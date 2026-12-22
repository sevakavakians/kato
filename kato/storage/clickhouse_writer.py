"""
ClickHouse Writer for Pattern Storage

Handles writing pattern data to ClickHouse patterns_data table with:
- Pattern data and metadata
- MinHash signatures for LSH
- LSH bands for fast similarity search
- Token sets for filtering
- Buffered batch inserts for high-throughput learning
"""

import json
import logging
import time
from datetime import datetime
from itertools import chain
from os import environ
from time import sleep
from typing import Any

from datasketch import MinHash

from kato.storage.identifiers import (
    PATTERN_NAMES_PER_STATEMENT,
    validate_kb_id,
    validate_pattern_name,
)

# Optional xxhash for faster MinHash computation (~3-5x speedup)
try:
    import xxhash
    XXHASH_AVAILABLE = True
except ImportError:
    XXHASH_AVAILABLE = False

logger = logging.getLogger('kato.storage.clickhouse_writer')

# MinHash hash function selection
# Set MINHASH_HASH_FUNC=xxhash to use xxhash (faster, requires reindexing existing patterns)
_MINHASH_HASH_FUNC_SETTING = environ.get('MINHASH_HASH_FUNC', 'sha1').lower()

def _get_minhash_hashfunc():
    """Get the configured MinHash hash function."""
    if _MINHASH_HASH_FUNC_SETTING == 'xxhash' and XXHASH_AVAILABLE:
        def _xxhash_func(b):
            return xxhash.xxh64(b).intdigest()
        return _xxhash_func
    return None  # Use datasketch default (SHA-1)

_MINHASH_HASHFUNC = _get_minhash_hashfunc()


def _is_privilege_refusal(exc: Exception) -> bool:
    """True when ClickHouse refused a statement for lack of privilege (code 497)."""
    text = str(exc)
    return 'ACCESS_DENIED' in text or 'Code: 497' in text or 'Not enough privileges' in text


