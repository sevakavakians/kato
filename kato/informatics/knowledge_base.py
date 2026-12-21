import logging
import time
from collections import Counter
from itertools import chain

from kato import resolve_log_level
from kato.config.session_config import NODE_DEFAULT_PERSISTENCE, NODE_DEFAULTS
from kato.config.settings import get_settings
from kato.exceptions import DataConsistencyError, KatoV2Exception, RetiredPatternError, StorageError
from kato.informatics.metrics import average_emotives
from kato.storage.identifiers import PATTERN_NAME_RE
from kato.storage.redis_writer import counted_frequency

logger = logging.getLogger('kato.informatics.knowledge-base')
# Configure logging lazily


class SuperKnowledgeBase:
    "KnowledgeBase database using ClickHouse + Redis for hybrid storage"
    def __init__(self, primitive_id, settings=None):
        "Provide the primitive's ID."
        self.id = primitive_id

        # Accept settings via dependency injection, fallback to get_settings() for compatibility
        if settings is None:
            settings = get_settings()

        # Configure logger level if not already set
        if logger.level == 0:  # Logger level not set
            logger.setLevel(resolve_log_level(settings.logging.log_level))

        logger.info(f" Attaching knowledgebase for {self.id} using ClickHouse + Redis ...")
        try:
            # Get ClickHouse and Redis clients (REQUIRED)
            from kato.storage.clickhouse_writer import ClickHouseWriter
            from kato.storage.connection_manager import get_clickhouse_client, get_redis_client
            from kato.storage.metadata_router import MetadataRouter
            from kato.storage.redis_writer import RedisWriter

            clickhouse_client = get_clickhouse_client()
            redis_client = get_redis_client()

            if clickhouse_client is None:
                raise RuntimeError(
                    "ClickHouse client is required but not available. "
                    "Ensure ClickHouse is running: docker ps | grep clickhouse"
                )

            if redis_client is None:
                raise RuntimeError(
                    "Redis client is required but not available. "
                    "Ensure Redis is running: docker ps | grep redis"
                )

            # Initialize hybrid storage writers
            self.clickhouse_writer = ClickHouseWriter(self.id, clickhouse_client)
            self.redis_writer = RedisWriter(self.id, redis_client)
            self.metadata_router = MetadataRouter(
                kb_id=self.id,
                redis_writer=self.redis_writer,
                clickhouse_writer=self.clickhouse_writer,
            )

            self._copy_retirements_to_clickhouse()

            logger.info(f"SuperKnowledgeBase initialized for {self.id} with ClickHouse + Redis")
        except Exception as e:
            logger.error(f"FAILED! Exception: {e}")
            raise Exception(f"\nFAILED! KnowledgeBase Exception: {e}")
        return

    def _copy_retirements_to_clickhouse(self) -> None:
        """Copy tombstones that exist only in Redis into kato.retired_patterns.

        Retirements are recorded in ClickHouse before Redis now, but a node
        retired before that holds its tombstones in Redis alone. They are
        copied the first time KATO opens the node, so a Redis loss cannot undo
        them. Only names the table holds no row for are copied, with a version
        taken before Redis is read, so an un-retire running meanwhile (whose
        'active' row is newer) still wins. Nothing is copied the other way:
        only scripts/rehydrate_redis.py restores Redis from the table.

        Best effort: a failure is logged and the copy is tried again the next
        time a worker opens the node.
        """
        try:
            version = time.time_ns()
            redis_names = self.redis_writer.get_retired_pattern_ids()
            if not redis_names:
                return
            valid = [n for n in redis_names if PATTERN_NAME_RE.match(n)]
            recorded = self.clickhouse_writer.get_retirements(valid, include_active=True)
            missing = [n for n in valid if n not in recorded]
            if not missing:
                return
            records = self.redis_writer.get_retirement_records(missing)
            purged = [n for n in missing if records.get(n, {}).get('state') == 'purged']
            retired = [n for n in missing if n not in set(purged)]
            self.clickhouse_writer.record_retirements(retired, 'retired', version=version)
            self.clickhouse_writer.record_retirements(purged, 'purged', version=version)
            logger.info("Copied %d retirement(s) of %s from Redis to ClickHouse", len(missing), self.id)
        except Exception as e:
            logger.warning("Could not copy the retirements of %s to ClickHouse (retried when the "
                           "node is next opened): %s", self.id, e)

    def clear_all_memory(self):
        """
        Core machine learning function.
        Used only if there is a need to clear out the entire knowledgebase.
        Deletes all patterns from ClickHouse + Redis for this kb_id.
        """
        try:
            # Inserts go through the server-side async_insert queue and can sit
            # there for ~200ms. Drain it first, or a pattern learned just before
            # this call lands in the partition after we drop it.
            self.clickhouse_writer.flush_async_insert_queue()

            # Delete from ClickHouse (drop partitions): pattern rows and the
            # per-pattern metadata sidecar both partition by kb_id.
            self.clickhouse_writer.delete_all_patterns()
            self.metadata_router.delete_all_pattern_metadata()
            # The durable retirements go too, as the Redis tombstones do below.
            self.clickhouse_writer.delete_all_retirements()
            logger.info(f"Dropped ClickHouse partitions for kb_id: {self.id}")

            # Delete from Redis (delete all keys with kb_id prefix)
            deleted_count = self.redis_writer.delete_all_metadata()
            logger.info(f"Deleted {deleted_count} Redis keys for kb_id: {self.id}")

            # The node's distributed STM event log (and its consumer group): it
            # records STM operations on memory that no longer exists. Its key
            # is not under the kb_id prefix, so delete_all_metadata misses it.
            from kato.storage.redis_streams import stm_stream_key
            self.redis_writer.client.delete(stm_stream_key(self.id))

        except Exception as e:
            logger.error(f"Error clearing memory for {self.id}: {e}")
            raise

        return

    def __repr__(self):
        return f"<SuperKnowledgeBase {self.id}>"

    def node_config(self) -> dict:
        """The node's configuration in effect: its own values, defaults elsewhere.

        Returns {'values': field -> value in effect, 'own': field -> bool}.
        The fields shape what the node stores, so every session of the node
        uses them: max_persistence (emotives window), sort_symbols (event
        order, part of a pattern's name), vector_event_mode and
        vector_search_limit (the vector symbols of an event). Read from
        ClickHouse on every call rather than cached, so every worker sees a
        change at once.
        """
        own = self.clickhouse_writer.get_node_config()
        values = {key: NODE_DEFAULTS[key] if own.get(key) is None else own[key] for key in NODE_DEFAULTS}
        return {'values': values, 'own': {key: own.get(key) is not None for key in NODE_DEFAULTS}}

    def node_max_persistence(self) -> int:
        """The node's maximum emotives window: how many entries a pattern keeps.

        Every learn trims a pattern's stored window to this, whatever the
        learning session's `persistence`; a session's `persistence` only limits
        how many of the newest entries its predictions average. It is the
        node's own maximum when it has set one (POST
        /sessions/{id}/node-config, stored in ClickHouse kato.node_config),
        NODE_DEFAULT_PERSISTENCE otherwise.

        Read on every learn and prediction rather than cached, so every worker
        sees a change at once. Changing it does not rewrite stored windows: a
        raised maximum lets later learns keep more entries; a lowered one caps
        reads at once, and each later learn of a pattern trims its window.
        """
        own = self.clickhouse_writer.get_node_max_persistence()
        return NODE_DEFAULT_PERSISTENCE if own is None else own

    @staticmethod
    def _averaged_affinity(emotives) -> dict[str, float] | None:
        """The averaged emotives a learn adds to each of its symbols' affinity.

        The learn's affinity increments and their journal entry (the affinity
        ledger, so a purge can subtract exactly what was added: the averaged
        value depends on the rolling persistence window at this moment and
        cannot be recomputed later) are written in the learn's transaction
        (RedisWriter.apply_learn). None when the learn had no emotives.
        """
        if not emotives:
            return None
        return average_emotives(emotives if isinstance(emotives, list) else [emotives]) or None

    def _undo_learn(self, pattern_name, prev, *, metadata_written, release_claim, stage, error):
        """Give back what a failed learn wrote, then raise, so a retry counts it once.

        A learn's Redis writes are one transaction (RedisWriter.apply_learn),
        so when it fails none of them applied. What may remain is the
        metadata row this learn wrote: it is written back as it was (`prev`;
        for a new pattern, an empty row). That row then tells the retry the
        pattern's patterns_data row exists, so item 115's check writes no
        second one, and the retry does not append the same emotives again. A
        new pattern's learn also releases its claim (DEL, which a full Redis
        still accepts), so the retry takes the new-pattern branch again.

        Raises:
            StorageError: the learn is undone; retrying it is safe (503).
            DataConsistencyError: the metadata row could not be written back,
                so part of the learn stays applied; a blind retry would not be
                safe (500, with what was stored).
        """
        prev = prev or {}
        if metadata_written:
            try:
                self.metadata_router.upsert_pattern_metadata(
                    pattern_name=pattern_name,
                    emotives=prev.get('emotives', []),
                    metadata=prev.get('metadata', {}),
                    prev=prev,
                )
            except Exception as restore_error:
                logger.error("Could not restore the metadata of %s after a failed learn (%s): %s",
                             pattern_name, error, restore_error)
                raise DataConsistencyError(
                    resource_id=pattern_name,
                    consistency_type="learn partly applied",
                    message=(f"Learning pattern {pattern_name} failed ({stage}: {error}), and its "
                             f"stored emotives and metadata could not be put back: {restore_error}"),
                    context={
                        "persisted": {"patterns_metadata": "this learn's emotives and metadata"},
                        "not_persisted": "the pattern's frequency and symbol statistics",
                        "safe_recovery": ["Check the pattern with GET /pattern/{pattern_id} before learning it again"],
                    },
                ) from error
        if release_claim:
            self.redis_writer.release_new_pattern_claim(pattern_name)
        if isinstance(error, KatoV2Exception):
            raise error
        raise StorageError(
            storage_type="redis" if stage == "update symbol statistics" else "clickhouse",
            operation=stage,
            resource_id=self.id,
            message=f"Could not learn pattern {pattern_name} ({stage}): {error}. Nothing of it is counted; retry it.",
        ) from error

    def _merge_learned_metadata(self, existing_meta, emotives, metadata, persistence=None):
        """A stored row's emotives and metadata, with this learn's added.

        Emotives append to the rolling window, which keeps the last
        `persistence` entries; None (every learn from a session) means the
        node's maximum. Metadata values accumulate as sorted unique lists.
        """
        window = self.node_max_persistence() if persistence is None else persistence
        existing_meta = existing_meta or {}

        updated_emotives = existing_meta.get('emotives', [])
        if emotives:
            if not isinstance(updated_emotives, list):
                updated_emotives = []  # Reset if corrupted
            else:
                updated_emotives = list(updated_emotives)

            if isinstance(emotives, list):
                updated_emotives.extend(emotives)
            else:
                logger.warning(f"Received non-list emotives during re-learning: {type(emotives)}")
                updated_emotives.append(emotives)

            # Enforce the rolling window
            if len(updated_emotives) > window:
                updated_emotives = updated_emotives[-window:]

        updated_metadata = existing_meta.get('metadata', {})
        if metadata:
            merged_metadata = {}
            all_keys = set(updated_metadata.keys()) | set(metadata.keys())
            for key in all_keys:
                existing_values = set(updated_metadata.get(key, []))
                new_values = set(metadata.get(key, []))
                merged_metadata[key] = sorted(list(existing_values | new_values))
            updated_metadata = merged_metadata

        return updated_emotives, updated_metadata

    def learnPattern(self, pattern_object, emotives=None, metadata=None, persistence=None):
        """
        Core machine learning function.
        Store pattern in ClickHouse + Redis.

        Uses Redis SETNX on the frequency key as an atomic "is this brand new?"
        claim. This prevents the TOCTOU race where two uvicorn workers learning
        the same pattern hash simultaneously both see frequency=0 and both take
        the new-pattern branch (which would duplicate ClickHouse rows and
        double-increment global counters).

        Args:
            pattern_object: Pattern object with name, pattern_data, length
            emotives: Emotional context dictionary (optional)
            metadata: Additional metadata dictionary (optional)
            persistence: How many emotive entries the pattern's window keeps
                after this learn. None, as every learn from a session passes,
                means the node's maximum (node_max_persistence): a session's
                own `persistence` never trims the stored window.

        Returns:
            True if this is a new pattern, False if pattern already existed
        """
        if emotives is None:
            emotives = []  # Emotives are stored as rolling window lists, not dicts
        if metadata is None:
            metadata = {}

        try:
            logger.debug(f"[HYBRID] learnPattern() called for {pattern_object.name}")

            # A pattern's identity is the SHA1 of its data, so re-observing the
            # same sequence yields the same hash. Without this guard, learning
            # would silently resurrect a retired pattern and retirement could be
            # undone by accident. Reversible: un-retire it first if it should
            # exist again. Raises RetiredPatternError, which the API maps to 409
            # rather than 500 -- the caller retired it and can undo that.
            if pattern_object.name in self.redis_writer.get_retired_pattern_ids(
                [pattern_object.name]
            ):
                raise RetiredPatternError(pattern_object.name, kb_id=self.id)

            # The pattern's stored metadata row, read BEFORE anything is
            # written, whenever this learn has emotives or metadata to merge
            # into it (both branches below need it then). The read is strict:
            # if ClickHouse cannot answer, StorageError propagates with
            # nothing written, and the learn can simply be retried. Reading it
            # after the SETNX/INCR would leave a half-done learn behind, and
            # treating a failed read as "no row" wrote empty history and NULL
            # metrics over the stored row.
            existing_meta = None
            if emotives or metadata:
                existing_meta = self.metadata_router.get_metadata_for_merge(pattern_object.name)

            # Atomic "is this a brand-new pattern?" claim via Redis SETNX.
            # Only one worker can succeed for a given pattern hash; all others
            # see the key already exists and take the re-learn branch.
            freq_key = f"{self.id}:frequency:{pattern_object.name}"
            is_new = self.redis_writer.client.set(freq_key, 1, nx=True)

            # Precompute symbol counts (shared by both branches)
            all_symbols = list(chain(*pattern_object.pattern_data))
            symbol_counts = Counter(all_symbols)

            if is_new:
                # `is_new` comes from Redis, and Redis can be empty while
                # ClickHouse still holds the pattern's metadata row -- exactly
                # the state after a Redis loss + rehydrate-from-ClickHouse. The
                # stored row must be read, never assumed absent, or every
                # rehydrated pattern would lose its emotives, metadata and
                # precomputed metrics on its next learn.
                if existing_meta is None:
                    try:
                        existing_meta = self.metadata_router.get_metadata_for_merge(pattern_object.name)
                    except StorageError:
                        # Nothing else is written yet. Give back the claim --
                        # unless a concurrent re-learner has already counted
                        # it -- so a retry takes the same path.
                        self.redis_writer.release_new_pattern_claim(pattern_object.name)
                        raise

                # The same holds for the pattern's own row. Redis can lose a
                # frequency key (a Redis loss, an eviction) while ClickHouse
                # keeps the row, and patterns_data is a plain MergeTree: it
                # keeps a second, identical row, which GET /patterns/count and
                # finalize-training then counted as a second pattern.
                #
                # The metadata row read above tells the two cases apart for
                # free. Every learn writes it right after the pattern's row, so
                # a pattern without one is new to ClickHouse too: the common
                # case, and it costs no extra lookup. A pattern with one was
                # stored before and Redis lost it: only then look for the row,
                # by the whole sorting key. Strict, like the read above: a
                # failed check must not read as "absent" and write the second
                # row.
                already_stored = False
                if existing_meta:
                    try:
                        already_stored = self.clickhouse_writer.pattern_exists(
                            pattern_object.name, pattern_object.length, strict=True)
                    except StorageError:
                        self.redis_writer.release_new_pattern_claim(pattern_object.name)
                        raise

                # Sole winner of the new-pattern race. Persist row + initial metadata.
                if already_stored:
                    # Redis had not counted it, so the Redis side below still
                    # runs as for a new pattern: its frequency starts again at
                    # 1 and its symbol statistics are counted.
                    logger.warning(
                        "Pattern %s of %s is stored in ClickHouse but Redis had no "
                        "frequency for it -- possible Redis data loss or eviction. "
                        "Not writing a second row; its frequency restarts at 1.",
                        pattern_object.name, self.id)
                else:
                    try:
                        self.clickhouse_writer.write_pattern(pattern_object)
                    except Exception as e:
                        # The insert was refused, so nothing of this learn is stored
                        # but the claim. Give the claim back and drop the row the
                        # writer kept buffered: the answer is a 503 (retry), so the
                        # retry must take this path again, and the row must not be
                        # written later by another learn's flush on this worker
                        # (patterns_data keeps duplicate rows).
                        self.clickhouse_writer.discard_buffered(pattern_object.name)
                        self.redis_writer.release_new_pattern_claim(pattern_object.name)
                        raise StorageError(
                            storage_type="clickhouse",
                            operation="insert patterns_data",
                            resource_id=self.id,
                            message=f"Could not store pattern {pattern_object.name} in ClickHouse: {e}",
                        ) from e
                # NOTE: write_pattern uses server-side async_insert with
                # wait_for_async_insert=0, so the patterns_data row may lag the
                # call by up to async_insert_busy_timeout_ms before it is
                # queryable. (The metadata sidecar below uses wait=1.)

                if existing_meta:
                    # A rehydrated pattern: this learn adds to its stored
                    # history, as a re-learn would.
                    new_emotives, new_metadata = self._merge_learned_metadata(
                        existing_meta, emotives, metadata, persistence)
                else:
                    # Enforce the persistence window for NEW patterns
                    window = self.node_max_persistence() if persistence is None else persistence
                    new_emotives = emotives if emotives else []
                    if isinstance(new_emotives, list) and len(new_emotives) > window:
                        new_emotives = new_emotives[-window:]
                        logger.debug(f"[HYBRID] Trimmed emotives from {len(emotives)} to {window} entries for NEW pattern {pattern_object.name}")
                    new_metadata = metadata if metadata else {}

                # Write emotives + metadata via the migration router, keeping
                # the stored row's precomputed metrics (prev). Frequency is
                # owned by the SETNX above and never touched here (a SET would
                # clobber concurrent INCRs from re-learners). Then every Redis
                # write of the learn in one transaction: the symbol statistics
                # and global counters (total_unique_patterns etc. -- only the
                # SETNX winner adds them) and the affinity of its emotives.
                # A failure gives everything back (see _undo_learn), so the
                # 503 it answers is safe to retry.
                stage = "write patterns_metadata"
                try:
                    self.metadata_router.upsert_pattern_metadata(
                        pattern_name=pattern_object.name,
                        emotives=new_emotives,
                        metadata=new_metadata,
                        prev=existing_meta,
                    )
                    stage = "update symbol statistics"
                    self.redis_writer.apply_learn(
                        pattern_name=pattern_object.name,
                        symbol_counts=symbol_counts,
                        total_symbol_count=len(all_symbols),
                        is_new_pattern=True,
                        increment_frequency=False,
                        averaged_emotives=self._averaged_affinity(emotives),
                    )
                except Exception as e:
                    self._undo_learn(pattern_object.name, existing_meta,
                                     metadata_written=stage != "write patterns_metadata",
                                     release_claim=True, stage=stage, error=e)
                logger.debug(f"[HYBRID] Successfully learned new pattern {pattern_object.name} to ClickHouse + Redis")
                return True  # New pattern

            # Pattern already exists: merge emotives/metadata, then the INCR
            # and every other Redis write of the learn in one transaction. The
            # INCR used to come first, so a failure after it counted the learn
            # though the client was told to retry; now nothing is counted
            # unless everything is. existing_meta was read before anything was
            # written (strict), and is reused as `prev` so the upsert does not
            # re-issue the same SELECT.
            metadata_written = False
            stage = "write patterns_metadata"
            try:
                if emotives or metadata:
                    updated_emotives, updated_metadata = self._merge_learned_metadata(
                        existing_meta, emotives, metadata, persistence)

                    # Write emotives + metadata via the migration router.
                    # Frequency is owned by the INCR below and never touched here.
                    self.metadata_router.upsert_pattern_metadata(
                        pattern_name=pattern_object.name,
                        emotives=updated_emotives,
                        metadata=updated_metadata,
                        prev=existing_meta,
                    )
                    metadata_written = True
                    logger.debug(f"Updated emotives (len={len(updated_emotives)}) and metadata for pattern {pattern_object.name}")

                stage = "update symbol statistics"
                self.redis_writer.apply_learn(
                    pattern_name=pattern_object.name,
                    symbol_counts=symbol_counts,
                    total_symbol_count=len(all_symbols),
                    is_new_pattern=False,
                    increment_frequency=True,
                    averaged_emotives=self._averaged_affinity(emotives),
                )
            except Exception as e:
                self._undo_learn(pattern_object.name, existing_meta, metadata_written=metadata_written,
                                 release_claim=False, stage=stage, error=e)
            logger.debug(f"[HYBRID] Incremented frequency and symbol stats for pattern {pattern_object.name}")

            return False  # Not a new pattern

        except KatoV2Exception:
            # Propagate unchanged (RetiredPatternError, StorageError, ...). The
            # bare `except Exception` below would re-raise it as a plain
            # Exception, which upstream then wraps in LearningError, and
            # the typed error that carries its status code (409, 503) and recovery
            # suggestions would be lost three frames from where it was raised.
            raise
        except Exception as e:
            logger.error(f"[HYBRID] Exception in learnPattern: {pattern_object.name}, {e}")
            raise Exception(f"\nException in learnPattern: {pattern_object.name}, \n{e}")

    def getPattern(self, pattern, by="name"):
        """
        Core machine learning function.
        Retrieves a specific learned pattern using the pattern's hashed name as input parameter.

        Args:
            pattern: Pattern name (hash)
            by: Search field (default: "name")

        Returns:
            Dictionary with pattern data, or None if not found
        """
        try:
            # Drain the server's async_insert buffer if a learn has landed since
            # the last drain, so a pattern written moments ago is visible. The
            # previous flush_if_pending() call here drained only the client
            # buffer, empty at batch_size=1, and so did nothing.
            self.clickhouse_writer.ensure_visible(
                self.redis_writer.get_global_metadata().get('stats_version', 0)
            )

            # Get pattern data from ClickHouse. Strict: a failed read is a 503,
            # not None -- which answered 404 "not found" for a stored pattern.
            pattern_data = self.clickhouse_writer.get_pattern_data(pattern, strict=True)
            if not pattern_data:
                return None

            # Emotives and metadata from ClickHouse, frequency from Redis. Strict:
            # a failed read is a 503, not a pattern without them.
            pattern_metadata = self.metadata_router.get_metadata(pattern, strict=True)

            # A missing counter reads 0 from Redis. The pattern is in ClickHouse,
            # so it was learned at least once: count it as predictions do.
            recorded = int(pattern_metadata.get('frequency') or 0)
            if recorded < 1:
                logger.warning(
                    "Pattern %s of %s has no frequency in Redis -- possible Redis "
                    "data loss. Counting it as learned once.", pattern, self.id,
                )

            # Combine ClickHouse and Redis data
            result = {
                'name': pattern,
                'pattern_data': pattern_data['pattern_data'],
                'length': pattern_data['length'],
                'frequency': counted_frequency(recorded)
            }

            # Add emotives and metadata if present
            if 'emotives' in pattern_metadata:
                result['emotives'] = pattern_metadata['emotives']
            if 'metadata' in pattern_metadata:
                result['metadata'] = pattern_metadata['metadata']

            return result

        except KatoV2Exception:
            # StorageError keeps its 503 (see learnPattern).
            raise
        except Exception as e:
            raise Exception(f"\nException in getPattern ({pattern}): {e}")

    def close(self):
        """
        Release this processor's knowledge base: a no-op by design.

        The ClickHouse, Redis and Qdrant clients are shared by every processor
        in the process and owned by the connection manager, which closes them
        at shutdown; closing them here would break the other processors.
        """
        logger.debug(f"KnowledgeBase.close() called for {self.id} - connection managed centrally, no action taken")
        return
