"""The stored token_set does not depend on the server process's hash seed.

patterns_data.token_set holds a pattern's distinct tokens. It was built as
list(set(tokens)), so its order followed the iteration order of a Python set of
strings, which the interpreter's hash seed (randomised per process unless
PYTHONHASHSEED is set) decides. The same pattern learned by two KATO processes
was therefore stored differently. Every query on the column is
order-insensitive, so no prediction changed, but KATO's stored data should be
as deterministic as its answers.

Two KATO variants with different hash seeds learn the same pattern on separate
nodes; their stored token_set must be identical and sorted.
"""

import json

import requests
from fixtures.livestack import expect_fixed, kato_variant, kb_id_for, new_node

PATTERN = [["delta", "alpha", "charlie"], ["bravo", "echo", "foxtrot", "golf", "hotel"]]


def _learn(base_url: str, node: str) -> str:
    sid = requests.post(f"{base_url}/sessions", json={"node_id": node}, timeout=30).json()["session_id"]
    for event in PATTERN:
        requests.post(f"{base_url}/sessions/{sid}/observe", json={"strings": event}, timeout=30).raise_for_status()
    resp = requests.post(f"{base_url}/sessions/{sid}/learn", timeout=30)
    resp.raise_for_status()
    requests.delete(f"{base_url}/sessions/{sid}", timeout=30)
    return resp.json()["pattern_name"].removeprefix("PTRN|")


def test_token_set_is_stored_the_same_whatever_the_hash_seed(live_stack):
    stored = {}
    for seed in ("1", "2"):
        node = new_node("test_tokset")
        with kato_variant(f"h1-hashseed{seed}", PYTHONHASHSEED=seed) as base_url:
            name = _learn(base_url, node)
        live_stack.flush_async_inserts()
        out = live_stack.ch(
            "SELECT token_set FROM kato.patterns_data WHERE kb_id = {kb:String} AND name = {n:String} "
            "FORMAT JSONEachRow", {"kb": kb_id_for(node), "n": name})
        rows = [json.loads(line) for line in out.splitlines() if line.strip()]
        assert len(rows) == 1, rows
        stored[seed] = rows[0]["token_set"]

    tokens = sorted({t for event in PATTERN for t in event})
    # Same tokens either way: this test measures order only.
    assert all(sorted(value) == tokens for value in stored.values()), stored
    expect_fixed("H1-TOKENSET", stored["1"] == stored["2"] == tokens,
                 f"token_set order depends on the process hash seed: {stored}")
