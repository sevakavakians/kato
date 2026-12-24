"""Backlog item 136 (DECISION-111): the example client does not send a POST twice.

examples/python-client.py retried read errors for every method, POST included
(urllib3 Retry with POST in allowed_methods). A read error means the request
went out, so KATO may already have applied it: an observe or a learn whose
answer timed out was sent again, up to three more times, and each copy
applied. The client now raises a POST after a read error and retries it only
when it could not connect or KATO answered 502/503/504.

The same held for a learn whose session expired while it ran: KATO stores the
pattern, cannot save the session and answers 404 SESSION_NOT_FOUND naming the
pattern in error.context.persisted. The client took that for an expired
session, opened a new one and sent the learn again. It now raises that 404.

Each test sends one observe-sequence that learns at its end while ClickHouse
is paused, so KATO holds the request, and counts how often the pattern was
learned once ClickHouse is back: once with a 3-second client timeout; once on
a 2-second session.

The code under test is the client in the checkout, not the server, so the red
run is this file executed in a worktree of the unfixed commit (see the PR).
"""

import importlib.util
import threading
import time
from pathlib import Path

import pytest
import requests
from fixtures.livestack import expect_fixed, kb_id_for, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("CLIENT-136")]

BUG = "CLIENT-136"
CLIENT_PATH = Path(__file__).resolve().parents[3] / "examples" / "python-client.py"
EVENTS = [{"strings": ["resend_a"]}, {"strings": ["resend_b"]}]


def _module():
    spec = importlib.util.spec_from_file_location("kato_example_client_136", CLIENT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pattern_name(live_stack) -> str:
    """The name EVENTS learn under; a pattern's name does not depend on its node."""
    s = live_stack.session(new_node("test_client136_name"))
    try:
        for event in EVENTS:
            assert s.observe(event["strings"]).status_code == 200
        learned = s.learn()
        assert learned.status_code == 200, learned.text
        return learned.json()["pattern_name"].removeprefix("PTRN|")
    finally:
        s.delete()


def _settled_frequency(live_stack, kb_id: str, name: str, wait: float = 20.0) -> int:
    """The pattern's frequency once requests KATO held while paused have run."""
    deadline = time.monotonic() + wait
    seen, steady = None, 0
    while time.monotonic() < deadline:
        value = live_stack.frequency(kb_id, name)
        steady = steady + 1 if value == seen and value > 0 else 0
        if steady >= 3:
            return value
        seen = value
        time.sleep(1)
    return live_stack.frequency(kb_id, name)


def test_a_post_whose_answer_times_out_is_not_sent_again(live_stack, faults):
    name = _pattern_name(live_stack)
    node = new_node("test_client136")
    client = _module().KATOClient(base_url=live_stack.base_url, node_id=node, timeout=3)
    try:
        with faults.paused("clickhouse"):
            # KATO takes the request and waits on ClickHouse; the client's answer times out.
            started = time.monotonic()
            try:
                client.observe_sequence(EVENTS, learn_at_end=True)
                outcome = "an answer"
            except requests.RequestException as error:
                outcome = type(error).__name__
            seconds = time.monotonic() - started
        # ClickHouse is back: KATO finishes every copy of the request it was sent.
        learned = _settled_frequency(live_stack, kb_id_for(node), name)
        expect_fixed(BUG, learned == 1,
                     f"one observe-sequence whose answer timed out ({outcome} after {seconds:.0f} s) "
                     f"learned its pattern {learned} times")
        assert outcome != "an answer", "ClickHouse was paused, so the request could not be answered in 3 s"
    finally:
        try:
            client.clear_all()
        finally:
            client.close()


def test_a_learn_whose_session_expired_after_storing_is_not_sent_again(live_stack, faults):
    name = _pattern_name(live_stack)
    node = new_node("test_client136")
    client = _module().KATOClient(base_url=live_stack.base_url, node_id=node, ttl_seconds=2)
    out: dict = {}

    def learn():
        try:
            out["answer"] = client.observe_sequence(EVENTS, learn_at_end=True)
        except requests.RequestException as error:
            out["answer"] = error

    try:
        with faults.paused("clickhouse"):
            thread = threading.Thread(target=learn)
            thread.start()
            time.sleep(4)  # the learn waits on ClickHouse while the session's 2 s run out
        thread.join(timeout=120)
        assert not thread.is_alive(), "the observe-sequence never returned"
        learned = _settled_frequency(live_stack, kb_id_for(node), name)
        answer = out.get("answer")
        expect_fixed(BUG, learned == 1,
                     f"one observe-sequence whose session expired after it learned learned its pattern "
                     f"{learned} times; the client answered {str(answer)[:200]}")
        response = getattr(answer, "response", None)
        assert response is not None and response.status_code == 404, f"the client answered {answer!r}"
        assert response.json()["error"]["context"].get("persisted"), response.text[:300]
    finally:
        try:
            client.clear_all()
        finally:
            client.close()
