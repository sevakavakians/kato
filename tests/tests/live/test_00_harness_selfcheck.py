"""Proves each live-test mechanism works on this exact stack.

A bug test is only as trustworthy as the fault it injects. If a REVOKE did not
reach KATO's next query, or a Redis fault also broke reads, a "red" result
would measure the harness instead of the bug. These checks run first.
"""

import socket
import uuid

import pytest
import redis
import requests
from fixtures.endpoints import clickhouse_http, get_endpoints
from fixtures.livestack import new_node, pin_all_workers

pytestmark = [pytest.mark.live, pytest.mark.harness]

APP_AUTH = ("kato_app", "livetest-kato")


def _ch_as_app(sql: str) -> requests.Response:
    ep = get_endpoints()
    return requests.post(ep.clickhouse_base + "/", data=sql.encode(), auth=APP_AUTH, timeout=30)


def _redis_as_app() -> redis.Redis:
    return redis.Redis(host="127.0.0.1", port=16379, username="kato_app", password="livetest-kato",
                       decode_responses=True, socket_timeout=5)


def test_identity_is_the_livetest_stack(live_stack):
    # verify_identity ran in the live_stack fixture; restate the essentials.
    ep = get_endpoints()
    assert ep.target == "livetest"
    assert ep.kato_base_url.endswith(":18000")
    assert clickhouse_http("SELECT count() FROM system.users WHERE name = 'kato_app'").strip() == "1"


def test_kato_app_can_run_every_statement_kato_issues(live_stack, faults):
    kb = f"test_harness_{uuid.uuid4().hex[:8]}"
    statements = [
        "SELECT count() FROM kato.patterns_data",
        "SELECT count() FROM kato.patterns_metadata",
        "SELECT name, value FROM system.settings LIMIT 1",
        f"INSERT INTO kato.patterns_metadata (kb_id, name, version) SETTINGS async_insert=1, "
        f"wait_for_async_insert=1 VALUES ('{kb}', 'probe', 1)",
        "SYSTEM FLUSH ASYNC INSERT QUEUE",
        f"ALTER TABLE kato.patterns_metadata UPDATE entropy = 1.0 WHERE kb_id = '{kb}'",
        f"ALTER TABLE kato.patterns_metadata DELETE WHERE kb_id = '{kb}'",
        f"ALTER TABLE kato.patterns_metadata DROP PARTITION '{kb}'",
    ]
    for sql in statements:
        resp = _ch_as_app(sql)
        assert resp.status_code == 200, f"kato_app cannot run {sql[:60]!r}: {resp.text[:300]}"


def test_clickhouse_mutations_actually_apply(live_stack):
    """KATO's purges and clears are ALTER ... DELETE mutations; they must run here as in production."""
    import time

    kb = f"test_harness_{uuid.uuid4().hex[:8]}"
    clickhouse_http(
        f"INSERT INTO kato.patterns_metadata (kb_id, name, version) VALUES ('{kb}', 'probe', 1)")
    clickhouse_http(f"ALTER TABLE kato.patterns_metadata DELETE WHERE kb_id = '{kb}'")
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if clickhouse_http(
                f"SELECT count() FROM kato.patterns_metadata WHERE kb_id = '{kb}'").strip() == "0":
            return
        time.sleep(0.5)
    pending = clickhouse_http(
        "SELECT count() FROM system.mutations WHERE database = 'kato' AND is_done = 0").strip()
    pytest.fail(f"an ALTER ... DELETE did not apply within 30 s ({pending} mutations pending)")


