"""A node that learns through a gate, against the node that learns everything.

    python -m benchmarks.variation_learning.feedback OUT.json [--patterns 300] [--noise 5] [--seed N]
                                                              [--arms a,b,...] [--jobs 2]

One stream of noisy occurrences of a generated library (stream.py), learned in
order by each arm. Then every arm's node answers the same next-event queries. A
query is right when the top entry of `future_potentials` is the event that
followed in the clean library pattern.

    all                        every sequence is its own pattern: KATO as it learns today
    oracle                     the clean library pattern of each occurrence is learned instead
    count:<value>:<t>          gate fires -> the sequence is not stored; the chosen pattern is learned once more
    drop:<value>:<t>           gate fires -> the sequence is not stored and nothing is counted
    cleanfirst_count:...       as count, on a stream whose first occurrence of each library pattern is the clean one
    variation:<value>:<t>      gate fires -> the sequence is kept as a variation of the chosen pattern

`<value>` is a gate value of gates.py and `<t>` its threshold: a number up to 1
for every value but `good_odds`, which is in bits. A `count` arm can carry
guards, written after the mode: `count+end:...`, `count+wrong:...`,
`count+end+wrong:...` (guard.py says what each protects). `learn_stream` and
`learn_one` take `bounded`: the gate is then asked only about the patterns that
could reach its threshold (gates.reach), which changes what a gate pass matches
and not what it decides.

In a `variation`
arm the gate is asked against **protos** only: the patterns that are not
themselves variations. A variation keeps its own name, frequency and share of
the node's counts, so the node holds exactly what `all` holds and answers as
`all` does. What changes is how its content could be stored: a variation as a
delta from its proto (delta.py). For those arms the result also holds

    the size of every variation as a delta, from both alignments, each rebuilt and checked by name
    the same sizes with another member of the family as the base: first learned, most learned, medoid
    what a prediction would have to read and match, today and through the protos (selection_report)
    the ensemble's sums taken family by family, against KATO's flat sums

A result holds counts and no times, so the same arguments give the same file.
"""

from __future__ import annotations

import argparse
import functools
import json
import math
import sys
from collections import Counter
from multiprocessing import Pool

from benchmarks.variation_learning import delta, gates, real, stream
from benchmarks.variation_learning.node import Node
from kato.filters.recall_bounds import compute_recall_bound

SEED = 20261228
QUERIES = 400
RECALL = 0.1
SELECTION_RECALLS = (0.1, 0.3)
TWO_LEVEL_QUERIES = 100

ARMS = (
    'all', 'oracle',
    'count:evidence_ratio:0.5', 'count:evidence_ratio:0.65', 'count:evidence_ratio:0.8',
    'count:information_coverage:0.8', 'count:information_coverage:0.9',
    'count:similarity:0.8', 'count:similarity:0.9',
    'count:one_minus_chance:0.8', 'count:bayesian_posterior:0.8', 'count:good_odds:32',
    'count:evidence_ratio_whole:0.65',
    'drop:evidence_ratio:0.65',
    'cleanfirst_count:evidence_ratio:0.65',
    'variation:evidence_ratio:0.5', 'variation:evidence_ratio:0.65', 'variation:evidence_ratio:0.8',
    'variation:evidence_ratio_whole:0.5', 'variation:evidence_ratio_whole:0.65',
)


# On real data: no arm that needs the generator's clean patterns, and both shares as the gate.
REAL_ARMS = (
    'all',
    'count:similarity:0.8', 'count:similarity:0.9',
    'count:evidence_ratio_whole:0.5', 'count:evidence_ratio_whole:0.65',
    'count:good_odds:32',
    'drop:similarity:0.9',
    'variation:similarity:0.8', 'variation:evidence_ratio_whole:0.65',
)


def sign_test(gained: int, lost: int) -> float:
    """Exact two-sided sign test on the queries only one of two nodes gets right."""
    n = gained + lost
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(gained, lost) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def top_answer(scores):
    return scores.future_potentials[0]['next_event'] if scores and scores.future_potentials else None


