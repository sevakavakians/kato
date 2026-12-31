"""Learning goes on while the node answers: can what a gate left out be learned later?

    python -m benchmarks.variation_learning.online OUT.json --source hdfs --data DIR [--tutorials DIR]
                                                   [--learn 1000] [--stream 500] [--gates a,b] [--jobs 2]

A node first learns a data set's sequences, as in feedback.py. Then it meets
held-out sequences one at a time, in the order they come. For each one it is
first asked that sequence's query, and then it learns the sequence. So every
query is answered by a node that has not seen its sequence, and what the node
learned from the sequences before it can help.

    all                        learns every sequence: KATO as it learns today
    all/frozen                 learns nothing during the stream: what the stream is worth to a node that does
    count:<value>:<t>          learns through the gate, before and during the stream
    count:<value>:<t>/miss     as `count`, but a sequence whose query the node answered wrongly is stored
                               whatever the gate says: an application that learns when its prediction was wrong

Every arm of one gate starts from the same node. A result holds, for each arm,
whether each query was answered right, in stream order, and how many patterns
the node held before and after. It holds counts and no times.
"""

from __future__ import annotations

import argparse
import copy
import functools
import json
import sys
from multiprocessing import Pool

from benchmarks.variation_learning import feedback, guard, real

STREAM = 500
GATES = guard.GATES[:2]            # the two gates that leave out most
FOLLOWS = ('', 'miss', 'frozen')


def arms_of(gates=GATES) -> list[str]:
    """Every arm, in the order of a result: `all` and its frozen node, then two arms for each gate."""
    return ['all', 'all/frozen'] + [f'count:{gate}{follow}' for gate in gates for follow in ('', '/miss')]


@functools.lru_cache(maxsize=2)
def stream_of(key: str, data, tutorials, learn_cap: int, length: int) -> tuple:
    """(sequences to learn first, [(held-out sequence, its query STM, the event that followed)])."""
    source = real.load(key, data, tutorials, learn_cap, length)
    if key in real.TABLES:
        held = real.evenly(source.held_out, length)
    else:
        held = real.evenly([sequence for sequence in source.held_out if len(sequence) > real.STM_EVENTS], length)
    if len(held) != len(source.queries):
        raise AssertionError("a query does not belong to the sequence it is listed with")
    return source.learn, [([list(event) for event in sequence], stm, truth)
                          for sequence, (stm, truth) in zip(held, source.queries, strict=True)]


def follow(start: feedback.Learned, arm: str, stream: list) -> dict:
    """One arm through the stream, from a copy of the node its learning left."""
    base, _, rule = arm.partition('/')
    if rule not in FOLLOWS:
        raise ValueError(f"unknown rule {rule!r}: one of {', '.join(repr(name) for name in FOLLOWS)}")
    mode, guards, key, threshold = feedback.parse_arm(base)
    learned = copy.deepcopy(start)
    node = learned.node
    before, fires = len(node.data), learned.fires
    right_each, stored_on_a_miss = [], 0
    for sequence, stm, truth in stream:
        right = feedback.top_answer(node.predict(stm, recall=feedback.RECALL)[1]) == truth
        right_each.append('1' if right else '0')
        if rule == 'frozen':
            continue
        missed = rule == 'miss' and not right
        known = node.name_of(sequence) in node.data
        feedback.learn_one(learned, mode, guards, key, threshold, None, sequence, store=missed, bounded=True)
        stored_on_a_miss += missed and not known
    return {'arm': arm, 'patterns_before': before, 'patterns_after': len(node.data),
            'fires_in_the_stream': learned.fires - fires, 'stored_on_a_miss': stored_on_a_miss,
            'right': right_each.count('1'), 'right_each': ''.join(right_each)}


def run_family(job) -> list:
    """Every arm that starts from one learning: `all`, or one gate's `count`."""
    base, arms, spec = job
    first, stream = stream_of(*spec)
    start = feedback.learn_stream(base, None, [(None, sequence) for sequence in first], bounded=True)
    return [follow(start, arm, stream) for arm in arms]


def run(key: str, data, tutorials=None, learn_cap: int = 1000, length: int = STREAM, gates=GATES, jobs: int = 2,
        log=None) -> dict:
    """Every arm on one real data set of real.py."""
    spec = (key, str(data), None if tutorials is None else str(tutorials), learn_cap, length)
    families = [('all', ['all', 'all/frozen'], spec)] + [
        (f'count:{gate}', [f'count:{gate}', f'count:{gate}/miss'], spec) for gate in gates]
    first, stream = stream_of(*spec)          # read once here, so that forked workers find the data already read
    results = {}

    def done(family: list) -> None:
        for result in family:
            results[result['arm']] = result
            if log:
                log(f"{result['arm']}: {result['patterns_before']} -> {result['patterns_after']} patterns, "
                    f"{result['right']} right")

    if jobs > 1:
        with Pool(jobs) as pool:
            for family in pool.imap_unordered(run_family, families):
                done(family)
    else:
        for job in families:
            done(run_family(job))
    return {'experiment': 'online', 'source': key, 'learn_cap': learn_cap, 'learns': len(first),
            'stream': len(stream), 'recall_threshold': feedback.RECALL,
            'arms': [results[arm] for arm in arms_of(gates)]}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('out')
    parser.add_argument('--source', required=True)
    parser.add_argument('--data', required=True)
    parser.add_argument('--tutorials', default=None)
    parser.add_argument('--learn', type=int, default=1000)
    parser.add_argument('--stream', type=int, default=STREAM)
    parser.add_argument('--gates', default=','.join(GATES))
    parser.add_argument('--jobs', type=int, default=2)
    arguments = parser.parse_args(argv)

    def log(line: str) -> None:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()

    result = run(arguments.source, arguments.data, arguments.tutorials, arguments.learn, arguments.stream,
                 arguments.gates.split(','), arguments.jobs, log)
    with open(arguments.out, 'w') as out:
        json.dump(result, out, indent=1)
        out.write('\n')


if __name__ == '__main__':
    main()
