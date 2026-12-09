"""B5: the distributed STM event log is bounded, per node, and records what happened.

Every observe XADDed its full observation to stm:events:<id> and stm:global
with no length limit. Each worker kept one manager, bound to the first node it
ever served, so every other node's events went into that node's stream under
its id. Only observations were logged (never learns, auto-learns or clears),
and they were logged before the session save, so an observation whose save
failed was logged anyway. clear-all left the streams behind, the stats endpoint
reported one sampled stream with hard-coded "expected improvements", and each
worker kept an unbounded in-memory copy of every observation.

The log is kept and made to work as designed, not removed.
"""

import json
import subprocess

import pytest
import requests
from fixtures.livestack import KATO_CONTAINER, expect_fixed, kato_variant, new_node, pin_all_workers

pytestmark = [pytest.mark.live, pytest.mark.bug("B5")]

GLOBAL = "stm:global"


def _stream(kb_id: str) -> str:
    return f"stm:events:{kb_id}"


def _events(live_stack, key: str) -> list[dict]:
    out = []
    for _id, fields in live_stack.redis().xrange(key):
        event = dict(fields)
        event["data"] = json.loads(event.get("data") or "{}")
        out.append(event)
    return out


def _session_events(live_stack, s) -> list[dict]:
    return [e for e in _events(live_stack, _stream(s.kb_id))
            if e["data"].get("session_id") == s.session_id]


def test_streams_stay_bounded(live_stack):
    s = live_stack.session(new_node("test_b05"))
    for batch in range(3):
        observations = [{"strings": [f"b{batch}_{i}"]} for i in range(500)]
        resp = live_stack.http.post(s.url("/observe-sequence"),
                                    json={"observations": observations, "clear_stm_between": True},
                                    timeout=300)
        assert resp.status_code == 200, resp.text[:300]

    r = live_stack.redis()
    node_len, global_len = r.xlen(_stream(s.kb_id)), r.xlen(GLOBAL)
    expect_fixed("B5", node_len <= 1100,
                 f"node stream holds {node_len} events after 1500 observations (cap 1000)")
    expect_fixed("B5", global_len <= 1100, f"stm:global holds {global_len} events (cap 1000)")


def test_each_node_logs_to_its_own_stream(live_stack):
    a, b = live_stack.session(new_node("test_b05a")), live_stack.session(new_node("test_b05b"))
    for i in range(20):
        assert a.observe([f"a{i}"]).status_code == 200
        assert b.observe([f"b{i}"]).status_code == 200

    for s, prefix in ((a, "a"), (b, "b")):
        observes = [e for e in _events(live_stack, _stream(s.kb_id)) if e["event_type"] == "observe"]
        expect_fixed("B5", len(observes) == 20,
                     f"{s.kb_id}'s stream holds {len(observes)} of its 20 observations")
        wrong = {e["processor_id"] for e in observes} - {s.kb_id}
        expect_fixed("B5", not wrong, f"{s.kb_id}'s stream holds events labelled {wrong}")
        stray = [e["data"]["strings"] for e in observes if not e["data"]["strings"][0].startswith(prefix)]
        expect_fixed("B5", not stray, f"{s.kb_id}'s stream holds another node's observations: {stray[:3]}")


def test_the_log_records_learns_clears_and_auto_learns_in_order(live_stack):
    s = live_stack.session(new_node("test_b05"))
    ids = []
    for event in (["e1"], ["e2"], ["e3"]):
        resp = s.observe(event)
        ids.append(resp.json()["unique_id"])
    learned = s.learn().json()["pattern_name"]
    ids.append(s.observe(["e4"]).json()["unique_id"])
    assert live_stack.http.post(s.url("/clear-stm"), timeout=30).status_code == 200

    events = _session_events(live_stack, s)
    types = [e["event_type"] for e in events]
    expect_fixed("B5", types == ["observe", "observe", "observe", "learn", "observe", "clear"],
                 f"the session's logged events are {types}")
    assert [e["data"]["unique_id"] for e in events if e["event_type"] == "observe"] == ids
    assert events[3]["data"]["pattern_name"] == learned

    t = live_stack.session(new_node("test_b05"))
    assert t.set_config({"max_pattern_length": 2}).status_code == 200
    assert t.observe(["a1"]).status_code == 200
    auto = t.observe(["a2"]).json()["auto_learned_pattern"]
    events = _session_events(live_stack, t)
    expect_fixed("B5", [e["event_type"] for e in events] == ["observe", "observe", "autolearn"],
                 f"an auto-learn was logged as {[e['event_type'] for e in events]}")
    assert events[-1]["data"]["pattern_name"] == auto


