"""B2: a read that fails is never written back as empty data.

patterns_metadata is a ReplacingMergeTree read with argMax(col, version), so a
newer row wins for every column. Several write paths read the stored row, merge
into it and write it back -- and every one of those reads turned an error into
"no row". A failed read therefore wrote empty emotives/metadata and NULL
metrics over good data, history that cannot be recomputed. The same shape in
three more places: finalize-training's Redis statistics read as zeros, the
purge's affinity estimate read as "contributed nothing", and a Qdrant check
read as "no collection", which reported vector deletes as done. Two more, even
without a fault: a rehydrated pattern's next learn replaced its stored emotives
and metadata, and an admin update_pattern wiped metadata.

The faults are real: KATO's ClickHouse user loses SELECT on patterns_metadata
(writes still work), a per-user max_query_size fails only the 500-name chunk,
Redis statistics are deleted, Qdrant is paused.
"""

import json

import pytest
from fixtures.livestack import expect_fixed, kato_exec, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B2")]

METADATA = "kato.patterns_metadata"


def _observe(s, events, emotives=None, metadata=None, vectors=None):
    for i, event in enumerate(events):
        resp = s.observe(event, emotives=emotives if i == 0 else None,
                         metadata=metadata if i == 0 else None,
                         vectors=vectors if i == 0 else None)
        assert resp.status_code == 200, resp.text


def _learn(s, events, emotives=None, metadata=None, vectors=None) -> str:
    _observe(s, events, emotives, metadata, vectors)
    resp = s.learn()
    assert resp.status_code == 200, resp.text
    return resp.json()["pattern_name"].removeprefix("PTRN|")


def _finalize(live_stack, s):
    return live_stack.http.post(s.url("/finalize-training"), timeout=120)


def _joy(row) -> list:
    return [e.get("joy") for e in (row or {}).get("emotives", []) if isinstance(e, dict)]


def _row_core(row) -> dict:
    keys = ("emotives", "metadata", "entropy", "normalized_entropy", "global_normalized_entropy", "tf_vector")
    return {k: (row or {}).get(k) for k in keys}


def _error(resp) -> dict:
    try:
        return resp.json().get("error") or {}
    except ValueError:
        return {}


# ---------------------------------------------------------------------------- learn

def test_relearn_whose_metadata_read_fails_writes_nothing(live_stack, faults):
    s = live_stack.session(new_node("test_b02"))
    name = _learn(s, [["x"], ["y"]], emotives={"joy": 1.0}, metadata={"tag": "a"})
    assert _finalize(live_stack, s).status_code == 200
    live_stack.flush_async_inserts()
    before = live_stack.metadata_row(s.kb_id, name)
    assert before["entropy"] is not None

    _observe(s, [["x"], ["y"]], emotives={"joy": 2.0}, metadata={"tag": "b"})
    with faults.clickhouse_revoke("SELECT", METADATA):
        resp = s.learn()
        # Item 89 (DECISION-073): a prediction whose metadata cannot be read is
        # a 503 too, as the re-learn is; it used to answer 200 without emotives.
        assert s.predictions().status_code == 503

    after = live_stack.metadata_row(s.kb_id, name)
    expect_fixed("B2", _row_core(after) == _row_core(before),
                 f"a re-learn whose metadata read failed overwrote the row:\n  before {_row_core(before)}"
                 f"\n  after  {_row_core(after)}")
    expect_fixed("B2", live_stack.frequency(s.kb_id, name) == 1,
                 "the failed re-learn was counted")
    expect_fixed("B2", resp.status_code == 503, f"answered {resp.status_code}: {resp.text[:200]}")
    assert live_stack.session_record(s.session_id)["stm"] == [["x"], ["y"]]

    retry = s.learn()
    assert retry.status_code == 200, retry.text
    merged = live_stack.metadata_row(s.kb_id, name)
    assert live_stack.frequency(s.kb_id, name) == 2
    assert sorted(_joy(merged)) == [1.0, 2.0], merged["emotives"]
    assert merged["metadata"] == {"tag": ["a", "b"]}, merged["metadata"]
    assert merged["entropy"] == before["entropy"] and merged["tf_vector"] == before["tf_vector"]


