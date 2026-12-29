"""The same sequences in two orders: does what a node holds depend on the order it learned in?

    python -m benchmarks.variation_learning.order OUT.json --source hdfs --data DIR
                                                  [--tutorials DIR] [--learn 1000] [--queries 200] [--arms ...]

Each arm learns a data set's sequences in the order they come, and again in
the reverse order. A node that keeps every sequence under its own name holds
the same patterns with the same frequencies both times: `all`, and the
`variation` arms. An arm that does not store a sequence its gate fires on keeps
whichever member of a family it met first, so its two nodes differ. The result
says by how much:

    patterns                     in each order, and under the same name in both
    same_frequency               of those in both, the ones learned equally often
    identical                    the same names with the same frequencies
    right, answers_differing     the data set's queries, asked of both nodes
    protos                       for a variation arm: in each order, and in both

A result holds counts and no times.
"""

from __future__ import annotations

import argparse
import json
import sys

from benchmarks.variation_learning import feedback, real

ARMS = ('all', 'count:similarity:0.9', 'count:evidence_ratio_whole:0.65', 'variation:similarity:0.8')


def compare(arm: str, sequences: list, queries: list) -> dict:
    """One arm on `sequences` forwards and backwards."""
    forward = feedback.learn_stream(arm, None, [(None, sequence) for sequence in sequences])
    backward = feedback.learn_stream(arm, None, [(None, sequence) for sequence in reversed(sequences)])
    one, other = forward.node, backward.node
    both = sorted(set(one.data) & set(other.data))
    answers = [[feedback.top_answer(node.predict(stm, recall=feedback.RECALL)[1]) for stm, _truth in queries]
               for node in (one, other)]
    out = {
        'arm': arm, 'learns': len(sequences), 'queries': len(queries),
        'patterns': [len(one.data), len(other.data)], 'patterns_in_both': len(both),
        'same_frequency': sum(1 for name in both if one.freq[name] == other.freq[name]),
        'identical': set(one.data) == set(other.data) and all(one.freq[name] == other.freq[name] for name in both),
        'right': [sum(got == truth for got, (_stm, truth) in zip(given, queries, strict=True)) for given in answers],
        'answers_differing': sum(1 for first, second in zip(*answers, strict=True) if first != second),
    }
    if arm.startswith('variation'):
        out['protos'] = [len(forward.protos), len(backward.protos)]
        out['protos_in_both'] = len(set(forward.protos) & set(backward.protos))
    return out


def run(key: str, data, tutorials=None, learn_cap: int = 1000, queries: int = 200, arms=ARMS, log=None) -> dict:
    """Every arm on one real data set of real.py, in both orders."""
    source = real.load(key, data, tutorials, learn_cap, queries)
    out = []
    for arm in arms:
        out.append(compare(arm, source.learn, source.queries))
        if log:
            done = out[-1]
            log(f"{arm}: {done['patterns'][0]} and {done['patterns'][1]} patterns, {done['patterns_in_both']} in both, "
                f"{done['answers_differing']} answers differ")
    return {'experiment': 'order', 'source': key, 'learn_cap': learn_cap, 'recall_threshold': feedback.RECALL,
            'arms': out}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('out')
    parser.add_argument('--source', required=True)
    parser.add_argument('--data', required=True)
    parser.add_argument('--tutorials', default=None)
    parser.add_argument('--learn', type=int, default=1000)
    parser.add_argument('--queries', type=int, default=200)
    parser.add_argument('--arms', default=','.join(ARMS))
    arguments = parser.parse_args(argv)

    def log(line: str) -> None:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()

    result = run(arguments.source, arguments.data, arguments.tutorials, arguments.learn, arguments.queries,
                 arguments.arms.split(','), log)
    with open(arguments.out, 'w') as out:
        json.dump(result, out, indent=1)
        out.write('\n')


if __name__ == '__main__':
    main()