def test_an_observation_whose_save_failed_is_not_logged(live_stack, faults):
    import uuid

    s = live_stack.session(new_node("test_b05"))
    assert s.observe(["ok"]).status_code == 200
    marker = f"lost_{uuid.uuid4().hex}"

    with faults.redis_deny_writes("kato:session:session-"):
        s.observe([marker])

    # Every event also goes to stm:global, so look there: it does not depend on
    # which node stream an event was routed to.
    logged = [e for e in _events(live_stack, GLOBAL)
              if e["event_type"] == "observe" and marker in e["data"].get("strings", [])]
    expect_fixed("B5", not logged,
                 f"an observation whose session save failed was logged ({len(logged)} event(s))")


def test_clear_all_removes_the_node_stream(live_stack):
    s = live_stack.session(new_node("test_b05"))
    assert s.observe(["x"]).status_code == 200
    expect_fixed("B5", live_stack.redis().exists(_stream(s.kb_id)) == 1,
                 "the node has no STM event stream after an observation")

    assert live_stack.http.post(s.url("/clear-all"), timeout=60).status_code == 200

    expect_fixed("B5", live_stack.redis().exists(_stream(s.kb_id)) == 0,
                 "clear-all left the node's STM event stream behind")
    tail = live_stack.redis().xrevrange(GLOBAL, count=50)
    clears = [json.loads(f["data"]) for _id, f in tail
              if f.get("processor_id") == s.kb_id and f.get("event_type") == "clear"]
    assert clears and clears[0].get("scope") == "all", clears


def test_stats_report_this_workers_streams(live_stack):
    s = live_stack.session(new_node("test_b05"))
    workers = pin_all_workers(live_stack.base_url, live_stack.workers())
    try:
        # Every worker serves this node once, so every worker has its stream.
        for worker in workers.values():
            resp = worker.request("POST", f"/sessions/{s.session_id}/observe",
                                  json={"strings": ["w"], "vectors": [], "emotives": {}})
            assert resp.status_code == 200, resp.text
        r = live_stack.redis()
        for pid, worker in workers.items():
            body = worker.request("GET", "/distributed-stm/stats").json()
            stats = body.get("performance_stats") or {}
            entries = [e for e in stats.get("streams", []) if e.get("processor_id") == s.kb_id]
            expect_fixed("B5", len(entries) == 1,
                         f"worker {pid}'s stats do not list the node it just served: {body}")
            expect_fixed("B5", entries[0]["stream_length"] == r.xlen(_stream(s.kb_id)),
                         f"worker {pid} reports stream_length {entries[0].get('stream_length')}")
            assert body.get("expected_improvements") is None, body["expected_improvements"]
            assert stats["global_stream"]["length"] == r.xlen(GLOBAL)
    finally:
        for worker in workers.values():
            worker.close()


def test_opting_out_creates_no_stream(live_stack):
    with kato_variant("b05-optout", KATO_DISTRIBUTED_STM_ENABLED="false") as base_url:
        node = new_node("test_b05")
        sid = requests.post(f"{base_url}/sessions", json={"node_id": node}, timeout=30).json()["session_id"]
        resp = requests.post(f"{base_url}/sessions/{sid}/observe",
                             json={"strings": ["x"], "vectors": [], "emotives": {}}, timeout=30)
        assert resp.status_code == 200
        from fixtures.livestack import kb_id_for

        assert live_stack.redis().exists(_stream(kb_id_for(node))) == 0


def _workers_rss_kb() -> int:
    """Summed RSS of the uvicorn worker processes (multiprocessing spawn children)."""
    out = subprocess.run(["docker", "exec", KATO_CONTAINER, "sh", "-c",
                          "for p in /proc/[0-9]*; do "
                          "grep -q spawn_main $p/cmdline 2>/dev/null && grep VmRSS $p/status; done"],
                         capture_output=True, text=True, timeout=30).stdout
    return sum(int(line.split()[1]) for line in out.splitlines() if line.startswith("VmRSS"))


def test_workers_do_not_keep_every_observation_in_memory(live_stack):
    s = live_stack.session(new_node("test_b05"))
    payload = [f"symbol_{i:04d}_" + "x" * 40 for i in range(300)]

    def send(batches):
        for _ in range(batches):
            observations = [{"strings": payload} for _ in range(100)]
            resp = live_stack.http.post(s.url("/observe-sequence"),
                                        json={"observations": observations, "clear_stm_between": True},
                                        timeout=300)
            assert resp.status_code == 200, resp.text[:300]

    send(5)  # warm up allocators and caches
    before = _workers_rss_kb()
    send(30)  # 3000 observations of ~16 KB each
    growth_mb = (_workers_rss_kb() - before) / 1024
    expect_fixed("B5", growth_mb < 15,
                 f"worker memory grew {growth_mb:.0f} MB over 3000 observations")
