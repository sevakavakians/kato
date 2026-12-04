"""Purge learned patterns left behind by earlier test runs.

Session cleanup (fixtures/redis_test_cleanup.py) removes test *sessions*, but
every suite run also *learns* patterns, and those are durable by design -- they
outlive the session that created them, which is exactly the property
test_database_persistence.py exercises. Nothing ever removed them, so a shared
stack accumulated them indefinitely: a stack examined during this work held
16,821 patterns, the bulk from `stress_200_*` runs months old.

That is not merely untidy. Corpus size feeds `total_unique_patterns` and the
symbol statistics behind prediction metrics, and a larger corpus means more
candidates through the filter pipeline, so an ever-growing pile of dead test
patterns makes the suite slower and its timing-sensitive tests less
reproducible over time.

Scope and safety. A kb_id is `<node_id>_<base_id>`, so a kb_id created by the
suite starts with one of the node prefixes in redis_test_cleanup. Only those are
touched; anything else -- production `node0..node3`, a colleague's node, a
training notebook's -- is left alone. Each candidate must additionally pass
`validate_kb_id`, because `DROP PARTITION` cannot bind parameters and the value
is inlined into statement text.

Runs before the suite rather than after, so a crashed run's residue is cleaned
on the next run and the data from the run you just watched fail is still there
to inspect. Set KATO_TEST_KEEP_PATTERNS=1 to skip it.

Only partitions untouched for QUIET_MINUTES are dropped. redis_test_cleanup was
deliberately made safe to run beside another suite or a live notebook, and
purging patterns by name alone would have given that property back up: two
concurrent runs both create test-prefixed nodes, so each would delete the
other's corpus mid-test. A partition still being written to is left alone. A node is judged as a whole:
it is dropped only when every one of its partitions is quiet.

Qdrant collections (vectors_<kb_id>) and test nodes that hold Redis keys or
vectors but no partition are covered too; see plan_idle_cleanup. This is the
only cleanup of test data: the server once deleted a test node's data when a
worker evicted its processor, while the node was often in use elsewhere.
"""

import json
import os
import re
import time
from typing import Optional

import requests
from fixtures.redis_test_cleanup import is_test_node, test_node_prefixes

# All four partition by kb_id (config/clickhouse/init.sql), so each is removable
# with DROP PARTITION rather than a row-by-row mutation. pattern_stats and
# lsh_buckets are empty in current deployments; included so that stops being a
# silent assumption.
PARTITIONED_TABLES = (
    "kato.patterns_data",
    "kato.patterns_metadata",
    "kato.pattern_stats",
    "kato.lsh_buckets",
)

# Historical, pre-convention data. generate_unique_node_id in
# tests/tests/integration/test_database_persistence.py used to emit
# "<descriptive>_<8 hex>" with no test marker, so cleanup could not recognise it
# and every run orphaned another batch -- `stress_200_*` alone reached 10,400
# patterns across 52 nodes. That generator now emits "test_<descriptive>_<8 hex>",
# so this list is closed: it covers only data created before the fix and every
# entry was traced to a call site in that file. It can be deleted once no stack
# carries pre-fix data.
#
# Matched with the exact shape the old generator produced, not by prefix alone.
# "user_alice" is the kind of name a real node could plausibly have; requiring
# the trailing 8-hex-digit token means a genuine node called "user_alice" or
# "user_alice_prod" is never touched.
LEGACY_TEST_NODE_PREFIXES = (
    "basic_persist",
    "emotive_persist",
    "frequency_test",
    "large_scale",
    "multi_basic",
    "multimodal",
    "persist_test",
    "stress_200",
    "user_alice",
    "user_bob",
    "vector_persist",
)

_LEGACY_KB_ID_RE = re.compile(
    r"^(?:" + "|".join(re.escape(p) for p in LEGACY_TEST_NODE_PREFIXES) + r")"
    r"_[0-9a-f]{8}_[A-Za-z0-9_]+$"
)


def is_legacy_test_kb_id(kb_id: str) -> bool:
    """True for a kb_id the old test generator produced.

    Requires "<known prefix>_<8 lowercase hex>_<base id>" exactly, so it cannot
    match a production node that merely shares a prefix.
    """
    return bool(kb_id) and bool(_LEGACY_KB_ID_RE.match(kb_id))


