"""Wave H2 (DECISION-068): one rule set validates session configuration.

Two validators checked config values: ConfigurationService.validate_configuration_update
(before applying, with field-named messages) and SessionConfiguration.validate()
(after applying, returning a bare False). They disagreed: a rule present in only
the second (e.g. fuzzy_token_threshold's range) produced a 400 that named no
field, and a boolean field was checked by neither, so "yes" was stored. Both
now use session_config.config_value_errors.
"""

import pytest
import requests
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("H2-CONFIG")]


def _errors(resp):
    detail = resp.json().get("detail", {}) if resp.status_code == 400 else {}
    return detail.get("validation_errors", {}) if isinstance(detail, dict) else {}


def test_every_refusal_names_its_field(live_stack):
    session = live_stack.session(new_node("test_h2_cfg"))
    for config, field in (({"fuzzy_token_threshold": 5}, "fuzzy_token_threshold"),
                          ({"process_predictions": "yes"}, "process_predictions"),
                          ({"minhash_rows": 50}, "minhash_rows")):
        resp = session.set_config(config)
        expect_fixed("H2-CONFIG", resp.status_code == 400 and field in _errors(resp),
                     f"config {config} answered {resp.status_code}: {resp.text[:200]}")


def test_create_refuses_what_update_refuses(live_stack):
    resp = requests.post(f"{live_stack.base_url}/sessions", timeout=30,
                         json={"node_id": new_node("test_h2_cfg"), "config": {"process_predictions": "yes"}})
    expect_fixed("H2-CONFIG", resp.status_code == 400 and "process_predictions" in _errors(resp),
                 f"create with process_predictions='yes' answered {resp.status_code}: {resp.text[:200]}")


def test_values_valid_before_stay_valid(live_stack):
    session = live_stack.session(new_node("test_h2_cfg"))
    config = {"recall_threshold": 1.0, "persistence": 1, "max_pattern_length": 0, "max_predictions": 10000,
              "fuzzy_token_threshold": 0.0, "process_predictions": False, "use_token_matching": True,
              "filter_pipeline": ["minhash", "jaccard"], "minhash_rows": 20, "minhash_bands": 1,
              "jaccard_threshold": 0.5, "jaccard_min_overlap": 1, "max_candidates_per_stage": 100,
              "rank_sort_algo": "similarity", "return_vector_search_results": True}
    resp = session.set_config(config)
    assert resp.status_code == 200, resp.text
    stored = requests.get(session.url("/config"), timeout=30).json()
    stored = stored.get("config", stored)
    for key, value in config.items():
        assert stored.get(key) == value, (key, stored.get(key), value)
    # An unknown stm_mode is normalised to CLEAR, as before.
    assert session.set_config({"stm_mode": "BOGUS"}).status_code == 200
