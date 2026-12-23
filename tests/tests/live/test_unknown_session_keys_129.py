"""Backlog item 129 (DECISION-108): a key that is not a session setting is a 400.

A session config key KATO did not know was dropped with 200, on session
create and on config update, so a typo such as recal_threshold left the
session on the default with nothing to say so. Each such key is now a 400
naming it, with the setting it most resembles.
"""

import pytest
import requests
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("UNK-129")]


def _refused(resp) -> dict:
    if resp.status_code != 400:
        return {}
    return resp.json().get("error", {}).get("context", {}).get("validation_errors", {})


def test_a_typo_on_create_is_a_400_naming_it(live_stack):
    resp = live_stack.http.post(f"{live_stack.base_url}/sessions", timeout=30, json={
        "node_id": new_node("test_unk129"), "config": {"recal_threshold": 0.5}})
    refused = _refused(resp)
    expect_fixed("UNK-129", refused.get("recal_threshold", "").endswith("did you mean recall_threshold?"),
                 f"session create with recal_threshold answered {resp.status_code}: {resp.text[:300]}")


def test_a_typo_on_update_is_a_400_and_applies_nothing(live_stack):
    s = live_stack.session(new_node("test_unk129"))
    try:
        resp = s.set_config({"max_predictions": 7, "max_prediction": 3})
        refused = _refused(resp)
        config = requests.get(s.url("/config"), timeout=30).json()["config"]
        expect_fixed("UNK-129", set(refused) == {"max_prediction"} and config["max_predictions"] != 7,
                     f"config update with max_prediction answered {resp.status_code} {resp.text[:200]}; "
                     f"max_predictions is now {config['max_predictions']}")
    finally:
        s.delete()


def test_settings_alone_are_still_accepted(live_stack):
    s = live_stack.session(new_node("test_unk129"), config={"recall_threshold": 0.4})
    try:
        assert s.set_config({"max_predictions": 7}).status_code == 200
        config = requests.get(s.url("/config"), timeout=30).json()["config"]
        assert (config["recall_threshold"], config["max_predictions"]) == (0.4, 7)
    finally:
        s.delete()
