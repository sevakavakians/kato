"""What the test-pattern purge will and will not delete.

This code issues DROP PARTITION against a stack that is routinely shared with
live work, so the matcher deciding which kb_ids are in scope deserves tests of
its own. The interesting cases are the near misses: names that share a prefix
with test data but belong to something real.
"""

import sys

import pytest

sys.path.insert(0, __file__.rsplit('/tests/', 1)[0] + '/tests')

from fixtures.store_test_cleanup import (  # noqa: E402
    LEGACY_TEST_NODE_PREFIXES,
    _is_safe_test_kb_id,
    is_legacy_test_kb_id,
)

PREFIXES = ("test", "topology_", "perf_", "load_test")


@pytest.mark.parametrize("kb_id", [
    "test_something_1790000000000_abcd1234_kato",
    "test_diagprobe_1790778366415_408ef677_kato",
    "topology_4w_kato",
    "perf_1w_kato",
    "load_test_abc_kato",
])
def test_current_convention_is_in_scope(kb_id):
    """Nodes the suite creates today carry one of the documented prefixes."""
    assert _is_safe_test_kb_id(kb_id, PREFIXES) is True


@pytest.mark.parametrize("kb_id", [
    "stress_200_76ebf8b8_kato",
    "large_scale_deadbeef_kato",
    "user_alice_0a1b2c3d_kato",
    "vector_persist_ffffffff_kato",
    "persist_test_00000000_kato",
])
def test_legacy_shape_is_in_scope(kb_id):
    """Data from before the generator carried a test marker is still reclaimable."""
    assert is_legacy_test_kb_id(kb_id) is True
    assert _is_safe_test_kb_id(kb_id, PREFIXES) is True


@pytest.mark.parametrize("kb_id", [
    "node0_kato",
    "node1_kato",
    "node2_kato",
    "node3_kato",
])
def test_production_nodes_are_never_in_scope(kb_id):
    """The documented production names. Deleting these would destroy real data."""
    assert _is_safe_test_kb_id(kb_id, PREFIXES) is False


@pytest.mark.parametrize("kb_id", [
    # Shares a legacy prefix but lacks the 8-hex token the old generator emitted.
    "user_alice_kato",
    "user_alice_prod_kato",
    "stress_200_kato",
    "large_scale_production_kato",
    # Right prefix, wrong token: too short, too long, not hex.
    "user_alice_0a1b2c3_kato",
    "user_alice_0a1b2c3d4_kato",
    "user_alice_zzzzzzzz_kato",
    # Uppercase hex is not what uuid4().hex produces.
    "user_alice_0A1B2C3D_kato",
    # No base-id segment at all.
    "user_alice_0a1b2c3d",
])
def test_legacy_prefix_alone_is_not_enough(kb_id):
    """A shared prefix must not be sufficient.

    "user_alice" is exactly the sort of name a real node could carry, which is
    why the legacy matcher requires the full shape the old generator produced
    rather than trusting the prefix.
    """
    assert is_legacy_test_kb_id(kb_id) is False
    assert _is_safe_test_kb_id(kb_id, PREFIXES) is False


@pytest.mark.parametrize("kb_id", [
    "",
    "   ",
    "'; DROP TABLE kato.patterns_data; --",
    "test_'; DROP TABLE kato.patterns_data; --",
    "test_node with spaces",
    "test_node-with-dashes",
])
def test_unsafe_identifiers_are_refused(kb_id):
    """DROP PARTITION cannot bind parameters, so the value is inlined.

    A test prefix must not on its own license inlining: validate_kb_id has to
    pass as well. The fourth case is the one that matters -- it carries a valid
    test prefix and would otherwise reach statement text.
    """
    assert _is_safe_test_kb_id(kb_id, PREFIXES) is False


def test_legacy_list_is_lowercase_and_sorted():
    """Kept sorted and duplicate-free so additions stay reviewable."""
    assert list(LEGACY_TEST_NODE_PREFIXES) == sorted(LEGACY_TEST_NODE_PREFIXES)
    assert len(set(LEGACY_TEST_NODE_PREFIXES)) == len(LEGACY_TEST_NODE_PREFIXES)
    assert all(p == p.lower() for p in LEGACY_TEST_NODE_PREFIXES)


