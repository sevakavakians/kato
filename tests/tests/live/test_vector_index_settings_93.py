"""Backlog item 93 (DECISION-089): vector settings KATO never read stop it at startup.

KATO_VECTOR_DIM, and a vector config file's `index` and `vector_dim`, were
accepted and never read: a node's first vector sets its dimension, and every
node's Qdrant collection is created with HNSW m=16, ef_construct=128,
full_scan_threshold=10000. A deployment that set them ran believing they were
in force. KATO now refuses to start while one is set, naming it.
"""

import json
import os
import tempfile

import pytest
import requests
from fixtures.livestack import expect_fixed, kato_variant, kb_id_for, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("VIDX-93")]

# The live-test KATO reaches Qdrant by its compose service name. Each file names
# it too; the environment's QDRANT_HOST, which wins over a file, gives the same.
QDRANT = {"host": "qdrant", "port": 6333}
FIXED_HNSW = {"m": 16, "ef_construct": 128, "full_scan_threshold": 10000}


def _vec(seed: int, dim: int = 4) -> list[float]:
    return [((i * 31 + seed * 17) % 97) / 97.0 for i in range(dim)]


@pytest.fixture
def config_file():
    """Write a vector config file Docker can bind-mount; yields a writer."""
    paths = []

    def write(content: dict) -> str:
        fd, path = tempfile.mkstemp(suffix=".json", prefix="kato-vidx93-")
        with os.fdopen(fd, "w") as f:
            json.dump(content, f)
        os.chmod(path, 0o644)
        paths.append(path)
        return f"{path}:/config/vectordb.json:ro"

    yield write
    for path in paths:
        os.unlink(path)


def _learn_vector(base_url: str, vector: list[float]) -> tuple[str, str]:
    """Learn a pattern holding `vector` on a new node: (node, what KATO answered)."""
    node = new_node("test_vidx93")
    sid = requests.post(f"{base_url}/sessions", json={"node_id": node}, timeout=30).json()["session_id"]
    url = f"{base_url}/sessions/{sid}"
    answers = [requests.post(f"{url}/observe", json=body, timeout=60).status_code
               for body in ({"strings": ["v"], "vectors": [vector], "emotives": {}},
                            {"strings": ["w"], "vectors": [], "emotives": {}})]
    answers.append(requests.post(f"{url}/learn", timeout=60).status_code)
    return node, f"observe {answers[0]}, observe {answers[1]}, learn {answers[2]}"


def _hnsw(live_stack, node: str) -> dict:
    info = live_stack.qdrant("GET", f"/collections/vectors_{kb_id_for(node)}")
    return info.json()["result"]["config"]["hnsw_config"] if info.status_code == 200 else {}


def _start(name: str, harm, **variant) -> tuple[bool, str, str]:
    """Start a variant; return (started, its logs if it never became healthy, harm seen)."""
    try:
        with kato_variant(name, startup_timeout=60, **variant) as base_url:
            return True, "", harm(base_url)
    except RuntimeError as never_healthy:
        return False, str(never_healthy), ""


def test_kato_vector_dim_stops_startup(live_stack):
    def harm(base_url):
        _, answered = _learn_vector(base_url, _vec(1, dim=4))
        return f"; with KATO_VECTOR_DIM=768, learning a 4-dimensional vector answered {answered}"

    started, logs, seen = _start("vidx93-env", harm, KATO_VECTOR_DIM="768")
    expect_fixed("VIDX-93", not started, f"KATO_VECTOR_DIM set, KATO started and answered /health{seen}")
    assert "KATO_VECTOR_DIM" in logs, f"startup failed without naming the setting:\n{logs[-1500:]}"


def test_a_config_file_setting_index_stops_startup(live_stack, config_file):
    mount = config_file({"backend": "qdrant", "qdrant": QDRANT,
                         "index": {"type": "hnsw", "parameters": {"m": 32, "ef_construct": 200}}})

    def harm(base_url):
        node, answered = _learn_vector(base_url, _vec(2))
        return (f"; the file set m=32 and ef_construct=200, the node's collection was created with "
                f"{_hnsw(live_stack, node)} ({answered})")

    started, logs, seen = _start("vidx93-index", harm, volumes=(mount,),
                                 KATO_VECTOR_CONFIG_FILE="/config/vectordb.json")
    expect_fixed("VIDX-93", not started, f"a vector config file setting index started KATO{seen}")
    assert "index" in logs and "KATO does not read" in logs, \
        f"startup failed without naming the key:\n{logs[-1500:]}"


def test_a_config_file_setting_vector_dim_stops_startup(live_stack, config_file):
    mount = config_file({"backend": "qdrant", "qdrant": QDRANT, "vector_dim": 768})

    def harm(base_url):
        _, answered = _learn_vector(base_url, _vec(3, dim=4))
        return f"; with vector_dim=768, learning a 4-dimensional vector answered {answered}"

    started, logs, seen = _start("vidx93-dim", harm, volumes=(mount,),
                                 KATO_VECTOR_CONFIG_FILE="/config/vectordb.json")
    expect_fixed("VIDX-93", not started, f"a vector config file setting vector_dim started KATO{seen}")
    assert "vector_dim" in logs and "KATO does not read" in logs, \
        f"startup failed without naming the key:\n{logs[-1500:]}"


def test_a_valid_config_file_starts_and_stores_vectors(live_stack, config_file):
    mount = config_file({"backend": "qdrant", "similarity_metric": "euclidean", "qdrant": QDRANT})
    with kato_variant("vidx93-valid", startup_timeout=90, volumes=(mount,),
                      KATO_VECTOR_CONFIG_FILE="/config/vectordb.json") as base_url:
        node = new_node("test_vidx93")
        sid = requests.post(f"{base_url}/sessions", json={"node_id": node}, timeout=30).json()["session_id"]
        url = f"{base_url}/sessions/{sid}"
        for body in ({"strings": ["v"], "vectors": [_vec(4)], "emotives": {}},
                     {"strings": ["w"], "vectors": [], "emotives": {}}):
            assert requests.post(f"{url}/observe", json=body, timeout=60).status_code == 200
        learned = requests.post(f"{url}/learn", timeout=60)
        assert learned.status_code == 200, learned.text
        points = live_stack.qdrant("GET", f"/collections/vectors_{kb_id_for(node)}").json()["result"]
        assert points["points_count"] == 1, f"the learned vector was stored as {points['points_count']} point(s)"

        requests.post(f"{url}/clear-stm", timeout=30)
        assert requests.post(f"{url}/observe", timeout=60,
                             json={"strings": ["v"], "vectors": [_vec(4)], "emotives": {}}).status_code == 200
        predictions = requests.get(f"{url}/predictions", timeout=60)
        assert predictions.status_code == 200, predictions.text
        futures = [p.get("future") for p in predictions.json()["predictions"]]
        assert [["w"]] in futures, f"the learned pattern was not predicted: {futures}"


def test_collections_use_the_fixed_hnsw_values(live_stack):
    """The values the refusal names are the ones every collection is created with."""
    node, answered = _learn_vector(live_stack.base_url, _vec(5))
    assert answered == "observe 200, observe 200, learn 200", answered
    hnsw = _hnsw(live_stack, node)
    assert {k: hnsw.get(k) for k in FIXED_HNSW} == FIXED_HNSW, hnsw