class Learned:
    """What one arm's learning left: the node, and for a variation arm its families."""

    def __init__(self) -> None:
        self.node = Node()
        self.owner: dict[str, str] = {}             # variation name -> proto name
        self.family: dict[str, list[str]] = {}      # proto name -> its variations, in learn order
        self.protos: list[str] = []                 # in learn order
        self.first_source: dict[str, int] = {}      # stored name -> library index that first produced it
        self.gate_queries = 0
        self.fires = 0
        self.fires_to_true_variant = 0
        self.repeats_of_protos = 0                  # learns of a sequence the node holds, found by its name
        self.repeats_of_variations = 0
        self.kept_by_end = 0                        # learns a guard stored, which the gate alone would not have
        self.kept_by_wrong = 0
        # Sums over the gate's matching passes, counted when a learn is `bounded`: the patterns asked about,
        # those KATO's recall bound would return for a prediction, and those within the gate's reach.
        self.rows_asked = 0
        self.rows_under_recall = 0
        self.rows_in_reach = 0


# A guard is written after the mode: `count+end:similarity:0.8`. It keeps a gate from firing.
#   end      only a stored pattern that ends in the sequence's last event can take the sequence
#   wrong    a sequence is stored when the node, asked with the events before its last one, does not answer
#            with that last event
GUARDS = ('end', 'wrong')


def parse_arm(arm: str) -> tuple:
    """(mode, guards, gate value or None, threshold or None) of an arm's name."""
    parts = arm.split(':')
    mode, *guards = parts[0].split('+')
    unknown = [guard for guard in guards if guard not in GUARDS]
    if unknown:
        raise ValueError(f"unknown guard {unknown[0]!r}: one of {', '.join(GUARDS)}")
    return mode, tuple(guards), parts[1] if len(parts) > 1 else None, float(parts[2]) if len(parts) > 2 else None


def within_reach(out: Learned, key: str, threshold: float, sequence, names):
    """The patterns among `names` (every pattern of the node when None) that could reach the gate's threshold.

    gates.reach says why none of the others can. The sums of `out` are added to.
    """
    node = out.node
    state = [symbol for event in sequence for symbol in sorted(event)]
    names = list(node.data) if names is None else names
    in_state, length = set(state), len(state)
    test = gates.reach(key, threshold, state, node.stats())
    recall = compute_recall_bound(state, RECALL, True)
    kept = []
    for name in names:
        flat = node.flat[name]
        shared = sum(1 for token in flat if token in in_state)
        out.rows_under_recall += gates.passes(recall, shared, len(flat), length)
        if test is None or test(len(flat), shared):
            kept.append(name)
    out.rows_asked += len(names)
    out.rows_in_reach += len(kept)
    return kept


def learn_one(out: Learned, mode: str, guards: tuple, key, threshold, index, sequence, made=None,
              store: bool = False, bounded: bool = False) -> None:
    """One learn of `sequence`, as an arm of `mode` does it.

    `store` keeps the sequence whatever the gate says. `bounded` asks the gate only about the patterns within
    its reach (within_reach), which changes what a learn costs and not what it decides.
    """
    node = out.node
    if mode == 'oracle':
        node.learn([list(event) for event in made.patterns[index]])
        return
    name = node.name_of(sequence)
    if mode == 'all' or store or name in node.data:
        if name not in node.data:
            out.first_source[name] = index
            out.protos.append(name)
        elif name in out.owner:
            out.repeats_of_variations += 1
        else:
            out.repeats_of_protos += 1
        node.learn(sequence)
        return
    out.gate_queries += 1
    asked = out.protos if mode == 'variation' else None
    if bounded:
        asked = within_reach(out, key, threshold, sequence, asked)
    predictions, scores, stats, state = node.predict(sequence, recall=RECALL, names=asked)
    target = gates.choose(predictions, scores, stats, state, key, threshold)
    if target is not None and 'end' in guards:
        last = sorted(sequence[-1])
        target = gates.choose(predictions, scores, stats, state, key, threshold,
                              allowed=lambda prediction: prediction['sequence'][-1] == last)
        out.kept_by_end += target is None
    if target is not None and 'wrong' in guards and len(sequence) > 1 \
            and top_answer(node.predict(sequence[:-1], recall=RECALL)[1]) != sorted(sequence[-1]):
        out.kept_by_wrong += 1
        target = None
    if target is None:
        out.first_source[node.learn(sequence)] = index
        out.protos.append(name)
        return
    out.fires += 1
    out.fires_to_true_variant += index is not None and out.first_source[target] == index
    if mode == 'count':
        node.relearn(target)
    elif mode == 'variation':
        out.first_source[node.learn(sequence)] = index
        out.owner[name] = target
        out.family.setdefault(target, []).append(name)
    # mode 'drop': the sequence is gone


