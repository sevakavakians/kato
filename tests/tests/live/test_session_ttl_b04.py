"""B4: a session's expiry follows its Redis key, so active sessions are not deleted.

KATO kept two clocks: the Redis key's TTL, which every read extends, and an
expires_at field in the record, which only a save rewrites. get_session
trusted the field, so a session that was only being read went "expired" while
its key was alive, and was deleted in the middle of use. Deleting it called
get_session again, which called delete again, until Python's recursion limit.
extend_session was undone by the next read, and TTLs were not bounded.
"""

import time

import pytest
import requests
from fixtures.livestack import expect_fixed, kato_variant, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B4")]


def _session_key(session_id: str) -> str:
    return f"kato:session:{session_id}"


def test_read_only_session_survives_past_its_last_save(live_stack):
    s = live_stack.session(new_node("test_b04"), ttl_seconds=4)
    assert s.observe(["a", "b"]).status_code == 200  # last save: stored expiry = now + 4 s
    r = live_stack.redis()

    statuses = []
    for _ in range(10):
        time.sleep(1)
        resp = s.stm()
        statuses.append(resp.status_code)
        if resp.status_code != 200:
            break
        assert r.pttl(_session_key(s.session_id)) > 2500

    expect_fixed("B4", statuses == [200] * 10,
                 f"a session read every second was deleted while in use: statuses {statuses}")
    expect_fixed("B4", r.exists(_session_key(s.session_id)) == 1, "the session key is gone")
    assert s.stm().json()["stm"] == [["a", "b"]]


def test_exists_check_never_deletes_a_live_session(live_stack):
    s = live_stack.session(new_node("test_b04"), ttl_seconds=4)
    assert s.observe(["a"]).status_code == 200
    time.sleep(2)
    assert s.stm().status_code == 200  # extends the key to t+6; the stored expiry stays t+4
    time.sleep(3)

    resp = requests.get(s.url("/exists"), timeout=10)
    assert resp.status_code == 200
    expect_fixed("B4", resp.json()["exists"] is True,
                 f"/exists reported a live session as gone: {resp.json()}")
    expect_fixed("B4", live_stack.redis().exists(_session_key(s.session_id)) == 1,
                 "/exists deleted a live session")


def test_exists_reports_a_session_whose_ttl_ran_out_as_expired(live_stack):
    s = live_stack.session(new_node("test_b04"), ttl_seconds=2)
    time.sleep(3.5)
    body = requests.get(s.url("/exists"), timeout=10).json()
    # The documented "expired" state was reachable only through the stale-expiry
    # deletion; a session whose key simply timed out was reported as never existing.
    expect_fixed("B4", body == {"exists": False, "expired": True, "session_id": s.session_id},
                 f"a session whose TTL ran out is not reported as expired: {body}")


def test_delete_of_a_session_with_a_stale_stored_expiry(live_stack, kato_logs):
    s = live_stack.session(new_node("test_b04"), ttl_seconds=4)
    assert s.observe(["a"]).status_code == 200
    time.sleep(2)
    assert s.stm().status_code == 200
    time.sleep(3)

    mark = kato_logs.mark()
    resp = s.delete()
    time.sleep(1)
    logs = kato_logs.since(mark)
    expect_fixed("B4", "recursion" not in logs.lower(),
                 "deleting the session recursed:\n" + "\n".join(
                     line for line in logs.splitlines() if "recursion" in line.lower())[:600])
    expect_fixed("B4", resp.status_code == 200 and resp.json().get("status") == "deleted",
                 f"DELETE answered {resp.status_code} {resp.text[:200]}")
    r = live_stack.redis()
    assert r.exists(_session_key(s.session_id)) == 0
    assert not r.sismember("kato:session:_active_index", s.session_id)


def test_extend_sets_a_new_ttl_that_later_reads_keep(live_stack):
    s = live_stack.session(new_node("test_b04"), ttl_seconds=5)
    resp = live_stack.http.post(s.url("/extend"), params={"ttl_seconds": 60}, timeout=10)
    assert resp.status_code == 200, resp.text

    assert s.stm().status_code == 200
    pttl = live_stack.redis().pttl(_session_key(s.session_id))
    expect_fixed("B4", 55_000 < pttl <= 60_000,
                 f"after extend to 60 s and one read, the key's TTL is {pttl} ms")
    expect_fixed("B4", live_stack.session_record(s.session_id)["ttl_seconds"] == 60,
                 "extend did not record the new TTL")
    time.sleep(7)
    expect_fixed("B4", s.stm().status_code == 200, "the session expired on its old 5 s TTL")


@pytest.mark.parametrize("ttl", [-5, 0, 86401])
def test_create_rejects_out_of_range_ttl(live_stack, ttl):
    resp = live_stack.http.post(f"{live_stack.base_url}/sessions",
                                json={"node_id": new_node("test_b04"), "ttl_seconds": ttl}, timeout=10)
    expect_fixed("B4", resp.status_code == 422,
                 f"create with ttl_seconds={ttl} answered {resp.status_code}: {resp.text[:200]}")


@pytest.mark.parametrize("ttl", [0, -1, 86401])
def test_extend_rejects_out_of_range_ttl_and_keeps_the_session(live_stack, ttl):
    s = live_stack.session(new_node("test_b04"), ttl_seconds=60)
    resp = live_stack.http.post(s.url("/extend"), params={"ttl_seconds": ttl}, timeout=10)
    expect_fixed("B4", resp.status_code == 422,
                 f"extend with ttl_seconds={ttl} answered {resp.status_code}: {resp.text[:200]}")
    expect_fixed("B4", live_stack.redis().exists(_session_key(s.session_id)) == 1,
                 f"extend with ttl_seconds={ttl} deleted the session")


def test_create_response_reports_the_servers_ttl(live_stack):
    with kato_variant("b04-ttl1800", SESSION_TTL="1800") as base_url:
        resp = requests.post(f"{base_url}/sessions", json={"node_id": new_node("test_b04")}, timeout=30)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        pttl = live_stack.redis().pttl(_session_key(body["session_id"]))
        assert 1_700_000 < pttl <= 1_800_000, pttl
        expect_fixed("B4", body["ttl_seconds"] == 1800,
                     f"create response says ttl_seconds={body['ttl_seconds']}; the server uses 1800")


def test_without_auto_extend_a_session_keeps_its_fixed_expiry(live_stack):
    # Regression guard for the KEEPTTL save path: activity must not extend it.
    with kato_variant("b04-noext", SESSION_AUTO_EXTEND="false") as base_url:
        resp = requests.post(f"{base_url}/sessions",
                             json={"node_id": new_node("test_b04"), "ttl_seconds": 6}, timeout=30)
        session_id = resp.json()["session_id"]
        url = f"{base_url}/sessions/{session_id}"
        time.sleep(3)
        assert requests.post(f"{url}/observe", json={"strings": ["a"], "vectors": [], "emotives": {}},
                             timeout=30).status_code == 200
        assert live_stack.redis().pttl(_session_key(session_id)) <= 3_200
        time.sleep(4)
        assert requests.get(f"{url}/stm", timeout=30).status_code == 404
        assert live_stack.redis().exists(_session_key(session_id)) == 0
