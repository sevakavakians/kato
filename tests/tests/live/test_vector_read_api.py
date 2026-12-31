"""The read-only vector endpoints: GET /vectors, /vectors/count, /vectors/{name}, POST /vectors/search.

A prediction names vectors as VCTR|<hash>, and nothing in the API turned such a
name back into numbers, counted a node's vectors, or searched them without
observing. These do, change nothing, and answer 503 when a store cannot.
"""

import importlib.util
import json
import random
from hashlib import sha1
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pytest
import requests
from fixtures.livestack import kato_variant, kb_id_for, new_node, pin_all_workers

pytestmark = pytest.mark.live


def name_of(vector) -> str:
    """KATO's name for a vector, worked out here and not by KATO."""
    values = np.asarray(vector, dtype="<f8")
    return "VCTR|" + sha1(repr(tuple(values.shape)).encode("ascii") + values.tobytes()).hexdigest()


class Api:
    """The vector endpoints of one node, and what is needed to teach it."""

    def __init__(self, base_url: str, node: str):
        self.base, self.node = base_url, node
        self.http = requests.Session()
        self.http.trust_env = False

    def session(self) -> str:
        created = self.http.post(f"{self.base}/sessions", json={"node_id": self.node}, timeout=30)
        created.raise_for_status()
        return f"{self.base}/sessions/{created.json()['session_id']}"

    def learn(self, vectors, url=None):
        url = url or self.session()
        for i, vector in enumerate(vectors):
            for body in ({"vectors": [list(vector)]}, {"strings": [f"label{i}"]}):
                self.http.post(f"{url}/observe", json=body, timeout=60).raise_for_status()
            self.http.post(f"{url}/learn", timeout=60).raise_for_status()

    def get(self, path="", **params):
        return self.http.get(f"{self.base}/vectors{path}", params={"node_id": self.node, **params}, timeout=60)

    def one(self, name):
        return self.get("/" + quote(name, safe=""))

    def search(self, vector, **body):
        return self.http.post(f"{self.base}/vectors/search", params={"node_id": self.node},
                              json={"vector": list(vector), **body}, timeout=60)

    def found(self, vector, **body):
        answer = self.search(vector, **body)
        assert answer.status_code == 200, answer.text[:400]
        return answer.json()


def names(answer: dict) -> list[str]:
    return [m["name"] for m in answer["matches"]]


@pytest.fixture
def api(live_stack):
    return Api(live_stack.base_url, new_node("test_vread"))


def _random_vectors(n: int, dim: int = 6, seed: int = 0) -> list[list[float]]:
    rng = random.Random(seed)
    return [[rng.uniform(-1, 1) for _ in range(dim)] for _ in range(n)]


# ---------------------------------------------------------------- by name

def test_a_learned_vector_comes_back_exactly_and_hashes_to_its_name(api):
    vectors = _random_vectors(5)
    api.learn(vectors)
    for vector in vectors:
        answer = api.one(name_of(vector))
        assert answer.status_code == 200, answer.text[:300]
        body = answer.json()
        assert body["vector"] == {"name": name_of(vector), "values": vector, "dimension": 6,
                                  "precision": "float64", "normalized": False}
        assert body["state"] == "learned" and body["node_id"] == kb_id_for(api.node)
        assert name_of(body["vector"]["values"]) == body["vector"]["name"]
        assert api.one(name_of(vector).removeprefix("VCTR|")).json() == body, "the bare hash names it too"


def test_an_observed_vector_is_readable_before_its_learn_but_not_counted(api):
    url, vector = api.session(), [0.1, 0.2, 1 / 3]
    api.http.post(f"{url}/observe", json={"vectors": [vector]}, timeout=60).raise_for_status()
    body = api.one(name_of(vector)).json()
    assert body["state"] == "observed" and body["vector"]["values"] == vector
    assert api.get("/count").json()["vector_count"] == 0
    assert api.get().json()["vectors"] == [] and api.found(vector, limit=5)["matches"] == []


def test_an_unknown_name_is_a_404(api):
    for name in (name_of([9.0]), "VCTR|nonsense", "a/b"):
        assert api.one(name).status_code in (404,), name
    assert api.one(name_of([9.0])).json()["error"]["code"]