def learn_stream(arm: str, made, occurrences, bounded: bool = False) -> Learned:
    """Learn the stream as `arm` does.

    `occurrences` is [(library index, events)]. Real data has no library: its
    index is None, `made` is None, and the two arms that need the clean library
    pattern (`oracle`, `cleanfirst_count`) cannot run on it. `bounded` is
    learn_one's.
    """
    mode, guards, key, threshold = parse_arm(arm)
    if made is None and mode in ('oracle', 'cleanfirst_count'):
        raise ValueError(f"{mode} needs the generator's clean patterns, which real data does not have")
    if mode == 'cleanfirst_count':
        occurrences, mode = stream.clean_first(made, occurrences), 'count'
    out = Learned()
    for index, sequence in occurrences:
        learn_one(out, mode, guards, key, threshold, index, sequence, made, bounded=bounded)
    return out


@functools.lru_cache(maxsize=4)
def source_of(spec: tuple, query_count: int) -> tuple:
    """(library or None, occurrences, queries) for ('generated', seed, patterns, noise percent) or
    ('real', data set, data folder, kato-tutorials folder or None, most sequences to learn)."""
    if spec[0] == 'generated':
        _kind, seed, patterns, noise_percent = spec
        made = stream.library(seed, patterns)
        return (made, stream.noisy_stream(made, seed, noise_percent),
                stream.queries(made, seed, query_count, noise_percent))
    _kind, key, data, tutorials, learn_cap = spec
    source = real.load(key, data, tutorials, learn_cap, query_count)
    return None, [(None, sequence) for sequence in source.learn], source.queries


def run_arm(job) -> dict:
    arm, spec, query_count = job
    made, occurrences, queries = source_of(spec, query_count)
    learned = learn_stream(arm, made, occurrences)
    node = learned.node

    answers, candidates = [], 0
    for stm, _truth in queries:
        predictions, scores, _, _ = node.predict(stm, recall=RECALL)
        answers.append(top_answer(scores))
        candidates += len(predictions)
    result = {
        'arm': arm, 'learns': len(occurrences), 'gate_queries': learned.gate_queries,
        'fires': learned.fires,
        'fires_to_true_variant': learned.fires_to_true_variant if made is not None else None,
        'patterns': len(node.data), 'stored_symbols': sum(len(node.flat[name]) for name in node.data),
        'right': sum(got == truth for got, (_stm, truth) in zip(answers, queries, strict=True)),
        'candidates_each': candidates / len(queries),
        'answers': answers,
    }
    if arm.startswith('variation'):
        result.update(variation_report(learned, queries))
    return result


# ---------------------------------------------------------------------------------- variation arms

