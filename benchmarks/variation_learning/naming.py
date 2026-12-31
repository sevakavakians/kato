"""What a learn costs under each of two names for a variation.

    python -m benchmarks.variation_learning.naming OUT.json --source hdfs --data DIR [--tutorials DIR]
                                                   [--learn 1000] [--chunk 8] [--jobs 2]

A node keeps every sequence, as a proto or as a variation of one (the
`variation` arms of feedback.py). What a variation is called decides what the
next learn of the same sequence costs:

    content       the name KATO gives every pattern today: the SHA-1 of its own events. It is known before
                  anything is matched, so a sequence the node holds is found by one lookup of its name.
    difference    the proto's name followed by the difference from the proto. It is known only after the
                  sequence has been matched against the protos, so every learn of a sequence that is not
                  itself a proto costs a matching pass. And it is the name of the sequence only as long as
                  the gate sends it to the same proto: sent elsewhere later, the same events are stored
                  again under another name.

Both namings learn the same sequences in the same order through the same gate,
each in a node of its own. A proto is named by its content in both. The counts
of one learning:

    learns                         sequences learned
    found_by_name                  learns that one lookup of a name settled, with no matching
    matching_passes                learns that matched the sequence against the protos
    records                        what the node holds at the end; protos and variations
    sequences                      distinct sequences among the records
    sequences_held_more_than_once  sequences that two records or more hold
    stored_again_under_another_proto, stored_again_whole
                                   learns of a sequence the node held that added a record: the gate sent it to
                                   another proto, or to none

And three sums over the matching passes, which say what one pass has to read:

    rows_asked           the protos in the node at each pass
    rows_under_recall    those KATO's recall bound returns for a prediction at the `recall_threshold`
    rows_in_reach        those that could reach the gate's threshold (gates.reach). The gate is asked about
                         these only, which changes what a pass costs and not what it decides

Two levels are run: a data set's sequences, and the same sequences cut into
chunks of `chunk` events, which repeat far more often. A result holds counts
and no times.
"""

from __future__ import annotations

import argparse
import json
import sys
from multiprocessing import Pool

from benchmarks.variation_learning import delta, feedback, gates, hierarchy, real

NAMINGS = ('content', 'difference')
SEQUENCE_GATES = ('similarity:0.8', 'evidence_ratio_whole:0.65')       # the variation arms of feedback.REAL_ARMS
CHUNK_GATES = ('similarity:0.75', 'evidence_ratio_whole:0.5')          # the gates of the two-node experiment
SEPARATOR = '||'


def rows_of(learned: feedback.Learned) -> dict:
    return {'rows_asked': learned.rows_asked, 'rows_under_recall': learned.rows_under_recall,
            'rows_in_reach': learned.rows_in_reach}


def by_content(gate: str, sequences: list) -> dict:
    """The counts of learning `sequences` with every pattern under its content name."""
    learned = feedback.learn_stream(f'variation:{gate}', None, [(None, sequence) for sequence in sequences],
                                    bounded=True)
    node = learned.node
    return {
        'learns': len(sequences), 'found_by_name': learned.repeats_of_protos + learned.repeats_of_variations,
        'repeats_of_a_variation': learned.repeats_of_variations, 'matching_passes': learned.gate_queries,
        'stored_again_under_another_proto': 0, 'stored_again_whole': 0,
        'records': len(node.data), 'protos': len(learned.protos), 'sequences': len(node.data),
        'sequences_held_more_than_once': 0, **rows_of(learned),
    }


