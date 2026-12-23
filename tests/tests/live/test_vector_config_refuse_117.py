"""Backlog item 117 (DECISION-099): a vector configuration KATO cannot use stops it.

KATO_VECTOR_CONFIG_FILE named a file that was missing, could not be parsed or
set an unknown key: KATO logged it, if at all, and ran on the environment's
settings instead of the file's. A configuration that failed validation was
replaced by the defaults (Qdrant on localhost:6333). Each now stops startup
with an error naming the file and the problem.
"""

import os
import tempfile

import pytest
import requests
from fixtures.livestack import expect_fixed, kato_variant, kb_id_for, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("VCFG-117")]

# The live-test KATO reaches Qdrant by its compose service name. Each file names
# it too; the environment's QDRANT_HOST, which wins over a file, gives the same.
QDRANT = '"qdrant": {"host": "qdrant", "port": 6333}'
IN_CONTAINER = "/config/vectordb.json"


@pytest.fixture
def config_file():
    """Write raw text to a file Docker can bind-mount; yields a writer."""
    paths = []

    def write(text: str) -> str:
        fd, path = tempfile.mkstemp(suffix=".json", prefix="kato-vcfg117-")
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.chmod(path, 0o644)
        paths.append(path)
        return f"{path}:{IN_CONTAINER}:ro"

    yield write
    for path in paths:
        os.unlink(path)


def _vec(seed: int) -> list[float]:
    return [((i * 31 + seed * 17) % 97) / 97.0 for i in range(4)]


def _learn_vector(base_url: str, seed: int) -> tuple[str, str]:
    """Learn a pattern holding a vector on a new node: (node, what KATO answered)."""
    node = new_node("test_vcfg117")
    sid = requests.post(f"{base_url}/sessions", json={"node_id": node}, timeout=30).json()["session_id"]
    url = f"{base_url}/sessions/{sid}"
    answers = [requests.post(f"{url}/observe", json=body, timeout=60).status_code
               for body in ({"strings": ["v"], "vectors": [_vec(seed)], "emotives": {}},
                            {"strings": ["w"], "vectors": [], "emotives": {}})]
    answers.append(requests.post(f"{url}/learn", timeout=60).status_code)
    return node, f"observe {answers[0]}, observe {answers[1]}, learn {answers[2]}"


def _distance(live_stack, node: str) -> str:
    info = live_stack.qdrant("GET", f"/collections/vectors_{kb_id_for(node)}")
    if info.status_code != 200:
        return f"no collection ({info.status_code})"
    return info.json()["result"]["config"]["params"]["vectors"]["distance"]


def _start(name: str, harm, **variant) -> tuple[bool, str, str]:
    """Start a variant; return (started, its logs if it never became healthy, harm seen)."""
    try:
        with kato_variant(name, startup_timeout=60, **variant) as base_url:
            return True, "", harm(base_url)
    except RuntimeError as never_healthy:
        return False, str(never_healthy), ""


def test_a_missing_file_stops_startup(live_stack):
    def harm(base_url):
        _, answered = _learn_vector(base_url, 1)
        return f" on the environment's settings instead ({answered})"

    started, logs, seen = _start("vcfg117-missing", harm, KATO_VECTOR_CONFIG_FILE=IN_CONTAINER)
    expect_fixed("VCFG-117", not started, f"KATO_VECTOR_CONFIG_FILE names no file, KATO started{seen}")
    assert IN_CONTAINER in logs and "not a file" in logs, \
        f"startup failed without naming the file:\n{logs[-1500:]}"


def test_a_file_that_is_not_json_stops_startup(live_stack, config_file):
    mount = config_file('{"backend": "qdrant", ' + QDRANT + ', "similarity_metric": "cosine"')

    def harm(base_url):
        node, answered = _learn_vector(base_url, 2)
        return (f"; the file asked for cosine, the node's collection uses {_distance(live_stack, node)} "
                f"({answered})")

    started, logs, seen = _start("vcfg117-json", harm, volumes=(mount,),
                                 KATO_VECTOR_CONFIG_FILE=IN_CONTAINER)
    expect_fixed("VCFG-117", not started, f"a vector config file that is not JSON started KATO{seen}")
    assert IN_CONTAINER in logs and "could not be loaded" in logs, \
        f"startup failed without naming the file:\n{logs[-1500:]}"


def test_an_unknown_key_stops_startup(live_stack, config_file):
    # similarity_metric misspelt: the file's other settings were dropped with it.
    mount = config_file('{"backend": "qdrant", ' + QDRANT + ', "similarity_metric": "cosine", '
                        '"quantisation": {"enabled": true}}')

    def harm(base_url):
        node, answered = _learn_vector(base_url, 3)
        return (f"; the file asked for cosine, the node's collection uses {_distance(live_stack, node)} "
                f"({answered})")

    started, logs, seen = _start("vcfg117-key", harm, volumes=(mount,),
                                 KATO_VECTOR_CONFIG_FILE=IN_CONTAINER)
    expect_fixed("VCFG-117", not started, f"a vector config file with an unknown key started KATO{seen}")
    assert "quantisation" in logs and "does not know" in logs, \
        f"startup failed without naming the key:\n{logs[-1500:]}"


def test_a_file_that_fails_validation_stops_startup(live_stack, config_file):
    mount = config_file('{"backend": "qdrant", "qdrant": {"host": "qdrant", "port": 0}}')

    def harm(base_url):
        node, answered = _learn_vector(base_url, 4)
        return (f" on the default settings (Qdrant at localhost:6333); after the learn the node's "
                f"collection: {_distance(live_stack, node)} ({answered})")

    # Without QDRANT_PORT, which would win over the file's port (item 125).
    started, logs, seen = _start("vcfg117-invalid", harm, volumes=(mount,), unset=("QDRANT_PORT",),
                                 KATO_VECTOR_CONFIG_FILE=IN_CONTAINER)
    expect_fixed("VCFG-117", not started, f"a vector config file with port 0 started KATO{seen}")
    assert "Invalid Qdrant port: 0" in logs, f"startup failed without the reason:\n{logs[-1500:]}"


def test_a_valid_file_still_starts_and_is_applied(live_stack, config_file):
    mount = config_file('{"backend": "qdrant", ' + QDRANT + ', "similarity_metric": "cosine"}')
    with kato_variant("vcfg117-valid", startup_timeout=90, volumes=(mount,),
                      KATO_VECTOR_CONFIG_FILE=IN_CONTAINER) as base_url:
        node, answered = _learn_vector(base_url, 5)
        assert answered == "observe 200, observe 200, learn 200", answered
        assert _distance(live_stack, node) == "Cosine"