def variation_report(learned: Learned, queries) -> dict:
    node, owner, family, protos = learned.node, learned.owner, learned.family, learned.protos
    sizes = sorted((len(members) for members in family.values()), reverse=True)
    out = {'protos': len(protos), 'variations': len(owner), 'families_with_variations': len(family),
           'largest_family': sizes[0] if sizes else 0, 'family_sizes_top10': sizes[:10],
           'protos_without_variations': len(protos) - len(family)}

    # Every variation as a delta from its proto, from both alignments, rebuilt and checked by name.
    whole_json = whole_symbols = 0
    deltas = {alignment: [0, 0, 0] for alignment in delta.ALIGNMENTS}    # json bytes, splices, symbols written
    contiguous = 0
    for name, proto in owner.items():
        whole_json += delta.json_bytes(node.data[name])
        whole_symbols += len(node.flat[name])
        for alignment in delta.ALIGNMENTS:
            made = delta.make(node.data[proto], node.data[name], alignment)
            if node.name_of(delta.apply(node.data[proto], made)) != name:
                raise AssertionError(f"the {alignment} delta of {name} does not rebuild it")
            splices, symbols = delta.cost(made)
            deltas[alignment][0] += delta.json_bytes(made)
            deltas[alignment][1] += splices
            deltas[alignment][2] += symbols
        a, b = node.flat[proto], node.flat[name]
        if len(b) < len(a) and any(a[i:i + len(b)] == b for i in range(len(a) - len(b) + 1)):
            contiguous += 1
    out['variations_whole_json_bytes'] = whole_json
    out['variations_whole_symbols'] = whole_symbols
    out['delta'] = {alignment: {'json_bytes': v[0], 'splices': v[1], 'symbols_written': v[2]}
                    for alignment, v in deltas.items()}
    out['protos_json_bytes'] = sum(delta.json_bytes(node.data[name]) for name in protos)
    out['protos_symbols'] = sum(len(node.flat[name]) for name in protos)
    out['variations_that_are_a_contiguous_part_of_their_proto'] = contiguous

    # Which member should the deltas be taken from? The first learned, the most learned, or the medoid.
    bases = {'first_learned': 0, 'most_learned': 0, 'medoid': 0}
    for proto, members in family.items():
        group = [proto] + members
        order = {name: position for position, name in enumerate(group)}
        flats = {name: delta.items(node.data[name]) for name in group}

        def total(base, group=group, flats=flats):
            return sum(delta.json_bytes(delta.from_lcs(flats[base], flats[name])) for name in group if name != base)

        most = max(group, key=lambda name: (node.freq[name], -order[name]))
        apart = {base: sum(delta.distance(flats[base], flats[name]) for name in group) for base in group}
        medoid = min(group, key=lambda name: (apart[name], order[name]))
        bases['first_learned'] += total(proto)
        bases['most_learned'] += total(most)
        bases['medoid'] += total(medoid)
    out['delta_json_bytes_by_base'] = bases

    out['selection'] = {str(recall): selection_report(learned, queries, recall) for recall in SELECTION_RECALLS}
    out['two_level_sum_max_abs_difference'] = two_level_sums(learned, queries[:TWO_LEVEL_QUERIES])
    return out