def test_a_vector_stored_without_its_exact_values_says_float32(api, live_stack):
    """What a node learned before KATO kept the exact values holds, and what a damaged value gives."""
    vector = [0.345584192064786, 0.8216181435011584, -1.303157231604361]
    api.learn([vector])
    points = f"/collections/vectors_{kb_id_for(api.node)}/points"
    point = live_stack.qdrant("POST", f"{points}/scroll", json={"limit": 1}).json()["result"]["points"][0]["id"]
    float32 = [float(str(np.float32(v))) for v in vector]

    live_stack.qdrant("POST", f"{points}/payload?wait=true",
                      json={"payload": {"values_f64": "AAAA"}, "points": [point]}).raise_for_status()
    damaged = api.one(name_of(vector)).json()["vector"]
    live_stack.qdrant("POST", f"{points}/payload/delete?wait=true",
                      json={"keys": ["values_f64"], "points": [point]}).raise_for_status()
    old = api.one(name_of(vector)).json()["vector"]
    for got in (damaged, old):
        assert got["precision"] == "float32" and got["normalized"] is False
        assert got["values"] == pytest.approx(float32, abs=1e-7) and got["values"] != vector

    api.learn([vector])
    assert api.one(name_of(vector)).json()["vector"]["values"] == vector, "learning it again stores the exact values"


# ---------------------------------------------------------------- count and list

def test_count_and_pages_hold_every_vector_once(api):
    vectors = _random_vectors(23)
    api.learn(vectors)
    assert api.get("/count").json() == {"vector_count": 23, "node_id": kb_id_for(api.node)}

    seen, cursor, pages = [], None, 0
    while True:
        page = api.get(limit=5, **({"cursor": cursor} if cursor else {})).json()
        seen += page["vectors"]
        pages, cursor = pages + 1, page["next_cursor"]
        if cursor is None:
            break
    assert pages == 5 and len(seen) == 23
    assert {v["name"] for v in seen} == {name_of(v) for v in vectors}
    assert all(v["values"] is None for v in seen)
    full = api.get(limit=1000, include_values="true").json()
    assert full["next_cursor"] is None
    assert [v["name"] for v in full["vectors"]] == [v["name"] for v in seen], "the order does not depend on the page"
    assert all(name_of(v["values"]) == v["name"] and v["precision"] == "float64" for v in full["vectors"])


def test_the_list_order_does_not_depend_on_the_order_of_learning(live_stack):
    vectors = _random_vectors(8)
    orders = []
    for taught in (vectors, vectors[::-1]):
        api = Api(live_stack.base_url, new_node("test_vread"))
        api.learn(taught)
        orders.append([v["name"] for v in api.get().json()["vectors"]])
    assert orders[0] == orders[1]


def test_an_empty_node_answers_nothing_and_a_node_sees_only_its_own(api, live_stack):
    assert api.get("/count").json()["vector_count"] == 0
    assert api.get().json()["vectors"] == [] and api.get().json()["next_cursor"] is None
    assert api.found([1.0, 2.0], limit=3)["matches"] == []
    vector = [1.0, 2.0]
    api.learn([vector])
    other = Api(live_stack.base_url, new_node("test_vread"))
    other.learn([[5.0, 6.0]])
    assert other.one(name_of(vector)).status_code == 404
    assert names(other.found(vector, limit=10)) == [name_of([5.0, 6.0])]


# ---------------------------------------------------------------- search

GRID = [[float(i), 0.0] for i in range(1, 11)]          # at distances 1 to 10 from the origin
ORIGIN = [0.0, 0.0]


