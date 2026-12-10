"""B9: the MinHash filter works with every documented layout.

Patterns store a 100-hash signature and 20x5 band hashes. A session with any
other rows/bands compared band hashes built for a different layout, so nothing
matched (zero predictions); with num_hashes other than 100 the Jaccard check
raised on the signature length, the executor swallowed it, and it was skipped.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B9")]

P_TOKENS = [f"p{i:02d}" for i in range(10)]
R_TOKENS = P_TOKENS[:3] + [f"r{i:02d}" for i in range(7)]  # Jaccard with P: 3/17


def _learn(live_stack, node, tokens):
    s = live_stack.session(node)
    assert s.observe(tokens).status_code == 200
    assert s.observe(["tail"]).status_code == 200
    return s.learn().json()["pattern_name"].removeprefix("PTRN|")


def _predicted(live_stack, node, config):
    s = live_stack.session(node)
    assert s.set_config(config).status_code == 200
    assert s.observe(P_TOKENS).status_code == 200
    return {p["name"] for p in s.predictions().json()["predictions"]}


def test_other_band_layouts_find_near_duplicates(live_stack):
    node = new_node("test_b09")
    p = _learn(live_stack, node, P_TOKENS)
    assert p in _predicted(live_stack, node, {"filter_pipeline": []})
    found = _predicted(live_stack, node, {"filter_pipeline": ["minhash"], "minhash_rows": 4,
                                          "minhash_bands": 25, "minhash_threshold": 0.5})
    expect_fixed("B9", p in found, "with 25 bands x 4 rows the MinHash stage matched nothing")


def test_the_jaccard_check_runs_with_another_signature_length(live_stack):
    node = new_node("test_b09")
    p = _learn(live_stack, node, P_TOKENS)
    r = _learn(live_stack, node, R_TOKENS)
    assert {p, r} <= _predicted(live_stack, node, {"filter_pipeline": []})
    # rows=1 passes almost anything at the band stage; the Jaccard check
    # (threshold 0.7) must then drop R (Jaccard 0.18) and keep P (1.0).
    found = _predicted(live_stack, node, {"filter_pipeline": ["minhash"], "minhash_num_hashes": 128,
                                          "minhash_rows": 1, "minhash_bands": 100,
                                          "minhash_threshold": 0.7})
    expect_fixed("B9", p in found, "the identical pattern was not found")
    expect_fixed("B9", r not in found, "the Jaccard check did not run: a pattern with Jaccard 0.18 passed")
