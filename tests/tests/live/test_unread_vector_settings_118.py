"""Backlog item 118 (DECISION-100): vector settings nothing read stop KATO at startup.

KATO_GPU_ENABLED and KATO_GPU_DEVICES, and a vector config file's gpu,
connection_pool_size, enable_* flags, auto_create_collection and the Qdrant
section's grpc_port, collection_name and vector_size were parsed and never
read. KATO now refuses to start while one is set, naming it and why.
"""

import json
import os
import tempfile

import pytest
import requests
from fixtures.livestack import expect_fixed, kato_variant, kb_id_for, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("VSET-118")]

# The live-test KATO reaches Qdrant by its compose service name. Each file names
# it too; the environment's QDRANT_HOST, which wins over a file, gives the same.
QDRANT = {"host": "qdrant", "port": 6333}
IN_CONTAINER = "/config/vectordb.json"


@pytest.fixture
def config_file():
    """Write a vector config file Docker can bind-mount; yields a writer."""
    paths = []

    def write(content: dict) -> str:
        fd, path = tempfile.mkstemp(suffix=".json", prefix="kato-vset118-")
        with os.fdopen(fd, "w") as f:
            json.dump(content, f)
        os.chmod(path, 0o644)
        paths.append(path)
        return f"{path}:{IN_CONTAINER}:ro"

    yield write
    for path in paths:
        os.unlink(path)


def _learn_vector(base_url: str, seed: int) -> tuple[str, str]:
    """Learn a pattern holding a 4-dimensional vector on a new node."""
    node = new_node("test_vset118")
    sid = requests.post(f"{base_url}/sessions", json={"node_id": node}, timeout=30).json()["session_id"]
    url = f"{base_url}/sessions/{sid}"
    vector = [((i * 31 + seed * 17) % 97) / 97.0 for i in range(4)]
    answers = [requests.post(f"{url}/observe", json=body, timeout=60).status_code
               for body in ({"strings": ["v"], "vectors": [vector], "emotives": {}},
                            {"strings": ["w"], "vectors": [], "emotives": {}})]
    answers.append(requests.post(f"{url}/learn", timeout=60).status_code)
    return node, f"observe {answers[0]}, observe {answers[1]}, learn {answers[2]}"


def _collection(live_stack, name: str) -> str:
    info = live_stack.qdrant("GET", f"/collections/{name}")
    if info.status_code != 200:
        return "absent"
    result = info.json()["result"]
    return f"present, {result['points_count']} point(s), size {result['config']['params']['vectors']['size']}"


def _start(name: str, harm, **variant) -> tuple[bool, str, str]:
    """Start a variant; return (started, its logs if it never became healthy, harm seen)."""
    try:
        with kato_variant(name, startup_timeout=60, **variant) as base_url:
            return True, "", harm(base_url)
    except RuntimeError as never_healthy:
        return False, str(never_healthy), ""


def test_kato_gpu_enabled_stops_startup(live_stack):
    def harm(base_url):
        _, answered = _learn_vector(base_url, 1)
        return f" and ran as before; nothing read it ({answered})"

    started, logs, seen = _start("vset118-gpu", harm, KATO_GPU_ENABLED="true", KATO_GPU_DEVICES="0")
    expect_fixed("VSET-118", not started, f"KATO_GPU_ENABLED=true started KATO{seen}")
    assert "KATO_GPU_ENABLED" in logs and "KATO_GPU_DEVICES" in logs, \
        f"startup failed without naming the variables:\n{logs[-1500:]}"


def test_a_file_naming_a_collection_stops_startup(live_stack, config_file):
    mount = config_file({"backend": "qdrant", "qdrant": {**QDRANT, "collection_name": "vset118_vectors"}})

    def harm(base_url):
        node, answered = _learn_vector(base_url, 2)
        return (f"; the file named the collection vset118_vectors: "
                f"{_collection(live_stack, 'vset118_vectors')}; the vector went to "
                f"vectors_{kb_id_for(node)}: {_collection(live_stack, f'vectors_{kb_id_for(node)}')} "
                f"({answered})")

    started, logs, seen = _start("vset118-name", harm, volumes=(mount,),
                                 KATO_VECTOR_CONFIG_FILE=IN_CONTAINER)
    expect_fixed("VSET-118", not started, f"a vector config file naming a collection started KATO{seen}")
    assert "qdrant.collection_name" in logs and "KATO does not read" in logs, \
        f"startup failed without naming the key:\n{logs[-1500:]}"


def test_a_file_turning_off_collection_creation_stops_startup(live_stack, config_file):
    mount = config_file({"backend": "qdrant", "qdrant": QDRANT, "auto_create_collection": False})

    def harm(base_url):
        node, answered = _learn_vector(base_url, 3)
        return (f"; with auto_create_collection false the node's collection is "
                f"{_collection(live_stack, f'vectors_{kb_id_for(node)}')} ({answered})")

    started, logs, seen = _start("vset118-create", harm, volumes=(mount,),
                                 KATO_VECTOR_CONFIG_FILE=IN_CONTAINER)
    expect_fixed("VSET-118", not started,
                 f"a vector config file setting auto_create_collection started KATO{seen}")
    assert "auto_create_collection" in logs and "KATO does not read" in logs, \
        f"startup failed without naming the key:\n{logs[-1500:]}"


def test_a_file_setting_a_vector_size_stops_startup(live_stack, config_file):
    mount = config_file({"backend": "qdrant", "qdrant": {**QDRANT, "vector_size": 768}})

    def harm(base_url):
        node, answered = _learn_vector(base_url, 4)
        return (f"; with vector_size 768 the node's collection is "
                f"{_collection(live_stack, f'vectors_{kb_id_for(node)}')} ({answered})")

    started, logs, seen = _start("vset118-size", harm, volumes=(mount,),
                                 KATO_VECTOR_CONFIG_FILE=IN_CONTAINER)
    expect_fixed("VSET-118", not started, f"a vector config file setting vector_size started KATO{seen}")
    assert "qdrant.vector_size" in logs and "KATO does not read" in logs, \
        f"startup failed without naming the key:\n{logs[-1500:]}"


def test_a_file_with_only_read_settings_still_starts(live_stack, config_file):
    mount = config_file({"backend": "qdrant", "similarity_metric": "euclidean", "search_timeout": 10.0,
                         "qdrant": QDRANT})
    with kato_variant("vset118-valid", startup_timeout=90, volumes=(mount,),
                      KATO_VECTOR_CONFIG_FILE=IN_CONTAINER) as base_url:
        node, answered = _learn_vector(base_url, 5)
        assert answered == "observe 200, observe 200, learn 200", answered
        assert _collection(live_stack, f"vectors_{kb_id_for(node)}").startswith("present, 1 point(s)")
