"""B14: a session config update applies only configuration fields, and says which keys it ignored.

update() applied any attribute name: "to_dict" replaced the method and broke
every later save of the session; "__dict__" wiped the object. Typos were
silently ignored with 200.
"""

import pytest
import requests
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B14")]


def test_non_config_keys_are_ignored_and_reported(live_stack):
    s = live_stack.session(new_node("test_b14"))
    resp = s.set_config({"to_dict": 1, "recal_threshold": 0.5, "recall_threshold": 0.3})
    expect_fixed("B14", resp.status_code == 200, f"answered {resp.status_code}: {resp.text[:200]}")
    expect_fixed("B14", resp.json().get("ignored_keys") == ["recal_threshold", "to_dict"],
                 f"ignored keys not reported: {resp.json()}")
    # The session still works: it can be saved, learned from and predicted on.
    assert s.observe(["k1"]).status_code == 200
    assert s.observe(["k2"]).status_code == 200
    assert s.learn().status_code == 200
    assert s.observe(["k1"]).status_code == 200
    assert s.predictions().status_code == 200
    config = requests.get(s.url("/config"), timeout=30).json()["config"]
    assert config["recall_threshold"] == 0.3


def test_create_reports_ignored_config_keys(live_stack):
    resp = live_stack.http.post(f"{live_stack.base_url}/sessions", json={
        "node_id": new_node("test_b14"), "config": {"recall_threshold": 0.4, "bogus_key": 1}}, timeout=30)
    assert resp.status_code == 200, resp.text
    expect_fixed("B14", resp.json().get("ignored_config_keys") == ["bogus_key"],
                 f"ignored config keys not reported on create: {resp.json()}")