def by_difference(gate: str, sequences: list) -> dict:
    """The counts of learning `sequences` with a variation named by its proto's name and its difference."""
    key, threshold = gate.split(':')
    threshold = float(threshold)
    learned = feedback.Learned()                # for its node and its sums over the matching passes
    node = learned.node
    protos: list[str] = []                      # content names, in learn order
    is_proto: set[str] = set()
    holders: dict[str, int] = {}                # content name -> records that hold those events
    out = {'learns': len(sequences), 'found_by_name': 0, 'repeats_of_a_variation': 0, 'matching_passes': 0,
           'stored_again_under_another_proto': 0, 'stored_again_whole': 0}
    for sequence in sequences:
        content = node.name_of(sequence)
        if content in is_proto:
            out['found_by_name'] += 1
            node.learn(sequence)
            continue
        out['matching_passes'] += 1
        predictions, scores, stats, state = node.predict(
            sequence, recall=feedback.RECALL, names=feedback.within_reach(learned, key, threshold, sequence, protos))
        target = gates.choose(predictions, scores, stats, state, key, threshold)
        if target is None:
            # No proto takes it: it is stored whole under its content name, and is a proto from now on.
            out['stored_again_whole'] += content in holders
            node.learn(sequence)
            protos.append(content)
            is_proto.add(content)
            holders[content] = holders.get(content, 0) + 1
            continue
        made = delta.make(node.data[target], [sorted(event) for event in sequence], 'blocks')
        name = target + SEPARATOR + hierarchy.compact(made)
        if name in node.data:
            out['repeats_of_a_variation'] += 1
        else:
            out['stored_again_under_another_proto'] += content in holders
            holders[content] = holders.get(content, 0) + 1
        node.learn(sequence, name=name)
    out.update({'records': len(node.data), 'protos': len(protos), 'sequences': len(holders),
                'sequences_held_more_than_once': sum(1 for count in holders.values() if count > 1),
                **rows_of(learned)})
    return out


def run_one(job) -> tuple:
    level, gate, naming, sequences = job
    counts = by_content(gate, sequences) if naming == 'content' else by_difference(gate, sequences)
    return level, gate, naming, counts


def run(key: str, data, tutorials=None, learn_cap: int = 1000, chunk: int = 8, chunked: bool = True,
        sequence_gates=SEQUENCE_GATES, chunk_gates=CHUNK_GATES, jobs: int = 2, log=None) -> dict:
    """Both namings on one real data set of real.py: its sequences and, when `chunked`, their chunks."""
    source = real.load(key, data, tutorials, learn_cap, 0)
    levels = [('sequences', gate, source.learn) for gate in sequence_gates]
    if chunked:
        chunks = [part for sequence in source.learn for part in hierarchy.chunks_of(sequence, chunk)]
        levels += [('chunks', gate, chunks) for gate in chunk_gates]
    jobs_to_run = [(level, gate, naming, sequences) for level, gate, sequences in levels for naming in NAMINGS]
    results = {}

    def done(result: tuple) -> None:
        level, gate, naming, counts = result
        results[(level, gate, naming)] = counts
        if log:
            log(f"{level} {gate} {naming}: {counts['matching_passes']} matching passes, {counts['records']} records")

    if jobs > 1:
        with Pool(jobs) as pool:
            for result in pool.imap_unordered(run_one, jobs_to_run):
                done(result)
    else:
        for job in jobs_to_run:
            done(run_one(job))
    return {'experiment': 'naming', 'source': key, 'learn_cap': learn_cap, 'chunk': chunk,
            'recall_threshold': feedback.RECALL,
            'levels': [{'level': level, 'gate': gate, **{naming: results[(level, gate, naming)] for naming in NAMINGS}}
                       for level, gate, _sequences in levels]}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('out')
    parser.add_argument('--source', required=True)
    parser.add_argument('--data', required=True)
    parser.add_argument('--tutorials', default=None)
    parser.add_argument('--learn', type=int, default=1000)
    parser.add_argument('--chunk', type=int, default=8)
    parser.add_argument('--no-chunks', action='store_true', help="the data set's sequences only")
    parser.add_argument('--jobs', type=int, default=2)
    arguments = parser.parse_args(argv)

    def log(line: str) -> None:
        sys.stderr.write(line + '\n')
        sys.stderr.flush()

    result = run(arguments.source, arguments.data, arguments.tutorials, arguments.learn, arguments.chunk,
                 not arguments.no_chunks, jobs=arguments.jobs, log=log)
    with open(arguments.out, 'w') as out:
        json.dump(result, out, indent=1)
        out.write('\n')


if __name__ == '__main__':
    main()