def test_search_by_number_by_distance_and_by_both(api):
    api.learn(GRID)
    by_number = api.found(ORIGIN, limit=3)
    assert names(by_number) == [name_of(v) for v in GRID[:3]]
    assert [(m["rank"], m["distance"], m["score"]) for m in by_number["matches"]] == [(1, 1, 1), (2, 2, 2), (3, 3, 3)]
    assert (by_number["metric"], by_number["exact"], by_number["truncated"]) == ("euclidean", False, False)

    by_distance = api.found(ORIGIN, max_distance=4)
    assert names(by_distance) == [name_of(v) for v in GRID[:4]], "a vector exactly at max_distance is within it"
    assert by_distance["exact"] is True and by_distance["truncated"] is False
    assert names(api.found(ORIGIN, max_distance=3.999)) == [name_of(v) for v in GRID[:3]]
    assert api.found(ORIGIN, max_distance=0.5)["matches"] == []
    assert names(api.found(GRID[4], max_distance=0)) == [name_of(GRID[4])], "distance 0 finds the vector itself"

    both = api.found(ORIGIN, limit=2, max_distance=4)
    assert names(both) == [name_of(v) for v in GRID[:2]] and both["truncated"] is True
    both = api.found(ORIGIN, limit=9, max_distance=4)
    assert names(both) == [name_of(v) for v in GRID[:4]] and both["truncated"] is False


@pytest.mark.parametrize("body, field", [
    ({}, "limit, max_distance or both"), ({"limit": None, "max_distance": None}, "limit, max_distance or both"),
    ({"limit": 0}, "limit"), ({"limit": 1001}, "limit"), ({"limit": True}, "limit"), ({"limit": 2.5}, "limit"),
    ({"max_distance": -1}, "max_distance"), ({"limit": 1, "k": 3}, "k"),
])
def test_a_search_without_a_usable_bound_is_a_422(api, body, field):
    answer = api.search(ORIGIN, **body)
    assert answer.status_code == 422, answer.text[:300]
    assert field in answer.text


@pytest.mark.parametrize("raw", ['{"vector": [NaN], "limit": 1}', '{"vector": [1.0], "max_distance": Infinity}',
                                 '{"vector": [], "limit": 1}', '{"limit": 1}'])
def test_a_search_with_an_unusable_number_is_a_422(api, raw):
    answer = api.http.post(f"{api.base}/vectors/search", params={"node_id": api.node}, data=raw,
                           headers={"Content-Type": "application/json"}, timeout=30)
    assert answer.status_code == 422, answer.text[:300]


def test_values_come_only_when_asked_for(api):
    api.learn(GRID[:3])
    assert all(m["values"] is None for m in api.found(ORIGIN, limit=3)["matches"])
    asked = api.found(ORIGIN, limit=3, include_values=True)["matches"]
    assert [m["values"] for m in asked] == GRID[:3] and all(m["precision"] == "float64" for m in asked)


def test_an_exact_search_cuts_equal_distances_in_name_order(api):
    circle = [[1.0, 0.0], [-1.0, 0.0], [0.0, 1.0], [0.0, -1.0], [0.6, 0.8], [0.8, 0.6]]
    api.learn(circle + [[0.5, 0.0], [3.0, 0.0]])
    order = [name_of([0.5, 0.0])] + sorted(name_of(v) for v in circle) + [name_of([3.0, 0.0])]
    for limit in range(1, 9):
        assert names(api.found(ORIGIN, limit=limit, exact=True)) == order[:limit], limit
    cut = api.found(ORIGIN, limit=3, max_distance=1, exact=True)
    assert names(cut) == order[:3] and cut["truncated"] is True


def test_a_distance_search_is_cut_at_1000_and_says_so(api, live_stack):
    api.learn([[0.0, 1.0]])
    collection = f"/collections/vectors_{kb_id_for(api.node)}"
    from kato.searches.vector_search_engine import _vctr_name_to_qdrant_id, encode_values
    vectors = [[float(i), 0.0] for i in range(1, 1201)]
    live_stack.qdrant("PUT", f"{collection}/points?wait=true", json={"points": [
        {"id": _vctr_name_to_qdrant_id(name_of(v)), "vector": v,
         "payload": {"vctr_name": name_of(v), "values_f64": encode_values(v)}} for v in vectors]}).raise_for_status()
    wide = api.found(ORIGIN, max_distance=5000)
    assert len(wide["matches"]) == 1000 and wide["truncated"] is True
    assert api.found(ORIGIN, max_distance=900)["truncated"] is False


