"""Self-check for the equivalence harness (tests/livestack/equivalence.py).

The harness proves that a code change left KATO's answers and stored data
unchanged, so it must itself be trustworthy:

- Two runs of the scenario against the same build must compare as identical.
  A difference here is either a volatile field the normaliser must learn, or
  real nondeterminism in KATO (a bug).
- A difference planted in one run must be reported, at the right place, and an
  allow entry must cover exactly what it names. An allow entry that matches
  nothing must be reported as unused.

Both runs use the running image, so this test does not swap containers.
"""

import sys
import uuid
from copy import deepcopy
from pathlib import Path

import pytest

LIVESTACK = Path(__file__).resolve().parents[2] / "livestack"
sys.path.insert(0, str(LIVESTACK))

import equivalence as eq  # noqa: E402


@pytest.fixture(scope="module")
def two_runs(live_stack):
    token = uuid.uuid4().hex[:6]
    runs = []
    for run in ("a", "b"):
        ctx = eq.Context.new(run, token)
        api = eq.run_scenario(ctx, live_stack.base_url, live_stack.workers())
        stores = eq.snapshot_stores(ctx)
        norm = eq.normaliser(ctx, api)
        runs.append({"api": norm(api), "stores": norm(stores)})
    return runs


def test_the_same_build_compares_identical(two_runs):
    a, b = two_runs
    assert len(a["api"]) == len(b["api"]) > 300
    unexpected, allowed, unused = eq.compare_runs(a, b, [])
    assert not unexpected, "same build, different results:\n" + "\n".join(d.line() for d in unexpected[:40])
    # The scenario really did something: patterns, metadata, Redis keys and vectors exist.
    stores = a["stores"]
    assert stores["clickhouse"]["tok"]["patterns_data"], "no patterns learned on the token node"
    assert stores["clickhouse"]["tok"]["patterns_metadata"]
    assert any(":frequency:" in key for key in stores["redis"]["tok"])
    assert stores["qdrant"]["vec"] and not isinstance(stores["qdrant"]["vec"], dict), "no vectors stored"
    assert stores["clickhouse"]["clr"]["patterns_data"] == [], "clear-all left patterns behind"
    assert not any(r["status"] >= 500 for r in a["api"]), [r["step"] for r in a["api"] if r["status"] >= 500]


def test_a_planted_difference_is_reported_and_allowed_precisely(two_runs):
    a, b = deepcopy(two_runs[0]), deepcopy(two_runs[1])
    step = next(r for r in b["api"] if r["step"].endswith("-predictions-tok") and r["body"]["predictions"])
    step["body"]["predictions"][0]["similarity"] = 0.123456
    b["stores"]["redis"]["tok"]["planted:key"] = {"type": "string", "ttl": "persistent", "value": "x"}

    unexpected, _, _ = eq.compare_runs(a, b, [])
    lines = [d.line() for d in unexpected]
    assert len(unexpected) == 2, lines
    assert {(d.where, d.locator, d.pointer, d.kind) for d in unexpected} == {
        ("api", step["step"], "/predictions/0/similarity", "value"),
        ("redis", "tok/planted:key", "", "added"),
    }, lines

    allows = [eq.Allow("api", step["step"], "/predictions/0/similarity", "value", "planted"),
              eq.Allow("redis", "tok/planted:*", change="added", reason="planted"),
              eq.Allow("qdrant", "nothing/*", reason="matches nothing")]
    unexpected, allowed, unused = eq.compare_runs(a, b, allows)
    assert not unexpected and len(allowed) == 2
    assert [u.locator for u in unused] == ["nothing/*"]
