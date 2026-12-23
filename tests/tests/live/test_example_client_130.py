"""Backlog item 130: the example Python client covers KATO 9.0.

examples/python-client.py raised a bare requests.HTTPError for every refusal,
so a caller could not read KATO's error code or the key a 400 named; it
created a session and then sent its configuration, so a refused configuration
left a session behind on the server; it could not ask for an observation's
stored predictions (unique_id) or retire, un-retire and purge patterns; it
could not set rank_sort_algo when it opened a session; and a KATO restart
made any request raise at once. The client now raises KATOError (an
HTTPError) carrying code, message and context, sends its configuration with
the session create request, has get_predictions(unique_id=), retire_patterns,
un_retire_patterns, purge_patterns and rank_sort_algo, and waits for KATO to
come back when a request cannot connect, then sends it again on the same
session.

The code under test is the client in the checkout, not the server, so the red
run is this file executed in a worktree of the unfixed commit (see the PR).
"""

import importlib.util
import json
import threading
import time
from pathlib import Path

import pytest
import requests
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("CLIENT-130")]

BUG = "CLIENT-130"
CLIENT_PATH = Path(__file__).resolve().parents[3] / "examples" / "python-client.py"


def _module():
    spec = importlib.util.spec_from_file_location("kato_example_client_130", CLIENT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def client(live_stack):
    """A real example client on a fresh node of the live-test stack."""
    kato_client = _module().KATOClient(base_url=live_stack.base_url, node_id=new_node("test_client130"))
    yield kato_client
    try:
        kato_client.clear_all()
    finally:
        kato_client.close()


def _sessions_of(live_stack, node_id: str) -> list[str]:
    """The ids of every session Redis holds for a node."""
    r = live_stack.redis()
    found = []
    for key in r.scan_iter("kato:session:session-*"):
        raw = r.get(key)
        if raw and json.loads(raw).get("node_id") == node_id:
            found.append(key.decode() if isinstance(key, bytes) else key)
    return found


# -- KATO's error body reaches the caller -------------------------------------

def test_a_refused_setting_raises_the_code_and_the_key(client):
    with pytest.raises(requests.HTTPError) as raised:
        client.update_session_config({"recal_threshold": 0.2})
    error = raised.value
    assert error.response.status_code == 400, error.response.text
    problems = getattr(error, "context", {}).get("validation_errors", {})
    expect_fixed(BUG, getattr(error, "code", None) == "INVALID_CONFIGURATION"
                 and problems.get("recal_threshold", "").endswith("did you mean recall_threshold?"),
                 f"a refused session setting raised {type(error).__name__} without KATO's code or "
                 f"the key it named: {error}")


def test_a_node_value_sent_as_a_session_setting_is_named(client):
    with pytest.raises(requests.HTTPError) as raised:
        client.update_session_config({"sort_symbols": False})
    problems = getattr(raised.value, "context", {}).get("validation_errors", {})
    expect_fixed(BUG, "sort_symbols" in problems,
                 f"a node value in a session config raised {type(raised.value).__name__}: {raised.value}")
    # The node value is set where it belongs (a guard: this worked before).
    assert client.update_node_config({"sort_symbols": False})["sort_symbols"] is False


def test_a_refused_configuration_leaves_no_session(live_stack):
    node = new_node("test_client130")
    with pytest.raises(requests.HTTPError) as raised:
        _module().KATOClient(base_url=live_stack.base_url, node_id=node, max_predictions=0)
    assert raised.value.response.status_code == 400, raised.value.response.text
    left = _sessions_of(live_stack, node)
    for key in left:
        live_stack.redis().delete(key)
    expect_fixed(BUG, left == [],
                 f"a client whose configuration KATO refused left {len(left)} session(s) on the "
                 f"server: {left}")


# -- 9.0 endpoints and settings ------------------------------------------------

def test_predictions_of_an_observation_by_unique_id(client, live_stack):
    client.observe(strings=["a"])
    client.observe(strings=["b"])
    client.learn()
    observed = client.observe(strings=["a"])
    client.observe(strings=["zzz"])
    stored = live_stack.http.get(
        f"{live_stack.base_url}/sessions/{client._session_id}/predictions",
        params={"unique_id": observed["unique_id"]}, timeout=30)
    assert stored.status_code == 200, stored.text
    try:
        answered = client.get_predictions(unique_id=observed["unique_id"])
    except TypeError as error:
        answered = f"TypeError: {error}"
    expect_fixed(BUG, answered == stored.json(),
                 f"get_predictions(unique_id=...) answered {str(answered)[:200]}")
    assert stored.json()["predictions"], "the observation of 'a' predicted the learned pattern"


def test_retire_un_retire_and_purge(client):
    client.observe(strings=["r1"])
    client.observe(strings=["r2"])
    name = client.learn()["pattern_name"].removeprefix("PTRN|")
    calls = {n: getattr(client, n, None) for n in ("retire_patterns", "un_retire_patterns", "purge_patterns")}
    expect_fixed(BUG, all(calls.values()),
                 f"the client has no {[n for n, f in calls.items() if f is None]}")

    def predicted() -> set[str]:
        client.clear_stm()
        client.observe(strings=["r1"])
        return {p["name"].removeprefix("PTRN|") for p in client.get_predictions()["predictions"]}

    assert name in predicted()
    assert client.retire_patterns([name])["retired"] == [name]
    assert name not in predicted(), "a retired pattern is not predicted"
    assert client.un_retire_patterns([name])["un_retired"] == [name]
    assert name in predicted(), "an un-retired pattern is predicted again"
    client.retire_patterns([name])
    purged = client.purge_patterns([name])
    assert purged["purged"] == [name], purged
    with pytest.raises(requests.HTTPError) as raised:
        client.get_pattern(name)
    assert raised.value.response.status_code == 404


def test_rank_sort_algo_is_set_when_the_session_opens(live_stack):
    try:
        kato_client = _module().KATOClient(base_url=live_stack.base_url,
                                           node_id=new_node("test_client130"),
                                           rank_sort_algo="similarity")
    except TypeError as error:
        expect_fixed(BUG, False, f"the client does not take rank_sort_algo: {error}")
    try:
        assert kato_client.get_session_config()["rank_sort_algo"] == "similarity"
    finally:
        kato_client.close()


def test_invalidate_cache_answers_the_generation(client):
    """Guard: the call worked before; its answer has no counts any more."""
    result = client.invalidate_cache()
    assert result["status"] in ("scheduled", "applied") and "generation" in result, result


# -- A KATO restart ------------------------------------------------------------

def test_a_kato_restart_waits_and_keeps_the_session(client, faults):
    client.observe(strings=["before"])
    first = client._session_id
    out: dict = {}

    def observe():
        try:
            out["answer"] = client.observe(strings=["during"])
        except Exception as error:  # noqa: BLE001 - reported below
            out["answer"] = f"{type(error).__name__}: {str(error)[:200]}"

    with faults.stopped("kato"):
        thread = threading.Thread(target=observe)
        thread.start()
        # Long enough for the client's own connection retries to run out.
        time.sleep(8)
    thread.join(timeout=120)
    assert not thread.is_alive(), "the observe never returned"
    expect_fixed(BUG, isinstance(out.get("answer"), dict) and out["answer"].get("status") == "okay",
                 f"an observe sent while KATO restarted answered {out.get('answer')}")
    assert client._session_id == first, "the session survives a KATO restart"
    assert client.get_stm()["stm"] == [["before"], ["during"]]
