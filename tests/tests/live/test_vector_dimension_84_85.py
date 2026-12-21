"""Backlog items 84 and 85 (DECISION-072): a node's vector dimension.

The client chooses one vector dimension per node; the first vector sent to the
node says which, and every later vector must have it.

84: an empty vector, or one of more than 65,536 dimensions (Qdrant's limit), was
answered 200 and never stored; its learn then locked the node to a dimension
Qdrant cannot hold, so the node refused every later vector. Now the observe
request refuses it with 422 naming the field, like other malformed vectors, and
the node stays usable.

85: until the first learn created the node's Qdrant collection, nothing knew the
node's dimension, so a vector of a second dimension was answered 200 and then
silently not stored by the learn. Now the first vector observed records the
dimension in Redis (`{kb_id}:vector_dimension`, no TTL), every worker checks it,
and a vector of another dimension is refused at observe with the same 400 as
once the collection exists. clear-all deletes the record.
"""

import threading
import time

import pytest
from fixtures.livestack import expect_fixed, new_node, pin_all_workers

pytestmark = [pytest.mark.live, pytest.mark.bug("VDIM-84-85")]

BUG = "VDIM-84-85"
MAX_DIMENSION = 65536


def _vec(dimension: int, seed: float = 0.5) -> list[float]:
    return [seed + i / (10 * dimension) for i in range(dimension)]


def _record(live_stack, kb_id: str) -> str | None:
    return live_stack.redis().get(f"{kb_id}:vector_dimension")


def _pattern_vectors(live_stack, node: str, pattern: str) -> set[str]:
    resp = live_stack.http.get(f"{live_stack.base_url}/pattern/{pattern.removeprefix('PTRN|')}",
                               params={"node_id": node}, timeout=30)
    assert resp.status_code == 200, resp.text
    events = resp.json()["pattern"]["pattern"]["pattern_data"]
    return {symbol for event in events for symbol in event if symbol.startswith("VCTR|")}


def _stored_vectors(live_stack, kb_id: str) -> set[str]:
    resp = live_stack.qdrant("POST", f"/collections/vectors_{kb_id}/points/scroll",
                             json={"limit": 1000, "with_payload": True, "with_vector": False})
    if resp.status_code == 404:
        return set()
    assert resp.status_code == 200, resp.text
    return {point["payload"]["vctr_name"] for point in resp.json()["result"]["points"]}


def _collection_dimension(live_stack, kb_id: str) -> int | None:
    resp = live_stack.qdrant("GET", f"/collections/vectors_{kb_id}")
    if resp.status_code == 404:
        return None
    assert resp.status_code == 200, resp.text
    return resp.json()["result"]["config"]["params"]["vectors"]["size"]


def _refused_field(resp) -> list:
    """Where a 422 says the request is wrong: its one validation error's `loc`,
    the same body as for any other malformed vector."""
    (error,) = resp.json()["error"]["context"]["validation_errors"]
    return error["loc"]


def _sequence(session, observations: list[dict]):
    return session.stack.http.post(session.url("/observe-sequence"),
                                   json={"observations": observations}, timeout=60)


# -- item 84: a vector Qdrant cannot store is refused ---------------------------

@pytest.mark.parametrize("size", [0, MAX_DIMENSION + 1])
def test_unstorable_vector_is_refused_with_422(live_stack, size):
    s = live_stack.session(new_node("test_vdim"))
    resp = s.observe(["x"], vectors=[_vec(size)])
    expect_fixed(BUG, resp.status_code == 422,
                 f"a {size}-dimension vector was answered {resp.status_code}, not 422: {resp.text[:300]}")
    assert _refused_field(resp) == ["body", "vectors", 0]
    assert s.stm().json()["stm"] == [], "nothing of the refused observation is in the STM"
    assert _record(live_stack, s.kb_id) is None, "a refused vector sets no dimension"


def test_node_stays_usable_after_an_empty_vector(live_stack):
    node = new_node("test_vdim")
    s = live_stack.session(node)
    s.observe(["empty"], vectors=[[]])
    assert s.observe(["four"], vectors=[_vec(4)]).status_code == 200
    learn = s.learn()
    assert learn.status_code == 200, learn.text
    pattern = learn.json()["pattern_name"]

    named = _pattern_vectors(live_stack, node, pattern)
    stored = _stored_vectors(live_stack, s.kb_id)
    expect_fixed(BUG, bool(named) and named <= stored,
                 f"the pattern names vectors Qdrant does not hold: {sorted(named - stored)}")
    again = s.observe(["four again"], vectors=[_vec(4, seed=0.9)])
    expect_fixed(BUG, again.status_code == 200,
                 f"a 4-dimension vector was refused after an empty one: {again.status_code} {again.text[:300]}")


