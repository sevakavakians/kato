"""B14: a session config update applies only configuration fields.

update() applied any attribute name: "to_dict" replaced the method and broke
every later save of the session; "__dict__" wiped the object. Typos were
silently ignored with 200. Since item 129 a key that is not a session setting
is refused with a 400 naming it, so nothing of such a request is applied.
"""

import pytest
import requests
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B14")]


def _refused(resp) -> dict:
    if resp.status_code != 400:
        return {}
    return resp.json().get("error", {}).get("context", {}).get("validation_errors", {})


def test_non_config_keys_are_refused_and_never_applied(live_stack):
    s = live_stack.session(new_node("test_b14"))
    resp = s.set_config({"to_dict": 1, "recal_threshold": 0.5, "recall_threshold": 0.3})
    refused = _refused(resp)
    expect_fixed("B14", set(refused) == {"to_dict", "recal_threshold"},
                 f"answered {resp.status_code}: {resp.text[:300]}")
    assert "recall_threshold" in refused["recal_threshold"], refused
    # Nothing of the refused request applied, and the session still works:
    # it can be saved, learned from and predicted on.
    config = requests.get(s.url("/config"), timeout=30).json()["config"]
    assert config["recall_threshold"] == 0.1, "a refused update must apply none of its keys"
    assert s.set_config({"recall_threshold": 0.3}).status_code == 200
    assert s.observe(["k1"]).status_code == 200
    assert s.observe(["k2"]).status_code == 200
    assert s.learn().status_code == 200
    assert s.observe(["k1"]).status_code == 200
    assert s.predictions().status_code == 200
    config = requests.get(s.url("/config"), timeout=30).json()["config"]
    assert config["recall_threshold"] == 0.3


def test_create_refuses_a_key_that_is_not_a_session_setting(live_stack):
    resp = live_stack.http.post(f"{live_stack.base_url}/sessions", json={
        "node_id": new_node("test_b14"), "config": {"recall_threshold": 0.4, "bogus_key": 1}}, timeout=30)
    expect_fixed("B14", set(_refused(resp)) == {"bogus_key"},
                 f"answered {resp.status_code}: {resp.text[:300]}")
