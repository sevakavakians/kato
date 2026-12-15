"""Backlog item 83 (DECISION-069): indexer_type names only vector indexers KATO has.

KATO has one vector indexer, 'VI': a node's vectors live in its Qdrant
collection and are matched by nearest-neighbour search. Yet the session field
accepted LSH, ANNOY and FAISS (stored, echoed, and never read: the session went
on using VI), and INDEXER_TYPE accepted any name, which switched vector handling
off -- nothing indexed, and every observe with a vector failing. Both settings
stay, with VI the default, so other indexers can be added; until then any other
name is refused: a 400 naming the field, and a startup error naming the setting.
"""

import pytest
import requests
from fixtures.livestack import expect_fixed, kato_variant, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("IDX-83")]

NEVER_EXISTED = ["LSH", "ANNOY", "FAISS"]


def _vec(seed: int, dim: int = 768) -> list[float]:
    return [((i * 31 + seed * 17) % 97) / 97.0 for i in range(dim)]


def _errors(resp) -> dict:
    detail = resp.json().get("detail", {}) if resp.status_code == 400 else {}
    return detail.get("validation_errors", {}) if isinstance(detail, dict) else {}


@pytest.mark.parametrize("indexer", NEVER_EXISTED)
def test_config_update_refuses_an_indexer_kato_lacks(live_stack, indexer):
    session = live_stack.session(new_node("test_idx83"))
    resp = session.set_config({"indexer_type": indexer})
    expect_fixed("IDX-83", resp.status_code == 400 and "indexer_type" in _errors(resp),
                 f"indexer_type={indexer!r} answered {resp.status_code}: {resp.text[:200]}")


@pytest.mark.parametrize("indexer", NEVER_EXISTED)
def test_session_create_refuses_an_indexer_kato_lacks(live_stack, indexer):
    resp = requests.post(f"{live_stack.base_url}/sessions", timeout=30,
                         json={"node_id": new_node("test_idx83"), "config": {"indexer_type": indexer}})
    expect_fixed("IDX-83", resp.status_code == 400 and "indexer_type" in _errors(resp),
                 f"create with indexer_type={indexer!r} answered {resp.status_code}: {resp.text[:200]}")


@pytest.mark.parametrize("value", ["LSH", "vi"])
def test_an_unsupported_indexer_type_stops_startup(live_stack, value):
    harm = ""
    try:
        with kato_variant(f"idx83-{value.lower()}", startup_timeout=60, INDEXER_TYPE=value) as base_url:
            started = True
            # Record what such a server does with a vector.
            sid = requests.post(f"{base_url}/sessions", json={"node_id": new_node("test_idx83")},
                                timeout=30).json()["session_id"]
            resp = requests.post(f"{base_url}/sessions/{sid}/observe", timeout=60,
                                 json={"strings": ["v"], "vectors": [_vec(1)], "emotives": {}})
            harm = f"; an observe with a vector then answered {resp.status_code}: {resp.text[:200]}"
    except RuntimeError as never_healthy:
        started = False
        logs = str(never_healthy)
    expect_fixed("IDX-83", not started, f"INDEXER_TYPE={value!r} started and answered /health{harm}")
    assert "INDEXER_TYPE" in logs, f"startup failed without naming the setting:\n{logs[-1500:]}"


def test_vi_stores_and_matches_vectors(live_stack):
    node = new_node("test_idx83")
    learner = live_stack.session(node, config={"indexer_type": "VI"})
    assert learner.set_config({"indexer_type": "VI"}).status_code == 200
    assert learner.observe(["v"], vectors=[_vec(1)]).status_code == 200
    assert learner.observe(["w"]).status_code == 200
    learned = learner.learn()
    assert learned.status_code == 200, learned.text
    pattern = learned.json()["pattern_name"].removeprefix("PTRN|")
    points = live_stack.qdrant("GET", f"/collections/vectors_{learner.kb_id}").json()["result"]["points_count"]
    assert points == 1, f"the learned vector was stored as {points} point(s)"

    # A nearby vector in another session finds the stored one by nearest-neighbour search.
    reader = live_stack.session(node)
    near = _vec(1)
    near[0] += 0.001
    assert reader.observe(["v"], vectors=[near]).status_code == 200
    stm_symbols = [sym for event in live_stack.session_record(reader.session_id)["stm"] for sym in event]
    vctr = [sym for sym in stm_symbols if sym.startswith("VCTR|")]
    assert len(vctr) == 2, f"expected the near vector and its stored neighbour, got {stm_symbols}"
    predictions = reader.predictions()
    assert predictions.status_code == 200, predictions.text
    names = [p["name"].removeprefix("PTRN|") for p in predictions.json()["predictions"]]
    assert pattern in names, f"the learned pattern {pattern} was not predicted: {names}"