def test_a_search_names_what_an_observation_names(api):
    vectors = _random_vectors(60)
    api.learn(vectors)
    url = api.session()
    api.http.post(f"{url}/config", json={"config": {"return_vector_search_results": True}}, timeout=30).raise_for_status()
    for query in _random_vectors(15, seed=1):
        searched = api.found(query, limit=3)
        truth = sorted(vectors, key=lambda v, q=query: np.linalg.norm(np.array(v) - q))[:3]
        assert names(searched) == [name_of(v) for v in truth] == names(api.found(query, limit=3, exact=True))
        observed = api.http.post(f"{url}/observe", json={"vectors": [query]}, timeout=60).json()["vector_search"]
        assert [(m["vctr_id"], m["raw_score"]) for m in observed["matches"] if m["source"] == "vector_index"] == \
               [(m["name"], m["score"]) for m in searched["matches"]]


def test_a_wrong_dimension_is_a_400_and_a_search_never_sets_the_dimension(api):
    assert api.found([1.0, 2.0, 3.0], limit=1)["matches"] == []
    api.learn([[1.0, 2.0]])                                    # still free to be 2
    answer = api.search([1.0, 2.0, 3.0], limit=1)
    assert answer.status_code == 400 and answer.json()["error"]["code"] == "VECTOR_DIMENSION_ERROR", answer.text[:300]

    fresh = Api(api.base, new_node("test_vread"))              # observed, nothing learned: Redis holds the dimension
    fresh.http.post(f"{fresh.session()}/observe", json={"vectors": [[1.0, 2.0]]}, timeout=60).raise_for_status()
    assert fresh.search([1.0], limit=1).status_code == 400


# ---------------------------------------------------------------- nothing changes, nothing is hidden

def _stored(live_stack, node: str) -> str:
    """Everything the node has stored, in all three stores."""
    kb = kb_id_for(node)
    r = live_stack.redis()
    kept = {}
    for key in sorted(r.scan_iter(f"{kb}:*")):
        kind = r.type(key)
        kept[key] = {"string": r.get, "hash": r.hgetall, "set": lambda k: sorted(r.smembers(k)),
                     "zset": lambda k: r.zrange(k, 0, -1, withscores=True),
                     "list": lambda k: r.lrange(k, 0, -1),
                     "stream": lambda k: r.xrange(k)}[kind](key)
    points = live_stack.qdrant("POST", f"/collections/vectors_{kb}/points/scroll",
                               json={"limit": 1000, "with_vector": True, "with_payload": True}).json()
    rows = live_stack.ch("SELECT * FROM kato.patterns_data WHERE kb_id = {kb:String} ORDER BY name FORMAT JSONEachRow",
                         {"kb": kb})
    return json.dumps([kept, points["result"], rows], default=str, sort_keys=True)


def test_no_call_changes_the_stm_the_predictions_or_anything_stored(api, live_stack):
    vectors = _random_vectors(12)
    url = api.session()
    api.learn(vectors, url)
    api.http.post(f"{url}/observe", json={"vectors": [vectors[0]], "strings": ["x"]}, timeout=60).raise_for_status()

    def view():
        return (api.http.get(f"{url}/stm", timeout=30).json()["stm"],
                api.http.get(f"{url}/predictions", timeout=60).json()["predictions"])

    view()                                                     # predictions may fill caches: before the snapshot
    before, stored = view(), _stored(live_stack, api.node)
    for _ in range(live_stack.workers() * 2):
        assert api.one(name_of(vectors[1])).status_code == 200
        assert api.get("/count").status_code == 200
        assert api.get(include_values="true").status_code == 200
        assert api.search([0.0] * 6, limit=3, include_values=True).status_code == 200
        assert api.search([0.0] * 6, max_distance=1).status_code == 200
    assert _stored(live_stack, api.node) == stored
    assert view() == before


def test_every_worker_gives_the_same_answers(api, live_stack):
    vectors = _random_vectors(10)
    api.learn(vectors)
    answers = set()
    for worker in pin_all_workers(live_stack.base_url, live_stack.workers()).values():
        node = {"node_id": api.node}
        got = [worker.request("GET", "/vectors", params={**node, "include_values": "true"}),
               worker.request("GET", "/vectors/count", params=node),
               worker.request("GET", f"/vectors/{quote(name_of(vectors[3]))}", params=node),
               worker.request("POST", "/vectors/search", params=node, json={"vector": [0.0] * 6, "limit": 4})]
        assert all(g.status_code == 200 for g in got)
        answers.add("\n".join(g.text for g in got))
        worker.close()
    assert len(answers) == 1


