"""The deterministic API scenario the equivalence harness drives.

Every step is data: an HTTP method, a path and a body, which may contain
placeholders the harness resolves from earlier responses:

    {S:name}     a session id captured when the session was created
    {NODE:name}  the node id of a logical node
    {P:name}     a pattern name captured from a learn response
    {U:name}     an observation unique_id captured from an observe response

The scenario is the same on every run: it is generated from a fixed seed, so
two KATO builds given the same steps must answer the same way.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

SEED = 1234
VECTOR_DIM = 768


@dataclass
class Step:
    id: str
    method: str
    path: str
    body: Any = None
    # name -> JSON pointer into the response body, e.g. {"P:tok0": "/pattern_name"}
    capture: dict[str, str] = field(default_factory=dict)
    # re-issue a purge while ClickHouse is still applying its deletes
    purge: bool = False


# logical node -> session config
PROFILES: dict[str, dict[str, Any]] = {
    "tok": {},
    "chr": {"use_token_matching": False, "recall_threshold": 0.6},
    "uns": {"filter_pipeline": ["minhash", "bloom", "rapidfuzz"]},
    "aff": {"affinity_emotive": "utility", "rank_sort_algo": "potential", "max_predictions": 5},
    "atr": {"max_pattern_length": 3, "stm_mode": "ROLLING"},
    "atc": {"max_pattern_length": 3, "stm_mode": "CLEAR"},
    "vec": {"return_vector_search_results": True},
    "clr": {},
}


# logical node -> node config (POST /sessions/{id}/node-config), set by every
# session created on the node before it observes. Event order is the node's:
# the character-level node and the unsorted node keep the observed order.
NODE_PROFILES: dict[str, dict[str, Any]] = {
    "chr": {"sort_symbols": False},
    "uns": {"sort_symbols": False},
}


def vector(k: int) -> list[float]:
    """A fixed 768-dimension vector; distinct k give distinct vectors."""
    return [round(((i * (k + 3)) % 101) / 101.0, 6) for i in range(VECTOR_DIM)]


class _Builder:
    def __init__(self) -> None:
        self.steps: list[Step] = []
        self.rng = random.Random(SEED)
        self.vocab = [f"w{i:02d}" for i in range(14)]
        self.words = ["alpha beta", "gamma delta", "epsilon zeta eta", "theta iota",
                      "kappa lambda mu", "nu xi", "omicron pi rho", "sigma tau"]

    def add(self, label: str, method: str, path: str, body: Any = None, **kw: Any) -> None:
        self.steps.append(Step(f"{len(self.steps):03d}-{label}", method, path, body, **kw))

    # -- vocabulary ---------------------------------------------------------

    def event(self, char_mode: bool = False) -> list[str]:
        if char_mode:
            return [self.rng.choice(self.words)]
        return self.rng.sample(self.vocab, self.rng.randint(1, 3))

    def sequence(self, char_mode: bool = False) -> list[list[str]]:
        return [self.event(char_mode) for _ in range(self.rng.randint(3, 5))]

    # -- step helpers -------------------------------------------------------

    def create(self, s: str, node: str) -> None:
        self.add(f"create-{s}", "POST", "/sessions",
                 {"node_id": f"{{NODE:{node}}}", "config": PROFILES[node]},
                 capture={f"S:{s}": "/session_id"})
        if node in NODE_PROFILES:
            self.add(f"node-config-{s}", "POST", f"/sessions/{{S:{s}}}/node-config",
                     NODE_PROFILES[node])

    def observe(self, s: str, strings: list[str], *, vectors: list | None = None,
                emotives: dict | None = None, metadata: dict | None = None, uid: str | None = None) -> None:
        body: dict[str, Any] = {"strings": strings}
        if vectors is not None:
            body["vectors"] = vectors
        if emotives is not None:
            body["emotives"] = emotives
        if metadata is not None:
            body["metadata"] = metadata
        self.add(f"observe-{s}", "POST", f"/sessions/{{S:{s}}}/observe", body,
                 capture={f"U:{uid}": "/unique_id"} if uid else {})

    def learn(self, s: str, pattern: str | None = None) -> None:
        self.add(f"learn-{s}", "POST", f"/sessions/{{S:{s}}}/learn",
                 capture={f"P:{pattern}": "/pattern_name"} if pattern else {})

    def get(self, label: str, path: str) -> None:
        self.add(label, "GET", path)

    def post(self, label: str, path: str, body: Any = None, **kw: Any) -> None:
        self.add(label, "POST", path, body, **kw)

    def reads(self, s: str, node: str) -> None:
        self.get(f"predictions-{s}", f"/sessions/{{S:{s}}}/predictions")
        self.get(f"stm-{s}", f"/sessions/{{S:{s}}}/stm")
        self.get(f"percept-{s}", f"/sessions/{{S:{s}}}/percept-data")
        self.get(f"cognition-{s}", f"/sessions/{{S:{s}}}/cognition-data")

    def node_reads(self, node: str, pattern: str) -> None:
        self.get(f"pattern-{node}", f"/pattern/{{P:{pattern}}}?node_id={{NODE:{node}}}")
        self.get(f"count-{node}", f"/patterns/count?node_id={{NODE:{node}}}")
        self.get(f"symstats-{node}", f"/symbols/stats?node_id={{NODE:{node}}}")

    # -- the scenario ---------------------------------------------------------

    def train(self, node: str, *, char_mode: bool = False, emotive_key: str | None = None,
              n: int = 6) -> list[list[list[str]]]:
        """Learn n sequences on a fresh session; learn the first one twice."""
        s = node
        self.create(s, node)
        seqs = [self.sequence(char_mode) for _ in range(n)]
        for k, seq in enumerate(seqs + [seqs[0]]):
            for j, ev in enumerate(seq):
                emotives = {emotive_key or "utility": round(self.rng.uniform(-1, 1), 3)} if j == 0 else None
                metadata = {"source": [f"doc{k}"]} if j == len(seq) - 1 else None
                self.observe(s, ev, emotives=emotives, metadata=metadata)
            self.learn(s, f"{node}{k}" if k < n else None)
        return seqs

    def probe(self, node: str, seqs: list[list[list[str]]]) -> None:
        """Predictions from a multi-event STM, then from a single symbol."""
        s = node
        for ev in seqs[1][:2]:
            self.observe(s, ev)
        self.reads(s, node)
        self.post(f"clear-stm-{s}", f"/sessions/{{S:{s}}}/clear-stm")
        self.observe(s, [seqs[2][0][0]])
        self.get(f"predictions-single-{s}", f"/sessions/{{S:{s}}}/predictions")
        self.post(f"clear-stm-{s}", f"/sessions/{{S:{s}}}/clear-stm")

    def build(self) -> list[Step]:
        # Token mode, character mode, unsorted with a filter pipeline, affinity ranking.
        for node, char_mode in (("tok", False), ("chr", True), ("uns", False), ("aff", False)):
            seqs = self.train(node, char_mode=char_mode)
            self.probe(node, seqs)
            self.node_reads(node, f"{node}0")
            self.post(f"finalize-{node}", f"/sessions/{{S:{node}}}/finalize-training")
            self.probe(node, seqs)

        self.get("affinity-all", "/symbols/affinity?node_id={NODE:aff}")
        self.get("affinity-one", f"/symbols/{self.vocab[0]}/affinity?node_id={{NODE:aff}}")

        # Auto-learn, rolling and clearing STM.
        for node in ("atr", "atc"):
            self.create(node, node)
            for _ in range(7):
                self.observe(node, self.event())
            self.reads(node, node)

        # Vectors: neighbours, vector search results, a vector-only event.
        self.create("vec", "vec")
        for k in range(4):
            self.observe("vec", [f"v{k}"], vectors=[vector(k)])
            self.observe("vec", [], vectors=[vector(k + 10)])
            self.learn("vec", f"vec{k}")
        self.observe("vec", ["v1"], vectors=[vector(1)])
        self.reads("vec", "vec")
        self.node_reads("vec", "vec0")

        # observe-sequence, client unique ids, learn after each and at the end.
        seq = self.sequence()
        self.post("observe-seq-each", "/sessions/{S:tok}/observe-sequence",
                  {"observations": [{"strings": ev, "unique_id": f"client-{i}"} for i, ev in enumerate(seq)],
                   "learn_after_each": True})
        self.post("observe-seq-end", "/sessions/{S:tok}/observe-sequence",
                  {"observations": [{"strings": ev} for ev in self.sequence()], "learn_at_end": True})
        self.observe("tok", self.event(), uid="last")
        self.get("predictions-after-seq", "/sessions/{S:tok}/predictions")

        # A config update with a key that is not a setting, then a config
        # update, then read it back. The unknown key is sent alone, so its
        # answer (a 400 naming it since item 129) changes nothing that follows.
        self.post("config-unknown-key", "/sessions/{S:tok}/config",
                  {"config": {"not_a_config_key": 1}})
        self.post("config-update", "/sessions/{S:tok}/config",
                  {"config": {"recall_threshold": 0.3}})
        self.get("config-read", "/sessions/{S:tok}/config")
        self.get("session-info", "/sessions/{S:tok}")
        self.get("session-exists", "/sessions/{S:tok}/exists")

        # Retire, predict, un-retire; retire and purge another, then read it.
        self.post("retire", "/sessions/{S:tok}/patterns/retire", {"pattern_ids": ["{P:tok1}"]})
        self.observe("tok", self.event())
        self.get("predictions-retired", "/sessions/{S:tok}/predictions")
        self.get("pattern-retired", "/pattern/{P:tok1}?node_id={NODE:tok}")
        self.post("un-retire", "/sessions/{S:tok}/patterns/un-retire", {"pattern_ids": ["{P:tok1}"]})
        self.get("predictions-unretired", "/sessions/{S:tok}/predictions")
        self.post("retire-for-purge", "/sessions/{S:tok}/patterns/retire", {"pattern_ids": ["{P:tok2}"]})
        self.post("purge", "/sessions/{S:tok}/patterns/purge", {"pattern_ids": ["{P:tok2}"]}, purge=True)
        self.get("pattern-purged", "/pattern/{P:tok2}?node_id={NODE:tok}")
        self.get("count-after-purge", "/patterns/count?node_id={NODE:tok}")

        # Node-level routes.
        self.get("root-percept", "/percept-data?node_id={NODE:tok}")
        self.get("root-cognition", "/cognition-data?node_id={NODE:tok}")

        # Clear-all on its own node.
        self.train("clr", n=2)
        self.get("count-before-clear-all", "/patterns/count?node_id={NODE:clr}")
        self.post("clear-all", "/sessions/{S:clr}/clear-all")
        self.get("count-after-clear-all", "/patterns/count?node_id={NODE:clr}")
        self.observe("clr", [self.vocab[0], self.vocab[1]])
        self.get("predictions-after-clear-all", "/sessions/{S:clr}/predictions")

        # Error paths.
        self.get("error-unknown-session", "/sessions/session-0000000000000000000000000000dead-1/predictions")
        self.post("error-bad-pattern-id", "/sessions/{S:tok}/patterns/retire", {"pattern_ids": ["not-a-sha1"]})
        self.get("error-unknown-pattern", "/pattern/" + "0" * 40 + "?node_id={NODE:tok}")
        self.post("error-empty-observe", "/sessions/{S:tok}/observe", {})
        self.post("error-bad-config", "/sessions/{S:tok}/config", {"config": {"recall_threshold": 7}})

        # Close the sessions.
        for s in PROFILES:
            self.add(f"delete-{s}", "DELETE", f"/sessions/{{S:{s}}}")
        return self.steps


def steps() -> list[Step]:
    return _Builder().build()