def test_clickhouse_revoke_reaches_the_next_query_and_only_that_privilege(live_stack, faults):
    assert _ch_as_app("SELECT count() FROM kato.patterns_metadata").status_code == 200
    with faults.clickhouse_revoke("SELECT", "kato.patterns_metadata"):
        denied = _ch_as_app("SELECT count() FROM kato.patterns_metadata")
        assert denied.status_code != 200 and "Code: 497" in denied.text, denied.text[:300]
        kb = f"test_harness_{uuid.uuid4().hex[:8]}"
        insert = _ch_as_app(
            f"INSERT INTO kato.patterns_metadata (kb_id, name, version) SETTINGS async_insert=1, "
            f"wait_for_async_insert=1 VALUES ('{kb}', 'probe', 1)")
        assert insert.status_code == 200, f"INSERT must still work: {insert.text[:300]}"
        other = _ch_as_app("SELECT count() FROM kato.patterns_data")
        assert other.status_code == 200, "other tables must stay readable"
    assert _ch_as_app("SELECT count() FROM kato.patterns_metadata").status_code == 200
    assert faults.show_grants() == faults.baseline_grants
    clickhouse_http(f"ALTER TABLE kato.patterns_metadata DROP PARTITION '{kb}'")


def test_clickhouse_user_setting_fails_only_large_queries(live_stack, faults):
    big = "SELECT count() FROM kato.patterns_data WHERE name IN (" + ",".join(
        f"'{uuid.uuid4().hex}'" for _ in range(500)) + ")"
    with faults.clickhouse_user_setting("max_query_size", 8192):
        assert _ch_as_app("SELECT 1").status_code == 200
        resp = _ch_as_app(big)
        assert resp.status_code != 200, "a 20 KB query must fail under max_query_size=8192"
    assert _ch_as_app(big).status_code == 200


def test_redis_oom_fails_writes_but_not_reads_expire_or_del(live_stack, faults):
    app = _redis_as_app()
    key = f"test_harness:{uuid.uuid4().hex}"
    app.set(key, "v")
    with faults.redis_oom():
        with pytest.raises(redis.exceptions.OutOfMemoryError):
            app.set(key + ":2", "v")
        assert app.get(key) == "v"
        assert app.expire(key, 100)
        assert app.delete(key) == 1
    app.set(key, "after")
    assert app.get(key) == "after"
    app.delete(key)


def test_redis_oom_headroom_fails_only_large_writes(live_stack, faults):
    app = _redis_as_app()
    key = f"test_harness:{uuid.uuid4().hex}"
    with faults.redis_oom(headroom_bytes=1_000_000):
        app.set(key, "small")
        with pytest.raises(redis.exceptions.OutOfMemoryError):
            app.set(key + ":big", "x" * 4_000_000)
    app.delete(key)


def test_redis_deny_writes_hits_only_the_prefix(live_stack, faults):
    app = _redis_as_app()
    session_key = f"kato:session:session-{uuid.uuid4().hex}"
    other_keys = [f"kato:session:node:test_{uuid.uuid4().hex}", f"test_harness:{uuid.uuid4().hex}",
                  "kato:session:_active_index_probe"]
    app.set(session_key, "before")
    with faults.redis_deny_writes("kato:session:session-"):
        with pytest.raises(redis.exceptions.NoPermissionError):
            app.set(session_key, "v")
        assert app.get(session_key) == "before", "reads of the denied prefix must still work"
        for k in other_keys:
            assert app.set(k, "v"), f"write to {k} must still work"
        counter = f"test_harness:{uuid.uuid4().hex}"
        assert app.hincrby(counter, "f", 1) == 1, "read-modify-write commands on other keys must work"
        assert app.incr(counter + ":n") == 1
        with pytest.raises(redis.exceptions.NoPermissionError):
            app.expire(session_key, 100)
    assert app.set(session_key, "after")
    app.delete(session_key, counter, counter + ":n", *other_keys)


def test_redis_deny_reads_hits_only_the_prefix(live_stack, faults):
    app = _redis_as_app()
    prefix = f"test_harness:deny_reads:{uuid.uuid4().hex}:"
    denied, other = prefix + "freq", f"test_harness:{uuid.uuid4().hex}"
    app.set(denied, "before")
    app.set(other, "before")
    with faults.redis_deny_reads(prefix):
        for read in (lambda: app.get(denied), lambda: app.mget([denied, other])):
            with pytest.raises(redis.exceptions.NoPermissionError):
                read()
        assert app.exists(denied) == 1, "EXISTS reads no data: write permission allows it"
        assert app.get(other) == "before", "reads of other keys must still work"
        assert app.set(denied, "written"), "writes to the denied prefix must still work"
        assert app.set(other, "written")
    assert app.get(denied) == "written"
    app.delete(denied, other)


