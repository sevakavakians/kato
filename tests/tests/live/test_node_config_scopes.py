"""Each value has one scope: the server, the node, or the session.

Owner decision (the scope review): a value that shapes what a node stores is
the node's, set once with POST /sessions/{id}/node-config and shared by every
session of the node: sort_symbols (event order is part of a pattern's name),
vector_event_mode and vector_search_limit (the vector symbols of an event, also
part of the name), and max_persistence. A value that only shapes how a session
reads or learns its own stream is the session's. Settings for running the
server stay on the server.

- A session sending a node value, indexer_type (not a setting) or
  enable_filter_metrics (a server setting) gets a 400 naming it.
- KATO refuses to start while a session or node value is set on the server
  (environment, .env or config file), naming each and where it is set now.
- node-config changes only the fields sent; null resets one field to its
  default; clear-all keeps the node's configuration.
"""

import json

import pytest
import requests
from fixtures.livestack import expect_fixed, kato_variant, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("CFG-SCOPE")]

DEFAULTS = {"max_persistence": 5, "sort_symbols": True,
            "vector_event_mode": "neighbors_plus_self", "vector_search_limit": 3}
REFUSED = [("sort_symbols", False), ("sort", False), ("vector_event_mode", "self_only"),
           ("vector_search_limit", 5), ("indexer_type", "VI"), ("enable_filter_metrics", False)]


def _errors(resp) -> dict:
    detail = resp.json().get("detail", {}) if resp.status_code == 400 else {}
    return detail.get("validation_errors", {}) if isinstance(detail, dict) else {}


def _node_config(session) -> dict:
    resp = session.node_config()
    expect_fixed("CFG-SCOPE", resp.status_code == 200,
                 f"GET node-config answered {resp.status_code}: {resp.text[:200]}")
    return resp.json()


def _set(session, config) -> dict:
    resp = session.set_node_config(config)
    expect_fixed("CFG-SCOPE", resp.status_code == 200,
                 f"POST node-config {config} answered {resp.status_code}: {resp.text[:200]}")
    return resp.json()


def _vec(seed: int, dim: int = 16) -> list[float]:
    return [((i * 31 + seed * 17) % 97) / 97.0 for i in range(dim)]


def _vctr(live_stack, session) -> list[str]:
    stm = live_stack.session_record(session.session_id)["stm"]
    return [sym for sym in stm[-1] if sym.startswith("VCTR|")]


def _stored_events(live_stack, kb_id, name):
    live_stack.flush_async_inserts()
    out = live_stack.ch(
        "SELECT pattern_data FROM kato.patterns_data WHERE kb_id = {kb:String} AND name = {name:String} "
        "LIMIT 1 FORMAT JSONEachRow", {"kb": kb_id, "name": name})
    return json.loads(out)["pattern_data"]


# -- node-config itself ---------------------------------------------------------

def test_a_new_node_uses_every_default(live_stack):
    config = _node_config(live_stack.session(new_node("test_cfgscope")))
    assert {k: config[k] for k in DEFAULTS} == DEFAULTS
    assert config["sources"] == dict.fromkeys(DEFAULTS, "default")


def test_a_post_changes_only_the_fields_sent(live_stack):
    session = live_stack.session(new_node("test_cfgscope"))
    _set(session, {"sort_symbols": False})
    config = _set(session, {"vector_search_limit": 7})
    assert (config["sort_symbols"], config["vector_search_limit"]) == (False, 7)
    assert config["sources"] == {"max_persistence": "default", "sort_symbols": "node",
                                 "vector_event_mode": "default", "vector_search_limit": "node"}
    assert _set(session, {})["sources"]["sort_symbols"] == "node"


def test_null_resets_one_field(live_stack):
    session = live_stack.session(new_node("test_cfgscope"))
    _set(session, {"sort_symbols": False, "vector_event_mode": "self_only"})
    config = _set(session, {"sort_symbols": None})
    assert (config["sort_symbols"], config["sources"]["sort_symbols"]) == (True, "default")
    assert (config["vector_event_mode"], config["sources"]["vector_event_mode"]) == ("self_only", "node")


@pytest.mark.parametrize("body", [{"vector_event_mode": "both"}, {"vector_search_limit": 0},
                                  {"vector_search_limit": 101}, {"sort_symbols": "no"},
                                  {"indexer_type": "VI"}])
def test_an_invalid_node_value_is_refused(live_stack, body):
    resp = live_stack.session(new_node("test_cfgscope")).set_node_config(body)
    assert resp.status_code == 422, resp.text


def test_clear_all_keeps_the_node_configuration(live_stack):
    session = live_stack.session(new_node("test_cfgscope"))
    _set(session, {"sort_symbols": False, "vector_search_limit": 9})
    assert session.stack.http.post(session.url("/clear-all"), timeout=60).status_code == 200
    config = _node_config(session)
    expect_fixed("CFG-SCOPE", (config["sort_symbols"], config["vector_search_limit"]) == (False, 9),
                 f"clear-all changed the node's configuration: {config}")