def test_rehydrated_pattern_keeps_its_history_on_the_next_learn(live_stack):
    s = live_stack.session(new_node("test_b02"))
    name = _learn(s, [["x"], ["y"]], emotives={"joy": 1.0}, metadata={"tag": "a"})
    assert _finalize(live_stack, s).status_code == 200
    before = live_stack.metadata_row(s.kb_id, name)

    # Redis lost the pattern (a Redis loss before rehydration): the next learn
    # claims it as new while ClickHouse still holds its row.
    live_stack.redis().delete(f"{s.kb_id}:frequency:{name}")
    assert _learn(s, [["x"], ["y"]], emotives={"joy": 2.0}, metadata={"tag": "b"}) == name

    after = live_stack.metadata_row(s.kb_id, name)
    expect_fixed("B2", sorted(_joy(after)) == [1.0, 2.0],
                 f"the rehydrated pattern's stored emotives were replaced: {after['emotives']}")
    expect_fixed("B2", after["metadata"] == {"tag": ["a", "b"]},
                 f"the rehydrated pattern's stored metadata was replaced: {after['metadata']}")
    assert after["entropy"] == before["entropy"] and after["tf_vector"] == before["tf_vector"]


@pytest.mark.parametrize("with_emotives", [True, False], ids=["emotives", "no-emotives"])
def test_rehydrated_learn_whose_read_fails_leaves_no_trace(live_stack, faults, with_emotives):
    s = live_stack.session(new_node("test_b02"))
    name = _learn(s, [["x"], ["y"]], emotives={"joy": 1.0}, metadata={"tag": "a"})
    assert _finalize(live_stack, s).status_code == 200
    live_stack.flush_async_inserts()
    before = live_stack.metadata_row(s.kb_id, name)
    rows_before = live_stack.count("patterns_data", s.kb_id, name)
    freq_key = f"{s.kb_id}:frequency:{name}"
    live_stack.redis().delete(freq_key)

    _observe(s, [["x"], ["y"]], emotives={"joy": 2.0} if with_emotives else None)
    with faults.clickhouse_revoke("SELECT", METADATA):
        resp = s.learn()
    live_stack.flush_async_inserts()

    after = live_stack.metadata_row(s.kb_id, name)
    expect_fixed("B2", _row_core(after) == _row_core(before),
                 f"the failed learn overwrote the stored row:\n  before {_row_core(before)}"
                 f"\n  after  {_row_core(after)}")
    expect_fixed("B2", live_stack.redis().exists(freq_key) == 0,
                 "the failed learn left its new-pattern claim (frequency key) behind")
    expect_fixed("B2", live_stack.count("patterns_data", s.kb_id, name) == rows_before,
                 "the failed learn wrote a second patterns_data row")
    expect_fixed("B2", resp.status_code == 503, f"answered {resp.status_code}: {resp.text[:200]}")


# ------------------------------------------------------------------------- finalize

def test_finalize_whose_metadata_read_fails_writes_nothing(live_stack, faults):
    s = live_stack.session(new_node("test_b02"))
    names = [_learn(s, [[f"p{i}a"], [f"p{i}b"]], emotives={"joy": 0.1 * (i + 1)}) for i in range(3)]
    live_stack.flush_async_inserts()
    before = {n: live_stack.metadata_row(s.kb_id, n) for n in names}
    rows_before = live_stack.count("patterns_metadata", s.kb_id)

    with faults.clickhouse_revoke("SELECT", METADATA):
        resp = _finalize(live_stack, s)

    after = {n: live_stack.metadata_row(s.kb_id, n) for n in names}
    expect_fixed("B2", all(_joy(after[n]) == _joy(before[n]) for n in names),
                 f"finalize-training wiped emotives it could not read: "
                 f"{ {n[:8]: _joy(after[n]) for n in names} }")
    expect_fixed("B2", live_stack.count("patterns_metadata", s.kb_id) == rows_before,
                 "finalize-training wrote rows built from a failed read")
    expect_fixed("B2", resp.status_code == 503, f"answered {resp.status_code}: {resp.text[:200]}")


def test_finalize_with_one_failed_chunk_writes_nothing(live_stack, faults):
    s = live_stack.session(new_node("test_b02"))
    observations = [{"strings": [f"c{i}a", f"c{i}b"], "emotives": {"joy": 1.0}} for i in range(501)]
    resp = live_stack.http.post(s.url("/observe-sequence"),
                                json={"observations": observations, "learn_after_each": True}, timeout=600)
    assert resp.status_code == 200, resp.text[:300]
    names = [n.removeprefix("PTRN|") for n in resp.json()["auto_learned_patterns"]]
    assert len(names) == 501
    live_stack.flush_async_inserts()
    rows_before = live_stack.count("patterns_metadata", s.kb_id)

    # A 500-name IN list is ~22 KB of SQL; the last chunk (1 name) is tiny.
    with faults.clickhouse_user_setting("max_query_size", 8192):
        resp = _finalize(live_stack, s)

    wiped = [n for n in names[:20] if _joy(live_stack.metadata_row(s.kb_id, n)) != [1.0]]
    expect_fixed("B2", not wiped,
                 f"finalize-training wiped the emotives of the chunk it could not read "
                 f"({len(wiped)} of the first 20 patterns checked)")
    expect_fixed("B2", live_stack.count("patterns_metadata", s.kb_id) == rows_before,
                 "finalize-training wrote rows after a failed chunk")
    expect_fixed("B2", resp.status_code == 503, f"answered {resp.status_code}: {resp.text[:200]}")