def selection_report(learned: Learned, queries, recall: float) -> dict:
    """What a prediction has to read and match, today and with families, at one recall threshold.

    today          rows KATO's recall bound returns (kato.filters.recall_bounds), then the candidates
                   the matcher keeps: each candidate costs one pass of the matcher
    family bound   the same bound taken over a whole family (its shortest and longest member, and each
                   symbol's highest count in a member): a family is opened unless no member can pass.
                   Recall-safe: no pattern the matcher keeps is left out, which is checked on every query
    proto-gated    a family is opened only when its proto is itself a candidate. Not recall-safe
    """
    node, owner, family, protos = learned.node, learned.owner, learned.family, learned.protos
    members_of = {proto: [proto] + family.get(proto, []) for proto in protos}
    family_stats = {}
    for proto, group in members_of.items():
        highest: Counter = Counter()
        for name in group:
            for symbol, n in Counter(node.flat[name]).items():
                if n > highest[symbol]:
                    highest[symbol] = n
        lengths = [len(node.flat[name]) for name in group]
        family_stats[proto] = (min(lengths), max(lengths), highest)

    sums: Counter = Counter()
    gated_differs = gated_right = full_right = 0
    for stm, truth in queries:
        state = [symbol for event in stm for symbol in sorted(event)]
        bound = compute_recall_bound(state, recall, True)
        state_set = set(state)
        length = len(state)

        def passes(tokens_in_state, pattern_length, bound=bound, length=length):
            return (bound.min_length <= pattern_length <= bound.max_length
                    and 2 * tokens_in_state * bound.den >= bound.num * (pattern_length + length))

        rows_today = sum(1 for name in node.data
                         if passes(sum(1 for token in node.flat[name] if token in state_set), len(node.flat[name])))
        opened = []
        for proto, (shortest, longest, highest) in family_stats.items():
            most_in_state = sum(highest[symbol] for symbol in state_set)
            if (longest >= bound.min_length and shortest <= bound.max_length
                    and 2 * most_in_state * bound.den >= bound.num * (shortest + length)):
                opened.append(proto)
        covered = {name for proto in opened for name in members_of[proto]}

        predictions, scores, _, _ = node.predict(stm, recall=recall)
        if not {p['name'] for p in predictions} <= covered:
            raise AssertionError("the family bound dropped a pattern the matcher keeps")
        full_answer = top_answer(scores)
        full_right += full_answer == truth
        sums['rows_today'] += rows_today
        sums['candidates'] += len(predictions)
        sums['candidates_that_are_protos'] += sum(1 for p in predictions if p['name'] not in owner)
        sums['family_bound_proto_rows'] += len(opened)
        sums['family_bound_variation_rows'] += len(covered) - len(opened)

        # proto-gated: only the families whose proto is itself a candidate
        proto_names = {p['name'] for p in predictions if p['name'] not in owner}
        kept = [p for p in predictions if owner.get(p['name'], p['name']) in proto_names]
        sums['proto_gated_variation_rows'] += sum(len(family.get(name, [])) for name in proto_names)
        sums['proto_gated_candidates'] += len(kept)
        if predictions:
            top = max(p['potential'] for p in predictions)
            weight = sum(math.exp(p['potential'] - top) for p in sorted(predictions, key=lambda p: p['name']))
            sums['weight_kept'] += sum(math.exp(p['potential'] - top)
                                       for p in sorted(kept, key=lambda p: p['name'])) / weight
        else:
            sums['weight_kept'] += 1.0
        if kept:
            # matched and scored again: the ensemble's sums are over the kept candidates only
            again, events, flat_state = node.candidates(stm, recall, names=sorted(p['name'] for p in kept))
            rescored, _ = node.score(again, events, flat_state)
            gated_answer = top_answer(rescored)
        else:
            gated_answer = None
        gated_differs += gated_answer != full_answer
        gated_right += gated_answer == truth

    report = {key: value / len(queries) for key, value in sorted(sums.items())}
    report.update({'patterns_in_node': len(node.data), 'protos_in_node': len(protos), 'queries': len(queries),
                   'right_full': full_right, 'right_proto_gated': gated_right,
                   'answers_proto_gated_differing_from_full': gated_differs})
    return report


def two_level_sums(learned: Learned, queries) -> dict:
    """The largest difference between the ensemble's sums taken family by family and KATO's flat sums."""
    node, owner = learned.node, learned.owner
    worst_future = worst_chance = 0.0
    for stm, _truth in queries:
        predictions, scores, _, _ = node.predict(stm, recall=RECALL)
        if not predictions:
            continue
        top = max(p['potential'] for p in predictions)
        groups: dict = {}
        for prediction in predictions:
            groups.setdefault(owner.get(prediction['name'], prediction['name']), []).append(prediction)
        total, events, odds = 0.0, {}, 0.0
        for proto in sorted(groups):
            weight, inner, family_odds = 0.0, {}, 0.0
            for prediction in sorted(groups[proto], key=lambda p: p['name']):
                share = math.exp(prediction['potential'] - top)
                weight += share
                family_odds += 2.0 ** prediction['good_odds']
                if prediction['future']:
                    event = tuple(prediction['future'][0])
                    inner[event] = inner.get(event, 0.0) + share
            total += weight
            odds += family_odds
            for event, share in inner.items():
                events[event] = events.get(event, 0.0) + share
        for entry in scores.future_potentials:
            worst_future = max(worst_future, abs(events[tuple(entry['next_event'])] / total - entry['probability']))
        worst_chance = max(worst_chance, abs(1.0 / (1.0 + odds) - scores.chance_posterior))
    return {'future_potentials': worst_future, 'chance_posterior': worst_chance}