def test_generator_now_emits_a_reclaimable_node_id():
    """The fix at source: new ids must be recognisable to cleanup.

    Without this, the legacy list above would need a new entry for every
    descriptive prefix anyone adds.
    """
    sys.path.insert(0, __file__.rsplit('/unit/', 1)[0] + '/integration')
    from test_database_persistence import generate_unique_node_id

    node_id = generate_unique_node_id("stress_200")
    assert node_id.startswith("test_"), node_id
    assert _is_safe_test_kb_id(f"{node_id}_kato", PREFIXES) is True


@pytest.mark.parametrize("raw,expected", [
    (None, 15),
    ("0", 0),
    ("30", 30),
    ("  45  ", 45),
    ("-5", 0),          # clamped: a negative window would purge the future
    ("not-a-number", 15),  # unparseable falls back rather than purging eagerly
    ("", 15),
])
def test_quiet_period_override(raw, expected, monkeypatch):
    """The quiet period is what keeps a concurrent suite's corpus intact.

    Every unusable value must fall back to the safe default rather than to zero,
    because zero means "purge partitions currently being written to".
    """
    from fixtures.store_test_cleanup import _quiet_minutes

    if raw is None:
        monkeypatch.delenv("KATO_TEST_PURGE_QUIET_MINUTES", raising=False)
    else:
        monkeypatch.setenv("KATO_TEST_PURGE_QUIET_MINUTES", raw)
    assert _quiet_minutes() == expected


# ------------------------------------------------------------------ idle tracking

import json  # noqa: E402

from fixtures import store_test_cleanup as cleanup  # noqa: E402

QUIET = 15 * 60


def _entry(fingerprint, since):
    return json.dumps({"fp": fingerprint, "since": since})


def test_an_unseen_node_is_recorded_not_deleted():
    doomed, to_write, to_drop = cleanup.plan_idle_cleanup(
        {"test_a_kato": "3:0"}, {}, now=1000.0, quiet_seconds=QUIET)
    assert doomed == []
    assert json.loads(to_write["test_a_kato"]) == {"fp": "3:0", "since": 1000.0}
    assert to_drop == []


def test_a_node_unchanged_for_the_quiet_window_is_deleted():
    doomed, to_write, to_drop = cleanup.plan_idle_cleanup(
        {"test_a_kato": "3:0"}, {"test_a_kato": _entry("3:0", 1000.0)},
        now=1000.0 + QUIET, quiet_seconds=QUIET)
    assert doomed == ["test_a_kato"]
    assert to_write == {}
    assert to_drop == ["test_a_kato"]


def test_a_node_unchanged_but_inside_the_window_is_kept():
    doomed, to_write, _ = cleanup.plan_idle_cleanup(
        {"test_a_kato": "3:0"}, {"test_a_kato": _entry("3:0", 1000.0)},
        now=1000.0 + QUIET - 1, quiet_seconds=QUIET)
    assert doomed == []
    assert to_write == {}


def test_a_changed_node_restarts_the_clock():
    """A node in use changes what it holds; it must never be deleted for age."""
    doomed, to_write, _ = cleanup.plan_idle_cleanup(
        {"test_a_kato": "4:2"}, {"test_a_kato": _entry("3:0", 0.0)},
        now=10 * QUIET, quiet_seconds=QUIET)
    assert doomed == []
    assert json.loads(to_write["test_a_kato"]) == {"fp": "4:2", "since": 10 * QUIET}


def test_unreadable_tracker_entries_start_over_rather_than_delete():
    doomed, to_write, _ = cleanup.plan_idle_cleanup(
        {"test_a_kato": "3:0", "test_b_kato": "1:0"},
        {"test_a_kato": "not json", "test_b_kato": json.dumps({"fp": "1:0"})},
        now=10 * QUIET, quiet_seconds=QUIET)
    assert doomed == []
    assert set(to_write) == {"test_a_kato", "test_b_kato"}


def test_entries_for_nodes_no_longer_held_are_dropped():
    _, _, to_drop = cleanup.plan_idle_cleanup(
        {}, {"test_gone_kato": _entry("1:0", 0.0)}, now=1.0, quiet_seconds=QUIET)
    assert to_drop == ["test_gone_kato"]


# ------------------------------------------------------------------ whole-node rule


class _FakeRedis:
    def __init__(self, keys, tracked=None):
        self.keys = set(keys)
        self.hashes = {cleanup.IDLE_TRACKER_KEY: dict(tracked or {})}

    def scan_iter(self, match="*", count=1000):
        return iter(sorted(self.keys))

    def delete(self, *keys):
        present = [k for k in keys if k in self.keys]
        self.keys -= set(present)
        return len(present)

    def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    def hset(self, key, mapping):
        self.hashes.setdefault(key, {}).update(mapping)

    def hdel(self, key, *fields):
        for field in fields:
            self.hashes.get(key, {}).pop(field, None)