# A partition modified more recently than this may belong to a suite running
# right now, or to the tail of one that just finished. Override with
# KATO_TEST_PURGE_QUIET_MINUTES.
DEFAULT_QUIET_MINUTES = 15


def _quiet_minutes() -> int:
    raw = os.environ.get("KATO_TEST_PURGE_QUIET_MINUTES")
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    return DEFAULT_QUIET_MINUTES


def _clickhouse_url() -> str:
    host = os.environ.get("CLICKHOUSE_HOST", "localhost")
    port = os.environ.get("CLICKHOUSE_PORT", "8123")
    return f"http://{host}:{port}/"


def _query(sql: str, timeout: float = 30.0) -> str:
    resp = requests.post(_clickhouse_url(), data=sql.encode("utf-8"), timeout=timeout)
    resp.raise_for_status()
    return resp.text.strip()


def _is_safe_test_kb_id(kb_id: str, prefixes: tuple[str, ...]) -> bool:
    """Two independent gates, both of which must pass.

    The prefix check establishes that the suite created it. validate_kb_id
    establishes that it is safe to inline into a DROP PARTITION statement, which
    cannot bind parameters. Neither alone is sufficient: a prefix match says
    nothing about the characters in the rest of the string, and a well-formed
    kb_id may well belong to production.
    """
    if not (is_test_node(kb_id, prefixes) or is_legacy_test_kb_id(kb_id)):
        return False
    try:
        from kato.storage.identifiers import UnsafeIdentifierError, validate_kb_id
    except ImportError:
        # Without the validator, refuse rather than inline an unvalidated value.
        return False
    try:
        validate_kb_id(kb_id)
    except UnsafeIdentifierError:
        return False
    return True


def _partition_activity(prefixes: tuple[str, ...]) -> dict[str, dict[str, bool]]:
    """Map in-scope kb_id -> {table: quiet} for every active partition.

    Read from system.parts rather than by SELECT DISTINCT per table, so the whole
    picture costs one query, and so DROP PARTITION is only issued for partitions
    that exist. A partition is quiet when none of its active parts was modified
    within the quiet window. Raises if ClickHouse cannot be read.
    """
    quiet = _quiet_minutes()
    rows = _query(
        "SELECT table, partition, "
        f"max(modification_time) < now() - INTERVAL {quiet} MINUTE AS quiet "
        "FROM system.parts WHERE database = 'kato' AND active "
        "GROUP BY table, partition FORMAT TabSeparated"
    )
    activity: dict[str, dict[str, bool]] = {}
    for line in rows.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        table, partition, is_quiet = (p.strip() for p in parts)
        qualified = f"kato.{table}"
        if qualified not in PARTITIONED_TABLES:
            continue
        if _is_safe_test_kb_id(partition, prefixes):
            activity.setdefault(partition, {})[qualified] = is_quiet == "1"
    return activity


def existing_partitions(prefixes: Optional[tuple[str, ...]] = None) -> dict[str, list[str]]:
    """Map table -> kb_ids whose data may be dropped: quiet in every table.

    A kb_id is judged as a whole. Judging each table on its own would drop a
    node's quiet patterns_data partition, and its Redis keys, while another of
    its tables was still being written -- which is a node in use.
    """
    prefixes = prefixes or test_node_prefixes()
    try:
        activity = _partition_activity(prefixes)
    except Exception:
        # Unreachable or restricted server: cleanup is optional, carry on.
        return {}

    by_table: dict[str, list[str]] = {}
    for kb_id, tables in sorted(activity.items()):
        if all(tables.values()):
            for table in tables:
                by_table.setdefault(table, []).append(kb_id)
    return by_table


def find_test_kb_ids(prefixes: Optional[tuple[str, ...]] = None) -> list[str]:
    """Return kb_ids holding learned patterns that the suite created."""
    by_table = existing_partitions(prefixes)
    return sorted({kb_id for kb_ids in by_table.values() for kb_id in kb_ids})


# ------------------------------------------------------------------ Redis


def _test_keys_by_kb_id(redis_client, prefixes: tuple[str, ...]) -> dict[str, list[str]]:
    """One keyspace pass: every key of every in-scope kb_id, bucketed.

    Keys are "<kb_id>:<rest>". Scanning per kb_id would mean one full pass each,
    and there can be hundreds.
    """
    buckets: dict[str, list[str]] = {}
    for key in redis_client.scan_iter(match="*", count=1000):
        head, sep, _ = key.partition(":")
        if sep and _is_safe_test_kb_id(head, prefixes):
            buckets.setdefault(head, []).append(key)
    return buckets