@pytest.mark.parametrize("size", [1, MAX_DIMENSION])
def test_vectors_of_1_and_65536_dimensions_are_stored(live_stack, size):
    node = new_node("test_vdim")
    s = live_stack.session(node)
    resp = s.observe(["edge"], vectors=[_vec(size)])
    assert resp.status_code == 200, resp.text[:300]
    learn = s.learn()
    assert learn.status_code == 200, learn.text
    named = _pattern_vectors(live_stack, node, learn.json()["pattern_name"])
    assert len(named) == 1 and named <= _stored_vectors(live_stack, s.kb_id)
    assert _collection_dimension(live_stack, s.kb_id) == size


def test_sequence_with_an_empty_vector_is_refused_whole(live_stack):
    s = live_stack.session(new_node("test_vdim"))
    resp = _sequence(s, [{"strings": ["a"], "vectors": [_vec(4)]},
                         {"strings": ["b"], "vectors": [[]]}])
    expect_fixed(BUG, resp.status_code == 422,
                 f"a sequence holding an empty vector was answered {resp.status_code}, not 422")
    assert _refused_field(resp) == ["body", "observations", 1, "vectors", 0]
    assert s.stm().json()["stm"] == [], "no observation of the refused sequence ran"


# -- item 85: the first vector sent sets the node's dimension --------------------

def test_first_vector_records_the_dimension_without_expiry(live_stack):
    s = live_stack.session(new_node("test_vdim"))
    assert s.observe(["four"], vectors=[_vec(4)]).status_code == 200
    record = _record(live_stack, s.kb_id)
    expect_fixed(BUG, record == "4", f"the node's dimension record is {record!r}, not '4'")
    assert live_stack.redis().ttl(f"{s.kb_id}:vector_dimension") == -1, "the record must not expire"


def test_second_dimension_is_refused_in_one_session(live_stack):
    s = live_stack.session(new_node("test_vdim"))
    assert s.observe(["four"], vectors=[_vec(4)]).status_code == 200
    resp = s.observe(["ten"], vectors=[_vec(10)])
    expect_fixed(BUG, resp.status_code == 400,
                 f"a 10-dimension vector after a 4-dimension one was answered {resp.status_code}, not 400")
    err = resp.json()["error"]
    assert err["code"] == "VECTOR_DIMENSION_ERROR"
    assert (err["context"]["expected_dimension"], err["context"]["actual_dimension"]) == (4, 10)
    assert s.observe(["four again"], vectors=[_vec(4, seed=0.9)]).status_code == 200


def test_second_dimension_is_refused_in_another_session(live_stack):
    node = new_node("test_vdim")
    first, second = live_stack.session(node), live_stack.session(node)
    assert first.observe(["four"], vectors=[_vec(4)]).status_code == 200
    resp = second.observe(["ten"], vectors=[_vec(10)])
    expect_fixed(BUG, resp.status_code == 400,
                 f"another session's 10-dimension vector was answered {resp.status_code}, not 400")


def test_every_worker_refuses_the_second_dimension(live_stack):
    node = new_node("test_vdim")
    s = live_stack.session(node)
    workers = pin_all_workers(live_stack.base_url, live_stack.workers())
    try:
        pids = sorted(workers)
        first = workers[pids[0]].request("POST", f"/sessions/{s.session_id}/observe",
                                         json={"strings": ["four"], "vectors": [_vec(4)]})
        assert first.status_code == 200, first.text
        answers = {}
        for pid in pids:
            resp = workers[pid].request("POST", f"/sessions/{s.session_id}/observe",
                                        json={"strings": ["ten"], "vectors": [_vec(10)]})
            answers[pid] = resp.status_code
        expect_fixed(BUG, set(answers.values()) == {400},
                     f"workers answered a 10-dimension vector on a 4-dimension node with {answers}")
        for i, pid in enumerate(pids):
            resp = workers[pid].request("POST", f"/sessions/{s.session_id}/observe",
                                        json={"strings": ["four"], "vectors": [_vec(4, seed=i)]})
            assert resp.status_code == 200, resp.text
    finally:
        for worker in workers.values():
            worker.close()


