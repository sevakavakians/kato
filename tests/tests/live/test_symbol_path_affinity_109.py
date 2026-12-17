"""Backlog item 109 (DECISION-079): GET /symbols/{symbol}/affinity reads a
symbol that contains "/".

The route's {symbol} parameter matched a single path segment, and Starlette
decodes %2F into "/" before routing, so a symbol with a slash answered 404
however it was sent, including as the %2F the example Python client sends.
Such symbols are ordinary: URLs, file paths, fractions.

Each symbol is learned with an emotive, so it has an affinity, and the answer
for one symbol must equal that symbol's entry in GET /symbols/affinity, which
lists every symbol whatever it contains.
"""

from urllib.parse import quote

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("SYM-109")]

BUG = "SYM-109"

SLASH_SYMBOLS = [
    "a/b",
    "/lead",
    "trail/",
    "a//b",
    "x/affinity",
    "1/2",
    "http://example.com/p?q=1",
]
# Symbols that already worked; they must keep working.
OTHER_SYMBOLS = ["plain", "c d", "x?y", "e%f", "g#h", "VCTR|abc"]


@pytest.fixture
def taught(live_stack):
    """A node that learned every symbol above with {"joy": 0.5}, and its
    affinity list as GET /symbols/affinity reports it."""
    node = new_node("test_sym109")
    teacher = live_stack.session(node)
    resp = teacher.observe(SLASH_SYMBOLS + OTHER_SYMBOLS, emotives={"joy": 0.5})
    assert resp.status_code == 200, resp.text
    learn = teacher.learn()
    assert learn.status_code == 200, learn.text

    listed = live_stack.http.get(f"{live_stack.base_url}/symbols/affinity",
                                 params={"node_id": node}, timeout=30)
    assert listed.status_code == 200, listed.text
    affinities = listed.json()["affinities"]
    for symbol in SLASH_SYMBOLS + OTHER_SYMBOLS:
        assert affinities.get(symbol) == {"joy": 0.5}, (symbol, affinities)
    return node, affinities


def _one(live_stack, sent: str, node: str):
    return live_stack.http.get(f"{live_stack.base_url}/symbols/{sent}/affinity",
                               params={"node_id": node}, timeout=30)


def _expect_affinity(resp, symbol: str, sent: str, affinities: dict) -> None:
    expect_fixed(BUG, resp.status_code == 200,
                 f"{symbol!r}, sent as {sent!r}, answered {resp.status_code}: {resp.text[:200]}")
    body = resp.json()
    assert body["symbol"] == symbol, body
    assert body["affinity"] == affinities[symbol], body


@pytest.mark.parametrize("symbol", SLASH_SYMBOLS)
def test_a_symbol_with_a_slash_reads_its_affinity_encoded(live_stack, taught, symbol):
    """The slash sent as %2F, as quote(symbol, safe="") and the example client send it."""
    node, affinities = taught
    sent = quote(symbol, safe="")
    _expect_affinity(_one(live_stack, sent, node), symbol, sent, affinities)


@pytest.mark.parametrize("symbol", SLASH_SYMBOLS)
def test_a_symbol_with_a_slash_reads_its_affinity_unencoded(live_stack, taught, symbol):
    """The slash sent as it is; any other reserved character still encoded."""
    node, affinities = taught
    sent = quote(symbol, safe="/")
    _expect_affinity(_one(live_stack, sent, node), symbol, sent, affinities)


@pytest.mark.parametrize("symbol", OTHER_SYMBOLS)
def test_other_symbols_still_read_their_affinity(live_stack, taught, symbol):
    node, affinities = taught
    sent = quote(symbol, safe="")
    resp = _one(live_stack, sent, node)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"symbol": symbol, "affinity": affinities[symbol],
                           "node_id": resp.json()["node_id"]}


def test_the_empty_symbol_reads_its_affinity(live_stack):
    """Observe keeps "" as a symbol, so a node can learn it and list its
    affinity; the single-segment route could not match /symbols//affinity."""
    node = new_node("test_sym109_empty")
    teacher = live_stack.session(node)
    resp = teacher.observe(["", "z"], emotives={"joy": 0.5})
    assert resp.status_code == 200, resp.text
    assert teacher.learn().status_code == 200
    listed = live_stack.http.get(f"{live_stack.base_url}/symbols/affinity",
                                 params={"node_id": node}, timeout=30)
    assert listed.json()["affinities"].get("") == {"joy": 0.5}, listed.text

    _expect_affinity(_one(live_stack, "", node), "", "", listed.json()["affinities"])


def test_an_unknown_symbol_with_a_slash_has_no_affinity(live_stack, taught):
    node, _ = taught
    resp = _one(live_stack, quote("never/seen", safe=""), node)
    expect_fixed(BUG, resp.status_code == 200, f"answered {resp.status_code}: {resp.text[:200]}")
    assert resp.json()["affinity"] == {}, resp.text


def test_the_list_endpoints_keep_their_routes(live_stack, taught):
    """/symbols/affinity and /symbols/stats are not read as a symbol's affinity."""
    node, affinities = taught
    listed = live_stack.http.get(f"{live_stack.base_url}/symbols/affinity",
                                 params={"node_id": node}, timeout=30)
    assert listed.status_code == 200 and listed.json()["affinities"] == affinities, listed.text
    stats = live_stack.http.get(f"{live_stack.base_url}/symbols/stats",
                                params={"node_id": node}, timeout=30)
    assert stats.status_code == 200, stats.text
    assert set(stats.json()["symbols"]) == set(SLASH_SYMBOLS + OTHER_SYMBOLS), stats.text