def _delete_keys(redis_client, keys: list[str]) -> int:
    deleted = 0
    for i in range(0, len(keys), 1000):
        deleted += redis_client.delete(*keys[i:i + 1000])
    return deleted


# ------------------------------------------------------------------ Qdrant

QDRANT_COLLECTION_PREFIX = "vectors_"


def _qdrant():
    url = os.environ.get("QDRANT_URL", "http://localhost:6333").rstrip("/")
    headers = {}
    if os.environ.get("QDRANT_API_KEY"):
        headers["api-key"] = os.environ["QDRANT_API_KEY"]
    return url, headers


def _test_collections(prefixes: tuple[str, ...]) -> dict[str, int]:
    """Map in-scope kb_id -> point count, for every vectors_<kb_id> collection.

    Raises if Qdrant cannot be read.
    """
    url, headers = _qdrant()
    resp = requests.get(f"{url}/collections", headers=headers, timeout=10)
    resp.raise_for_status()
    counts: dict[str, int] = {}
    for collection in resp.json()["result"]["collections"]:
        name = collection["name"]
        if not name.startswith(QDRANT_COLLECTION_PREFIX):
            continue
        kb_id = name[len(QDRANT_COLLECTION_PREFIX):]
        if not _is_safe_test_kb_id(kb_id, prefixes):
            continue
        info = requests.get(f"{url}/collections/{name}", headers=headers, timeout=10)
        info.raise_for_status()
        counts[kb_id] = int(info.json()["result"].get("points_count") or 0)
    return counts


def _delete_collection(kb_id: str) -> bool:
    url, headers = _qdrant()
    resp = requests.delete(f"{url}/collections/{QDRANT_COLLECTION_PREFIX}{kb_id}",
                           headers=headers, timeout=30)
    return resp.status_code == 200


# ------------------------------------------------------------------ idle tracking

# Test nodes that hold Redis keys or vectors but no ClickHouse partition: nodes
# that never learned, or whose patterns were all purged. There is no partition
# to read a modification time from, so whether one is idle is decided across
# runs: each run records a fingerprint of what the node holds, and the node is
# deleted only once a later run finds the same fingerprint at least the quiet
# window after it was first seen. A node in use changes its fingerprint and
# restarts the clock. The hash lives under "kato:", which no kb_id can be, so
# no node cleanup can match it.
IDLE_TRACKER_KEY = "kato:test_cleanup:idle"


def plan_idle_cleanup(
    holdings: dict[str, str],
    tracked: dict[str, str],
    now: float,
    quiet_seconds: float,
) -> tuple[list[str], dict[str, str], list[str]]:
    """Decide which partition-less test nodes are idle long enough to delete.

    Args:
        holdings: kb_id -> fingerprint of what the node holds now.
        tracked: kb_id -> JSON {"fp", "since"} from earlier runs.
        now: current epoch seconds.
        quiet_seconds: how long a fingerprint must stay unchanged.

    Returns:
        (doomed kb_ids, tracker entries to write, tracker fields to drop).
    """
    doomed: list[str] = []
    to_write: dict[str, str] = {}
    to_drop: list[str] = []

    for kb_id, fingerprint in sorted(holdings.items()):
        try:
            previous = json.loads(tracked[kb_id]) if kb_id in tracked else None
        except (TypeError, ValueError):
            previous = None
        if (
            previous is None
            or previous.get("fp") != fingerprint
            or not isinstance(previous.get("since"), (int, float))
        ):
            to_write[kb_id] = json.dumps({"fp": fingerprint, "since": now})
        elif now - previous["since"] >= quiet_seconds:
            doomed.append(kb_id)
            to_drop.append(kb_id)

    # Nodes that are gone, or that have partitions again, are not tracked here.
    to_drop.extend(sorted(set(tracked) - set(holdings)))
    return doomed, to_write, to_drop


# ------------------------------------------------------------------ entry point