# ---------------------------------------------------------------------------------- a run

def run_arms(spec: tuple, arms, queries: int, jobs: int, log) -> list:
    """Every arm on one source, each compared with `all`, which is always run."""
    arms = list(arms)
    if 'all' not in arms:
        arms.insert(0, 'all')
    runs = [(arm, spec, queries) for arm in arms]
    source_of(spec, queries)          # read once here, so that forked workers find the data already read
    results = {}
    if jobs > 1:
        with Pool(jobs) as pool:
            for result in pool.imap_unordered(run_arm, runs):
                results[result['arm']] = result
                if log:
                    log(f"{result['arm']}: {result['patterns']} patterns, {result['right']} right")
    else:
        for job in runs:
            result = run_arm(job)
            results[result['arm']] = result
            if log:
                log(f"{result['arm']}: {result['patterns']} patterns, {result['right']} right")

    truths = [truth for _stm, truth in source_of(spec, queries)[2]]
    base = results['all']['answers']
    for result in results.values():
        mine = result.pop('answers')
        gained = sum(1 for a, b, t in zip(mine, base, truths, strict=True) if a == t and b != t)
        lost = sum(1 for a, b, t in zip(mine, base, truths, strict=True) if a != t and b == t)
        result['gained'], result['lost'], result['sign_test_p'] = gained, lost, sign_test(gained, lost)
        result['answers_differing_from_all'] = sum(a != b for a, b in zip(mine, base, strict=True))
    return [results[arm] for arm in arms]


def run(patterns: int = 300, noise_percent: int = 5, seed: int = SEED, arms=ARMS, queries: int = QUERIES,
        jobs: int = 2, log=None) -> dict:
    """Every arm on one generated stream."""
    results = run_arms(('generated', seed, patterns, noise_percent), arms, queries, jobs, log)
    return {'experiment': 'feedback', 'seed': seed, 'library_patterns': patterns, 'noise_percent': noise_percent,
            'queries': queries, 'learns': results[0]['learns'], 'recall_threshold': RECALL, 'arms': results}


def run_real(key: str, data, tutorials=None, learn_cap: int = 1500, queries: int = 200, arms=REAL_ARMS,
             jobs: int = 2, log=None) -> dict:
    """Every arm on one real data set (real.py). The queries are held-out next events."""
    spec = ('real', key, str(data), None if tutorials is None else str(tutorials), learn_cap)
    results = run_arms(spec, arms, queries, jobs, log)
    return {'experiment': 'feedback', 'source': key, 'learn_cap': learn_cap, 'queries': len(source_of(spec, queries)[2]),
            'learns': results[0]['learns'], 'recall_threshold': RECALL, 'arms': results}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('out')
    parser.add_argument('--patterns', type=int, default=300)
    parser.add_argument('--noise', type=int, default=5)
    parser.add_argument('--seed', type=int, default=SEED)
    parser.add_argument('--queries', type=int, default=None, help="400 on generated data, 200 on a real data set")
    parser.add_argument('--arms', default=None)
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--source', default=None, help="a real data set of real.py, in place of a generated stream")
    parser.add_argument('--data', default=None, help="the folder that holds one folder of downloads for each data set")
    parser.add_argument('--tutorials', default=None, help="a checkout of kato-tutorials, for credit and churn")
    parser.add_argument('--learn', type=int, default=1500, help="most sequences to learn from a real data set")
    arguments = parser.parse_args(argv)

    def log(line: str) -> None:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()

    if arguments.source:
        result = run_real(arguments.source, arguments.data, arguments.tutorials, arguments.learn,
                          arguments.queries or 200, (arguments.arms or ','.join(REAL_ARMS)).split(','),
                          arguments.jobs, log)
    else:
        result = run(arguments.patterns, arguments.noise, arguments.seed,
                     (arguments.arms or ','.join(ARMS)).split(','), arguments.queries or QUERIES,
                     arguments.jobs, log)
    with open(arguments.out, 'w') as out:
        json.dump(result, out, indent=1)
        out.write('\n')


if __name__ == '__main__':
    main()
