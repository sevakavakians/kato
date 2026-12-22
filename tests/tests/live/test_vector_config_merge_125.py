"""Backlog item 125 (DECISION-105): a vector config file and the environment merge.

A KATO_VECTOR_CONFIG_FILE replaced the environment's vector settings: a file
that only tuned the distance metric connected to Qdrant on localhost:6333,
whatever QDRANT_HOST said, and the learned vector never reached Qdrant. The
configuration is now the defaults, then the file, then every vector variable
that is set: the environment wins, as for KATO_CONFIG_FILE.
"""

import json
import os
import tempfile

import pytest
import requests
from fixtures.livestack import expect_fixed, kato_variant, kb_id_for, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("VMRG-125")]

IN_CONTAINER = "/config/vectordb.json"


@pytest.fixture
def config_file():
    paths = []

    def write(content: dict) -> str:
        fd, path = tempfile.mkstemp(suffix=".json", prefix="kato-vmrg125-")
        with os.fdopen(fd, "w") as f:
            json.dump(content, f)
        os.chmod(path, 0o644)
        paths.append(path)
        return f"{path}:{IN_CONTAINER}:ro"

    yield write
    for path in paths:
        os.unlink(path)


def _learn_vector(base_url: str, seed: int) -> tuple[str, str]:
    node = new_node("test_vmrg125")
    sid = requests.post(f"{base_url}/sessions", json={"node_id": node}, timeout=30).json()["session_id"]
    url = f"{base_url}/sessions/{sid}"
    vector = [((i * 31 + seed * 17) % 97) / 97.0 for i in range(4)]
    answers = [requests.post(f"{url}/observe", json=body, timeout=60).status_code
               for body in ({"strings": ["v"], "vectors": [vector], "emotives": {}},
                            {"strings": ["w"], "vectors": [], "emotives": {}})]
    answers.append(requests.post(f"{url}/learn", timeout=60).status_code)
    return node, f"observe {answers[0]}, observe {answers[1]}, learn {answers[2]}"


def _collection(live_stack, node: str) -> str:
    info = live_stack.qdrant("GET", f"/collections/vectors_{kb_id_for(node)}")
    if info.status_code != 200:
        return f"absent ({info.status_code})"
    result = info.json()["result"]
    return f"{result['config']['params']['vectors']['distance']}, {result['points_count']} point(s)"


def test_a_tuning_file_uses_the_environments_qdrant(live_stack, config_file):
    """The file sets only the metric; QDRANT_HOST (qdrant) must still be used."""
    mount = config_file({"backend": "qdrant", "similarity_metric": "cosine"})
    with kato_variant("vmrg125-tune", startup_timeout=90, volumes=(mount,),
                      KATO_VECTOR_CONFIG_FILE=IN_CONTAINER) as base_url:
        node, answered = _learn_vector(base_url, 1)
        collection = _collection(live_stack, node)
    expect_fixed("VMRG-125", collection == "Cosine, 1 point(s)",
                 f"a file setting only similarity_metric, with QDRANT_HOST=qdrant: the node's collection "
                 f"is {collection} ({answered}); the file replaced the environment, so Qdrant was "
                 f"looked for on localhost")


def test_the_environment_wins_over_the_file(live_stack, config_file):
    mount = config_file({"backend": "qdrant", "qdrant": {"host": "vmrg125-nowhere", "port": 6333}})
    with kato_variant("vmrg125-env", startup_timeout=90, volumes=(mount,),
                      KATO_VECTOR_CONFIG_FILE=IN_CONTAINER) as base_url:
        node, answered = _learn_vector(base_url, 2)
        collection = _collection(live_stack, node)
    expect_fixed("VMRG-125", collection.endswith("1 point(s)"),
                 f"the file names host vmrg125-nowhere and QDRANT_HOST=qdrant: the node's collection is "
                 f"{collection} ({answered}); the file's host was used")