def purge_test_patterns(
    redis_client=None,
    prefixes: Optional[tuple[str, ...]] = None,
    dry_run: bool = False,
) -> dict:
    """Remove data the suite created and has since stopped using.

    Two kinds of test node:

    - With ClickHouse partitions: deleted when every partition is quiet, from
      ClickHouse, Redis and Qdrant.
    - Without any: deleted from Redis and Qdrant once idle across runs (see
      plan_idle_cleanup).

    This is the only cleanup of test data. The server used to delete a test
    node's data when a worker evicted its processor from the in-memory LRU, but
    the node was often still in use through another worker, so that was removed.

    Never raises: cleanup is a convenience and must not fail a suite that would
    otherwise run. Failures are counted and reported.

    Returns counts: kb_ids, partitions_dropped, redis_keys_deleted,
    collections_deleted, idle_kb_ids, idle_tracked, failures.
    """
    prefixes = prefixes or test_node_prefixes()
    result = {
        "kb_ids": 0,
        "partitions_dropped": 0,
        "redis_keys_deleted": 0,
        "collections_deleted": 0,
        "idle_kb_ids": 0,
        "idle_tracked": 0,
        "failures": 0,
    }

    try:
        activity = _partition_activity(prefixes)
    except Exception:
        # Without the partition picture nothing can be judged safely.
        result["failures"] += 1
        return result

    by_table: dict[str, list[str]] = {}
    for kb_id, tables in sorted(activity.items()):
        if all(tables.values()):
            for table in tables:
                by_table.setdefault(table, []).append(kb_id)
    doomed = {kb_id for kb_ids in by_table.values() for kb_id in kb_ids}
    result["kb_ids"] = len(doomed)

    try:
        collections = _test_collections(prefixes)
    except Exception:
        collections = None
        result["failures"] += 1

    redis_keys: dict[str, list[str]] = {}
    if redis_client is not None:
        try:
            redis_keys = _test_keys_by_kb_id(redis_client, prefixes)
        except Exception:
            redis_client = None
            result["failures"] += 1

    # Partition-less nodes need both stores read to fingerprint them; with
    # either unreadable, leave them for a run that can see everything.
    idle_doomed: list[str] = []
    if redis_client is not None and collections is not None:
        holdings = {
            kb_id: f"{len(redis_keys.get(kb_id, []))}:{collections.get(kb_id, 0)}"
            for kb_id in (set(redis_keys) | set(collections)) - set(activity)
        }
        try:
            tracked = redis_client.hgetall(IDLE_TRACKER_KEY) or {}
            idle_doomed, to_write, to_drop = plan_idle_cleanup(
                holdings, tracked, time.time(), _quiet_minutes() * 60)
            if not dry_run:
                if to_write:
                    redis_client.hset(IDLE_TRACKER_KEY, mapping=to_write)
                if to_drop:
                    redis_client.hdel(IDLE_TRACKER_KEY, *to_drop)
            result["idle_tracked"] = len(holdings) - len(idle_doomed)
        except Exception:
            idle_doomed = []
            result["failures"] += 1
    result["idle_kb_ids"] = len(idle_doomed)

    if dry_run:
        return result

    # Several DROP PARTITION actions are legal in one ALTER, which turns
    # thousands of round trips into a handful. Chunked so no single statement
    # grows unreasonably long.
    for table, kb_ids in by_table.items():
        for i in range(0, len(kb_ids), 100):
            chunk = kb_ids[i:i + 100]
            # Re-validate at the point of use: this is the line that becomes SQL.
            if not all(_is_safe_test_kb_id(kb, prefixes) for kb in chunk):
                result["failures"] += len(chunk)
                continue
            actions = ", ".join(f"DROP PARTITION '{kb}'" for kb in chunk)
            try:
                _query(f"ALTER TABLE {table} {actions}", timeout=120.0)
                result["partitions_dropped"] += len(chunk)
            except Exception:
                result["failures"] += len(chunk)

    for kb_id in sorted(doomed | set(idle_doomed)):
        if redis_client is not None and redis_keys.get(kb_id):
            try:
                result["redis_keys_deleted"] += _delete_keys(redis_client, redis_keys[kb_id])
            except Exception:
                result["failures"] += 1
        if collections is not None and kb_id in collections:
            try:
                if _delete_collection(kb_id):
                    result["collections_deleted"] += 1
                else:
                    result["failures"] += 1
            except Exception:
                result["failures"] += 1

    return result
