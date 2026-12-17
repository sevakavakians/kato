"""
Integration tests for GET /symbols/stats.

Pins what docs/reference/api/utility.md says the two counters mean:
`frequency` counts every learn of a symbol, repeats of a pattern included, and
`pattern_member_frequency` counts the distinct patterns that contain it. What
purge subtracts from them is covered by test_pattern_purge_redis.py.
"""


def _symbol_stats(kato_fixture):
    response = kato_fixture.requests_session.get(
        f"{kato_fixture.base_url}/symbols/stats",
        params={"node_id": kato_fixture.processor_id},
    )
    assert response.status_code == 200, response.text
    return response.json()["symbols"]


def _counts(symbols):
    """symbol -> (frequency, pattern_member_frequency)"""
    return {name: (s["frequency"], s["pattern_member_frequency"]) for name, s in symbols.items()}


def _learn(kato_fixture, events):
    for strings in events:
        kato_fixture.observe({'strings': strings, 'vectors': [], 'emotives': {}})
    assert kato_fixture.learn(), "learn did not produce a pattern"


def test_symbol_stats_empty_before_any_learn(kato_fixture):
    """A node with nothing learned lists no symbols."""
    kato_fixture.clear_all_memory()

    assert _symbol_stats(kato_fixture) == {}


def test_symbol_stats_count_learns_and_patterns(kato_fixture):
    """frequency grows with every learn; pattern_member_frequency with new patterns only."""
    kato_fixture.clear_all_memory()

    _learn(kato_fixture, [['hello', 'world'], ['world']])
    assert _counts(_symbol_stats(kato_fixture)) == {'hello': (1, 1), 'world': (2, 1)}

    # Learning the same pattern again adds to frequency only.
    _learn(kato_fixture, [['hello', 'world'], ['world']])
    assert _counts(_symbol_stats(kato_fixture)) == {'hello': (2, 1), 'world': (4, 1)}

    # A second pattern sharing `world` adds to both of its counters.
    _learn(kato_fixture, [['world'], ['again']])
    symbols = _symbol_stats(kato_fixture)
    assert _counts(symbols) == {'again': (1, 1), 'hello': (2, 1), 'world': (5, 2)}
    assert all(entry['name'] == name for name, entry in symbols.items())