# -- the node's values apply to every session of the node ------------------------

def test_sort_symbols_false_keeps_the_observed_order_for_every_session(live_stack):
    node = new_node("test_cfgscope")
    first, second = live_stack.session(node), live_stack.session(node)
    _set(first, {"sort_symbols": False})
    events = [["b", "a"], ["z", "y"]]
    for event in events:
        assert second.observe(event).status_code == 200
    stm = live_stack.session_record(second.session_id)["stm"]
    expect_fixed("CFG-SCOPE", stm == events, f"a session of an unsorted node stored {stm}")
    name = second.learn().json()["pattern_name"].removeprefix("PTRN|")
    assert _stored_events(live_stack, second.kb_id, name) == events


def test_the_same_events_learn_under_another_name_when_sort_symbols_changes(live_stack):
    session = live_stack.session(new_node("test_cfgscope"))
    events = [["b", "a"], ["d", "c"]]

    def learn():
        for event in events:
            assert session.observe(event).status_code == 200
        return session.learn().json()["pattern_name"]

    sorted_name = learn()
    _set(session, {"sort_symbols": False})
    unsorted_name = learn()
    expect_fixed("CFG-SCOPE", sorted_name != unsorted_name,
                 "sorted and unsorted events learned under one name")


def test_self_only_applies_to_every_session_of_the_node(live_stack):
    node = new_node("test_cfgscope")
    learner = live_stack.session(node)
    for seed in range(3):
        assert learner.observe(["v"], vectors=[_vec(seed)]).status_code == 200
    assert learner.learn().status_code == 200

    other = live_stack.session(node)
    assert other.observe(["q"], vectors=[_vec(10)]).status_code == 200
    assert len(_vctr(live_stack, other)) > 1, "the default mode adds the nearest stored vectors"

    _set(learner, {"vector_event_mode": "self_only"})
    reader = live_stack.session(node)
    assert reader.observe(["q"], vectors=[_vec(11)]).status_code == 200
    vctr = _vctr(live_stack, reader)
    expect_fixed("CFG-SCOPE", len(vctr) == 1, f"a session of a self_only node made the event {vctr}")


def test_vector_search_limit_applies_to_every_session_of_the_node(live_stack):
    node = new_node("test_cfgscope")
    learner = live_stack.session(node)
    for seed in range(5):
        assert learner.observe(["v"], vectors=[_vec(seed)]).status_code == 200
    assert learner.learn().status_code == 200

    _set(learner, {"vector_search_limit": 1})
    reader = live_stack.session(node)
    assert reader.observe(["q"], vectors=[_vec(20)]).status_code == 200
    vctr = _vctr(live_stack, reader)
    # The observed vector itself plus its one nearest stored vector.
    expect_fixed("CFG-SCOPE", len(vctr) == 2, f"vector_search_limit 1 made the event {vctr}")


# -- what a session refuses -----------------------------------------------------

@pytest.mark.parametrize("key, value", REFUSED)
def test_a_session_config_update_refuses_node_and_server_values(live_stack, key, value):
    resp = live_stack.session(new_node("test_cfgscope")).set_config({key: value})
    expect_fixed("CFG-SCOPE", resp.status_code == 400 and key in _errors(resp),
                 f"config {{{key!r}: {value!r}}} answered {resp.status_code}: {resp.text[:200]}")


@pytest.mark.parametrize("key, value", REFUSED)
def test_session_create_refuses_node_and_server_values(live_stack, key, value):
    resp = requests.post(f"{live_stack.base_url}/sessions", timeout=30,
                         json={"node_id": new_node("test_cfgscope"), "config": {key: value}})
    expect_fixed("CFG-SCOPE", resp.status_code == 400 and key in _errors(resp),
                 f"create with {{{key!r}: {value!r}}} answered {resp.status_code}: {resp.text[:200]}")


def test_a_refused_node_value_points_to_node_config(live_stack):
    resp = live_stack.session(new_node("test_cfgscope")).set_config({"sort_symbols": False})
    assert "node-config" in _errors(resp).get("sort_symbols", ""), resp.text


# -- what the server refuses ----------------------------------------------------

@pytest.mark.parametrize("name, value", [("SORT_SYMBOLS", "false"), ("RECALL_THRESHOLD", "0.5")])
def test_a_session_or_node_value_set_on_the_server_stops_startup(live_stack, name, value):
    try:
        with kato_variant(f"cfgscope-{name.lower().replace('_', '-')}", startup_timeout=60, **{name: value}):
            started = True
            logs = ""
    except RuntimeError as never_healthy:
        started = False
        logs = str(never_healthy)
    expect_fixed("CFG-SCOPE", not started, f"KATO started and answered /health with {name}={value}")
    assert name in logs and "not server settings" in logs, \
        f"startup failed without naming {name}:\n{logs[-1500:]}"
