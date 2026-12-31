"""Guards on a gate that does not store: which near copies must be kept after all?

    python -m benchmarks.variation_learning.guard OUT.json --source credit --data DIR --tutorials DIR
                                                  [--learn 1000] [--queries 200] [--arms a,b,...] [--jobs 2]

A `count` arm of feedback.py does not store a sequence its gate fires on, and
learns the chosen pattern once more. On two real data sets that cost answers.
A **guard** names sequences the gate may not leave out. Two are tried, alone
and together:

    count+end:<value>:<t>         only a stored pattern that ends in the sequence's last event can take the
                                  sequence. A near copy that ends otherwise is stored. Read from the candidates
                                  the gate already has: no further matching.
    count+wrong:<value>:<t>       before the gate may fire, the node is asked with the sequence's events up to
                                  the last one. When its top answer is not that last event, the sequence is
                                  stored. One more prediction for each learn the gate would fire on.
    count+end+wrong:<value>:<t>   both: `end` chooses the pattern, `wrong` can still store the sequence.

Both guards protect one event, the last. A row of a table is learned as its
fields and then its outcome, so there the last event is what a query asks for.
A query on a sequence asks for the event after five events anywhere in it,
which a guard on the last event does not name.

Every arm learns the same sequences and answers the same held-out queries as
in feedback.py. A result holds, for each arm, whether each query was answered
right, so that any two arms can be compared query by query. It holds counts
and no times.
"""

from __future__ import annotations

import argparse
import json
import sys
from multiprocessing import Pool

from benchmarks.variation_learning import feedback

# The three gates of feedback.REAL_ARMS that cost answers on one real data set or another.
GATES = ('similarity:0.8', 'evidence_ratio_whole:0.5', 'evidence_ratio_whole:0.65')
MODES = ('count', 'count+end', 'count+wrong', 'count+end+wrong')
ARMS = ('all',) + tuple(f'{mode}:{gate}' for gate in GATES for mode in MODES)


def unguarded(arm: str) -> str:
    """The arm with the same gate and no guard: `count+end:similarity:0.8` -> `count:similarity:0.8`."""
    mode, _guards, key, threshold = feedback.parse_arm(arm)
    return arm if key is None else f"{mode}:{arm.split(':', 1)[1]}"


def answered(node, queries) -> str:
    """One character for each query: 1 when the node's top answer is the event that followed, else 0."""
    return ''.join('1' if feedback.top_answer(node.predict(stm, recall=feedback.RECALL)[1]) == truth else '0'
                   for stm, truth in queries)


def run_arm(job) -> dict:
    arm, spec, query_count = job
    _made, occurrences, queries = feedback.source_of(spec, query_count)
    learned = feedback.learn_stream(arm, None, occurrences, bounded=True)
    node = learned.node
    right_each = answered(node, queries)
    return {
        'arm': arm, 'learns': len(occurrences), 'gate_queries': learned.gate_queries, 'fires': learned.fires,
        'kept_by_end': learned.kept_by_end, 'kept_by_wrong': learned.kept_by_wrong,
        'patterns': len(node.data), 'stored_symbols': sum(len(node.flat[name]) for name in node.data),
        'right': right_each.count('1'), 'right_each': right_each,
    }


def run(key: str, data, tutorials=None, learn_cap: int = 1000, queries: int = 200, arms=ARMS, jobs: int = 2,
        log=None) -> dict:
    """Every arm on one real data set of real.py."""
    spec = ('real', key, str(data), None if tutorials is None else str(tutorials), learn_cap)
    jobs_to_run = [(arm, spec, queries) for arm in arms]
    feedback.source_of(spec, queries)          # read once here, so that forked workers find the data already read
    results = {}

    def done(result: dict) -> None:
        results[result['arm']] = result
        if log:
            log(f"{result['arm']}: {result['patterns']} patterns, {result['right']} right")

    if jobs > 1:
        with Pool(jobs) as pool:
            for result in pool.imap_unordered(run_arm, jobs_to_run):
                done(result)
    else:
        for job in jobs_to_run:
            done(run_arm(job))
    return {'experiment': 'guard', 'source': key, 'learn_cap': learn_cap,
            'queries': len(feedback.source_of(spec, queries)[2]), 'recall_threshold': feedback.RECALL,
            'arms': [results[arm] for arm in arms]}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('out')
    parser.add_argument('--source', required=True)
    parser.add_argument('--data', required=True)
    parser.add_argument('--tutorials', default=None)
    parser.add_argument('--learn', type=int, default=1000)
    parser.add_argument('--queries', type=int, default=200)
    parser.add_argument('--arms', default=','.join(ARMS))
    parser.add_argument('--jobs', type=int, default=2)
    arguments = parser.parse_args(argv)

    def log(line: str) -> None:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()

    result = run(arguments.source, arguments.data, arguments.tutorials, arguments.learn, arguments.queries,
                 arguments.arms.split(','), arguments.jobs, log)
    with open(arguments.out, 'w') as out:
        json.dump(result, out, indent=1)
        out.write('\n')


if __name__ == '__main__':
    main()