def test_finalize_without_redis_statistics_writes_nothing(live_stack):
    s = live_stack.session(new_node("test_b02"))
    names = [_learn(s, [[f"g{i}a"], [f"g{i}b", "shared"]]) for i in range(2)]
    assert _finalize(live_stack, s).status_code == 200
    before = {n: live_stack.metadata_row(s.kb_id, n) for n in names}
    assert all(before[n]["global_normalized_entropy"] for n in names)

    r = live_stack.redis()
    for key in list(r.scan_iter(match=f"{s.kb_id}:global:*")):
        r.delete(key)
    resp = _finalize(live_stack, s)

    after = {n: live_stack.metadata_row(s.kb_id, n) for n in names}
    expect_fixed("B2", all(after[n]["global_normalized_entropy"] == before[n]["global_normalized_entropy"]
                           for n in names),
                 f"finalize-training stored metrics computed from missing statistics: "
                 f"{[after[n]['global_normalized_entropy'] for n in names]}")
    expect_fixed("B2", resp.status_code == 500 and _error(resp).get("code") == "DATA_CONSISTENCY_ERROR",
                 f"answered {resp.status_code}: {resp.text[:200]}")


# ---------------------------------------------------------------------- update_pattern

_UPDATE_SCRIPT = """
import json
from kato.config.settings import get_settings
from kato.workers.kato_processor import KatoProcessor
p = KatoProcessor(name="Node-b02", processor_id={kb!r}, settings=get_settings())
try:
    p.update_pattern({name!r}, 5, {{"joy": [0.5, 0.7]}})
    print("RESULT " + json.dumps({{"ok": True}}))
except Exception as e:
    print("RESULT " + json.dumps({{"ok": False, "type": type(e).__name__, "message": str(e)[:300]}}))
"""


