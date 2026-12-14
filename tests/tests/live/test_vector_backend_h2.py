"""Wave H2 (DECISION-068): an unsupported vector backend stops KATO at startup.

KATO_VECTOR_DB_BACKEND accepted 'faiss', 'milvus' and 'weaviate', whose store
modules do not exist: KATO started, then failed at the first vector. Any other
name failed validation and KATO silently fell back to Qdrant. Only 'qdrant' is
supported; anything else must stop startup with an error that names the setting.
"""

import pytest
from fixtures.livestack import expect_fixed, kato_variant

pytestmark = [pytest.mark.live, pytest.mark.bug("H2-VECTORDB")]


@pytest.mark.parametrize("backend", ["faiss", "not-a-backend"])
def test_an_unsupported_backend_stops_startup(live_stack, backend):
    try:
        with kato_variant(f"h2-vectordb-{backend}", startup_timeout=45, KATO_VECTOR_DB_BACKEND=backend):
            started = True
    except RuntimeError as never_healthy:
        started = False
        logs = str(never_healthy)
    expect_fixed("H2-VECTORDB", not started,
                 f"KATO_VECTOR_DB_BACKEND={backend!r} started and answered /health")
    assert "KATO_VECTOR_DB_BACKEND" in logs, f"startup failed without naming the setting:\n{logs[-1500:]}"


def test_qdrant_still_starts(live_stack):
    with kato_variant("h2-vectordb-qdrant", startup_timeout=90, KATO_VECTOR_DB_BACKEND="qdrant") as base_url:
        assert base_url
