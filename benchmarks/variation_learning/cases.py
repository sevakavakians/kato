"""Controlled cases: how each gate value reads known differences from one learned pattern.

    python -m benchmarks.variation_learning.cases OUT.json

The node holds a generated library learned as whole, clean sequences. One
learned pattern P of 20 single-symbol events is taken, and each variant of it
is presented as the short-term memory a learn would store. Every figure comes
from KATO's own matcher and `score_ensemble` (node.py).

Three things are recorded:

    rows          one kind of difference each: a replaced, dropped or inserted symbol, a
                  different ending, half of P, P shifted, P with a tail
    sweep         a block of 0 to 14 symbols of P replaced: where each value stops firing
    equal_split   a twin of P is learned and an STM both explain equally is presented:
                  what `bayesian_posterior` gives each

It also records one case where the matcher's block alignment finds fewer
matches than the longest common subsequence holds (`alignment_miss`).
"""

from __future__ import annotations

import argparse
import json

from rapidfuzz.distance import LCSseq

from benchmarks.ranking.generated import symbol_name
from benchmarks.variation_learning import gates, stream
from benchmarks.variation_learning.node import Node

SEED = 20261228
PATTERNS = 600
LENGTH = 20


def run() -> dict:
    made = stream.library(SEED, PATTERNS)
    node = Node()
    for sequence in made.learned_as_units():
        node.learn(sequence)

    # P: the most often learned pattern of exactly LENGTH events (equal counts: the lowest library index).
    counts: dict = {}
    for index in made.occurrences:
        counts[index] = counts.get(index, 0) + 1
    ranked = sorted((-counts[i], i) for i in counts if len(made.patterns[i]) == LENGTH)
    p_events = [list(event) for event in made.patterns[ranked[0][1]]]
    p_name = node.name_of(p_events)
    flat = [event[0] for event in p_events]
    in_p = set(flat)

    def fresh(rank_from: int, n: int) -> list:
        """n symbols not in P, from the given Zipf rank upward (rank 1 is the most frequent)."""
        out, rank = [], rank_from
        while len(out) < n:
            symbol = symbol_name(rank - 1)
            if symbol not in in_p and symbol not in out:
                out.append(symbol)
            rank += 1
        return out

    def replaced(positions, symbols) -> list:
        out = list(flat)
        for position, symbol in zip(positions, symbols, strict=False):
            out[position] = symbol
        return out

    def read(symbols) -> dict:
        predictions, scores, stats, state = node.predict([[s] for s in symbols])
        top = gates.top_by_odds(predictions)
        values = gates.gate_values(top, state, stats)
        return {
            'stm_symbols': len(state), 'candidates': len(predictions), 'top_is_p': top['name'] == p_name,
            'matches': values['matches'], 'missing': values['missing'], 'extras': values['extras'],
            'outside': values['outside'], 'similarity': values['similarity'],
            'bayesian_likelihood': values['W'], 'good_odds': values['G'],
            'bayesian_posterior': values['posterior'], 'one_minus_chance': 1.0 - scores.chance_posterior,
            'evidence_ratio': values['evidence_ratio'], 'evidence_ratio_whole': values['evidence_ratio_whole'],
            'odds_ratio': values['odds_ratio'],
        }

    stats = node.stats()
    described = {
        'node': {'patterns': len(node.data), 'learns': node.total_freq, 'symbols': len(node.sym_freq),
                 'symbol_occurrences': node.total_symbols,
                 # what a match earns: the least for the node's most frequent symbol, the most for one learned once
                 'match_bits_lowest': min(stats.match_bits[symbol] for symbol in node.sym_freq),
                 'match_bits_highest': max(stats.match_bits[symbol] for symbol in node.sym_freq)},
        'p': {'symbols': LENGTH, 'frequency': node.freq[p_name],
              'mean_match_bits': sum(stats.match_bits[s] for s in flat) / LENGTH},
    }
    rare = fresh(700, 20)          # symbols the node has rarely or never learned
    common = fresh(1, 12)          # its most often learned symbols
    rare_bits, common_bits = stats.match_bits[rare[0]], stats.match_bits[common[0]]
    learned = "never learned" if node.sym_freq.get(rare[0], 0) == 0 else "rarely learned"
    every_other = replaced(range(0, LENGTH, 2), rare)
    variants = [
        ('exact', "An exact copy of P (a re-learn)", list(flat)),
        ('replaced_1_rare', f"1 symbol replaced by one the node has {learned} ({rare_bits:.1f} bits)",
         replaced([9], rare)),
        ('replaced_1_common',
         f"1 symbol replaced by one of the node's most frequent symbols ({common_bits:.1f} bits)",
         replaced([9], common)),
        ('replaced_2_rare', "2 symbols replaced by rare ones", replaced([4, 14], rare)),
        ('replaced_5_rare', "5 symbols replaced by rare ones", replaced([1, 5, 9, 13, 17], rare)),
        ('replaced_every_other', "Every other symbol replaced by a rare one", every_other),
        ('dropped_1', "1 symbol dropped", flat[:9] + flat[10:]),
        ('inserted_1_rare', "1 rare symbol inserted", flat[:10] + rare[:1] + flat[10:]),
        ('last_replaced_rare', "The last symbol replaced by a rare one (a different ending)",
         flat[:LENGTH - 1] + rare[:1]),
        ('first_half', "The first half of P only", flat[:LENGTH // 2]),
        ('second_half', "The second half of P only", flat[LENGTH // 2:]),
        ('shifted_3', "P shifted by 3: its first 3 dropped, 3 rare symbols appended", flat[3:] + rare[:3]),
        ('followed_by_10', "P followed by 10 rare symbols", flat + rare[:10]),
    ]
    rows = [{'key': key, 'label': label, **read(symbols)} for key, label, symbols in variants]

    sweep = [{'replaced': k, **read(flat[:3] + rare[:k] + flat[3 + k:])} for k in range(0, 15)]

    # The matcher takes the longest block first; where a symbol repeats it can pair the wrong occurrences.
    predictions, _, _ = node.candidates([[s] for s in every_other])
    against_p = next(p for p in predictions if p['name'] == p_name)
    alignment_miss = {'case': 'replaced_every_other', 'matcher_matches': len(against_p['matches']),
                      'longest_common_subsequence': LCSseq.similarity(flat, every_other),
                      'distinct_symbols_in_p': len(in_p)}

    # Last, because it changes the node: a twin of P, learned as often, and an STM both hold.
    twin = list(flat)
    twin[15] = rare[15]
    twin_name = node.learn([[s] for s in twin], times=node.freq[p_name])
    predictions, scores, stats, state = node.predict([[s] for s in flat[:12]])
    equal_split = []
    for prediction in sorted(predictions, key=lambda p: (-p['good_odds'], p['name']))[:3]:
        values = gates.gate_values(prediction, state, stats)
        who = 'P' if prediction['name'] == p_name else ('twin' if prediction['name'] == twin_name else 'other')
        equal_split.append({'pattern': who, 'bayesian_posterior': values['posterior'],
                            'evidence_ratio': values['evidence_ratio'], 'good_odds': values['G']})

    return {
        'experiment': 'cases', 'seed': SEED, 'library_patterns': PATTERNS, **described,
        'replacement_bits': {'rare': rare_bits, 'common': common_bits},
        'rows': rows, 'sweep': sweep, 'equal_split': equal_split, 'alignment_miss': alignment_miss,
    }


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('out')
    arguments = parser.parse_args(argv)
    with open(arguments.out, 'w') as out:
        json.dump(run(), out, indent=1)
        out.write('\n')


if __name__ == '__main__':
    main()
