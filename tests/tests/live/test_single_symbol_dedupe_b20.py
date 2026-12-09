"""B20: a pattern with two patterns_data rows is predicted once, not twice.

patterns_data is a plain MergeTree, so a pattern can have a second row (a
re-learn after Redis lost its frequency key wrote one). The single-symbol path
built one prediction per row.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("B20")]


def test_duplicated_row_yields_one_prediction(live_stack):
    node = new_node("test_b20")
    s = live_stack.session(node)
    assert s.observe(["d1", "d2"]).status_code == 200
    assert s.observe(["d3"]).status_code == 200
    name = s.learn().json()["pattern_name"].removeprefix("PTRN|")
    live_stack.flush_async_inserts()
    live_stack.ch(
        "INSERT INTO kato.patterns_data SELECT * FROM kato.patterns_data "
        "WHERE kb_id = {kb:String} AND name = {name:String} LIMIT 1",
        {"kb": s.kb_id, "name": name})
    live_stack.flush_async_inserts()
    assert live_stack.count("patterns_data", s.kb_id, name) == 2

    t = live_stack.session(node)
    assert t.observe(["d1"]).status_code == 200
    names = [p["name"] for p in t.predictions().json()["predictions"]]
    expect_fixed("B20", names.count(name) == 1,
                 f"the pattern was predicted {names.count(name)} times for a one-symbol STM")