def test_with_qdrant_down_every_endpoint_is_a_503(api, faults):
    api.learn([[1.0, 2.0]])
    with faults.stopped("qdrant"):
        got = {"one": api.one(name_of([1.0, 2.0])), "count": api.get("/count"), "list": api.get(),
               "search": api.search([1.0, 2.0], limit=1)}
    for call, answer in got.items():
        assert answer.status_code == 503, f"{call}: {answer.status_code} {answer.text[:200]}"
        error = answer.json()["error"]
        assert (error["code"], error["context"]["storage_type"]) == ("STORAGE_ERROR", "qdrant"), call
    assert api.get("/count").json()["vector_count"] == 1


# ---------------------------------------------------------------- the other metrics

@pytest.mark.parametrize("metric", ["cosine", "manhattan", "dot"])
def test_each_metric(live_stack, metric):
    vectors = [[2.0, 0.0], [3.0, 4.0], [0.0, 5.0], [-1.0, 0.0]]
    query = [1.0, 0.0]
    truth = {                                                  # vector -> (score, distance)
        "cosine": [(1.0, 0.0), (0.6, 0.4), (0.0, 1.0), (-1.0, 2.0)],
        "manhattan": [(1.0, 1.0), (6.0, 6.0), (6.0, 6.0), (2.0, 2.0)],
        "dot": [(2.0, None), (3.0, None), (0.0, None), (-1.0, None)],
    }[metric]
    with kato_variant(f"vread-{metric}", KATO_SIMILARITY_METRIC=metric) as base_url:
        api = Api(base_url, new_node("test_vread"))
        api.learn(vectors)
        sign = 1 if metric == "manhattan" else -1
        order = sorted(range(4), key=lambda i: (sign * truth[i][0], name_of(vectors[i])))
        for exact in (False, True):
            found = api.found(query, limit=4, exact=exact)
            assert found["metric"] == metric and names(found) == [name_of(vectors[i]) for i in order]
            assert [m["score"] for m in found["matches"]] == pytest.approx([truth[i][0] for i in order], abs=1e-6)
            assert [m["distance"] for m in found["matches"]] == [
                None if metric == "dot" else pytest.approx(truth[i][1], abs=1e-6) for i in order]
        got = api.one(name_of(vectors[1])).json()["vector"]
        assert got["values"] == vectors[1] and got["precision"] == "float64" and got["normalized"] is False

        if metric == "dot":
            refused = api.search(query, max_distance=1)
            assert refused.status_code == 422 and "dot" in refused.text, refused.text[:300]
            return
        for bound in (0.4, 1.0, 2.0, 6.0):
            within = {name_of(v) for v, (_, distance) in zip(vectors, truth, strict=True) if distance <= bound}
            assert set(names(api.found(query, max_distance=bound))) == within, bound


# ---------------------------------------------------------------- the example client

def test_the_example_client_reads_vectors(live_stack):
    path = Path(__file__).resolve().parents[3] / "examples" / "python-client.py"
    spec = importlib.util.spec_from_file_location("kato_example_client_vectors", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with module.KATOClient(base_url=live_stack.base_url, node_id=new_node("test_vread")) as client:
        client.observe(vectors=[[0.1, 0.2]])
        name = client.get_stm()["stm"][0][0]
        assert client.get_vector(name)["state"] == "observed"
        client.observe(strings=["label"])
        client.learn()
        assert client.get_vector(name)["vector"]["values"] == [0.1, 0.2]
        assert client.get_vector_count()["vector_count"] == 1
        page = client.list_vectors(limit=1, include_values=True)
        assert [v["values"] for v in page["vectors"]] == [[0.1, 0.2]] and page["next_cursor"] is None
        found = client.search_vectors([0.1, 0.5], limit=5, max_distance=0.5)
        assert [m["name"] for m in found["matches"]] == [name]
        assert client.search_vectors([0.1, 0.5], max_distance=0.1)["matches"] == []
        with pytest.raises(ValueError):
            client.search_vectors([0.1, 0.5])
        with pytest.raises(module.KATOError) as refused:
            client.get_vector("VCTR|" + "0" * 40)
        assert refused.value.code == "NOT_FOUND"