def test_second_dimension_is_refused_mid_sequence(live_stack):
    s = live_stack.session(new_node("test_vdim"))
    resp = _sequence(s, [{"strings": ["a"], "vectors": [_vec(4)]},
                         {"strings": ["b"], "vectors": [_vec(10)]}])
    expect_fixed(BUG, resp.status_code == 400,
                 f"a sequence of a 4- then a 10-dimension vector was answered {resp.status_code}, not 400")
    assert resp.json()["error"]["context"]["observation_index"] == 1


def test_every_vector_a_learned_pattern_names_is_stored(live_stack):
    node = new_node("test_vdim")
    s = live_stack.session(node)
    assert s.observe(["a"], vectors=[_vec(4)]).status_code == 200
    s.observe(["b"], vectors=[_vec(10)])
    assert s.observe(["c"], vectors=[_vec(4, seed=0.9)]).status_code == 200
    learn = s.learn()
    assert learn.status_code == 200, learn.text

    named = _pattern_vectors(live_stack, node, learn.json()["pattern_name"])
    stored = _stored_vectors(live_stack, s.kb_id)
    expect_fixed(BUG, named <= stored,
                 f"the learned pattern names {len(named)} vectors, Qdrant holds "
                 f"{len(named & stored)} of them; missing {sorted(named - stored)}")
    assert len(named) == 2
    assert _collection_dimension(live_stack, s.kb_id) == 4


def test_of_concurrent_first_vectors_exactly_one_dimension_is_accepted(live_stack):
    node = new_node("test_vdim")
    dimensions = list(range(3, 11))
    sessions = [live_stack.session(node) for _ in dimensions]
    barrier = threading.Barrier(len(sessions))
    answers: dict[int, int] = {}

    def send(session, dimension):
        barrier.wait()
        answers[dimension] = session.observe(["first"], vectors=[_vec(dimension)]).status_code

    threads = [threading.Thread(target=send, args=pair) for pair in zip(sessions, dimensions, strict=True)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    accepted = [d for d, status in answers.items() if status == 200]
    expect_fixed(BUG, len(accepted) == 1,
                 f"concurrent first vectors of dimensions {dimensions} on one node: accepted {accepted}")
    assert sorted(answers.values()) == [200] + [400] * (len(dimensions) - 1)
    assert _record(live_stack, sessions[0].kb_id) == str(accepted[0])


def test_the_dimension_outlives_the_staged_vectors(live_stack):
    node = new_node("test_vdim")
    short = live_stack.session(node, ttl_seconds=2)
    assert short.observe(["four"], vectors=[_vec(4)]).status_code == 200
    r = live_stack.redis()
    staged = f"{short.kb_id}:vector_staging:*"
    assert list(r.scan_iter(match=staged)), "the observed vector is staged"
    deadline = time.monotonic() + 30
    while list(r.scan_iter(match=staged)):
        assert time.monotonic() < deadline, "the staged vector never expired"
        time.sleep(0.5)

    resp = live_stack.session(node).observe(["ten"], vectors=[_vec(10)])
    expect_fixed(BUG, resp.status_code == 400,
                 f"after the staged vectors expired, a 10-dimension vector was answered "
                 f"{resp.status_code}, not 400: the node forgot its dimension")


def test_clear_all_frees_the_dimension_of_a_node_that_never_learned(live_stack):
    s = live_stack.session(new_node("test_vdim"))
    assert s.observe(["four"], vectors=[_vec(4)]).status_code == 200
    cleared = live_stack.http.post(s.url("/clear-all"), timeout=60)
    assert cleared.status_code == 200, cleared.text
    assert s.observe(["ten"], vectors=[_vec(10)]).status_code == 200
    resp = s.observe(["four"], vectors=[_vec(4, seed=0.9)])
    expect_fixed(BUG, resp.status_code == 400,
                 f"after clear-all and a 10-dimension vector, a 4-dimension one was answered "
                 f"{resp.status_code}, not 400")
    assert resp.json()["error"]["context"]["expected_dimension"] == 10


def test_a_learned_node_keeps_its_dimension_through_clear_all(live_stack):
    s = live_stack.session(new_node("test_vdim"))
    assert s.observe(["four"], vectors=[_vec(4)]).status_code == 200
    assert s.learn().status_code == 200
    cleared = live_stack.http.post(s.url("/clear-all"), timeout=60)
    assert cleared.status_code == 200, cleared.text
    resp = s.observe(["ten"], vectors=[_vec(10)])
    assert resp.status_code == 400, resp.text
    assert resp.json()["error"]["context"]["expected_dimension"] == 4
