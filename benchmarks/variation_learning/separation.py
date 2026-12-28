"""Which gate value tells a true variant from a different pattern?

    python -m benchmarks.variation_learning.separation OUT.json.gz [--patterns 600] [--noise 5]

A stream of noisy occurrences of a generated library is learned in order, every
occurrence as its own pattern: KATO as it learns today. Before a new sequence
is learned it is presented as the short-term memory, and every candidate's
gate values are read (gates.py). The generator knows which library pattern
each stored pattern came from, so a candidate is a **true variant** when it
came from the same one.

One record is kept for each new sequence, with, for each gate value, the
highest value any candidate reached and whether that candidate was a true
variant. For `good_odds` in bits and for the two ensemble values
(`bayesian_posterior`, `one_minus_chance`) the candidate is the one with the
highest `good_odds`. `self_evidence` is the STM's own evidence, W_self, with
which a ratio can be read in bits again. report.py turns the records into, for
a threshold:

    fires       share of new sequences on which some candidate reaches the threshold
    precision   share of those whose candidate is a true variant
    recall      share of the new sequences that have a true variant stored and were sent to one

A sequence whose content is already stored is a plain re-learn and has no record.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys

from benchmarks.variation_learning import gates, stream
from benchmarks.variation_learning.node import Node

SEED = 20261228
RECALL = 0.1


def run(patterns: int = 600, noise_percent: int = 5, seed: int = SEED, log=None) -> dict:
    made = stream.library(seed, patterns)
    occurrences = stream.noisy_stream(made, seed, noise_percent)
    node = Node()
    source: dict = {}                 # pattern name -> library index that first produced it
    records = []
    for position, (index, sequence) in enumerate(occurrences):
        if node.name_of(sequence) in node.data:
            node.learn(sequence)
            continue
        predictions, scores, stats, state = node.predict(sequence, recall=RECALL)
        record = {'position': position, 'symbols': len(state), 'candidates': len(predictions),
                  'has_true_variant': any(source[name] == index for name in node.data)}
        if predictions:
            values = gates.read_all(predictions, state, stats)
            for key in gates.PREDICTION_VALUES:
                chosen = gates.best_of(values, key)
                record[key] = [chosen[key], source[chosen['name']] == index]
            top = max(values, key=lambda v: (v['G'], v['name']))
            true = source[top['name']] == index
            record['good_odds'] = [top['G'], true]
            record['bayesian_posterior'] = [top['posterior'], true]
            record['one_minus_chance'] = [1.0 - scores.chance_posterior, true]
            # what the candidate the ensemble values point at looks like
            record['top_odds_similarity'] = top['similarity']
            record['top_odds_evidence_ratio'] = top['evidence_ratio']
            # the STM's own evidence, which turns a ratio back into bits
            record['self_evidence'] = top['W_self']
        records.append(record)
        source[node.learn(sequence)] = index
        if log and position % 200 == 0:
            log(f"{position}/{len(occurrences)} learns, {len(node.data)} patterns")
    return {'experiment': 'separation', 'seed': seed, 'library_patterns': patterns,
            'noise_percent': noise_percent, 'recall_threshold': RECALL,
            'learns': len(occurrences), 'patterns': len(node.data), 'records': records}


def write(result: dict, path: str) -> None:
    """Compact JSON, gzipped with no file name and no time, so the same result gives the same bytes."""
    content = (json.dumps(result, separators=(',', ':')) + '\n').encode()
    with open(path, 'wb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw,
                                                compresslevel=9, mtime=0) as out:
        out.write(content)


def read(path: str) -> dict:
    with gzip.open(path, 'rb') as stored:
        return json.loads(stored.read().decode())


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('out')
    parser.add_argument('--patterns', type=int, default=600)
    parser.add_argument('--noise', type=int, default=5)
    parser.add_argument('--seed', type=int, default=SEED)
    arguments = parser.parse_args(argv)

    def log(line: str) -> None:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()

    write(run(arguments.patterns, arguments.noise, arguments.seed, log), arguments.out)


if __name__ == '__main__':
    main()
