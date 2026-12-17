"""Backlog item 113 (DECISION-081): the example Python client recreates its
session only when KATO says the session is gone.

examples/python-client.py treated every 404 as an expired session. A 404 about
something else - a pattern ID the node does not have, a metric name the server
does not know - made the client read the STM, open a new session, replay the
STM into it with strings only, back off and retry, twice, before it raised the
404. The client's session changed under the caller, the replay dropped the
STM's emotives (so the next learn stored a pattern without them), and the old
sessions were left on the server until their TTL.

A session 404 is one whose body says so: `error.code` (or `detail.code`) is
SESSION_NOT_FOUND, or `detail` is "Session <id> not found...". Those still
recover, exactly as before; the guard tests below delete a session on the
server and check that the client recovers.

The code under test is the client in the checkout, not the server, so the red
run is this file executed in a worktree of the unfixed commit (see the PR).
"""

import importlib.util
import threading
import time
from pathlib import Path

import pytest
import requests
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("CLIENT-113")]

BUG = "CLIENT-113"
CLIENT_PATH = Path(__file__).resolve().parents[3] / "examples" / "python-client.py"
UNKNOWN_PATTERN = "0" * 40


def _client_class():
    spec = importlib.util.spec_from_file_location("kato_example_client_113", CLIENT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.KATOClient


@pytest.fixture
def client(live_stack):
    """A real example client on a fresh node of the live-test stack."""
    kato_client = _client_class()(base_url=live_stack.base_url, node_id=new_node("test_client113"))
    yield kato_client
    try:
        kato_client.clear_all()
    finally:
        kato_client.close()


def _session_alive(live_stack, session_id: str) -> bool:
    resp = live_stack.http.get(f"{live_stack.base_url}/sessions/{session_id}/exists", timeout=30)
    assert resp.status_code == 200, resp.text
    return resp.json()["exists"]


def _not_found(call):
    """Run `call`, which must raise the 404; return the seconds it took."""
    start = time.monotonic()
    with pytest.raises(requests.HTTPError) as raised:
        call()
    assert raised.value.response.status_code == 404, raised.value.response.text
    return time.monotonic() - start


# -- A 404 that is not about the session leaves the session alone -------------

def test_an_unknown_pattern_keeps_the_session(client, live_stack):
    first = client._session_id
    client.observe(strings=["a"])

    took = _not_found(lambda: client.get_pattern(UNKNOWN_PATTERN))

    expect_fixed(BUG, client._session_id == first,
                 f"a pattern 404 replaced the client's session ({first} -> {client._session_id}) "
                 f"and took {took:.2f}s")
    assert _session_alive(live_stack, first)
    assert client.get_stm()["stm"] == [["a"]]


def test_an_unknown_pattern_keeps_the_stm_emotives(client, live_stack):
    client.observe(strings=["a"], emotives={"joy": 0.5})
    client.observe(strings=["b"])

    _not_found(lambda: client.get_pattern(UNKNOWN_PATTERN))

    name = client.learn()["pattern_name"]
    stored = client.get_pattern(name)["pattern"]["pattern"]
    assert stored["pattern_data"] == [["a"], ["b"]]
    expect_fixed(BUG, stored["emotives"] == [{"joy": 0.5}],
                 f"after a pattern 404 the learned pattern lost the STM's emotives: {stored['emotives']}")


def test_an_unknown_metric_keeps_the_session(client, live_stack):
    first = client._session_id

    took = _not_found(lambda: client.get_metric_history("no_such_metric"))

    expect_fixed(BUG, client._session_id == first,
                 f"a metric 404 replaced the client's session ({first} -> {client._session_id}) "
                 f"and took {took:.2f}s")
    assert _session_alive(live_stack, first)


# -- A session that is gone is still recovered (guards: pass before and after) -

def _delete_on_server(live_stack, session_id: str) -> None:
    resp = live_stack.http.delete(f"{live_stack.base_url}/sessions/{session_id}", timeout=30)
    assert resp.status_code == 200, resp.text
    assert not _session_alive(live_stack, session_id)


def test_a_deleted_session_is_recovered_for_observe(client, live_stack):
    first = client._session_id
    _delete_on_server(live_stack, first)

    client.observe(strings=["x"])

    assert client._session_id != first
    assert _session_alive(live_stack, client._session_id)
    assert client.get_stm()["stm"] == [["x"]]


def test_a_deleted_session_is_recovered_for_a_read(client, live_stack):
    first = client._session_id
    _delete_on_server(live_stack, first)

    stm = client.get_stm()

    assert client._session_id != first
    assert stm["stm"] == []
    assert stm["session_id"] == client._session_id


def test_a_deleted_session_is_recovered_for_session_info(client, live_stack):
    """GET /sessions/{id} answers {"detail": "Session <id> not found or expired"},
    not the SESSION_NOT_FOUND envelope; it is a session 404 too."""
    first = client._session_id
    _delete_on_server(live_stack, first)

    info = client.get_session_info()

    assert client._session_id != first
    assert info["session_id"] == client._session_id


def _session_404_body(body) -> str | None:
    """Which of KATO's session-404 bodies this is, or None."""
    error, detail = body.get("error"), body.get("detail")
    if isinstance(error, dict) and error.get("code") == "SESSION_NOT_FOUND":
        return "error.code"
    if isinstance(detail, dict) and detail.get("code") == "SESSION_NOT_FOUND":
        return "detail.code"
    return None


def test_a_session_deleted_during_a_request_is_recovered(client, live_stack):
    """A session deleted while its observe-sequence runs is a 404 whose body is
    {"detail": {"code": "SESSION_NOT_FOUND", ...}} (the request already passed
    the session check). The client recovers and replays the sequence."""
    seen = []
    send = client._http_session.request

    def recording(method, url, **kwargs):
        response = send(method, url, **kwargs)
        if response.status_code == 404:
            seen.append(response.json())
        return response

    client._http_session.request = recording
    first = client._session_id
    observations = [{"strings": [f"s{i}"]} for i in range(400)]
    worker = threading.Thread(target=lambda: client.observe_sequence(observations))
    worker.start()
    time.sleep(0.3)
    deleted = live_stack.http.delete(f"{live_stack.base_url}/sessions/{first}", timeout=30)
    worker.join(timeout=240)

    assert deleted.status_code == 200, deleted.text
    assert not worker.is_alive()
    assert seen, "the client never saw the session's 404"
    assert all(_session_404_body(body) for body in seen), seen
    print("404 bodies the client saw:", seen)
    assert client._session_id != first
    assert len(client.get_stm()["stm"]) == len(observations)


def test_a_recovered_session_keeps_its_configuration(live_stack):
    kato_client = _client_class()(base_url=live_stack.base_url, node_id=new_node("test_client113"),
                                  recall_threshold=0.3)
    try:
        first = kato_client._session_id
        _delete_on_server(live_stack, first)

        config = kato_client.get_session_config()

        assert kato_client._session_id != first
        assert config["recall_threshold"] == 0.3, config
    finally:
        try:
            kato_client.clear_all()
        finally:
            kato_client.close()
