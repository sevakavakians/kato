"""What a prediction reads, matches and answers when a node's patterns come in families.

    python -m benchmarks.variation_learning.search OUT.json --source hdfs --data DIR [--tutorials DIR]
                                                   [--learn 1000] [--queries 200] [--gates a,b] [--jobs 2]

A node keeps every sequence, as a proto or as a variation of one (the
`variation` arms of feedback.py). Stored as a difference in its proto's record,
a variation is no row of its own: a prediction reaches it through its proto or
not at all. Each **path** is one way to do that, and all of them answer the
same held-out queries on the same node:

    flat             every pattern is a row, read and matched: KATO today
    bound            the protos are read. A variation is rebuilt and matched when its proto's longest common
                     subsequence with the STM, plus the symbols its difference adds, could reach the recall
                     threshold. No candidate is lost, which is checked on every query, so the ensemble and
                     the answer are `flat`'s
    gated            the protos are read and matched. The variations of every proto that is a candidate are
                     rebuilt and matched
    top5, top1       as `gated` for the five, or the one, highest-ranked protos only. Every other family is
                     its proto, with the frequency of the whole family
    protos           only protos are matched, each with the frequency of its whole family
    protos+futures   as `protos`, and each proto's share of the next event is divided among the next events
                     of its family's members by their frequencies. A member's next event is the one that
                     follows the proto's past and present in that member (next_event). The STM is matched
                     against the protos only

For each path, at each recall threshold: the queries answered right, the
answers that differ from `flat`'s, and three sums over the queries.

    read        rows read from the store: patterns that pass KATO's recall bound for `flat`, protos for the rest
    rebuilt     variations rebuilt from their difference and handed to the matcher
    ensemble    predictions in the ensemble the answer was read from

`read + rebuilt` is how many patterns the matcher was given. A result holds
counts and no times.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from multiprocessing import Pool

from rapidfuzz.distance import LCSseq

from benchmarks.variation_learning import delta, feedback, gates, naming
from kato.filters.recall_bounds import compute_recall_bound
from kato.informatics.prediction_metrics import Observation, score_ensemble
from kato.representations.prediction import rank_predictions

PATHS = ('flat', 'bound', 'gated', 'top5', 'top1', 'protos', 'protos+futures')
OPENED = (('top1', 1), ('top5', 5), ('gated', None))        # how many of the highest-ranked protos' families are opened
RECALLS = (0.1, 0.3)
GATES = naming.SEQUENCE_GATES


def next_event(node, name: str, seen: list):
    """The event of the pattern `name` that follows the events `seen`, or None when it has none.

    It is the first event of the `future` KATO's own matcher gives the pattern
    against `seen` as an STM, at any similarity. For a family member and the
    proto's past and present, it does not depend on the STM beyond where the
    proto's present ends, so it could be kept with the variation when it is
    learned.
    """
    predictions, _events, _state = node.candidates(seen, 0.0, names=[name])
    return tuple(predictions[0]['future'][0]) if predictions and predictions[0]['future'] else None


def scored(node, chosen: list, events: list, state: list) -> tuple:
    """(copies of the chosen predictions with their ensemble scores set, the ensemble's own scores or None).

    `chosen` is [(prediction, frequency)]. The predictions are copied, so one
    matching pass can be scored as several ensembles.
    """
    copies = []
    for prediction, frequency in chosen:
        copy = dict(prediction)
        copy['frequency'] = frequency
        copies.append(copy)
    if not copies:
        return copies, None
    stats = node.stats()
    return copies, score_ensemble(copies, Observation(events if any(events) else [state], stats), stats)


class Families:
    """A node whose patterns are protos and variations, and what a prediction needs to know of each family."""

    def __init__(self, learned: feedback.Learned) -> None:
        node = learned.node
        self.node, self.protos, self.is_proto = node, learned.protos, set(learned.protos)
        self.members = {proto: [proto] + learned.family.get(proto, []) for proto in learned.protos}
        self.frequency = {proto: sum(node.freq[name] for name in group) for proto, group in self.members.items()}
        self.difference = {name: delta.make(node.data[proto], node.data[name], 'blocks')
                           for name, proto in learned.owner.items()}
        self.added = {name: delta.cost(made)[1] for name, made in self.difference.items()}
        # For the bound of a whole family: its shortest and longest member, and each symbol's highest count in one.
        self.extent = {}
        for proto, group in self.members.items():
            highest: Counter = Counter()
            for name in group:
                for symbol, count in Counter(node.flat[name]).items():
                    if count > highest[symbol]:
                        highest[symbol] = count
            lengths = [len(node.flat[name]) for name in group]
            self.extent[proto] = (min(lengths), max(lengths), highest)
        self._following: dict = {}

    def following(self, proto: str, at: int) -> list:
        """[(next event or None, frequency)] of a family after the proto's first `at` events, in a fixed order."""
        key = (proto, at)
        if key not in self._following:
            node, counts = self.node, {}
            seen = node.data[proto][:at]
            for name in self.members[proto]:
                event = next_event(node, name, seen)
                counts[event] = counts.get(event, 0) + node.freq[name]
            self._following[key] = sorted(counts.items(), key=lambda item: (item[0] is None, item[0] or ()))
        return self._following[key]

    def family_answer(self, copies: list):
        """The most probable next event when each proto's share is divided among its family's next events."""
        if not copies:
            return None
        order = sorted(range(len(copies)), key=lambda index: copies[index]['name'])
        top = max(copy['potential'] for copy in copies)
        total = 0.0
        for index in order:
            total += math.exp(copies[index]['potential'] - top)
        events: dict = {}
        for index in order:
            copy = copies[index]
            share = math.exp(copy['potential'] - top) / total
            whole = self.frequency[copy['name']]
            for event, frequency in self.following(copy['name'], len(copy['past']) + len(copy['present'])):
                if event is not None:
                    events[event] = events.get(event, 0.0) + share * frequency / whole
        if not events:
            return None
        return list(min(events.items(), key=lambda item: (-item[1], item[0]))[0])

    def ask(self, stm: list, recall: float) -> dict:
        """{path: (answer, rows read, variations rebuilt, predictions in the ensemble)} for one query."""
        node = self.node
        flat, events, state = node.candidates(stm, recall)
        if len(state) < 2:
            raise ValueError("an STM of one symbol takes KATO's single-symbol path, which this experiment does not model")
        length, in_state = len(state), set(state)
        bound = compute_recall_bound(state, recall, True)
        rows = {name for name in node.data if gates.passes(
            bound, sum(1 for token in node.flat[name] if token in in_state), len(node.flat[name]), length)}
        candidates = {prediction['name']: prediction for prediction in flat}
        if not set(candidates) <= rows:
            raise AssertionError("KATO's recall bound dropped a pattern the matcher keeps")
        proto_rows = sum(1 for name in self.protos if name in rows)
        proto_candidates = [prediction for prediction in flat if prediction['name'] in self.is_proto]
        out = {}

        _copies, scores = scored(node, [(p, node.freq[p['name']]) for p in flat], events, state)
        out['flat'] = (feedback.top_answer(scores), len(rows), 0, len(flat))

        copies, scores = scored(node, [(p, self.frequency[p['name']]) for p in proto_candidates], events, state)
        out['protos'] = (feedback.top_answer(scores), proto_rows, 0, len(copies))
        out['protos+futures'] = (self.family_answer(copies), proto_rows, 0, len(copies))

        for path, limit in OPENED:
            best = rank_predictions(copies, 'potential', len(copies) if limit is None else limit) if copies else []
            opened = {prediction['name'] for prediction in best}
            chosen, rebuilt = [], 0
            for prediction in proto_candidates:
                name = prediction['name']
                if name not in opened:
                    chosen.append((prediction, self.frequency[name]))
                    continue
                chosen.append((prediction, node.freq[name]))
                for member in self.members[name][1:]:
                    rebuilt += 1
                    if member in candidates:
                        chosen.append((candidates[member], node.freq[member]))
            again, scores = scored(node, chosen, events, state)
            out[path] = (feedback.top_answer(scores), proto_rows, rebuilt, len(again))

        # bound: a family is read unless no member can pass, and a variation is rebuilt unless it cannot pass.
        read, rebuilt, reached = 0, 0, set()
        for proto in self.protos:
            shortest, longest, highest = self.extent[proto]
            if not (longest >= bound.min_length and shortest <= bound.max_length
                    and 2 * sum(highest[symbol] for symbol in in_state) * bound.den >= bound.num * (shortest + length)):
                continue
            read += 1
            reached.add(proto)
            group = self.members[proto]
            if len(group) == 1:
                continue
            common = LCSseq.similarity(node.flat[proto], state)
            for member in group[1:]:
                if not 2.0 * (common + self.added[member]) / (len(node.flat[member]) + length) < recall:
                    rebuilt += 1
                    reached.add(member)
        if not set(candidates) <= reached:
            raise AssertionError("the bound through the protos dropped a pattern the matcher keeps")
        out['bound'] = (out['flat'][0], read, rebuilt, len(flat))
        return out


def run_gate(job) -> dict:
    gate, spec, query_count, recalls = job
    _made, occurrences, queries = feedback.source_of(spec, query_count)
    learned = feedback.learn_stream(f'variation:{gate}', None, occurrences, bounded=True)
    families = Families(learned)
    sizes = sorted((len(group) - 1 for group in families.members.values()), reverse=True)
    out = {'gate': gate, 'patterns': len(learned.node.data), 'protos': len(learned.protos),
           'variations': len(learned.owner), 'largest_family': sizes[0] if sizes else 0, 'recalls': []}
    for recall in recalls:
        tally = {path: {'right_each': [], 'differs_from_flat': 0, 'read': 0, 'rebuilt': 0, 'ensemble': 0}
                 for path in PATHS}
        for stm, truth in queries:
            asked = families.ask(stm, recall)
            for path in PATHS:
                answer, read, rebuilt, ensemble = asked[path]
                count = tally[path]
                count['right_each'].append('1' if answer == truth else '0')
                count['differs_from_flat'] += answer != asked['flat'][0]
                count['read'] += read
                count['rebuilt'] += rebuilt
                count['ensemble'] += ensemble
        out['recalls'].append({'recall_threshold': recall, 'paths': [
            {'path': path, 'right': tally[path]['right_each'].count('1'),
             **{name: tally[path][name] for name in ('differs_from_flat', 'read', 'rebuilt', 'ensemble')},
             'right_each': ''.join(tally[path]['right_each'])} for path in PATHS]})
    return out


def run(key: str, data, tutorials=None, learn_cap: int = 1000, queries: int = 200, gates=GATES, recalls=RECALLS,
        jobs: int = 2, log=None) -> dict:
    """Every path on one real data set of real.py, for each gate the node's families were formed through."""
    spec = ('real', key, str(data), None if tutorials is None else str(tutorials), learn_cap)
    asked = feedback.source_of(spec, queries)[2]      # read once here, so that forked workers find the data already read
    jobs_to_run = [(gate, spec, queries, tuple(recalls)) for gate in gates]
    results = {}

    def done(result: dict) -> None:
        results[result['gate']] = result
        if log:
            first = {path['path']: path for path in result['recalls'][0]['paths']}
            log(f"{result['gate']}: {result['protos']} protos + {result['variations']} variations; right: "
                + ', '.join(f"{path} {first[path]['right']}" for path in PATHS))

    if jobs > 1:
        with Pool(jobs) as pool:
            for result in pool.imap_unordered(run_gate, jobs_to_run):
                done(result)
    else:
        for job in jobs_to_run:
            done(run_gate(job))
    return {'experiment': 'search', 'source': key, 'learn_cap': learn_cap, 'queries': len(asked),
            'gates': [results[gate] for gate in gates]}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('out')
    parser.add_argument('--source', required=True)
    parser.add_argument('--data', required=True)
    parser.add_argument('--tutorials', default=None)
    parser.add_argument('--learn', type=int, default=1000)
    parser.add_argument('--queries', type=int, default=200)
    parser.add_argument('--gates', default=','.join(GATES))
    parser.add_argument('--jobs', type=int, default=2)
    arguments = parser.parse_args(argv)

    def log(line: str) -> None:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()

    result = run(arguments.source, arguments.data, arguments.tutorials, arguments.learn, arguments.queries,
                 arguments.gates.split(','), jobs=arguments.jobs, log=log)
    with open(arguments.out, 'w') as out:
        json.dump(result, out, indent=1)
        out.write('\n')


if __name__ == '__main__':
    main()
