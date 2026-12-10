"""B18: LOG_LEVEL is accepted in any case.

`import kato` ran getattr(logging, LOG_LEVEL), so LOG_LEVEL=info returned the
function logging.info and setLevel raised: KATO could not start.
"""

import pytest
import requests
from fixtures.livestack import expect_fixed, kato_variant, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B18")]


@pytest.mark.parametrize("level", ["info", "Warning"])
def test_kato_starts_with_a_lowercase_log_level(live_stack, level):
    try:
        with kato_variant(f"b18-{level.lower()}", startup_timeout=60, LOG_LEVEL=level) as base_url:
            resp = requests.post(f"{base_url}/sessions", json={"node_id": new_node("test_b18")}, timeout=30)
            started = resp.status_code == 200
    except RuntimeError as e:
        started, resp = False, e
    expect_fixed("B18", started, f"KATO with LOG_LEVEL={level} did not start: {str(resp)[-400:]}")