def _update_pattern(kb_id: str, name: str) -> dict:
    proc = kato_exec(_UPDATE_SCRIPT.format(kb=kb_id, name=name))
    lines = [line for line in proc.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, f"update_pattern script produced no result:\n{proc.stdout[-800:]}\n{proc.stderr[-800:]}"
    return json.loads(lines[-1][len("RESULT "):])


def test_update_pattern_keeps_metadata_and_stores_the_learn_shape(live_stack):
    s = live_stack.session(new_node("test_b02"))
    name = _learn(s, [["x"], ["y"]], emotives={"joy": 1.0}, metadata={"tag": "a"})
    assert _finalize(live_stack, s).status_code == 200
    before = live_stack.metadata_row(s.kb_id, name)

    result = _update_pattern(s.kb_id, name)
    assert result["ok"], result
    after = live_stack.metadata_row(s.kb_id, name)
    assert live_stack.frequency(s.kb_id, name) == 5
    expect_fixed("B2", after["metadata"] == {"tag": ["a"]},
                 f"update_pattern wiped the pattern's metadata: {after['metadata']}")
    expect_fixed("B2", after["emotives"] == [{"joy": 0.5}, {"joy": 0.7}],
                 f"update_pattern stored emotives in a shape learn does not use: {after['emotives']}")
    assert after["entropy"] == before["entropy"] and after["tf_vector"] == before["tf_vector"]


def test_update_pattern_whose_read_fails_changes_nothing(live_stack, faults):
    s = live_stack.session(new_node("test_b02"))
    name = _learn(s, [["x"], ["y"]], emotives={"joy": 1.0}, metadata={"tag": "a"})
    assert _finalize(live_stack, s).status_code == 200
    before = live_stack.metadata_row(s.kb_id, name)

    with faults.clickhouse_revoke("SELECT", METADATA):
        result = _update_pattern(s.kb_id, name)

    after = live_stack.metadata_row(s.kb_id, name)
    expect_fixed("B2", _row_core(after) == _row_core(before),
                 f"update_pattern overwrote the row it could not read: {_row_core(after)}")
    expect_fixed("B2", live_stack.frequency(s.kb_id, name) == 1,
                 "update_pattern set the frequency although its read failed")
    expect_fixed("B2", not result["ok"] and result.get("type") == "StorageError",
                 f"update_pattern did not report the failed read: {result}")


# ---------------------------------------------------------------------------- purge

def _retire(live_stack, s, name):
    resp = live_stack.http.post(s.url("/patterns/retire"), json={"pattern_ids": [name]}, timeout=30)
    assert resp.status_code == 200, resp.text


def _purge(live_stack, s, name):
    return live_stack.http.post(s.url("/patterns/purge"), json={"pattern_ids": [name]}, timeout=180)


def _purge_until_settled(live_stack, s, name, attempts: int = 10):
    """Re-run a purge, as its 'partial' answer asks, until it completes or stops moving."""
    import time

    resp = _purge(live_stack, s, name)
    for _ in range(attempts):
        if resp.status_code != 200 or resp.json().get("status") != "partial":
            return resp
        time.sleep(1)
        resp = _purge(live_stack, s, name)
    return resp


def _tombstone_state(live_stack, s, name):
    raw = live_stack.redis().hget(f"{s.kb_id}:retired_patterns", name)
    return json.loads(raw).get("state") if raw else None


def test_purge_whose_affinity_read_fails_stays_resumable(live_stack, faults):
    s = live_stack.session(new_node("test_b02"))
    name = _learn(s, [["ax"], ["ay"]], emotives={"joy": 1.0})
    r = live_stack.redis()
    # A pattern without a ledger (learned before ledgers existed): its affinity
    # contribution has to be estimated from its stored emotives.
    r.delete(f"{s.kb_id}:pattern_affinity_ledger:{name}")
    affinity_key = f"{s.kb_id}:affinity:ax"
    assert r.hgetall(affinity_key), "learn should have accrued affinity"
    _retire(live_stack, s, name)

    with faults.clickhouse_revoke("SELECT", METADATA):
        first = _purge(live_stack, s, name)
    expect_fixed("B2", _tombstone_state(live_stack, s, name) == "retired",
                 f"a purge that could not read the pattern's emotives moved on "
                 f"(tombstone {_tombstone_state(live_stack, s, name)!r}, answered {first.status_code})")

    second = _purge_until_settled(live_stack, s, name)
    assert second.status_code == 200, second.text
    expect_fixed("B2", r.exists(affinity_key) == 0,
                 f"the purged pattern's affinity was never reversed: {r.hgetall(affinity_key)}")


def _vector(seed: int) -> list[float]:
    return [((i * 7919 + seed * 104729) % 1000) / 1000.0 for i in range(768)]


def _vector_point(live_stack, s) -> tuple[str, str]:
    from kato.searches.vector_search_engine import _vctr_name_to_qdrant_id

    vctr = next(sym for event in live_stack.session_record(s.session_id)["stm"] for sym in event
                if sym.startswith("VCTR|"))
    return f"vectors_{s.kb_id}", _vctr_name_to_qdrant_id(vctr)


def test_purge_with_qdrant_down_does_not_report_vectors_deleted(live_stack, faults):
    s = live_stack.session(new_node("test_b02"))
    _observe(s, [["vx"], ["vy"]], vectors=[_vector(1)])
    collection, point_id = _vector_point(live_stack, s)
    name = s.learn().json()["pattern_name"].removeprefix("PTRN|")
    assert live_stack.qdrant("GET", f"/collections/{collection}/points/{point_id}").status_code == 200
    _retire(live_stack, s, name)

    with faults.paused("qdrant"):
        first = _purge(live_stack, s, name)

    point_after = live_stack.qdrant("GET", f"/collections/{collection}/points/{point_id}").status_code
    expect_fixed("B2", not (first.ok and first.json().get("status") == "completed" and point_after == 200),
                 f"the purge reported completed while the vector is still in Qdrant: {first.text[:200]}")
    expect_fixed("B2", _tombstone_state(live_stack, s, name) == "redis_cleaned",
                 f"tombstone {_tombstone_state(live_stack, s, name)!r}; the vector step must stay resumable")

    second = _purge_until_settled(live_stack, s, name)
    assert second.status_code == 200 and second.json()["status"] == "completed", second.text
    expect_fixed("B2", live_stack.qdrant("GET", f"/collections/{collection}/points/{point_id}").status_code == 404,
                 "the vector survived the purge")


def test_clear_all_with_qdrant_down_is_a_503_and_retryable(live_stack, faults):
    s = live_stack.session(new_node("test_b02"))
    _observe(s, [["cx"], ["cy"]], vectors=[_vector(2)])
    collection, _ = _vector_point(live_stack, s)
    assert s.learn().status_code == 200

    with faults.paused("qdrant"):
        first = live_stack.http.post(s.url("/clear-all"), timeout=120)

    points = live_stack.qdrant("GET", f"/collections/{collection}").json()["result"]["points_count"]
    expect_fixed("B2", not (first.status_code == 200 and points > 0),
                 f"clear-all answered 200 while {points} vector point(s) remain")
    expect_fixed("B2", first.status_code == 503, f"answered {first.status_code}: {first.text[:200]}")

    retry = live_stack.http.post(s.url("/clear-all"), timeout=120)
    assert retry.status_code == 200, retry.text
    assert live_stack.qdrant("GET", f"/collections/{collection}").json()["result"]["points_count"] == 0