def _run(monkeypatch, partitions, collections, redis_client):
    """purge_test_patterns against fake stores; returns (result, statements, deleted collections)."""
    statements, deleted_collections = [], []

    def fake_query(sql, timeout=30.0):
        if sql.startswith("SELECT"):
            return "\n".join(f"{t}\t{kb}\t{int(q)}" for t, kb, q in partitions)
        statements.append(sql)
        return ""

    monkeypatch.setattr(cleanup, "_query", fake_query)
    monkeypatch.setattr(cleanup, "_test_collections", lambda prefixes: dict(collections))
    monkeypatch.setattr(cleanup, "_delete_collection",
                        lambda kb: deleted_collections.append(kb) or True)
    monkeypatch.delenv("KATO_TEST_PURGE_QUIET_MINUTES", raising=False)
    result = cleanup.purge_test_patterns(redis_client=redis_client, prefixes=PREFIXES)
    return result, statements, deleted_collections


def test_a_node_is_dropped_only_when_every_table_is_quiet(monkeypatch):
    redis_client = _FakeRedis(["test_old_kato:frequency:x", "test_busy_kato:frequency:y",
                               "node0_kato:frequency:z"])
    result, statements, deleted = _run(
        monkeypatch,
        partitions=[("patterns_data", "test_old_kato", True),
                    ("patterns_metadata", "test_old_kato", True),
                    # Quiet in one table, written in another: in use.
                    ("patterns_data", "test_busy_kato", True),
                    ("patterns_metadata", "test_busy_kato", False),
                    ("patterns_data", "node0_kato", True)],
        collections={"test_old_kato": 4, "test_busy_kato": 2},
        redis_client=redis_client,
    )

    assert result["kb_ids"] == 1
    assert all("test_busy_kato" not in sql and "node0_kato" not in sql for sql in statements)
    assert any("DROP PARTITION 'test_old_kato'" in sql for sql in statements)
    assert deleted == ["test_old_kato"]
    assert redis_client.keys == {"test_busy_kato:frequency:y", "node0_kato:frequency:z"}


def test_a_partitionless_node_is_deleted_only_on_a_later_idle_run(monkeypatch):
    """Recorded on first sight; deleted once unchanged for the quiet window."""
    keys = ["test_vec_kato:symbol:a", "test_vec_kato:symbol:b"]
    redis_client = _FakeRedis(keys)

    first, statements, deleted = _run(monkeypatch, [], {"test_vec_kato": 3}, redis_client)
    assert first["idle_kb_ids"] == 0 and first["idle_tracked"] == 1
    assert deleted == [] and statements == []
    assert redis_client.keys == set(keys)

    # Same holdings, first seen long enough ago.
    entry = json.loads(redis_client.hashes[cleanup.IDLE_TRACKER_KEY]["test_vec_kato"])
    entry["since"] -= QUIET
    redis_client.hashes[cleanup.IDLE_TRACKER_KEY]["test_vec_kato"] = json.dumps(entry)

    second, _, deleted = _run(monkeypatch, [], {"test_vec_kato": 3}, redis_client)
    assert second["idle_kb_ids"] == 1
    assert deleted == ["test_vec_kato"]
    assert redis_client.keys == set()
    assert "test_vec_kato" not in redis_client.hashes[cleanup.IDLE_TRACKER_KEY]


def test_without_qdrant_partitionless_nodes_are_left_alone(monkeypatch):
    """A fingerprint needs both stores; with one unreadable, judge nothing."""
    redis_client = _FakeRedis(["test_vec_kato:symbol:a"],
                              tracked={"test_vec_kato": _entry("1:0", 0.0)})

    def unreadable(prefixes):
        raise ConnectionError("qdrant down")

    monkeypatch.setattr(cleanup, "_query", lambda sql, timeout=30.0: "")
    monkeypatch.setattr(cleanup, "_test_collections", unreadable)
    result = cleanup.purge_test_patterns(redis_client=redis_client, prefixes=PREFIXES)

    assert result["idle_kb_ids"] == 0
    assert result["failures"] == 1
    assert redis_client.keys == {"test_vec_kato:symbol:a"}
