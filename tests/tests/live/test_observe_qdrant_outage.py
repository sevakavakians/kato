"""An observe whose vector Qdrant cannot be asked about is a 503, and changes nothing.

With Qdrant down, an observe with a vector answered 200 and put the vector's own
name alone in the event, without the neighbours it names when Qdrant is up. The
learn that followed, once Qdrant was back, stored that event: the same input gave
another pattern because of an outage, with nothing in any response to say so.
The dimension check failed open the same way, so a refused dimension could be
accepted, and recorded as the node's.
"""

import pytest
from fixtures.livestack import expect_fixed, kb_id_for, new_node, pin_all_workers

pytestmark = [pytest.mark.live, pytest.mark.bug("OBSQ")]

STORED = [[1.0, 0.0], [0.0, 1.0], [1.0, 1.0]]
ASKED = [0.9, 0.8]


def _taught(live_stack, **session):
    """A session on a new node that has learned three vectors; its STM is empty."""
    s = live_stack.session(new_node("test_obsq"), **session)
    for i, vector in enumerate(STORED):
        assert s.observe([], vectors=[vector]).status_code == 200
        assert s.observe([f"label{i}"]).status_code == 200
        assert s.learn().status_code == 200
    return s


def _answer(resp) -> str:
    if resp.status_code != 503:
        return f"{resp.status_code} {resp.text[:200]}"
    error = resp.json().get("error", {})
    return f"503 {error.get('code')} {error.get('context', {}).get('storage_type')}"


def _staged(live_stack, s) -> list[str]:
    return sorted(live_stack.redis().scan_iter(f"{s.kb_id}:vector_staging:*"))


REFUSED = "503 STORAGE_ERROR qdrant"


def test_the_same_input_gives_the_same_pattern_whether_or_not_qdrant_was_down(live_stack, faults):
    undisturbed, s = _taught(live_stack), _taught(live_stack)
    assert undisturbed.observe([], vectors=[ASKED]).status_code == 200
    event = undisturbed.stm().json()["stm"]
    assert len(event[0]) == 4, f"three neighbours and the vector itself: {event}"

    with faults.stopped("qdrant"):
        refused = s.observe(["x"], vectors=[ASKED])
        stm, staged = s.stm().json()["stm"], _staged(live_stack, s)
    expect_fixed("OBSQ", _answer(refused) == REFUSED,
                 f"with Qdrant down the observe answered {_answer(refused)} and the STM held {stm}")
    assert stm == [] and staged == [], "a refused observe changes nothing"

    assert s.observe([], vectors=[ASKED]).status_code == 200, "the same request, sent again"
    assert s.stm().json()["stm"] == event
    for each in (undisturbed, s):
        assert each.observe(["end"]).status_code == 200
    assert s.learn().json()["pattern_name"] == undisturbed.learn().json()["pattern_name"]


def test_a_stalled_qdrant_is_a_503_too(live_stack, faults):
    s = _taught(live_stack)
    with faults.paused("qdrant"):
        refused = s.observe([], vectors=[ASKED])
    expect_fixed("OBSQ", _answer(refused) == REFUSED, f"with Qdrant stalled the observe answered {_answer(refused)}")
    assert s.stm().json()["stm"] == []


def test_an_outage_never_lets_an_observe_set_the_nodes_dimension(live_stack, faults):
    """The node's dimension is its collection's. A worker that has not read it yet
    asks Qdrant; unanswered, it took the observed dimension as the node's first."""
    s = _taught(live_stack)
    key = f"{s.kb_id}:vector_dimension"
    live_stack.redis().delete(key)              # a node with a collection and no record, as older nodes are
    workers = pin_all_workers(live_stack.base_url, live_stack.workers())
    try:
        with faults.stopped("qdrant"):
            got = [w.request("POST", f"/sessions/{s.session_id}/observe",
                             json={"strings": [], "vectors": [[1.0, 2.0, 3.0]], "emotives": {}})
                   for w in workers.values()]
            recorded = live_stack.redis().get(key)
    finally:
        for w in workers.values():
            w.close()
    # 400 from a worker that knows the dimension, 503 from one that cannot ask
    statuses = sorted({r.status_code for r in got})
    expect_fixed("OBSQ", recorded is None and set(statuses) <= {400, 503},
                 f"with Qdrant down, a 3-number vector on a 2-dimension node answered {statuses}, "
                 f"and the node's recorded dimension became {recorded}")
    assert s.observe([], vectors=[ASKED]).status_code == 200


def test_a_sequence_stopped_by_an_outage_can_be_sent_again(live_stack, faults):
    s = _taught(live_stack)
    body = {"observations": [{"strings": ["a"]}, {"vectors": [ASKED]}, {"strings": ["b"]}]}  # no learn: that is a 503 of its own

    def send():
        return live_stack.http.post(s.url("/observe-sequence"), json=body, timeout=60)

    with faults.stopped("qdrant"):
        refused = send()
        stm = s.stm().json()["stm"]
    expect_fixed("OBSQ", _answer(refused) == REFUSED,
                 f"with Qdrant down the sequence answered {_answer(refused)}")
    assert stm == [], "nothing was learned, so the session is as it was"
    again = send()
    assert again.status_code == 200, again.text[:300]
    assert [len(event) for event in s.stm().json()["stm"]] == [1, 4, 1], "the vector's event has its neighbours"


def test_what_needs_no_vector_search_works_through_an_outage(live_stack, faults):
    s = _taught(live_stack)
    with faults.stopped("qdrant"):
        assert s.observe(["label0"]).status_code == 200
        assert s.observe(["label1"]).status_code == 200
        assert s.predictions().status_code == 200
        assert s.learn().status_code == 200


def test_a_node_without_vectors_has_no_neighbours_and_that_is_not_an_error(live_stack):
    s = live_stack.session(new_node("test_obsq"))
    assert s.observe([], vectors=[ASKED]).status_code == 200
    assert [len(event) for event in s.stm().json()["stm"]] == [1]
    missing = live_stack.qdrant("GET", f"/collections/vectors_{kb_id_for(s.node_id)}")
    assert missing.status_code == 404, "an observe creates no collection"


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity"])
def test_a_vector_that_can_never_be_stored_is_refused_at_the_observe(live_stack, number):
    """Accepted before, and then its learn answered "503, retry" for ever."""
    s = _taught(live_stack)
    got = live_stack.http.post(s.url("/observe"), data=f'{{"vectors": [[{number}, 1.0]]}}',
                               headers={"Content-Type": "application/json"}, timeout=30)
    expect_fixed("OBSQ", got.status_code == 422, f"a vector holding {number} answered {got.status_code}")
    error = got.json()["error"]
    assert error["code"] == "VALIDATION_ERROR" and "vectors[0]" in got.text, got.text[:300]
    assert s.stm().json()["stm"] == []