def test_redis_deny_access_hits_only_the_prefix(live_stack, faults):
    app = _redis_as_app()
    prefix = f"test_harness:deny_access:{uuid.uuid4().hex}:"
    denied, other = prefix + "retired", f"test_harness:{uuid.uuid4().hex}"
    app.set(denied, "before")
    app.set(other, "before")
    with faults.redis_deny_access(prefix):
        for command in (lambda: app.get(denied), lambda: app.exists(denied),
                        lambda: app.hmget(denied, ["f"]), lambda: app.set(denied, "v")):
            with pytest.raises(redis.exceptions.NoPermissionError):
                command()
        assert app.get(other) == "before" and app.exists(other) == 1, "other keys must still work"
        assert app.set(other, "written")
    assert app.get(denied) == "before"
    app.delete(denied, other)


@pytest.mark.parametrize("service", ["clickhouse", "redis", "qdrant"])
def test_paused_store_stops_answering_and_comes_back(live_stack, faults, service):
    ep = get_endpoints()

    def probe() -> bool:
        try:
            if service == "clickhouse":
                return requests.get(ep.clickhouse_base + "/ping", timeout=2).status_code == 200
            if service == "redis":
                return _redis_as_app().ping()
            return requests.get(ep.qdrant_url + "/readyz", timeout=2).status_code == 200
        except Exception:  # noqa: BLE001
            return False

    assert probe()
    with faults.paused(service):
        assert not probe(), f"{service} still answered while paused"
    assert probe()


def test_stopped_qdrant_refuses_and_keeps_its_data(live_stack, faults):
    ep = get_endpoints()
    with faults.stopped("qdrant"), pytest.raises(requests.exceptions.ConnectionError):
        requests.get(ep.qdrant_url + "/readyz", timeout=2)
    assert requests.get(ep.qdrant_url + "/readyz", timeout=5).status_code == 200


def test_every_worker_can_be_pinned(live_stack):
    workers = live_stack.workers()
    pinned = pin_all_workers(live_stack.base_url, workers)
    try:
        assert len(pinned) == workers
        for pid, worker in pinned.items():
            for _ in range(3):
                assert worker.request("GET", "/health").json()["worker_pid"] == pid
    finally:
        for w in pinned.values():
            w.close()


def test_deployment_ports_are_blocked_during_live_tests(live_stack):
    for port in (8000, 6379, 8123):
        with pytest.raises(ConnectionRefusedError, match="live-test guard"):
            socket.create_connection(("127.0.0.1", port), timeout=2)


def test_kato_logs_see_a_request(live_stack, kato_logs):
    mark = kato_logs.mark()
    probe = uuid.uuid4().hex
    requests.get(f"{live_stack.base_url}/health", params={"probe": probe}, timeout=10)
    kato_logs.assert_seen(mark, probe)


def test_live_session_roundtrip_reads_the_stores(live_stack):
    s = live_stack.session(new_node("test_harness"))
    assert s.observe(["a", "b"], emotives={"joy": 1.0}).status_code == 200
    assert s.observe(["c"]).status_code == 200
    learned = s.learn()
    assert learned.status_code == 200
    name = learned.json()["pattern_name"]
    live_stack.flush_async_inserts()
    assert live_stack.count("patterns_data", s.kb_id, name.removeprefix("PTRN|")) == 1
    assert live_stack.frequency(s.kb_id, name) == 1
    row = live_stack.metadata_row(s.kb_id, name)
    assert row is not None and row["emotives"] == [{"joy": 1.0}], row
    assert live_stack.session_record(s.session_id)["stm"] == []
    s.delete()