class ClickHouseWriter:
    """Writes pattern data to ClickHouse.

    Client-side buffering is disabled by default (batch_size=1); batching is
    delegated to ClickHouse's server-side `async_insert` feature, which batches
    across all uvicorn workers rather than per-worker. This eliminates the
    cross-worker visibility gap that per-worker client buffers created during
    multi-worker deployments.
    """

    # Default batch size for client-side buffering. 1 means "no buffering —
    # flush on every write_pattern call". Server-side async_insert handles the
    # actual batching across all callers.
    DEFAULT_BATCH_SIZE = 1

    # Distinct from every possible stats_version, including 0.
    _UNDRAINED = object()

    # Class-level flag: ensure-DDL runs once per process, not once per kb_id.
    _metadata_table_ensured: bool = False

    # Set if SYSTEM FLUSH ASYNC INSERT QUEUE is refused. The privilege belongs to
    # the server, not to a kb_id, so one refusal applies to every writer in this
    # process and must not be rediscovered per call -- ensure_visible runs on the
    # read path.
    _async_flush_unavailable: bool = False

    # A read-path drain (ensure_visible) that takes longer than this answers
    # 503: a stalled ClickHouse must not hold a prediction, or the worker, for
    # the client's whole send/receive timeout.
    DRAIN_TIMEOUT_SECONDS = 2.0
    # The client those drains run on, built once per process at the first
    # drain: a client of its own, so the bound applies to the drain alone.
    # Two threads draining first at once may each build one; both work.
    _drain_client: Any = None

    def __init__(self, kb_id: str, clickhouse_client, batch_size: int = None):
        """
        Initialize ClickHouse writer.

        Args:
            kb_id: Knowledge base identifier (used for partitioning)
            clickhouse_client: ClickHouse client from connection manager
            batch_size: Number of patterns to buffer before auto-flush (default: DEFAULT_BATCH_SIZE, 1)
        """
        self.kb_id = kb_id
        self.client = clickhouse_client
        self.batch_size = batch_size or self.DEFAULT_BATCH_SIZE
        self.max_buffer_size = self.batch_size * 10  # Cap buffer to prevent OOM on persistent flush failures

        # Write buffer for batch inserts
        self._write_buffer: list[list] = []
        self._column_names: list[str] | None = None

        # Redis stats version at which this writer last drained the server's
        # async_insert queue. _UNDRAINED, not None or 0: delete_all_metadata
        # removes the version key and get_global_metadata then reports 0, which
        # is a real value that must still force a drain.
        self._last_drained_stats_version: object = self._UNDRAINED

        if not self.client:
            raise RuntimeError("ClickHouse client is required but was None")

        if _MINHASH_HASH_FUNC_SETTING == 'xxhash':
            if XXHASH_AVAILABLE:
                logger.info("MinHash using xxhash (faster). Existing patterns may need reindexing.")
            else:
                logger.warning("MINHASH_HASH_FUNC=xxhash but xxhash not installed. Using default SHA-1.")

        logger.debug(f"ClickHouseWriter initialized for kb_id: {kb_id}, batch_size: {self.batch_size}")

        # One-time DDL for the patterns_metadata sidecar (idempotent CREATE IF NOT EXISTS).
        # Lets the dual-write rollout succeed on clusters whose init.sql predates this column set.
        if not ClickHouseWriter._metadata_table_ensured:
            self._ensure_patterns_metadata_table()
            self._ensure_node_config_table()
            self._ensure_retired_patterns_table()
            ClickHouseWriter._metadata_table_ensured = True

    def _ensure_patterns_metadata_table(self) -> None:
        """Create the patterns_metadata sidecar table if it doesn't exist.

        Safe to run on every process startup. Existing tables are untouched
        because of CREATE TABLE IF NOT EXISTS. Logs a warning on failure rather
        than raising — if the DDL fails the metadata-write paths will surface
        the real error later.
        """
        ddl = """
            CREATE TABLE IF NOT EXISTS kato.patterns_metadata (
                kb_id                     String,
                name                      String,
                emotives                  String  DEFAULT '[]',
                metadata                  String  DEFAULT '{}',
                entropy                   Nullable(Float64),
                normalized_entropy        Nullable(Float64),
                global_normalized_entropy Nullable(Float64),
                tf_vector                 String  DEFAULT '{}',
                version                   UInt64,
                updated_at                DateTime64(3) DEFAULT now64(3)
            )
            ENGINE = ReplacingMergeTree(version)
            PARTITION BY kb_id
            ORDER BY (kb_id, name)
        """
        try:
            self.client.command(ddl)
            logger.debug("Ensured kato.patterns_metadata table exists")
        except Exception as e:
            logger.warning(f"Could not ensure kato.patterns_metadata table: {e}")

    # The node's own configuration fields, in kato.node_config column order.
    # NULL (None) in a field means its default.
    NODE_CONFIG_FIELDS = ('max_persistence', 'sort_symbols', 'vector_event_mode', 'vector_search_limit')

    def _ensure_node_config_table(self) -> None:
        """Create the node_config table if it doesn't exist (as init.sql does),
        and add any of its columns a table created earlier lacks.

        Same contract as _ensure_patterns_metadata_table: idempotent, and a
        failure is logged, not raised; reads and writes of the table surface it.
        """
        statements = [
            """
            CREATE TABLE IF NOT EXISTS kato.node_config (
                kb_id               String,
                max_persistence     Nullable(UInt8),
                sort_symbols        Nullable(Bool),
                vector_event_mode   Nullable(String),
                vector_search_limit Nullable(UInt8),
                version             UInt64,
                updated_at          DateTime64(3) DEFAULT now64(3)
            )
            ENGINE = ReplacingMergeTree(version)
            ORDER BY kb_id
            """,
            "ALTER TABLE kato.node_config ADD COLUMN IF NOT EXISTS sort_symbols Nullable(Bool) AFTER max_persistence",
            "ALTER TABLE kato.node_config ADD COLUMN IF NOT EXISTS vector_event_mode Nullable(String) AFTER sort_symbols",
            "ALTER TABLE kato.node_config ADD COLUMN IF NOT EXISTS vector_search_limit Nullable(UInt8) AFTER vector_event_mode",
        ]
        try:
            for statement in statements:
                self.client.command(statement)
            logger.debug("Ensured kato.node_config table exists")
        except Exception as e:
            logger.warning(f"Could not ensure kato.node_config table: {e}")

    def get_node_config(self) -> dict[str, Any]:
        """The node's own configuration: field -> value, None where it uses the default.

        The newest row for the kb_id wins (argMax on version), so no FINAL is
        needed. The fields are read through a tuple because argMax skips NULL
        values, which would bring back a value that a reset to the default
        replaced.

        Raises:
            StorageError: ClickHouse could not answer. Never read as "not set":
                a learn would trim stored windows, or order symbols, by the
                defaults instead.
        """
        try:
            # The columns are NODE_CONFIG_FIELDS, in order, written out so the
            # statement is a literal.
            result = self.client.query(
                "SELECT count(), argMax(tuple(max_persistence, sort_symbols, "
                "vector_event_mode, vector_search_limit), version) "
                "FROM kato.node_config WHERE kb_id = %(kb_id)s",
                parameters={'kb_id': self.kb_id},
            )
        except Exception as e:
            from kato.exceptions import StorageError

            logger.error(f"Failed to read the node configuration of {self.kb_id}: {e}")
            raise StorageError(
                storage_type="clickhouse", operation="read node configuration",
                resource_id=self.kb_id,
                message=f"Could not read the node configuration of {self.kb_id}: {e}",
            ) from e
        rows, values = result.result_rows[0] if result.result_rows else (0, None)
        if not rows or values is None:
            return dict.fromkeys(self.NODE_CONFIG_FIELDS)
        config = dict(zip(self.NODE_CONFIG_FIELDS, values, strict=True))
        for key in ('max_persistence', 'vector_search_limit'):
            if config[key] is not None:
                config[key] = int(config[key])
        if config['sort_symbols'] is not None:
            config['sort_symbols'] = bool(config['sort_symbols'])
        return config

    def get_node_max_persistence(self) -> int | None:
        """The node's own maximum emotives window, or None when it uses the default."""
        return self.get_node_config()['max_persistence']

    def set_node_config(self, config: dict[str, Any]) -> None:
        """Write the node's whole configuration (every field; None = default).

        A synchronous insert, so the next read on any worker sees it. clear-all
        drops the node's pattern partitions and leaves this table alone: the
        configuration is the node's, not its memory.
        """
        row = [self.kb_id] + [config.get(key) for key in self.NODE_CONFIG_FIELDS] + [time.time_ns(), datetime.now()]
        try:
            self.client.insert(
                'kato.node_config',
                [row],
                column_names=['kb_id', *self.NODE_CONFIG_FIELDS, 'version', 'updated_at'],
                settings={'async_insert': 0},
            )
        except Exception as e:
            from kato.exceptions import StorageError

            logger.error(f"Failed to write the node configuration of {self.kb_id}: {e}")
            raise StorageError(
                storage_type="clickhouse", operation="write node configuration",
                resource_id=self.kb_id,
                message=f"Could not write the node configuration of {self.kb_id}: {e}",
            ) from e

    # States of kato.retired_patterns. 'active' records an un-retire.
    RETIREMENT_STATES = ('retired', 'purged', 'active')

    def _ensure_retired_patterns_table(self) -> None:
        """Create the retired_patterns table if it doesn't exist (as init.sql does).

        Same contract as _ensure_node_config_table: idempotent, and a failure
        is logged, not raised; reads and writes of the table surface it.
        """
        ddl = """
            CREATE TABLE IF NOT EXISTS kato.retired_patterns (
                kb_id       String,
                name        String,
                state       LowCardinality(String),
                version     UInt64,
                updated_at  DateTime64(3) DEFAULT now64(3)
            )
            ENGINE = ReplacingMergeTree(version)
            PARTITION BY kb_id
            ORDER BY (kb_id, name)
        """
        try:
            self.client.command(ddl)
            logger.debug("Ensured kato.retired_patterns table exists")
        except Exception as e:
            logger.warning(f"Could not ensure kato.retired_patterns table: {e}")

    def _retirements_failed(self, operation: str, error: Exception):
        from kato.exceptions import StorageError

        logger.error(f"Failed to {operation} of {self.kb_id}: {error}")
        return StorageError(
            storage_type="clickhouse", operation=operation, resource_id=self.kb_id,
            message=f"Could not {operation} of {self.kb_id}: {error}",
        )

    def get_retirements(self, names: list[str] | None = None, *, include_active: bool = False) -> dict[str, str]:
        """The node's recorded retirements: name -> 'retired' or 'purged'.

        The durable copy of the Redis tombstones (RedisWriter.retired_patterns_key);
        the newest row of a name wins. A name whose newest row is 'active' was
        un-retired: left out unless `include_active`.

        Raises:
            StorageError: ClickHouse could not answer. Never read as "nothing
                retired".
        """
        sql = ("SELECT name, argMax(state, version) AS state FROM kato.retired_patterns "
               "WHERE kb_id = %(kb_id)s")
        parameters: dict[str, Any] = {'kb_id': self.kb_id}
        if names is not None:
            if not names:
                return {}
            sql += " AND name IN %(names)s"
            parameters['names'] = [validate_pattern_name(n) for n in names]
        sql += " GROUP BY name"
        try:
            rows = self.client.query(sql, parameters=parameters).result_rows
        except Exception as e:
            raise self._retirements_failed("read the retired patterns", e) from e
        return {name: state for name, state in rows if include_active or state != 'active'}

    def record_retirements(self, names: list[str], state: str, *, version: int | None = None) -> None:
        """Record `state` for each name, newer than any earlier row of it.

        A synchronous insert, so the row is durable (and readable on every
        worker) before the caller changes Redis.

        Raises:
            StorageError: ClickHouse refused the insert; nothing was recorded.
        """
        if state not in self.RETIREMENT_STATES:
            raise ValueError(f"unknown retirement state {state!r}")
        if not names:
            return
        version = time.time_ns() if version is None else version
        now = datetime.now()
        rows = [[self.kb_id, validate_pattern_name(name), state, version, now] for name in names]
        try:
            self.client.insert(
                'kato.retired_patterns',
                rows,
                column_names=['kb_id', 'name', 'state', 'version', 'updated_at'],
                settings={'async_insert': 0},
            )
        except Exception as e:
            raise self._retirements_failed(f"record {len(rows)} pattern(s) as {state}", e) from e

    def delete_all_retirements(self) -> None:
        """Drop the node's retirement partition (clear-all forgets them, as it
        does the Redis tombstones)."""
        safe_kb_id = validate_kb_id(self.kb_id)
        try:
            self.client.command(f"ALTER TABLE kato.retired_patterns DROP PARTITION '{safe_kb_id}'")
        except Exception as e:
            if "doesn't exist" in str(e).lower() or "not found" in str(e).lower():
                return
            raise self._retirements_failed("drop the retired patterns", e) from e

    @property
    def has_pending(self) -> bool:
        """Check if there are unflushed patterns in the write buffer."""
        return len(self._write_buffer) > 0

    def flush_if_pending(self) -> int:
        """Flush the write buffer only if there are pending patterns.

        Returns:
            Number of patterns flushed (0 if buffer was empty)
        """
        if self._write_buffer:
            return self.flush()
        return 0

    def flush_async_insert_queue(self, client: Any = None, strict: bool = False) -> None:
        """Drain the ClickHouse server-side async_insert queue to the target table.

        With async_insert=1 and wait_for_async_insert=0, inserted rows sit in the
        server's async buffer for up to async_insert_busy_timeout_ms (~200ms by
        default) before they become queryable. Callers that need read-your-writes
        at a checkpoint (finalize_training) call this to force an immediate drain.

        Args:
            client: The client to run it on (default: the writer's own).
            strict: Raise StorageError when ClickHouse fails to answer (a
                timeout, a lost connection). Otherwise that is logged and the
                caller goes on, as it did before the drain existed.

        A refusal of the statement itself (ACCESS_DENIED: the user lacks the
        privilege) is latched for the process and never raises: it will not
        change, so it costs one attempt. Any other failure is not latched: a
        ClickHouse that stalled once answers the next drain.
        """
        if ClickHouseWriter._async_flush_unavailable:
            # Already established that this server refuses the statement. Do not
            # retry and do not sleep: this runs on the read path, where a 0.5s
            # sleep per prediction would be far worse than the staleness it is
            # trying to avoid.
            return

        try:
            (client or self.client).command('SYSTEM FLUSH ASYNC INSERT QUEUE')
            logger.debug(f"Flushed server async_insert queue (kb_id={self.kb_id})")
        except Exception as e:
            if _is_privilege_refusal(e):
                # Requires a privilege the default deployment grants. Latch the
                # refusal so it costs one attempt per process, and say plainly
                # what is lost.
                ClickHouseWriter._async_flush_unavailable = True
                logger.warning(
                    "SYSTEM FLUSH ASYNC INSERT QUEUE was refused (%s). Read-your-writes "
                    "is disabled for this process: a prediction issued within "
                    "async_insert_busy_timeout of a learn may not see the new pattern. "
                    "Grant the privilege to restore it.", e
                )
                return
            if strict:
                from kato.exceptions import StorageError

                raise StorageError(
                    storage_type="clickhouse",
                    operation="flush async insert queue",
                    resource_id=self.kb_id,
                    message=(f"ClickHouse did not make the latest learns of {self.kb_id} "
                             f"queryable: {e}"),
                ) from e
            logger.warning("SYSTEM FLUSH ASYNC INSERT QUEUE failed (%s); patterns learned "
                           "in the last moments may not be queryable yet", e)

    @classmethod
    def _bounded_drain_client(cls) -> Any:
        """The process's drain client (DRAIN_TIMEOUT_SECONDS), or None without ClickHouse."""
        if cls._drain_client is None:
            from kato.storage.connection_manager import get_connection_manager

            cls._drain_client = get_connection_manager().build_clickhouse_client(
                name='drain', send_receive_timeout=cls.DRAIN_TIMEOUT_SECONDS)
        return cls._drain_client

    def ensure_visible(self, stats_version, flush_client_buffer: bool = True) -> bool:
        """Make patterns written since our last drain queryable.

        flush() inserts with wait_for_async_insert=0, so a row is enqueued in the
        server's async buffer and is not queryable until that buffer flushes.
        ClickHouse adapts the delay between async_insert_busy_timeout_min_ms and
        _max_ms (50ms and 200ms by default), increasing it under load -- so the
        window is widest exactly when traffic is heaviest.

        Without this, a prediction issued straight after a learn can miss the new
        pattern. Observed directly: for one symbol the fast path's query logged
        "No patterns found" and then, 182ms later, "Found 1 patterns", with
        nothing changing but time. finalize-training is documented as optional,
        so callers are entitled to predict immediately after learning.

        Gated on `stats_version`, the Redis stamp bumped by every learnPattern
        (RedisWriter.batch_update_symbol_stats). Two properties make it the right
        gate. It is written *after* write_pattern enqueues the insert, so
        observing a new version implies the row is already in the server's buffer
        and a drain will expose it. And it is shared across uvicorn workers, which
        an instance flag could not be: each worker process holds its own
        ClickHouseWriter, so a learn served by one worker must be visible to a
        prediction served by another.

        Drains are therefore bounded by learns, not by reads: a workload that
        stops learning stops draining. That matters because the statement is
        server-global.

        Compared by equality only, never ordering: the value is a wall-clock
        time.time_ns() from whichever worker wrote last, so it is not monotonic
        across workers whose clocks differ.

        The drain runs on a client of its own and is bounded by
        DRAIN_TIMEOUT_SECONDS: a ClickHouse that does not answer in time is a
        StorageError (503, safe to retry), and the version is left undrained so
        the next call drains again.

        Args:
            stats_version: `stats_version` from RedisWriter.get_global_metadata()
            flush_client_buffer: Also flush this writer's client-side buffer.
                Only on the event loop, where learns fill and flush it: a flush
                from a thread could race a learn's write_pattern and insert its
                row twice. A thread passes False; it needs no flush, because
                write_pattern sends each row (batch_size 1) before the learn
                bumps stats_version, and a failed write leaves nothing buffered.

        Returns:
            True if a drain was performed, False if it was unnecessary.

        Raises:
            StorageError: ClickHouse did not complete the drain in time.
        """
        if stats_version == self._last_drained_stats_version:
            return False

        if flush_client_buffer:
            self.flush_if_pending()
        self.flush_async_insert_queue(client=self._bounded_drain_client(), strict=True)
        self._last_drained_stats_version = stats_version
        return True

    def _prepare_row(self, pattern_object) -> dict:
        """
        Prepare a row for ClickHouse insertion from a pattern object.

        Computes MinHash signature, LSH bands, and token set.

        Args:
            pattern_object: Pattern object with name, pattern_data, length

        Returns:
            Dictionary with all column values
        """
        # Pre-encode all tokens to bytes at once (avoids per-iteration overhead)
        all_tokens = list(chain(*pattern_object.pattern_data))
        encoded_tokens = [token.encode('utf8') for token in all_tokens]

        # Compute MinHash signature for LSH (100 permutations)
        if _MINHASH_HASHFUNC:
            minhash = MinHash(num_perm=100, hashfunc=_MINHASH_HASHFUNC)
        else:
            minhash = MinHash(num_perm=100)
        for encoded_token in encoded_tokens:
            minhash.update(encoded_token)
        minhash_sig = list(minhash.hashvalues)

        # Compute LSH bands (20 bands, 5 rows each)
        lsh_bands = []
        for i in range(20):
            band = minhash_sig[i*5:(i+1)*5]
            band_hash = abs(hash(tuple(band)))
            lsh_bands.append(band_hash)

        # Distinct tokens, sorted: a set's own order follows the process hash
        # seed, and the stored row should not depend on which worker wrote it.
        token_set = sorted(set(all_tokens))

        token_count = len(token_set)
        first_token = pattern_object.pattern_data[0][0] if pattern_object.pattern_data and pattern_object.pattern_data[0] else ''
        last_token = pattern_object.pattern_data[-1][-1] if pattern_object.pattern_data and pattern_object.pattern_data[-1] else ''

        now = datetime.now()

        return {
            'kb_id': self.kb_id,
            'name': pattern_object.name,
            'pattern_data': pattern_object.pattern_data,
            'length': pattern_object.length,
            'token_set': token_set,
            'token_count': token_count,
            'minhash_sig': minhash_sig,
            'lsh_bands': lsh_bands,
            'first_token': first_token,
            'last_token': last_token,
            'created_at': now,
            'updated_at': now
        }

    def write_pattern(self, pattern_object) -> bool:
        """
        Buffer pattern for batch insertion into ClickHouse.

        Patterns are accumulated in an internal buffer and flushed to ClickHouse
        when the buffer reaches batch_size. Call flush() to write remaining
        buffered patterns.

        Args:
            pattern_object: Pattern object with name, pattern_data, length

        Returns:
            True if pattern was buffered (and possibly flushed) successfully

        Raises:
            Exception: If row preparation or flush fails
        """
        try:
            row = self._prepare_row(pattern_object)

            if self.batch_size <= 1:
                # Unbuffered (the default, and every request path): this call
                # inserts its own row and touches no shared state. Learns run
                # off the event loop, several at a time on one worker, so a
                # shared buffer could have one learn's flush send another's
                # row twice, or clear it unsent.
                self._insert_rows([list(row.values())], list(row.keys()))
                logger.debug(f"Inserted pattern {pattern_object.name}")
                return True

            # Batched: for a single caller that loads many patterns.
            # Set column names on first write
            if self._column_names is None:
                self._column_names = list(row.keys())

            self._write_buffer.append(list(row.values()))

            # Auto-flush when buffer is full
            if len(self._write_buffer) >= self.batch_size:
                self.flush()

            logger.debug(f"Buffered pattern {pattern_object.name} (buffer: {len(self._write_buffer)}/{self.batch_size})")
            return True

        except Exception as e:
            import traceback
            logger.error(f"Failed to prepare pattern {pattern_object.name}: {type(e).__name__}: {e}")
            logger.error(f"Traceback: {traceback.format_exc()}")
            raise

    def discard_buffered(self, name: str) -> int:
        """Drop a pattern's rows from the client buffer, after its insert failed.

        flush() keeps a failed batch buffered, so the next write sends it again.
        A learn whose insert fails answers 503 -- nothing written, retry -- so
        its row must not be written later by another learn's flush. Rows of
        other patterns stay.

        Returns:
            Number of rows dropped
        """
        if not self._write_buffer or not self._column_names:
            return 0
        index = self._column_names.index('name')
        kept = [row for row in self._write_buffer if row[index] != name]
        dropped = len(self._write_buffer) - len(kept)
        self._write_buffer = kept
        return dropped

    def flush(self) -> int:
        """
        Flush buffered patterns to ClickHouse in a single batch insert.

        Returns:
            Number of patterns flushed

        Raises:
            Exception: If batch insert fails
        """
        if not self._write_buffer:
            return 0

        count = len(self._write_buffer)
        try:
            self._insert_rows(self._write_buffer, self._column_names)
            self._write_buffer.clear()
            return count
        except Exception:
            # Prevent unbounded buffer growth on persistent failures
            if len(self._write_buffer) > self.max_buffer_size:
                dropped = len(self._write_buffer) - self.max_buffer_size
                self._write_buffer = self._write_buffer[dropped:]
                logger.error(f"Write buffer exceeded max size, dropped {dropped} oldest entries (kept {self.max_buffer_size})")
            raise

    def _insert_rows(self, rows: list[list], column_names: list[str]) -> None:
        """Insert pattern rows into kato.patterns_data; raises if the insert fails.

        async_insert=1: the server batches inserts across all clients
        (multi-worker safe; batches flush at ~1 MiB or the busy timeout).
        wait_for_async_insert=0 returns once the rows are in the server's
        buffer, so they become queryable up to the busy timeout later;
        ensure_visible drains that buffer before a prediction that needs them.
        """
        try:
            self.client.insert(
                'kato.patterns_data',
                rows,
                column_names=column_names,
                settings={
                    'async_insert': 1,
                    'wait_for_async_insert': 0,
                },
            )
            logger.debug(f"Inserted {len(rows)} pattern row(s) into ClickHouse (kb_id={self.kb_id})")
        except Exception as e:
            import traceback
            logger.error(f"Failed to insert {len(rows)} pattern row(s) into ClickHouse: "
                         f"{type(e).__name__}: {e}")
            logger.error(f"Traceback: {traceback.format_exc()}")
            raise

    def delete_all_patterns(self) -> bool:
        """
        Drop entire partition for this kb_id.

        This is much faster than deleting individual rows,
        as ClickHouse can drop the entire partition atomically.

        Returns:
            True if deletion successful

        Raises:
            Exception: If partition drop fails
        """
        try:
            # Drop partition by kb_id (specify database name).
            # DROP PARTITION does not accept bound parameters, so the kb_id is
            # allowlist-validated before it is inlined into statement text.
            safe_kb_id = validate_kb_id(self.kb_id)
            self.client.command(f"ALTER TABLE kato.patterns_data DROP PARTITION '{safe_kb_id}'")
            logger.info(f"Dropped ClickHouse partition for kb_id: {self.kb_id}")
            return True

        except Exception as e:
            # Partition might not exist if no patterns were ever written
            if "doesn't exist" in str(e).lower() or "not found" in str(e).lower():
                logger.debug(f"Partition {self.kb_id} doesn't exist, nothing to drop")
                return True
            logger.error(f"Failed to drop partition {self.kb_id}: {e}")
            raise

    def count_patterns(self, *, strict: bool = False) -> int:
        """
        Count patterns for this kb_id.

        Args:
            strict: Raise StorageError when ClickHouse cannot answer, instead
                of returning 0 as if the node had no patterns. GET
                /patterns/count passes True: a failed count answered 200 with 0.

        Returns:
            Number of distinct patterns in ClickHouse for this kb_id. A pattern
            can have more than one patterns_data row (a plain MergeTree keeps
            duplicates; a learn before the fix of item 115 wrote a second row
            when Redis had lost the pattern's frequency key), so this counts
            names, not rows.
        """
        try:
            result = self.client.query(
                "SELECT uniqExact(name) FROM kato.patterns_data WHERE kb_id = %(kb_id)s",
                parameters={'kb_id': self.kb_id},
            )
            count = result.result_rows[0][0] if result.result_rows else 0
            return count

        except Exception as e:
            logger.error(f"Failed to count patterns for {self.kb_id}: {e}")
            if strict:
                from kato.exceptions import StorageError

                raise StorageError(
                    storage_type="clickhouse", operation="count patterns_data",
                    resource_id=self.kb_id,
                    message=f"Could not count the patterns of {self.kb_id}: {e}",
                ) from e
            return 0

    def pattern_exists(self, pattern_name: str, length: int | None = None, *,
                       strict: bool = False) -> bool:
        """
        Check if pattern exists in ClickHouse.

        Args:
            pattern_name: Pattern name (hash)
            length: The pattern's length, when known. With it the lookup uses
                the whole sorting key (kb_id, length, name), so it reads one
                granule rather than every length range of the partition.
            strict: Raise StorageError when ClickHouse cannot answer, instead
                of returning False as if the pattern were absent. The learn
                path passes True: a failed check read as "absent" would write
                a second row of a stored pattern.

        Returns:
            True if pattern exists
        """
        try:
            if length is None:
                result = self.client.query(
                    "SELECT 1 FROM kato.patterns_data "
                    "WHERE kb_id = %(kb_id)s AND name = %(name)s LIMIT 1",
                    parameters={'kb_id': self.kb_id, 'name': pattern_name},
                )
            else:
                result = self.client.query(
                    "SELECT 1 FROM kato.patterns_data "
                    "WHERE kb_id = %(kb_id)s AND length = %(length)s AND name = %(name)s LIMIT 1",
                    parameters={'kb_id': self.kb_id, 'length': length, 'name': pattern_name},
                )
            return bool(result.result_rows)

        except Exception as e:
            logger.error(f"Failed to check if pattern {pattern_name} exists: {e}")
            if strict:
                from kato.exceptions import StorageError

                raise StorageError(
                    storage_type="clickhouse", operation="read patterns_data",
                    resource_id=self.kb_id,
                    message=f"Could not check whether {pattern_name} is stored in {self.kb_id}: {e}",
                ) from e
            return False

    def get_pattern_data(self, pattern_name: str, *, strict: bool = False) -> dict[str, Any] | None:
        """
        Retrieve pattern data from ClickHouse.

        Args:
            pattern_name: Pattern name (hash)
            strict: Raise StorageError when ClickHouse cannot be read, instead
                of returning None as if the pattern did not exist. GET /pattern
                passes True: a failed read answered 404 "not found".

        Returns:
            Dictionary with pattern_data and length, or None if not found
        """
        try:
            result = self.client.query(
                "SELECT pattern_data, length FROM kato.patterns_data "
                "WHERE kb_id = %(kb_id)s AND name = %(name)s",
                parameters={'kb_id': self.kb_id, 'name': pattern_name},
            )

            if not result.result_rows:
                return None

            pattern_data, length = result.result_rows[0]
            return {
                'pattern_data': pattern_data,
                'length': length,
                'name': pattern_name
            }

        except Exception as e:
            logger.error(f"Failed to get pattern data for {pattern_name}: {e}")
            if strict:
                from kato.exceptions import StorageError

                raise StorageError(
                    storage_type="clickhouse",
                    operation="read patterns_data",
                    resource_id=self.kb_id,
                    message=f"Could not read pattern {pattern_name} of {self.kb_id}: {e}",
                ) from e
            return None

    # ── Pattern metadata sidecar (offloaded from Redis) ─────────────────

    _METADATA_COLUMNS = (
        'kb_id', 'name', 'emotives', 'metadata',
        'entropy', 'normalized_entropy', 'global_normalized_entropy',
        'tf_vector', 'version', 'updated_at'
    )

    def _build_metadata_row(
        self,
        name: str,
        emotives: list[dict] | None,
        metadata: dict | None,
        entropy: float | None,
        normalized_entropy: float | None,
        global_normalized_entropy: float | None,
        tf_vector: dict | None,
        version: int,
        now: datetime,
    ) -> list:
        return [
            self.kb_id,
            name,
            json.dumps(emotives if emotives is not None else []),
            json.dumps(metadata if metadata is not None else {}),
            entropy,
            normalized_entropy,
            global_normalized_entropy,
            json.dumps(tf_vector if tf_vector is not None else {}),
            version,
            now,
        ]

    def write_pattern_metadata(
        self,
        name: str,
        emotives: list[dict] | None = None,
        metadata: dict | None = None,
        entropy: float | None = None,
        normalized_entropy: float | None = None,
        global_normalized_entropy: float | None = None,
        tf_vector: dict | None = None,
    ) -> bool:
        """
        INSERT a row into patterns_metadata (ReplacingMergeTree dedupes by (kb_id, name)).

        Callers must provide the full intended state of the row. To preserve
        existing fields, read via get_pattern_metadata_batch first and merge
        in Python — there is no partial-update semantics, omitted columns are
        written as their DEFAULTs.

        The row carries a strictly-monotonic `version` (time.time_ns()) that
        serves as the ReplacingMergeTree version and the argMax read tiebreaker,
        so a later write to the same (kb_id, name) always wins — even when two
        writes land in the same wall-clock second. Metadata is low-volume, so
        this uses wait_for_async_insert=1 for immediate read-after-write
        visibility (unlike the high-throughput patterns_data path).
        """
        try:
            row = self._build_metadata_row(
                name, emotives, metadata,
                entropy, normalized_entropy, global_normalized_entropy,
                tf_vector, time.time_ns(), datetime.now(),
            )
            self.client.insert(
                'kato.patterns_metadata',
                [row],
                column_names=list(self._METADATA_COLUMNS),
                settings={'async_insert': 1, 'wait_for_async_insert': 1},
            )
            return True
        except Exception as e:
            logger.error(f"Failed to write metadata for pattern {name}: {e}")
            raise

    def write_pattern_metadata_batch(self, rows: list[dict]) -> int:
        """
        Bulk INSERT multiple metadata rows in one ClickHouse call.

        Each dict accepts the same keys as write_pattern_metadata's kwargs
        (name, emotives, metadata, entropy, normalized_entropy,
        global_normalized_entropy, tf_vector). Missing keys → DEFAULT.
        """
        if not rows:
            return 0
        now = datetime.now()
        # Strictly-increasing version per row (base ns + index) so even repeated
        # names within one batch get distinct, monotonic versions.
        base_version = time.time_ns()
        values = [
            self._build_metadata_row(
                r['name'],
                r.get('emotives'),
                r.get('metadata'),
                r.get('entropy'),
                r.get('normalized_entropy'),
                r.get('global_normalized_entropy'),
                r.get('tf_vector'),
                base_version + i,
                now,
            )
            for i, r in enumerate(rows)
        ]
        try:
            self.client.insert(
                'kato.patterns_metadata',
                values,
                column_names=list(self._METADATA_COLUMNS),
                settings={'async_insert': 1, 'wait_for_async_insert': 1},
            )
            logger.debug(f"Batch wrote {len(rows)} metadata rows (kb_id={self.kb_id})")
            return len(rows)
        except Exception as e:
            logger.error(f"Failed to batch write {len(rows)} metadata rows: {e}")
            raise

    def get_pattern_metadata_batch(self, names: list[str], *, strict: bool = False) -> dict[str, dict]:
        """
        Batch fetch metadata for multiple patterns.

        Uses argMax(field, version) GROUP BY name to retrieve the latest
        values across unmerged ReplacingMergeTree parts, without depending on
        the FINAL modifier's merge timing. `version` is a strictly-monotonic
        time.time_ns() stamp, so same-second re-writes are ordered correctly
        (the prior DateTime `updated_at` version tied at 1-second resolution
        and could return a stale row).

        Args:
            names: Pattern names (plain hashes).
            strict: Raise StorageError if any part of the read fails. Every
                caller that writes rows built from this read must pass True:
                a failed read returned as "no rows" makes it write empty
                emotives/metadata or NULL metrics over good data, and argMax
                then serves the newer, empty row. The default (False) suits
                read-only callers (predictions), which degrade instead: a chunk
                that fails is logged and left out of the result.

        Returns:
            Dict mapping pattern_name → {emotives, metadata, entropy,
            normalized_entropy, global_normalized_entropy, tf_vector}.
            Patterns absent from the table are omitted from the result —
            callers must default appropriately.
        """
        if not names:
            return {}

        # Chunk here, at the point the IN list is built, rather than leaving it
        # to callers. The names are expanded into the statement text, and
        # ClickHouse rejects anything over max_query_size (262144 bytes) -- at
        # ~42 bytes per quoted SHA1 that is roughly 6000 names.
        merged: dict[str, dict] = {}
        for start in range(0, len(names), PATTERN_NAMES_PER_STATEMENT):
            chunk = names[start:start + PATTERN_NAMES_PER_STATEMENT]
            try:
                merged.update(self._query_metadata_chunk(chunk))
            except Exception as e:
                logger.error(
                    f"Failed to batch get pattern metadata for {len(chunk)} patterns "
                    f"(names {start}..{start + len(chunk) - 1} of {len(names)}): {e}"
                )
                if strict:
                    from kato.exceptions import StorageError

                    raise StorageError(
                        storage_type="clickhouse",
                        operation="read patterns_metadata",
                        resource_id=self.kb_id,
                        message=f"Could not read pattern metadata for {self.kb_id}: {e}",
                        context={
                            "names_requested": len(names),
                            "failed_chunk_start": start,
                            "failed_chunk_size": len(chunk),
                        },
                    ) from e
        return merged

    def _query_metadata_chunk(self, names: list[str]) -> dict[str, dict]:
        """One metadata query for at most PATTERN_NAMES_PER_STATEMENT names. Raises on failure."""
        result = self.client.query(
            """
            SELECT
              name,
              argMax(emotives, version)                  AS emotives,
              argMax(metadata, version)                  AS metadata,
              argMax(entropy, version)                   AS entropy,
              argMax(normalized_entropy, version)        AS normalized_entropy,
              argMax(global_normalized_entropy, version) AS global_normalized_entropy,
              argMax(tf_vector, version)                 AS tf_vector
            FROM kato.patterns_metadata
            WHERE kb_id = %(kb_id)s AND name IN %(names)s
            GROUP BY name
            """,
            parameters={'kb_id': self.kb_id, 'names': tuple(names)},
        )
        out: dict[str, dict] = {}
        for row in result.result_rows:
            (
                name,
                emotives_str,
                metadata_str,
                entropy,
                norm_entropy,
                global_norm_entropy,
                tf_str,
            ) = row
            entry: dict[str, Any] = {'name': name}
            try:
                entry['emotives'] = json.loads(emotives_str) if emotives_str else []
            except (json.JSONDecodeError, TypeError):
                entry['emotives'] = []
            try:
                entry['metadata'] = json.loads(metadata_str) if metadata_str else {}
            except (json.JSONDecodeError, TypeError):
                entry['metadata'] = {}
            if entropy is not None:
                entry['entropy'] = float(entropy)
            if norm_entropy is not None:
                entry['normalized_entropy'] = float(norm_entropy)
            if global_norm_entropy is not None:
                entry['global_normalized_entropy'] = float(global_norm_entropy)
            try:
                entry['tf_vector'] = json.loads(tf_str) if tf_str else {}
            except (json.JSONDecodeError, TypeError):
                entry['tf_vector'] = {}
            out[name] = entry
        return out

    def delete_pattern_metadata(self, name: str) -> bool:
        """Delete a single pattern's metadata row (async ALTER ... DELETE)."""
        try:
            # ALTER ... DELETE does not accept bound parameters; validate the
            # identifiers against a strict allowlist before inlining them.
            safe_kb_id = validate_kb_id(self.kb_id)
            safe_name = validate_pattern_name(name)
            self.client.command(
                f"ALTER TABLE kato.patterns_metadata "
                f"DELETE WHERE kb_id = '{safe_kb_id}' AND name = '{safe_name}'"
            )
            return True
        except Exception as e:
            logger.error(f"Failed to delete metadata for pattern {name}: {e}")
            return False

    def purge_patterns(self, names: list[str]) -> int:
        """Irreversibly delete pattern rows and their metadata for this kb_id.

        The mutations are submitted, not waited on. Blocking on them with
        mutations_sync was tried first and is worse: the wait has its own timeout,
        and under a batch of concurrent purges it expires while the mutation is
        still queued, so the client raises UNFINISHED for a delete that then
        completes seconds later. That turns a success into a reported failure --
        the one error shape worth going out of the way to avoid. Confirmation
        comes instead from wait_until_absent, which reads the rows back; a read is
        the authority on whether they are gone, and it cannot report a false
        failure for work that succeeded.

        Scoped to names, never a partition drop: the partition key is kb_id, so
        dropping it would take every other pattern on the node with it.

        Returns:
            Number of names submitted for deletion.

        Raises:
            UnsafeIdentifierError: if any name is not a SHA1 hex digest.
            Exception: if a statement is rejected, leaving the remaining chunks
                unsubmitted. Callers resume from the tombstone states.
        """
        if not names:
            return 0

        # Validate every name before issuing anything. A bad name must not leave
        # the first half of the batch deleted and the second half not.
        safe_kb_id = validate_kb_id(self.kb_id)
        safe_names = [validate_pattern_name(name) for name in names]

        # The two statements are written out rather than built by interpolating a
        # table name through a loop. ALTER ... DELETE cannot bind parameters, so
        # this predicate is assembled as text; keeping the table names literal
        # means the only interpolated values are the allowlist-validated kb_id and
        # SHA1 names above, which is the project rule for statement text.
        # ClickHouse mutations are per-statement heavyweight operations, so
        # purge batches names rather than issuing one per pattern; a rejected
        # (oversized) statement would delete nothing.
        for start in range(0, len(safe_names), PATTERN_NAMES_PER_STATEMENT):
            chunk = safe_names[start:start + PATTERN_NAMES_PER_STATEMENT]
            name_list = ', '.join(f"'{name}'" for name in chunk)
            predicate = f"DELETE WHERE kb_id = '{safe_kb_id}' AND name IN ({name_list})"
            self.client.command(f"ALTER TABLE kato.patterns_data {predicate}")
            self.client.command(f"ALTER TABLE kato.patterns_metadata {predicate}")

        logger.info(
            f"Submitted deletion of {len(safe_names)} pattern(s) from ClickHouse "
            f"(kb_id={self.kb_id})"
        )
        return len(safe_names)

    def wait_until_absent(self, names: list[str], timeout_seconds: float = 30.0,
                          poll_seconds: float = 0.2) -> list[str]:
        """Poll until these patterns are unreadable, or the timeout expires.

        Deletion is a mutation applied in the background, so a read immediately
        after submitting it still returns the rows. This is what establishes they
        are really gone -- the precondition for marking a pattern purged.

        A timeout is not a failure of the delete; the mutation stays queued and
        completes. It only means this call cannot confirm it yet, so the caller
        leaves the pattern at 'redis_cleaned' and a later call finishes the job.

        Returns:
            Names still readable when the wait ended. Empty means confirmed gone.
        """
        if not names:
            return []

        deadline = time.monotonic() + timeout_seconds
        remaining = self.patterns_still_present(names)
        while remaining and time.monotonic() < deadline:
            sleep(poll_seconds)
            remaining = self.patterns_still_present(remaining)

        if remaining:
            logger.warning(
                f"{len(remaining)} pattern(s) still readable after waiting "
                f"{timeout_seconds}s for deletion to apply (kb_id={self.kb_id}); "
                f"the mutation is still queued and a later purge will confirm it"
            )
        return remaining

    def patterns_still_present(self, names: list[str]) -> list[str]:
        """Names that still have a row in either table, for post-purge verification.

        A non-empty result must block the 'purged' transition: marking a pattern
        purged while a row of it survives is the one outcome worse than a failed
        purge, because the tombstone's snapshot is dropped at that point and the
        counter reversal can no longer be replayed.
        """
        if not names:
            return []

        # Both queries are constant text with bound parameters -- no table name is
        # interpolated, so nothing here is assembled from a variable.
        present: set[str] = set()
        for start in range(0, len(names), PATTERN_NAMES_PER_STATEMENT):
            chunk = names[start:start + PATTERN_NAMES_PER_STATEMENT]
            parameters = {'kb_id': self.kb_id, 'names': chunk}
            for result in (
                self.client.query(
                    "SELECT DISTINCT name FROM kato.patterns_data "
                    "WHERE kb_id = %(kb_id)s AND name IN %(names)s",
                    parameters=parameters,
                ),
                self.client.query(
                    "SELECT DISTINCT name FROM kato.patterns_metadata "
                    "WHERE kb_id = %(kb_id)s AND name IN %(names)s",
                    parameters=parameters,
                ),
            ):
                present.update(row[0] for row in result.result_rows)

        # Input order, so the caller's logs and retries are deterministic.
        return [name for name in names if name in present]

    def invalidate_precomputed_metrics(self) -> bool:
        """Clear precomputed entropy metrics for every pattern on this node.

        Node-wide, not scoped to the purged names, because that is the true blast
        radius: normalized_entropy uses the node's unique-symbol count as its log
        base, and global_normalized_entropy uses the node's symbol probabilities.
        Purge changes both, so every surviving pattern's stored values are now
        wrong -- including patterns that shared no symbol with the purged ones.

        All three entropy columns are nulled together even though `entropy`
        itself is pattern-intrinsic and still correct. The read path treats
        precomputed metrics as all-or-nothing, gating on `entropy is not None`
        and then reading the others with a 0.0 default -- so nulling only the two
        stale columns would make predictions report 0.0 for them rather than
        falling back to runtime computation. Nulling all three restores the
        documented pre-finalize-training fallback, which computes correct values
        from current statistics.

        tf_vector is left alone: it is pattern-local, and the branch that reads it
        is gated on the same entropy check.

        Submitted without waiting, like the deletes: nothing reads these values
        back to verify, and a stale precomputed metric for a few more seconds is
        not worth a blocking wait that can time out and report a false failure.

        Callers should re-run finalize-training afterwards to restore the
        precomputation; predictions are correct either way, only slower.
        """
        try:
            safe_kb_id = validate_kb_id(self.kb_id)
            self.client.command(
                f"ALTER TABLE kato.patterns_metadata "
                f"UPDATE entropy = NULL, normalized_entropy = NULL, "
                f"global_normalized_entropy = NULL "
                f"WHERE kb_id = '{safe_kb_id}'"
            )
            logger.info(
                f"Invalidated precomputed entropy metrics for kb_id={self.kb_id}; "
                f"re-run finalize-training to restore them"
            )
            return True
        except Exception as e:
            # Not fatal to a purge: the metrics are stale, not wrong-by-identity,
            # and the next finalize-training overwrites them regardless.
            logger.error(
                f"Failed to invalidate precomputed metrics for {self.kb_id}: {e}"
            )
            return False

    def delete_all_pattern_metadata(self) -> bool:
        """Drop the metadata partition for this kb_id (matches delete_all_patterns)."""
        try:
            # DROP PARTITION does not accept bound parameters.
            safe_kb_id = validate_kb_id(self.kb_id)
            self.client.command(
                f"ALTER TABLE kato.patterns_metadata DROP PARTITION '{safe_kb_id}'"
            )
            logger.info(f"Dropped patterns_metadata partition for kb_id: {self.kb_id}")
            return True
        except Exception as e:
            if "doesn't exist" in str(e).lower() or "not found" in str(e).lower():
                return True
            logger.error(f"Failed to drop metadata partition for {self.kb_id}: {e}")
            raise
