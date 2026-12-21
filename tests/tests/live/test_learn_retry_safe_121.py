"""Backlog item 121 (DECISION-094): a learn Redis refuses midway is safe to retry.

A learn claims a new pattern in Redis (or, for a known one, counts it), writes
its row and its emotives and metadata to ClickHouse, then updates the symbol
statistics and affinity in Redis. Those Redis writes were separate pipelines:
one Redis refused midway (a full Redis, a denied key) left part of the learn
counted, while the client was told to retry, and the retry counted the pattern
again and appended its emotives again. Now every Redis write of a learn after
its claim is one transaction, a failure puts the pattern's metadata back, a new
pattern gives back its claim, and the retry counts the learn once.

The fault here denies KATO's Redis user writes to the node's `symbols:` keys:
the learn's claim and its ClickHouse writes succeed, and Redis refuses its
statistics, as a Redis at its memory limit does for writes larger than the bytes
left.
"""

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("LEARN-121")]

JOY = {"joy": 0.5}


def _node_keys(live_stack, kb_id: str) -> set[str]:
    """The node's Redis keys, without stored predictions (an observe writes those)."""
    return {k for k in live_stack.redis().scan_iter(f"{kb_id}:*", count=1000) if ":prediction:" not in k}


def _int(live_stack, key: str) -> int:
    value = live_stack.redis().get(key)
    return int(value) if value is not None else 0


def _emotives(live_stack, kb_id: str, name: str) -> list:
    row = live_stack.metadata_row(kb_id, name)
    return (row or {}).get("emotives") or []


def _observe_ab(session):
    assert session.observe(["a"], emotives=JOY).status_code == 200
    assert session.observe(["b"]).status_code == 200


def test_a_new_pattern_whose_learn_redis_refuses_is_learned_once_on_retry(live_stack, faults):
    s = live_stack.session(new_node("test_learn121"))
    _observe_ab(s)
    keys_before = _node_keys(live_stack, s.kb_id)

    with faults.redis_deny_writes(f"{s.kb_id}:symbols:"):
        refused = s.learn()
    after_refusal = _node_keys(live_stack, s.kb_id) - keys_before

    retried = s.learn()
    assert retried.status_code == 200, retried.text
    name = retried.json()["pattern_name"].removeprefix("PTRN|")

    problems = []
    if refused.status_code != 503:
        problems.append(f"the refused learn answered {refused.status_code}: {refused.text[:160]}")
    if after_refusal:
        problems.append(f"the refused learn left {sorted(k.split(':', 1)[1] for k in after_refusal)} in Redis")
    frequency = live_stack.frequency(s.kb_id, name)
    if frequency != 1:
        problems.append(f"after the retry the pattern's frequency is {frequency}, not 1")
    unique = _int(live_stack, f"{s.kb_id}:global:total_unique_patterns")
    if unique != 1:
        problems.append(f"total_unique_patterns is {unique}, not 1")
    emotives = _emotives(live_stack, s.kb_id, name)
    if len(emotives) != 1:
        problems.append(f"the pattern holds {len(emotives)} emotives entries, not 1: {emotives}")
    expect_fixed("LEARN-121", not problems, "; ".join(problems))
    assert live_stack.count("patterns_data", s.kb_id, name) == 1


def test_a_relearn_redis_refuses_counts_once_on_retry(live_stack, faults):
    s = live_stack.session(new_node("test_learn121"))
    _observe_ab(s)
    first = s.learn()
    assert first.status_code == 200, first.text
    name = first.json()["pattern_name"].removeprefix("PTRN|")
    total_before = _int(live_stack, f"{s.kb_id}:global:total_pattern_frequencies")

    _observe_ab(s)
    with faults.redis_deny_writes(f"{s.kb_id}:symbols:"):
        refused = s.learn()
    state_after_refusal = (live_stack.frequency(s.kb_id, name), len(_emotives(live_stack, s.kb_id, name)),
                           _int(live_stack, f"{s.kb_id}:global:total_pattern_frequencies"))

    retried = s.learn()
    assert retried.status_code == 200, retried.text

    problems = []
    if refused.status_code != 503:
        problems.append(f"the refused re-learn answered {refused.status_code}: {refused.text[:160]}")
    if state_after_refusal != (1, 1, total_before):
        problems.append("after the refused re-learn (frequency, emotives entries, total frequencies) were "
                        f"{state_after_refusal}, not {(1, 1, total_before)}")
    after_retry = (live_stack.frequency(s.kb_id, name), len(_emotives(live_stack, s.kb_id, name)),
                   _int(live_stack, f"{s.kb_id}:global:total_pattern_frequencies"))
    if after_retry != (2, 2, total_before + 1):
        problems.append(f"after the retry they were {after_retry}, not {(2, 2, total_before + 1)}")
    expect_fixed("LEARN-121", not problems, "; ".join(problems))


def test_a_learn_on_a_redis_at_its_limit_is_all_or_nothing(live_stack, faults):
    """At its exact limit Redis takes small writes and refuses larger ones."""
    s = live_stack.session(new_node("test_learn121"))
    _observe_ab(s)
    keys_before = _node_keys(live_stack, s.kb_id)
    with faults.redis_full(at_the_edge=True):
        resp = s.learn()
    gained = _node_keys(live_stack, s.kb_id) - keys_before
    if resp.status_code == 200:
        name = resp.json()["pattern_name"].removeprefix("PTRN|")
        assert live_stack.frequency(s.kb_id, name) == 1
        assert _int(live_stack, f"{s.kb_id}:global:total_unique_patterns") == 1
    else:
        expect_fixed("LEARN-121", resp.status_code == 503 and not gained,
                     f"a learn on a Redis at its limit answered {resp.status_code} and left "
                     f"{sorted(k.split(':', 1)[1] for k in gained)} in Redis")


def test_a_learn_without_faults_counts_once(live_stack):
    s = live_stack.session(new_node("test_learn121"))
    _observe_ab(s)
    learned = s.learn()
    assert learned.status_code == 200, learned.text
    name = learned.json()["pattern_name"].removeprefix("PTRN|")
    assert live_stack.frequency(s.kb_id, name) == 1
    assert len(_emotives(live_stack, s.kb_id, name)) == 1
    assert live_stack.redis().hget(f"{s.kb_id}:symbols:pmf", "a") == "1"
    assert float(live_stack.redis().hget(f"{s.kb_id}:affinity:a", "joy")) == pytest.approx(0.5)
