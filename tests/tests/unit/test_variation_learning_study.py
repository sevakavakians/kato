"""The study of gated learning and variation patterns (benchmarks/variation_learning).

Its node, its gate values, its deltas, its experiments and the notes built from
its result files. Everything here runs in process on KATO's own matcher and
scores: no service is asked, and nothing in kato/ is changed by the study.
"""

import gzip
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

import kato  # noqa: E402
from benchmarks.ranking import datasets  # noqa: E402
from benchmarks.ranking.generated import Rng  # noqa: E402
from benchmarks.variation_learning import (  # noqa: E402
    cases,
    delta,
    feedback,
    gates,
    guard,
    hierarchy,
    layout,
    naming,
    online,
    order,
    real,
    report,
    report_design,
    run,
    search,
    separation,
    stream,
)
from benchmarks.variation_learning.node import Node, count  # noqa: E402
from kato.informatics.extractor import SequenceMatcher  # noqa: E402
from kato.informatics.prediction_metrics import PENALTY_BITS  # noqa: E402
from kato.representations.pattern import Pattern  # noqa: E402
from kato.storage.identifiers import PATTERN_NAME_RE  # noqa: E402

SEED = 20261228
PILOT = run.PILOT
REAL = run.REAL
DESIGN = run.DESIGN
ADR = REPO / 'docs' / 'architecture-decisions' / 'ADR-003-gated-learning-and-variations.md'


def events(text: str) -> list:
    """'ab c' -> [['a', 'b'], ['c']]: one event per word, one symbol per letter."""
    return [list(word) for word in text.split()]


def one_each(text: str) -> list:
    """'abc' -> [['a'], ['b'], ['c']]: one symbol per event."""
    return [[letter] for letter in text]


def same(a, b, tolerance: float = 1e-9) -> bool:
    """Equal, with floats compared to a tolerance: a logarithm may differ in its last bit between machines."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, float) or isinstance(b, float):
        return math.isclose(a, b, rel_tol=tolerance, abs_tol=tolerance)
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(same(a[key], b[key], tolerance) for key in a)
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(
            same(x, y, tolerance) for x, y in zip(a, b, strict=True))
    return a == b


@pytest.fixture(scope="module")
def small():
    """A library of 40 patterns, its noisy stream, and the node that learned every occurrence."""
    made = stream.library(SEED, 40)
    occurrences = stream.noisy_stream(made, SEED, 5)
    return made, occurrences, feedback.learn_stream('all', made, occurrences).node


# ---------------------------------------------------------------------------------- the node

def test_the_node_gives_the_figures_of_the_bayesian_framework_document():
    """docs/research/bayesian-framework-for-kato.md, sections 3.5, 4.2 and 4.3."""
    node = Node()
    learned = node.learn(events("AB CD EF GH"))
    node.learn(events("Y Z"), times=3)
    assert (node.total_symbols, node.total_freq, len(node.data)) == (14, 4, 2)

    predictions, scores, _stats, state = node.predict(events("A CDX"))
    assert state == ['A', 'C', 'D', 'X']
    (prediction,) = predictions
    assert prediction['name'] == learned
    assert prediction['matches'] == ['A', 'C', 'D']
    assert (count(prediction['missing']), count(prediction['extras'])) == (1, 1)
    assert prediction['past'] == [] and prediction['future'] == events("EF GH")
    assert prediction['similarity'] == 0.5
    assert round(prediction['bayesian_likelihood'], 2) == 2.56
    assert round(prediction['good_odds'], 2) == 0.56
    assert round(prediction['bayesian_posterior'], 3) == 0.595
    assert round(scores.chance_posterior, 3) == 0.405


def test_the_node_gives_chance_its_share():
    """Section 4.4 of the same document: one weak candidate, and chance takes nearly all."""
    node = Node()
    node.learn(one_each("abcd"))
    node.learn(one_each("pqrs"), times=10)
    predictions, scores, _stats, _state = node.predict(one_each("azwv"))
    (prediction,) = predictions
    assert round(prediction['bayesian_prior'], 3) == 0.091
    assert round(prediction['bayesian_likelihood'], 2) == -7.58
    assert round(prediction['good_odds'], 2) == -11.04
    assert round(prediction['bayesian_posterior'], 4) == 0.0005
    assert round(scores.chance_posterior, 4) == 0.9995


def test_the_node_adds_up_the_patterns_that_predict_one_event():
    """Section 5.1 of the same document."""
    node = Node()
    node.learn(one_each("abcd"), times=5)
    node.learn(one_each("abce"), times=4)
    node.learn(one_each("abxy"), times=6)
    predictions, scores, _stats, _state = node.predict(one_each("ab"))
    posterior = {''.join(symbol for event in p['pattern_data'] for symbol in event): round(p['bayesian_posterior'], 3)
                 for p in predictions}
    assert posterior == {'abxy': 0.374, 'abcd': 0.312, 'abce': 0.249}
    assert [(entry['next_event'], round(entry['probability'], 4), entry['supporting_patterns'])
            for entry in scores.future_potentials] == [(['c'], 0.6216, 2), (['x'], 0.3784, 1)]


def test_the_node_keeps_the_counters_a_learn_keeps():
    node = Node()
    name = node.learn(events("ba c"))
    assert node.data[name] == [['a', 'b'], ['c']], "symbols are sorted within an event, as a node does by default"
    assert node.flat[name] == ['a', 'b', 'c']
    assert PATTERN_NAME_RE.match(name) and name == Pattern([['a', 'b'], ['c']]).name == Node.name_of(events("ba c"))
    assert node.learn(events("ab c")) == name, "the same content is the same pattern"
    other = node.learn(one_each("aad"))
    assert node.relearn(other) == other

    assert node.freq == {name: 2, other: 2}
    assert dict(node.sym_freq) == {'a': 6, 'b': 2, 'c': 2, 'd': 2}, "every learn adds a symbol's count in the pattern"
    assert dict(node.sym_pmf) == {'a': 2, 'b': 1, 'c': 1, 'd': 1}, "a pattern counts once for a symbol, on its first learn"
    assert (node.total_symbols, node.total_freq, len(node.data)) == (12, 4, 2)

    stats = node.stats()
    assert (stats.total_symbol_occurrences, stats.total_pattern_frequency, stats.pattern_count) == (12, 4, 2)
    assert (stats.occurrences('a'), stats.knows('d'), stats.knows('e')) == (6, True, False)


def test_a_sequence_of_one_symbol_is_not_learned():
    node = Node()
    assert node.learn([['a']]) is None and node.learn([]) is None
    assert not node.data and node.total_freq == 0


def test_a_one_symbol_stm_reaches_every_pattern_that_holds_the_symbol():
    node = Node()
    long_one = node.learn(one_each("abcdefghijklmnopqrst"))
    node.learn(one_each("xy"))
    predictions, _scores, _stats, _state = node.predict([['t']], recall=0.5)
    assert [p['name'] for p in predictions] == [long_one], "whatever its similarity"


def test_the_node_can_be_asked_about_some_of_its_patterns_only(small):
    _made, occurrences, node = small
    stm = occurrences[3][1]
    everything, _, _, _ = node.predict(stm)
    names = sorted(p['name'] for p in everything)[::2]
    some, _, _, _ = node.predict(stm, names=names)
    assert sorted(p['name'] for p in some) == names
    by_name = {p['name']: p for p in everything}
    assert all(p['similarity'] == by_name[p['name']]['similarity']
               and p['bayesian_likelihood'] == by_name[p['name']]['bayesian_likelihood'] for p in some), \
        "a pattern's own match does not depend on which other patterns were asked"


# ---------------------------------------------------------------------------------- the gate values

def test_one_minus_the_evidence_ratio_is_the_cost_of_the_difference(small):
    """W_self - W = penalty x missing + sum over extras of (penalty + the extra's own bits), for every candidate."""
    _made, occurrences, node = small
    checked = 0
    for _index, stm in occurrences[:25]:
        predictions, _scores, stats, state = node.predict(stm)
        for prediction in predictions:
            values = gates.gate_values(prediction, state, stats)
            cost = PENALTY_BITS * count(prediction['missing']) + sum(
                PENALTY_BITS + stats.match_bits[symbol] for event in prediction['extras'] for symbol in event)
            assert math.isclose(values['W_self'] - values['W'], cost, abs_tol=1e-9)
            assert math.isclose(1.0 - values['evidence_ratio'], cost / values['W_self'], abs_tol=1e-9)
            outside = count(prediction['past']) + count(prediction['future'])
            assert values['outside'] == outside
            assert math.isclose(values['evidence_ratio'] - values['evidence_ratio_whole'],
                                PENALTY_BITS * outside / values['W_self'], abs_tol=1e-9)
            checked += 1
    assert checked > 500


def test_an_exact_copy_scores_one_and_a_stretch_of_a_pattern_only_without_the_charge():
    node = Node()
    whole = one_each("abcdefghij")
    name = node.learn(whole)
    node.learn(one_each("klmnopqrst"), times=3)

    def read(stm):
        predictions, _scores, stats, state = node.predict(stm)
        (prediction,) = [p for p in predictions if p['name'] == name]
        return gates.gate_values(prediction, state, stats)

    exact = read(whole)
    assert exact['evidence_ratio'] == exact['evidence_ratio_whole'] == 1.0
    assert exact['similarity'] == 1.0 and exact['information_coverage'] == exact['information_dice'] == 1.0

    half = read(whole[:5])
    assert half['evidence_ratio'] == 1.0, "bayesian_likelihood takes the unobserved future as given"
    assert half['outside'] == 5
    assert math.isclose(half['evidence_ratio_whole'], 1.0 - 5 * PENALTY_BITS / half['W_self'])
    assert half['evidence_ratio_whole'] < 0.5


def test_a_rarer_foreign_symbol_costs_more():
    node = Node()
    name = node.learn(one_each("abcdefghij"))
    node.learn(one_each("kkkkkkkkkk"), times=5)          # k is the node's most frequent symbol
    node.learn(one_each("zy"))                           # z was learned once

    def ratio(stm):
        predictions, _scores, stats, state = node.predict(one_each(stm))
        (prediction,) = [p for p in predictions if p['name'] == name]
        return gates.gate_values(prediction, state, stats)['evidence_ratio']

    common, rare, unknown = ratio("abcdkfghij"), ratio("abcdzfghij"), ratio("abcd?fghij")
    assert 1.0 > common > rare, "the same replacement, by the most frequent symbol and by one learned once"
    assert rare == unknown, "KATO counts a symbol it has never learned as one occurrence"


def test_two_patterns_that_explain_an_stm_equally_share_the_posterior():
    node = Node()
    first = node.learn(one_each("abcdefgh"), times=2)
    twin = node.learn(one_each("abcdefgz"), times=2)
    predictions, _scores, stats, state = node.predict(one_each("abcdef"))
    values = {v['name']: v for v in gates.read_all(predictions, state, stats)}
    assert math.isclose(values[first]['posterior'], values[twin]['posterior'])
    assert 0.49 < values[first]['posterior'] < 0.5, "each a little under a half: chance has a share too"
    assert values[first]['evidence_ratio'] == values[twin]['evidence_ratio'] == 1.0

    # Equal on the value and on good_odds: the name decides, whichever way the candidates arrive.
    for key in ('evidence_ratio', 'similarity', 'good_odds', 'one_minus_chance'):
        scores = node.score(predictions, [[s] for s in state], state)[0]
        there = gates.choose(predictions, scores, stats, state, key, 0.0)
        back = gates.choose(predictions[::-1], scores, stats, state, key, 0.0)
        assert there == back == max(first, twin), key


def test_the_gate_takes_the_best_candidate_or_none(small):
    _made, occurrences, node = small
    for _index, stm in occurrences[:20]:
        predictions, scores, stats, state = node.predict(stm)
        if not predictions:
            continue
        values = gates.read_all(predictions, state, stats)
        for key in gates.PREDICTION_VALUES:
            top = max(v[key] for v in values)
            chosen = gates.choose(predictions, scores, stats, state, key, top)
            assert chosen is not None and {v['name']: v for v in values}[chosen][key] == top
            assert gates.choose(predictions[::-1], scores, stats, state, key, top) == chosen
            assert gates.choose(predictions, scores, stats, state, key, top + 1e-9) is None
        most = gates.top_by_odds(predictions)
        assert gates.choose(predictions, scores, stats, state, 'good_odds', most['good_odds']) == most['name']
        assert gates.choose(predictions, scores, stats, state, 'good_odds', most['good_odds'] + 1e-9) is None
        assert gates.choose(predictions, scores, stats, state, 'one_minus_chance', 0.0) == most['name']
    assert gates.choose([], None, node.stats(), [], 'similarity', 0.0) is None


def test_the_gate_refuses_a_value_it_does_not_know(small):
    _made, occurrences, node = small
    predictions, scores, stats, state = node.predict(occurrences[0][1])
    with pytest.raises(ValueError, match="unknown gate value 'closeness'"):
        gates.choose(predictions, scores, stats, state, 'closeness', 0.5)


def test_a_threshold_in_bits_depends_on_how_long_the_stm_is():
    """`good_odds` grows with every matched symbol, so a short STM cannot reach what a long one does."""
    node = Node()
    names = [node.learn([[f"s{pattern}_{position}"] for position in range(12)]) for pattern in range(40)]
    short = node.learn([['x'], ['y']])
    long_stm, short_stm = node.data[names[0]], node.data[short]

    predictions, scores, stats, state = node.predict(long_stm)
    assert gates.choose(predictions, scores, stats, state, 'good_odds', 32) == names[0]
    assert gates.choose(predictions, scores, stats, state, 'evidence_ratio_whole', 1.0) == names[0]

    predictions, scores, stats, state = node.predict(short_stm)
    assert gates.choose(predictions, scores, stats, state, 'evidence_ratio_whole', 1.0) == short, "an exact copy"
    assert gates.choose(predictions, scores, stats, state, 'good_odds', 32) is None, "and too few bits"


# ---------------------------------------------------------------------------------- deltas

PAIRS = [
    ("ab c", "ab c"),                 # nothing differs
    ("ab c", "ab d"),                 # a symbol replaced
    ("ab c", "a c"),                  # a symbol dropped from an event
    ("ab c", "ab c d"),               # an event added at the end
    ("ab c", "z ab c"),               # and at the start
    ("ab c d", "ab d"),               # a whole event dropped
    ("abc", "a b c"),                 # the same symbols, other events
    ("a b c", "abc"),
    ("ab cd ef", "xy"),               # nothing in common
    ("a a a b", "a b a a"),           # repeats
    ("abcdefgh", "h"),
]


@pytest.mark.parametrize("alignment", delta.ALIGNMENTS)
@pytest.mark.parametrize("base,other", PAIRS)
def test_a_delta_rebuilds_the_other_pattern(alignment, base, other):
    made = delta.make(events(base), events(other), alignment)
    assert delta.apply(events(base), made) == events(other)
    assert made == [] if base == other else made
    positions = [position for position, _removed, _inserted in made]
    assert positions == sorted(positions)
    assert json.loads(json.dumps(made)) == made, "a delta is plain JSON: null is the boundary"


def test_deltas_of_generated_pairs_rebuild_them_under_both_alignments():
    rng = Rng(7)
    alphabet = [chr(ord('a') + i) for i in range(6)]          # few symbols, so they repeat

    def sequence():
        return [sorted({alphabet[rng.below(6)] for _ in range(1 + rng.below(3))}) for _ in range(1 + rng.below(8))]

    for _ in range(400):
        base, other = sequence(), sequence()
        blocks, lcs = delta.make(base, other, 'blocks'), delta.make(base, other, 'lcs')
        assert delta.apply(base, blocks) == other and delta.apply(base, lcs) == other
        removed = sum(removed for _position, removed, _inserted in lcs)
        inserted = sum(len(inserted) for _position, _removed, inserted in lcs)
        assert removed + inserted == delta.distance(delta.items(base), delta.items(other)), \
            "the LCS delta drops and adds the fewest items"
        assert removed + inserted <= sum(r + len(i) for _p, r, i in blocks)


def test_no_symbol_is_reserved():
    """The boundary between events is None, which no symbol can be: a symbol is a string."""
    odd = [['\x1f', 'None', '|'], [''], ['null', ',', '[]']]
    assert delta.events_of(delta.items(odd)) == odd
    assert delta.items(odd).count(None) == 2
    for alignment in delta.ALIGNMENTS:
        made = delta.make([['a'], ['None']], odd, alignment)
        assert delta.apply([['a'], ['None']], made) == odd
        assert delta.apply(odd, delta.make(odd, [['a']], alignment)) == [['a']]


def test_the_matchers_delta_is_its_opcodes_without_the_equal_entries():
    base, other = delta.items(events("ab c d e")), delta.items(events("ab x d e f"))
    matcher = SequenceMatcher()
    matcher.set_seq1(base)
    matcher.set_seq2(other)
    opcodes = matcher.get_opcodes()
    assert delta.from_blocks(base, other) == [[i1, i2 - i1, other[j1:j2]]
                                              for tag, i1, i2, j1, j2 in opcodes if tag != 'equal']
    assert any(tag == 'equal' for tag, *_ in opcodes)


def test_operations_that_touch_are_one_splice():
    base, other = list("abcdef"), list("abXYef")
    assert delta.from_lcs(base, other) == [[2, 2, ['X', 'Y']]]
    assert delta.from_lcs(list("abc"), list("abc")) == []
    assert delta.from_lcs(list("abc"), list("ac")) == [[1, 1, []]]
    assert delta.from_lcs(list("ac"), list("abc")) == [[1, 0, ['b']]]


def test_a_delta_that_does_not_fit_its_base_is_refused():
    base = list("abcd")
    with pytest.raises(ValueError, match="overlap or are out of order"):
        delta.apply_items(base, [[2, 1, []], [1, 1, []]])
    with pytest.raises(ValueError, match="overlap or are out of order"):
        delta.apply_items(base, [[0, 3, []], [2, 1, ['x']]])
    with pytest.raises(ValueError, match="past the end"):
        delta.apply_items(base, [[3, 2, []]])
    with pytest.raises(ValueError, match="unknown alignment"):
        delta.make([['a']], [['b']], 'nearest')


def test_what_a_delta_costs():
    made = delta.make(events("ab c"), events("ab x yz"), 'lcs')
    assert made == [[3, 1, ['x', None, 'y', 'z']]]
    assert delta.cost(made) == (1, 3), "one splice; a boundary inside an insert is not a symbol"
    assert delta.json_bytes(made) == len('[[3,1,["x",null,"y","z"]]]')
    assert delta.distance(list("abc"), list("axc")) == 2


# ---------------------------------------------------------------------------------- the data

def test_the_stream_is_the_same_on_every_machine():
    made = stream.library(SEED, 40)
    occurrences = stream.noisy_stream(made, SEED, 5)
    asked = stream.queries(made, SEED, 30, 5)
    assert len(occurrences) == 160 and len(asked) == 30

    def digest(value) -> str:
        return hashlib.sha256(json.dumps(value, separators=(',', ':')).encode()).hexdigest()[:16]

    assert digest(occurrences) == "80dae01d90ae2404"
    assert digest([[stm, list(truth)] for stm, truth in asked]) == "d1b17a1c4991bdf1"
    assert stream.noisy_stream(made, SEED, 5) == occurrences
    assert stream.noisy_stream(made, SEED + 1, 5) != occurrences


def test_most_noisy_occurrences_are_new_sequences(small):
    made, occurrences, node = small
    clean = {Node.name_of(pattern) for pattern in made.patterns}
    assert len(node.data) > 0.5 * len(occurrences), "the node grows with its data"
    assert sum(1 for name in node.data if name in clean) < len(node.data)
    assert node.total_freq == len(occurrences)


def test_clean_first_replaces_the_first_occurrence_of_each_library_pattern(small):
    made, occurrences, _node = small
    cleaned = stream.clean_first(made, occurrences)
    seen = set()
    for (index, noisy), (same_index, sequence) in zip(occurrences, cleaned, strict=True):
        assert index == same_index
        if index in seen:
            assert sequence == noisy
        else:
            assert sequence == [list(event) for event in made.patterns[index]]
            seen.add(index)


# ---------------------------------------------------------------------------------- the experiments

def test_the_controlled_cases_are_the_ones_in_the_result_file():
    stored = json.loads((PILOT / 'cases.json').read_text())
    assert same(cases.run(), stored)
    by_key = {row['key']: row for row in stored['rows']}
    assert by_key['exact']['evidence_ratio'] == by_key['exact']['evidence_ratio_whole'] == 1.0
    assert [row['replaced'] for row in stored['sweep']] == list(range(15))
    assert [row['top_is_p'] for row in stored['sweep']] == [True] * 13 + [False] * 2, \
        "with 13 of its 20 symbols replaced, P is no longer the pattern with the highest good_odds"


def test_a_separation_record_holds_each_values_best_candidate(tmp_path):
    result = separation.run(patterns=30, noise_percent=5)
    records = result['records']
    assert result['learns'] > result['patterns'] == len(records), "one record for each new sequence"
    assert records[0]['candidates'] == 0 and 'similarity' not in records[0], "the first sequence meets an empty node"
    assert not records[0]['has_true_variant']
    full = [record for record in records if record['candidates']]
    keys = set(gates.GATE_VALUES) | {'top_odds_similarity', 'top_odds_evidence_ratio', 'self_evidence'}
    assert all(keys <= record.keys() for record in full)
    assert all(record['evidence_ratio_whole'][0] <= record['evidence_ratio'][0] + 1e-12 for record in full)
    assert all(record[key][1] <= record['has_true_variant'] for record in full for key in gates.GATE_VALUES), \
        "a candidate can only be a true variant where one is stored"
    assert any(record['similarity'][1] for record in full)

    # Stored compressed, with no file name and no time: the same result gives the same bytes.
    separation.write(result, str(tmp_path / 'a.json.gz'))
    separation.write(result, str(tmp_path / 'b.json.gz'))
    content = (tmp_path / 'a.json.gz').read_bytes()
    assert content == (tmp_path / 'b.json.gz').read_bytes()
    assert content[3] & 0x08 == 0 and content[4:8] == b"\x00" * 4
    assert separation.read(str(tmp_path / 'a.json.gz')) == json.loads(gzip.decompress(content)) == result


ARMS = ['all', 'oracle', 'count:evidence_ratio:0.65', 'drop:evidence_ratio:0.65', 'count:good_odds:32',
        'cleanfirst_count:evidence_ratio:0.65', 'variation:evidence_ratio:0.5',
        'variation:evidence_ratio_whole:0.65']


@pytest.fixture(scope="module")
def fed():
    return feedback.run(patterns=30, noise_percent=5, seed=SEED, arms=ARMS, queries=60, jobs=1)


def test_every_arm_learns_the_same_stream_and_answers_the_same_queries(fed):
    arms = {arm['arm']: arm for arm in fed['arms']}
    assert list(arms) == ARMS and fed['queries'] == 60
    assert {arm['learns'] for arm in arms.values()} == {fed['learns']}
    base = arms['all']
    assert (base['gate_queries'], base['fires'], base['answers_differing_from_all']) == (0, 0, 0)
    assert (base['gained'], base['lost'], base['sign_test_p']) == (0, 0, 1.0)
    assert arms['oracle']['patterns'] <= 30 and arms['oracle']['fires'] == 0
    for name in ARMS[2:6]:
        arm = arms[name]
        assert 0 < arm['fires'] <= arm['gate_queries'] and arm['fires_to_true_variant'] <= arm['fires']
        assert arm['patterns'] < base['patterns'], "what the gate fires on is not stored"
        assert arm['right'] - base['right'] == arm['gained'] - arm['lost']
    assert all('answers' not in arm for arm in arms.values())
    assert 'seconds' not in json.dumps(fed), "a result holds counts and no times"


def test_a_node_that_keeps_variations_answers_as_the_node_that_learns_everything(fed):
    arms = {arm['arm']: arm for arm in fed['arms']}
    base = arms['all']
    for name in ARMS[6:]:
        arm = arms[name]
        assert arm['variations'] == arm['fires'] > 0
        assert arm['protos'] + arm['variations'] == arm['patterns'] == base['patterns']
        assert arm['stored_symbols'] == base['stored_symbols']
        assert (arm['right'], arm['answers_differing_from_all']) == (base['right'], 0)
        assert arm['families_with_variations'] + arm['protos_without_variations'] == arm['protos']
        assert arm['largest_family'] == arm['family_sizes_top10'][0]

        # Every variation was rebuilt from its delta by both alignments, or the run would have stopped.
        assert set(arm['delta']) == set(delta.ALIGNMENTS)
        for made in arm['delta'].values():
            assert 0 < made['json_bytes'] < arm['variations_whole_json_bytes']
            assert made['symbols_written'] < arm['variations_whole_symbols']
        assert arm['delta']['lcs']['symbols_written'] <= arm['delta']['blocks']['symbols_written']
        bases = arm['delta_json_bytes_by_base']
        assert bases['medoid'] <= bases['first_learned']

        # The ensemble's sums can be taken family by family.
        assert arm['two_level_sum_max_abs_difference']['future_potentials'] < 1e-12
        assert arm['two_level_sum_max_abs_difference']['chance_posterior'] < 1e-12

        for recall in ('0.1', '0.3'):
            seen = arm['selection'][recall]
            assert seen['patterns_in_node'] == arm['patterns'] and seen['right_full'] <= seen['queries'] == 60
            assert seen['candidates'] <= seen['rows_today'], "the recall bound keeps every candidate"
            assert seen['candidates'] <= seen['family_bound_proto_rows'] + seen['family_bound_variation_rows']
            assert seen['proto_gated_candidates'] <= seen['candidates']
            assert 0.0 < seen['weight_kept'] <= 1.0 + 1e-12
        assert arm['selection']['0.1']['right_full'] == arm['right']


def test_the_order_of_learning_changes_a_node_that_counts_and_not_one_that_keeps_variations(small):
    made, occurrences, _node = small
    backwards = occurrences[::-1]

    kept = feedback.learn_stream('variation:evidence_ratio_whole:0.65', made, occurrences)
    again = feedback.learn_stream('variation:evidence_ratio_whole:0.65', made, backwards)
    assert kept.node.data == again.node.data and kept.node.freq == again.node.freq
    assert kept.node.sym_freq == again.node.sym_freq and kept.node.sym_pmf == again.node.sym_pmf
    assert kept.owner != again.owner, "only the grouping differs"
    for stm, _truth in stream.queries(made, SEED, 20, 5):
        one, other = kept.node.predict(stm)[1], again.node.predict(stm)[1]
        assert same(one.future_potentials if one else None, other.future_potentials if other else None, 1e-12)

    counted = feedback.learn_stream('count:evidence_ratio_whole:0.65', made, occurrences)
    recounted = feedback.learn_stream('count:evidence_ratio_whole:0.65', made, backwards)
    assert set(counted.node.data) != set(recounted.node.data), "the first learned member is the one that stays"
    assert counted.node.total_freq == recounted.node.total_freq == len(occurrences)


def test_two_orders_of_one_stream_are_compared_arm_by_arm(small):
    made, occurrences, _node = small
    sequences = [sequence for _index, sequence in occurrences]
    asked = [(stm, truth) for stm, truth in stream.queries(made, SEED, 30, 5)]

    everything = order.compare('all', sequences, asked)
    assert everything['identical'] and everything['answers_differing'] == 0
    assert everything['patterns'][0] == everything['patterns'][1] == everything['patterns_in_both'] \
        == everything['same_frequency']
    assert everything['right'][0] == everything['right'][1] and 'protos' not in everything

    kept = order.compare('variation:evidence_ratio_whole:0.65', sequences, asked)
    assert kept['identical'] and kept['answers_differing'] == 0, "every sequence is kept, whatever came first"
    assert kept['patterns'] == everything['patterns'] and kept['right'] == everything['right']
    assert kept['protos_in_both'] < min(kept['protos']), "only the grouping depends on the order"

    counted = order.compare('count:evidence_ratio_whole:0.65', sequences, asked)
    assert not counted['identical'] and counted['patterns_in_both'] < min(counted['patterns'])
    assert counted['same_frequency'] <= counted['patterns_in_both'] and max(counted['patterns']) < kept['patterns'][0]
    assert (counted['learns'], counted['queries']) == (len(sequences), 30)
    assert order.compare('count:evidence_ratio_whole:0.65', sequences, asked) == counted


def test_the_sign_test():
    assert feedback.sign_test(0, 0) == 1.0
    assert feedback.sign_test(5, 5) == 1.0
    assert math.isclose(feedback.sign_test(0, 5), 2 / 32)
    assert math.isclose(feedback.sign_test(1, 9), 2 * 11 / 1024)
    assert feedback.sign_test(9, 1) == feedback.sign_test(1, 9)


def test_results_do_not_depend_on_string_hashing(tmp_path):
    """Two processes with different hash seeds write the same bytes."""
    commands = {
        'feedback.json': ['feedback', '--patterns', '20', '--queries', '20', '--jobs', '1', '--arms',
                          'all,count:similarity:0.8,variation:evidence_ratio:0.5'],
        'separation.json.gz': ['separation', '--patterns', '20'],
    }
    for name, arguments in commands.items():
        written = []
        for hash_seed in ('1', '2'):
            out = tmp_path / f"{hash_seed}_{name}"
            subprocess.run([sys.executable, '-m', f'benchmarks.variation_learning.{arguments[0]}', str(out),
                            *arguments[1:]], cwd=REPO, check=True, capture_output=True,
                           env={**os.environ, 'PYTHONHASHSEED': hash_seed})
            written.append(out.read_bytes())
        assert written[0] == written[1], name


# ---------------------------------------------------------------------------------- real data

def test_a_cap_takes_sequences_at_even_steps():
    assert real.evenly(list(range(10)), 4) == [0, 2, 5, 7]
    assert real.evenly(list(range(3)), 10) == [0, 1, 2]
    assert real.evenly([], 3) == []


def test_a_query_on_a_held_out_sequence_is_five_events_and_the_one_that_followed():
    held_out = [[[f"s{sequence}_{event}"] for event in range(length)] for sequence, length in enumerate((3, 5, 6, 9, 40))]
    asked = real.sequence_queries(held_out, 10)
    assert len(asked) == 3, "a sequence of five events or fewer has no event left to ask for"
    for stm, truth in asked:
        sequence, first = stm[0][0].split('_')
        assert [event[0] for event in stm] == [f"{sequence}_{int(first) + step}" for step in range(5)]
        assert truth == [f"{sequence}_{int(first) + 5}"]
    assert real.sequence_queries(held_out, 10) == asked and real.sequence_queries(held_out, 10, seed=1) != asked


def a_table(folder: Path, rows: int = 60) -> Path:
    """A small table laid out as kato-tutorials lays out its churn data."""
    path = folder / real.TABLE_FILES['churn'][0]
    path.parent.mkdir(parents=True)
    lines = ["State,Account Length,Phone,Int'l Plan,Day Mins,CustServ Calls,Churn?"]
    for row in range(rows):
        lines.append(f"{'KS' if row % 3 else 'OH'},{row},555-{row:04d},{'yes' if row % 4 == 0 else 'no'},"
                     f"{(row * 37) % 100}.5,{row % 5},{'True.' if row % 4 == 0 else 'False.'}")
    path.write_text('\n'.join(lines) + '\n')
    return folder


def test_a_row_of_a_table_is_its_fields_and_then_its_outcome(tmp_path):
    learned, held_out = real.read_table('churn', a_table(tmp_path))
    assert (len(learned), len(held_out)) == (54, 6), "row j is held out when j % 10 is 9"
    fields, outcome = learned[0]
    assert outcome == ['Churn?|True'] and learned[1][1] == ['Churn?|False']
    assert fields == ['State|OH', 'Account Length|q1', "Int'l Plan|yes", 'Day Mins|q1', 'CustServ Calls|0'], \
        "the telephone number is left out, and a number is the quartile it falls in"
    assert {row[0][1] for row in learned} == {f'Account Length|q{quarter}' for quarter in (1, 2, 3, 4)}
    assert real.quartile_edges([1, 1, 1, 1, 5, 9]) == [1, 5], "repeats leave fewer than three edges"

    source = real.load('churn', tmp_path / 'no data needed', tmp_path, learn_cap=20, queries=4)
    assert (len(source.learn), len(source.queries)) == (20, 4)
    stm, truth = source.queries[0]
    assert len(stm) == 1 and len(stm[0]) == 5 and truth in (['Churn?|True'], ['Churn?|False'])
    with pytest.raises(ValueError, match="checkout of kato-tutorials"):
        real.load('churn', tmp_path)
    with pytest.raises(ValueError, match="unknown data set 'payments'"):
        real.load('payments', tmp_path)


def test_real_data_is_learned_through_the_same_arms(tmp_path):
    a_table(tmp_path, rows=120)
    arms = ['all', 'count:similarity:0.8', 'drop:similarity:0.8', 'variation:similarity:0.8']
    result = feedback.run_real('churn', tmp_path, tmp_path, learn_cap=80, queries=10, arms=arms, jobs=1)
    by_arm = {arm['arm']: arm for arm in result['arms']}
    assert (result['source'], result['learns'], result['queries'], list(by_arm)) == ('churn', 80, 10, arms)
    assert all(arm['fires_to_true_variant'] is None for arm in by_arm.values()), "real data has no library to say"
    kept, base = by_arm['variation:similarity:0.8'], by_arm['all']
    assert kept['variations'] > 0 and kept['patterns'] == base['patterns']
    assert (kept['right'], kept['answers_differing_from_all']) == (base['right'], 0)
    assert by_arm['count:similarity:0.8']['patterns'] < base['patterns']
    with pytest.raises(ValueError, match="oracle needs the generator's clean patterns"):
        feedback.learn_stream('oracle', None, [(None, [['a'], ['b']])])


# ---------------------------------------------------------------------------------- guards, names and paths

def stored(learned) -> dict:
    """{a pattern's symbols run together: its frequency} of a node whose events hold one symbol each."""
    node = learned.node
    return {''.join(event[0] for event in node.data[name]): node.freq[name] for name in node.data}


def test_an_arms_name_says_its_mode_its_guards_and_its_gate():
    assert feedback.parse_arm('all') == ('all', (), None, None)
    assert feedback.parse_arm('variation:evidence_ratio_whole:0.65') == ('variation', (), 'evidence_ratio_whole', 0.65)
    assert feedback.parse_arm('count+end+wrong:similarity:0.8') == ('count', ('end', 'wrong'), 'similarity', 0.8)
    with pytest.raises(ValueError, match="unknown guard 'close'"):
        feedback.parse_arm('count+close:similarity:0.8')
    assert guard.unguarded('count+end:evidence_ratio_whole:0.5') == 'count:evidence_ratio_whole:0.5'
    assert guard.unguarded('all') == 'all'
    assert set(guard.ARMS) == {'all'} | {f'{mode}:{gate}' for mode in guard.MODES for gate in guard.GATES}


def test_the_gate_can_be_told_which_candidates_it_may_choose(small):
    _made, occurrences, node = small
    predictions, scores, stats, state = node.predict(occurrences[3][1])
    first = gates.choose(predictions, scores, stats, state, 'similarity', 0.0)
    second = gates.choose(predictions, scores, stats, state, 'similarity', 0.0,
                          allowed=lambda prediction: prediction['name'] != first)
    assert first is not None and second not in (None, first)
    assert gates.choose(predictions, scores, stats, state, 'similarity', 0.0, allowed=lambda prediction: False) is None


def test_a_guard_stores_a_near_copy_the_gate_alone_leaves_out():
    """abcy is a near copy of abcx that ends otherwise; abccx is one that ends as abcx does."""
    learns = [(None, one_each(text)) for text in ('abcx', 'abcy', 'abccx')]
    plain = feedback.learn_stream('count:similarity:0.7', None, learns)
    assert stored(plain) == {'abcx': 3} and (plain.fires, plain.kept_by_end, plain.kept_by_wrong) == (2, 0, 0)

    for arm, by_end, by_wrong in (('count+end:similarity:0.7', 1, 0), ('count+wrong:similarity:0.7', 0, 1),
                                  ('count+end+wrong:similarity:0.7', 1, 0)):
        kept = feedback.learn_stream(arm, None, learns)
        assert stored(kept) == {'abcx': 2, 'abcy': 1}, arm
        assert (kept.fires, kept.kept_by_end, kept.kept_by_wrong) == (1, by_end, by_wrong), arm

    # `end` chooses among the patterns that end as the sequence does, when there is one.
    learns = [(None, one_each(text)) for text in ('abcdx', 'abcdy', 'abcey')]
    chosen = feedback.learn_stream('count+end:similarity:0.7', None, learns)
    assert stored(chosen) == {'abcdx': 1, 'abcdy': 2} and chosen.kept_by_end == 1


def test_a_gate_asked_within_its_reach_decides_as_a_gate_asked_about_every_pattern(small):
    """gates.reach never fails a pattern that reaches the threshold, so only what a learn costs changes."""
    made, occurrences, node = small
    for arm in ('count:similarity:0.8', 'count:evidence_ratio_whole:0.5', 'count+end+wrong:evidence_ratio_whole:0.65',
                'variation:similarity:0.75', 'variation:evidence_ratio_whole:0.65', 'drop:similarity:0.9'):
        plain = feedback.learn_stream(arm, made, occurrences)
        bounded = feedback.learn_stream(arm, made, occurrences, bounded=True)
        assert plain.node.data == bounded.node.data and plain.node.freq == bounded.node.freq, arm
        assert plain.node.sym_freq == bounded.node.sym_freq and plain.node.sym_pmf == bounded.node.sym_pmf, arm
        assert (plain.owner, plain.protos, plain.fires, plain.gate_queries, plain.kept_by_end, plain.kept_by_wrong) == (
            bounded.owner, bounded.protos, bounded.fires, bounded.gate_queries, bounded.kept_by_end,
            bounded.kept_by_wrong), arm
        assert plain.rows_asked == 0 and 0 < bounded.rows_in_reach < bounded.rows_asked, arm
        assert bounded.rows_under_recall <= bounded.rows_asked

    # A value with no known test is asked about every pattern.
    other = feedback.learn_stream('count:information_coverage:0.8', made, occurrences, bounded=True)
    assert other.rows_in_reach == other.rows_asked > 0
    assert gates.reach('good_odds', 32.0, ['a', 'b'], node.stats()) is None

    # Candidate by candidate: whatever reaches a threshold passes the test for it.
    checked = 0
    for _index, stm in occurrences[:30]:
        predictions, _scores, stats, state = node.predict(stm)
        held = set(state)
        for key, threshold in (('similarity', 0.6), ('evidence_ratio_whole', 0.3), ('evidence_ratio_whole', 0.7)):
            test = gates.reach(key, threshold, state, stats)
            for values in gates.read_all(predictions, state, stats):
                if values[key] >= threshold:
                    flat = node.flat[values['name']]
                    assert test(len(flat), sum(1 for token in flat if token in held)), (key, threshold)
                    checked += 1
    assert checked > 30


def test_learning_goes_on_while_the_node_answers(small):
    made, occurrences, _node = small
    first = [(None, sequence) for _index, sequence in occurrences[:100]]
    later = [(sequence, stm, truth) for (_index, sequence), (stm, truth) in zip(
        occurrences[100:], stream.queries(made, SEED, 60, 5), strict=False)]
    start = feedback.learn_stream('count:similarity:0.8', None, first, bounded=True)
    before = (dict(start.node.freq), start.fires)

    frozen = online.follow(start, 'count:similarity:0.8/frozen', later)
    assert frozen['patterns_before'] == frozen['patterns_after'] == len(start.node.data)
    assert frozen['fires_in_the_stream'] == frozen['stored_on_a_miss'] == 0

    gated = online.follow(start, 'count:similarity:0.8', later)
    missed = online.follow(start, 'count:similarity:0.8/miss', later)
    assert (dict(start.node.freq), start.fires) == before, "every arm follows the stream from its own copy of the node"
    assert gated['stored_on_a_miss'] == 0 and len(gated['right_each']) == len(later) == 60
    assert gated['right'] == gated['right_each'].count('1')
    wrong = missed['right_each'].count('0')
    assert 0 < missed['stored_on_a_miss'] <= wrong, "a sequence whose query was answered wrongly is stored"
    assert missed['patterns_after'] >= gated['patterns_after'] > gated['patterns_before']
    assert missed['patterns_after'] - missed['patterns_before'] >= missed['stored_on_a_miss']
    assert online.arms_of(('a:1',)) == ['all', 'all/frozen', 'count:a:1', 'count:a:1/miss']
    with pytest.raises(ValueError, match="unknown rule 'thawed'"):
        online.follow(start, 'count:similarity:0.8/thawed', later)


def test_a_name_made_of_a_difference_costs_a_matching_pass_and_can_store_a_sequence_twice():
    """abcdefxy is first a variation of abcdefgh. qbcdefxy is then a proto, and nearer to it."""
    sequences = [one_each(text) for text in ('abcdefgh', 'abcdefxy', 'qbcdefxy', 'abcdefxy', 'abcdefgh')]
    content = naming.by_content('similarity:0.75', sequences)
    assert (content['learns'], content['matching_passes'], content['found_by_name']) == (5, 3, 2)
    assert (content['records'], content['protos'], content['sequences']) == (3, 2, 3)
    assert (content['repeats_of_a_variation'], content['sequences_held_more_than_once']) == (1, 0)

    other = naming.by_difference('similarity:0.75', sequences)
    assert (other['matching_passes'], other['found_by_name']) == (4, 1), "only a proto is found by its name"
    assert (other['records'], other['protos'], other['sequences']) == (4, 2, 3)
    assert (other['stored_again_under_another_proto'], other['sequences_held_more_than_once']) == (1, 1)
    assert other['stored_again_whole'] == other['repeats_of_a_variation'] == 0
    for counts in (content, other):
        assert counts['rows_in_reach'] <= counts['rows_asked']

    # Sent to the same proto again, the name is found, but only after a matching pass.
    again = naming.by_difference('similarity:0.75', sequences[:2] + sequences[1:2])
    assert (again['matching_passes'], again['repeats_of_a_variation'], again['records']) == (3, 1, 2)
    assert naming.by_content('similarity:0.75', sequences[:2] + sequences[1:2])['matching_passes'] == 2


def test_both_namings_keep_every_sequence_of_a_stream(small):
    _made, occurrences, _node = small
    sequences = [sequence for _index, sequence in occurrences]
    distinct = len({Node.name_of(sequence) for sequence in sequences})
    for gate in ('similarity:0.75', 'evidence_ratio_whole:0.5'):
        content, other = naming.by_content(gate, sequences), naming.by_difference(gate, sequences)
        assert content['records'] == content['sequences'] == other['sequences'] == distinct
        assert content['matching_passes'] == distinct, "one matching pass for each sequence the node did not hold"
        assert content['found_by_name'] + content['matching_passes'] == other['found_by_name'] + other['matching_passes'] \
            == len(sequences)
        assert other['matching_passes'] >= content['matching_passes'] and other['records'] >= content['records']
        assert other['records'] - other['sequences'] == other['stored_again_under_another_proto'] + other['stored_again_whole']


def test_the_event_that_follows_in_a_family_member_is_where_kato_cuts_it():
    node = Node()
    proto = [['p'], ['n'], ['z']]
    members = {'the proto itself': proto, 'an event put in': [['p'], ['y'], ['n'], ['z']],
               'a symbol added to the present': [['p', 'x'], ['n'], ['z']],
               'a symbol added to the next event': [['p'], ['n', 'w'], ['z']], 'nothing after': [['p', 'x']]}
    following = {what: search.next_event(node, node.learn(events), proto[:1]) for what, events in members.items()}
    assert following == {'the proto itself': ('n',), 'an event put in': ('y',), 'a symbol added to the present': ('n',),
                         'a symbol added to the next event': ('n', 'w'), 'nothing after': None}
    assert search.next_event(node, node.learn(proto), proto) is None, "the whole pattern has been seen"
    assert search.next_event(node, node.learn([['q'], ['n']]), proto[:1]) is None, "a pattern without the symbol seen"


def test_every_path_answers_from_one_matching_pass(fed):
    """search.py on the stream of the `fed` fixture, whose variation arm reports the same node another way."""
    spec = ('generated', SEED, 30, 5)
    result = search.run_gate(('evidence_ratio_whole:0.65', spec, 60, (0.1, 0.3)))
    stored_arm = {arm['arm']: arm for arm in fed['arms']}['variation:evidence_ratio_whole:0.65']
    assert (result['patterns'], result['protos'], result['variations']) == (
        stored_arm['patterns'], stored_arm['protos'], stored_arm['variations'])
    assert result['largest_family'] == stored_arm['largest_family']

    for at in result['recalls']:
        paths = {path['path']: path for path in at['paths']}
        seen = stored_arm['selection'][str(at['recall_threshold'])]
        assert list(paths) == list(search.PATHS)
        flat = paths['flat']
        assert (flat['right'], flat['differs_from_flat'], flat['rebuilt']) == (seen['right_full'], 0, 0)
        assert math.isclose(flat['read'] / 60, seen['rows_today']) and math.isclose(flat['ensemble'] / 60, seen['candidates'])

        # The bound through the protos loses no candidate: flat's ensemble and answers, with fewer patterns matched.
        bound = paths['bound']
        assert (bound['right_each'], bound['differs_from_flat'], bound['ensemble']) == (flat['right_each'], 0, flat['ensemble'])
        assert bound['read'] <= result['protos'] * 60 and bound['rebuilt'] <= result['variations'] * 60

        # Opening every candidate proto's family is what feedback.py calls proto-gated.
        gated = paths['gated']
        assert (gated['right'], gated['differs_from_flat']) == (
            seen['right_proto_gated'], seen['answers_proto_gated_differing_from_full'])
        assert math.isclose(gated['ensemble'] / 60, seen['proto_gated_candidates'])
        assert math.isclose(gated['rebuilt'] / 60, seen['proto_gated_variation_rows'])

        protos = paths['protos']
        assert math.isclose(protos['ensemble'] / 60, seen['candidates_that_are_protos'])
        assert protos['read'] == gated['read'] == paths['top1']['read'] == paths['top5']['read'] \
            == paths['protos+futures']['read'] <= flat['read']
        assert protos['rebuilt'] == paths['protos+futures']['rebuilt'] == 0
        assert paths['top1']['rebuilt'] <= paths['top5']['rebuilt'] <= gated['rebuilt']
        assert protos['ensemble'] <= paths['top1']['ensemble'] <= paths['top5']['ensemble'] <= gated['ensemble'] \
            <= flat['ensemble']
        for path in paths.values():
            assert path['right'] == path['right_each'].count('1') and len(path['right_each']) == 60
    assert 'seconds' not in json.dumps(result), "a result holds counts and no times"


def test_the_design_experiments_run_on_a_table(tmp_path):
    a_table(tmp_path, rows=160)
    guarded = guard.run('churn', tmp_path, tmp_path, learn_cap=100, queries=12, jobs=1,
                        arms=['all', 'count:similarity:0.8', 'count+end:similarity:0.8'])
    by_arm = {arm['arm']: arm for arm in guarded['arms']}
    assert (guarded['source'], guarded['queries'], list(by_arm)) == (
        'churn', 12, ['all', 'count:similarity:0.8', 'count+end:similarity:0.8'])
    assert by_arm['count:similarity:0.8']['patterns'] <= by_arm['count+end:similarity:0.8']['patterns'] \
        <= by_arm['all']['patterns']
    assert by_arm['count:similarity:0.8']['fires'] > 0 and by_arm['all']['gate_queries'] == 0
    assert by_arm['count:similarity:0.8']['kept_by_end'] == by_arm['count+end:similarity:0.8']['kept_by_wrong'] == 0
    assert all(len(arm['right_each']) == 12 for arm in by_arm.values())

    followed = online.run('churn', tmp_path, tmp_path, learn_cap=100, length=10, gates=('similarity:0.8',), jobs=1)
    assert [arm['arm'] for arm in followed['arms']] == online.arms_of(('similarity:0.8',))
    assert (followed['learns'], followed['stream']) == (100, 10)
    everything, frozen = followed['arms'][0], followed['arms'][1]
    assert everything['patterns_after'] > everything['patterns_before'] == frozen['patterns_after']

    named = naming.run('churn', tmp_path, tmp_path, learn_cap=100, chunked=False, jobs=1)
    assert [(level['level'], level['gate']) for level in named['levels']] == [
        ('sequences', gate) for gate in naming.SEQUENCE_GATES]
    assert all(set(level) >= set(naming.NAMINGS) for level in named['levels'])

    searched = search.run('churn', tmp_path, tmp_path, learn_cap=100, queries=12, gates=('similarity:0.8',), jobs=1)
    (families,) = searched['gates']
    assert families['variations'] > 0 and [at['recall_threshold'] for at in families['recalls']] == list(search.RECALLS)
    assert 'seconds' not in json.dumps([guarded, followed, named, searched])


def test_the_design_experiments_do_not_depend_on_string_hashing(tmp_path):
    """Two processes with different hash seeds write the same bytes."""
    data = a_table(tmp_path / 'data', rows=160)
    common = ['--source', 'churn', '--data', str(data), '--tutorials', str(data), '--learn', '100', '--jobs', '1']
    commands = {
        'guard': [*common, '--queries', '12', '--arms', 'all,count+end+wrong:similarity:0.8'],
        'online': [*common, '--stream', '10', '--gates', 'similarity:0.8'],
        'naming': [*common, '--no-chunks'],
        'search': [*common, '--queries', '12', '--gates', 'similarity:0.8'],
    }
    for module, arguments in commands.items():
        written = []
        for hash_seed in ('1', '2'):
            out = tmp_path / f"{hash_seed}_{module}.json"
            subprocess.run([sys.executable, '-m', f'benchmarks.variation_learning.{module}', str(out), *arguments],
                           cwd=REPO, check=True, capture_output=True, env={**os.environ, 'PYTHONHASHSEED': hash_seed})
            written.append(out.read_bytes())
        assert written[0] == written[1], module


# ---------------------------------------------------------------------------------- what a pattern takes

def test_the_schema_is_split_as_the_repository_applies_it():
    statements = layout.schema_statements()
    assert statements[0] == "CREATE DATABASE IF NOT EXISTS kato"
    assert statements[1].startswith("CREATE TABLE IF NOT EXISTS kato.patterns_data")
    assert sum("ALTER TABLE kato.patterns_data" in statement for statement in statements) == 3, "its three indexes"
    assert not any('--' in statement for statement in statements)


def test_a_pattern_row_is_the_row_katos_writer_prepares():
    row = layout.pattern_row(events('ab c'), layout.FIRST_SECOND + 7)
    create = layout.schema_statements()[1]
    assert all(f"\n    {column} " in create for column in row), "every column of the row is one of patterns_data"
    assert set(row) == {column for columns in layout.GROUPS.values() for column in columns} - {'proto', 'difference'}
    assert (row['name'], row['pattern_data'], row['length']) == (Pattern(events('ab c')).name, [['a', 'b'], ['c']], 3)
    assert (row['token_set'], row['token_count'], row['first_token'], row['last_token']) == (['a', 'b', 'c'], 3, 'a', 'c')
    assert (len(row['minhash_sig']), len(row['lsh_bands'])) == (100, 20)
    assert all(type(value) is int for value in row['minhash_sig'] + row['lsh_bands'])
    assert row['created_at'] == row['updated_at'] == layout.FIRST_SECOND + 7, "stand-ins: a result holds no time"
    assert layout.pattern_row(events('ab c'), 1) == {**row, 'created_at': 1, 'updated_at': 1}, "the same row every time"


def test_a_layout_is_its_tables_added_up():
    def a_table_of(**columns):
        return {'rows': 2, 'columns': columns, 'part': {}}

    tables = {
        'every_pattern': a_table_of(name=[96, 80, 44, 80], pattern_data=[400, 60, 30, 40], minhash_sig=[800, 700, 600, 700]),
        'protos': a_table_of(name=[48, 40, 22, 40], pattern_data=[200, 40, 20, 30], minhash_sig=[400, 390, 380, 390]),
        'variations_whole': a_table_of(name=[48, 40, 22, 40], proto=[48, 6, 5, 6], pattern_data=[200, 30, 15, 20],
                                       token_set=[90, 12, 9, 11], token_count=[4, 3, 3, 3]),
        'variations_as_differences': a_table_of(name=[48, 40, 22, 40], proto=[48, 6, 5, 6], difference=[60, 25, 12, 20]),
    }
    assert layout.grouped(tables['variations_whole'])['names'] == [96, 46, 27, 46]
    assert layout.grouped(tables['variations_whole'], left_out=('token_set',))['token_set'] == [0, 0, 0, 0]

    def stored(name: str) -> list:
        return [sum(sizes[index] for sizes in layout.layout_bytes(tables, name).values()) for index in range(4)]

    assert stored('today') == [1296, 840, 674, 820]
    assert stored('whole') == [648 + 296, 470 + 76, 422 + 42, 460 + 66], "the protos, and the variations without a token set"
    assert stored('whole_with_token_set') == [648 + 390, 470 + 91, 422 + 54, 460 + 80]
    assert stored('differences') == [648 + 156, 470 + 71, 422 + 39, 460 + 66]
    assert set(layout.LAYOUT_TABLES) == set(layout.LAYOUTS) and set(sum(layout.LAYOUT_TABLES.values(), ())) == set(layout.TABLES)


def test_the_layout_experiment_says_what_it_needs(monkeypatch, tmp_path):
    monkeypatch.setattr(importlib.util, 'find_spec', lambda name, package=None: None)
    with pytest.raises(RuntimeError, match="pip install chdb"):
        layout.run('churn', tmp_path, tmp_path)


@pytest.mark.skipif(importlib.util.find_spec('chdb') is None,
                    reason="sizes tables in an in-process ClickHouse, which is not one of KATO's requirements: pip install chdb")
def test_the_engine_is_asked_what_katos_rows_take(tmp_path):
    """jobs=2, so the engine starts in a worker process and never in the one that runs the tests."""
    data = a_table(tmp_path / 'data', rows=160)
    result = layout.run('churn', data, data, learn_cap=100, gates=('similarity:0.8',), jobs=2)
    assert (result['source'], result['codecs'], result['first_second']) == ('churn', list(layout.CODECS), layout.FIRST_SECOND)
    assert set(result['engine']) == {'chdb', 'clickhouse', 'defaults'} and set(result['engine']['defaults']) == set(
        layout.ENGINE_DEFAULTS)
    (families,) = result['gates']
    tables = families['tables']
    assert list(tables) == list(layout.TABLES)
    assert families['variations'] > 0 and families['protos'] + families['variations'] == families['patterns']
    assert [tables[name]['rows'] for name in layout.TABLES] == [
        families['patterns'], families['protos'], families['variations'], families['variations']]
    statement = layout.schema_statements()[1]
    assert all(f"\n    {column} " in statement for column in tables['every_pattern']['columns'])
    assert set(tables['every_pattern']['columns']) == set(tables['protos']['columns']) == set(layout.pattern_row(events('ab c'), 1))
    assert 'difference' in tables['variations_as_differences']['columns']
    assert 'pattern_data' not in tables['variations_as_differences']['columns']
    assert {'proto', 'pattern_data', 'token_set'} <= set(tables['variations_whole']['columns'])
    for table in tables.values():
        assert list(table['part']) == list(layout.CODECS)
        for sizes in table['columns'].values():
            assert len(sizes) == 1 + len(layout.CODECS) and all(type(size) is int and size > 0 for size in sizes)
        for index, codec in enumerate(layout.CODECS, start=1):
            data_bytes = sum(sizes[index] for sizes in table['columns'].values())
            assert data_bytes < table['part'][codec]['bytes_on_disk'], "a part is its column data and more"
    names = tables['every_pattern']['columns']['name']
    assert names[0] == families['patterns'] * (40 + 8), "a name: 40 hexadecimal digits and a length of eight bytes"
    assert names[2] < names[1], "an entropy coder shortens hexadecimal digits, LZ4 does not"
    assert sum(sizes[1] for sizes in layout.layout_bytes(tables, 'whole').values()) < sum(
        sizes[1] for sizes in layout.layout_bytes(tables, 'whole_with_token_set').values())
    assert families['symbol_set_members']['protos'] + families['symbol_set_members']['variations'] == 6 * families['patterns'], \
        "a row of this table is five fields and an outcome: six distinct symbols"
    assert 'seconds' not in json.dumps(result)
    assert layout.run('churn', data, data, learn_cap=100, gates=('similarity:0.8',), jobs=2) == result, "the same bytes again"


# ---------------------------------------------------------------------------------- what a node sends up

def test_a_sequence_is_cut_into_chunks_and_a_last_symbol_alone_is_left_out():
    sequence = [[f"e{event}"] for event in range(17)]
    assert [len(part) for part in hierarchy.chunks_of(sequence, 8)] == [8, 8]
    assert [len(part) for part in hierarchy.chunks_of(sequence[:11], 8)] == [8, 3]
    assert hierarchy.chunks_of([['a', 'b']], 8) == [[['a', 'b']]], "one event of two symbols can be learned"
    assert hierarchy.chunks_of([['a']], 8) == []


@pytest.mark.parametrize("scheme", ['family+difference', 'family+splices', 'family+items'])
def test_the_symbols_of_a_difference_rebuild_the_chunk(scheme):
    rng = Rng(11)
    alphabet = [chr(ord('a') + i) for i in range(6)] + ['|', ':', '.', '1']

    def chunk():
        return [sorted({alphabet[rng.below(10)] for _ in range(1 + rng.below(3))}) for _ in range(1 + rng.below(8))]

    for _ in range(300):
        proto, other = chunk(), chunk()
        made = delta.make(proto, other, 'blocks')
        symbols = hierarchy.components(made, scheme, delta.items(proto))
        assert all(isinstance(symbol, str) for symbol in symbols) and len(set(symbols)) == len(symbols)
        assert bool(symbols) == (proto != other)
        assert delta.events_of(hierarchy.rebuild(delta.items(proto), sorted(symbols))) == other, \
            "in any order: a node sorts the symbols of an event"
    base = ['a', None, 'b', None, 'c']
    assert hierarchy.components([[2, 1, ['x', None]]], 'family+items', base) == \
        ['R|2|\"b\"', 'I|2.0|\"x\"', 'I|2.1|null'], "a dropped item is named, so only the same drop is the same symbol"
    assert hierarchy.components([[2, 1, ['x']]], 'family+splices', base) == ['S|2:1:[\"x\"]']
    assert hierarchy.components([[2, 1, ['x']]], 'family+difference', base) == ['D|[[2,1,[\"x\"]]]']
    assert hierarchy.components([[2, 1, ['x']]], 'family+member', base) == \
        hierarchy.components([], 'family+items', base) == []


def test_the_changes_of_a_difference_carry_no_position():
    base = ['a', None, 'b', None, 'c', None, 'b']
    here = hierarchy.components([[2, 1, ['x']]], 'family+changes', base)
    there = hierarchy.components([[6, 1, ['x']]], 'family+changes', base)
    assert here == there == ['+|x', '-|b'], "the same change at another place is the same symbols"
    assert hierarchy.components([[1, 2, [None, 'x', 'x']]], 'family+changes', base) == ['+|x', '-|b'], \
        "an event boundary is not a symbol, and a symbol that came twice is named once"
    assert hierarchy.components([], 'family+changes', base) == []


@pytest.fixture(scope="module")
def lower(small):
    made, occurrences, _node = small
    parts = [part for _index, sequence in occurrences for part in hierarchy.chunks_of(sequence, 8)]
    learned = feedback.learn_stream('variation:similarity:0.75', None, [(None, part) for part in parts])
    return hierarchy.Lower(learned, 'similarity', 0.75), parts


def test_what_the_lower_node_sends_up_reads_back_to_the_chunk(lower):
    lower, parts = lower
    node = lower.node
    assert lower.owner and len(lower.protos) + len(lower.owner) == len(node.data)
    for name, content in node.data.items():
        proto = lower.proto_of(name)
        assert lower.event(name, 'member') == ['M|' + name]
        assert lower.event(name, 'family') == ['F|' + proto]
        for scheme in hierarchy.SCHEMES:
            event = sorted(lower.event(name, scheme))
            read_proto, read_content = lower.read_back(event, scheme)
            assert read_proto == proto
            if scheme not in ('family', 'family+changes'):
                assert read_content == content, "the event says which chunk it was"
            if scheme != 'member':
                assert event.count('F|' + proto) == 1
            if proto == name and scheme != 'member':
                assert event == ['F|' + name], "a proto sends its own name and nothing else"
        for scheme in hierarchy.REBUILDING:
            assert lower.rebuilt(name, scheme), "from the proto and the event alone"
    assert {lower.event(name, 'family+member')[1] for name in lower.owner} == {'M|' + name for name in lower.owner}
    for name in lower.owner:
        both, changes = lower.event(name, 'family+member+changes'), lower.event(name, 'family+changes')
        assert both == [changes[0], 'M|' + name] + changes[1:]

    # An event that several chunks give is read back as the most learned of them, the first by name among equals.
    for proto in lower.protos:
        family = [name for name in node.data if lower.proto_of(name) == proto]
        most = max(node.freq[name] for name in family)
        expected = min(name for name in family if node.freq[name] == most)
        assert lower.read_back(['F|' + proto], 'family') == (proto, node.data[expected])

    # A chunk the node holds is seen as itself. One it does not hold goes where the gate sends it.
    held = lower.seen(parts[0])
    assert held['stored'] == node.name_of(parts[0]) and held['ranked'][0] == held['stored']
    assert lower.shown(parts[0], 'family+splices', 'recognized') == lower.event(held['stored'], 'family+splices')
    changed = [list(event) for event in parts[0]]
    changed[2] = ['never seen']
    new = lower.seen(changed)
    assert new['stored'] is None and new['proto'] == lower.proto_of(held['stored'])
    shown = lower.shown(changed, 'family+items', 'recognized')
    assert shown[0] == 'F|' + new['proto']
    assert [symbol for symbol in shown if symbol.endswith('|\"never seen\"')], "the item it gained is one symbol"
    assert delta.events_of(hierarchy.rebuild(delta.items(node.data[new['proto']]), shown)) == changed
    assert lower.shown(changed, 'family+member', 'recognized') == ['F|' + new['proto']], "it was never learned: no name"
    assert '+|never seen' in lower.shown(changed, 'family+member+changes', 'recognized')
    assert lower.shown(changed, 'member', 'top1') == ['M|' + new['ranked'][0]]
    assert len(lower.shown(changed, 'member', 'top5')) == len(new['ranked']) <= 5
    assert lower.shown([['nothing'], ['like it']], 'family', 'recognized') == []


def test_the_two_node_experiment_asks_every_scheme_the_same_queries(small):
    made, occurrences, _node = small
    sequences = [sequence for _index, sequence in occurrences if len(sequence) >= 12]
    source = real.Source('generated', sequences[:60], sequences[60:], [])
    result = hierarchy.run_source(source, chunk=6, gate='similarity:0.75', queries=25)
    assert result == hierarchy.run_source(source, chunk=6, gate='similarity:0.75', queries=25)
    assert result['protos'] + result['variations'] == result['chunks'] <= result['chunk_instances']
    assert 0 < result['queries'] <= 25 and result['variations'] > 0
    cells = {(cell['scheme'], cell['mode']): cell for cell in result['cells']}
    assert len(cells) == len(hierarchy.SCHEMES) * len(hierarchy.MODES) - 1 and ('member', 'recognized') not in cells
    for cell in cells.values():
        for read in (*hierarchy.READS, 'new_context'):
            tally = cell[read]
            assert max(tally['exact'], tally['first_event'], tally['family']) <= tally['answered'] <= result['queries']
            assert tally['exact'] <= tally['closeness'] <= tally['answered'] + 1e-9
        assert cell['new_context']['answered'] <= result['queries_with_a_new_context_chunk']
        assert len(cell['exact_each']) == result['queries'] and cell['exact_each'].count('1') == cell['event']['exact']
        each = [int(value) for value in cell['closeness_each'].split()]
        assert len(each) == result['queries'] and abs(sum(each) / 10000 - cell['event']['closeness']) < 0.01
    assert len(result['new_context_each']) == result['queries']
    assert result['new_context_each'].count('1') == result['queries_with_a_new_context_chunk']
    assert result['rebuilt_from_the_event'] == dict.fromkeys(hierarchy.REBUILDING, result['variations'])
    stands_for = result['chunks_an_event_stands_for']
    assert stands_for['family'] == result['chunks'] / result['protos'] and stands_for['family+changes'] >= 1
    assert all(stands_for[scheme] == 1 for scheme in hierarchy.SCHEMES if scheme not in ('family', 'family+changes'))
    for cell in cells.values():
        assert cell['event']['answered'] == cell['family']['answered'], "both reads answer when the ensemble has entries"
    upper = result['upper']
    assert upper['family']['distinct_symbols'] == result['protos'] or upper['family']['distinct_symbols'] < result['protos']
    assert upper['family']['symbols'] <= upper['family+member']['symbols'] <= upper['family+items']['symbols']


# ---------------------------------------------------------------------------------- the notes

def record(value: float, true: bool, has: bool = True, symbols: int = 5) -> dict:
    return {'candidates': 1, 'has_true_variant': has, 'symbols': symbols, 'similarity': [value, true]}


def test_what_fires_at_a_threshold():
    records = [record(0.9, True), record(0.8, False, has=False), record(0.8, True), record(0.3, True),
               {'candidates': 0, 'has_true_variant': False, 'symbols': 3}]
    assert report.fired(records, 'similarity', 0.95) == (0, 0)
    assert report.fired(records, 'similarity', 0.8) == (3, 2)
    assert report.fired(records, 'similarity', 0.0) == (4, 3)


def test_the_lowest_threshold_that_is_precise_enough():
    records = [record(0.9, True), record(0.9, True), record(0.8, True), record(0.8, False, has=False),
               record(0.7, True), record(0.7, True), record(0.7, True), record(0.2, False, has=False)]
    assert report.at_precision(records, 'similarity', 100) == (0.9, 2, 2)
    assert report.at_precision(records, 'similarity', 80) == (0.7, 7, 6), "values that are equal fire together"
    assert report.at_precision(records, 'similarity', 75) == (0.2, 8, 6)
    assert report.at_precision([record(0.5, False, has=False)], 'similarity', 50) is None


def test_the_cost_of_a_difference_in_bits_is_read_back_from_the_ratio():
    records = [{'candidates': 2, 'has_true_variant': True, 'symbols': 9, 'evidence_ratio_whole': [0.75, True],
                'self_evidence': 80.0}, {'candidates': 0, 'has_true_variant': False, 'symbols': 2}]
    with_bits = report.with_bits(records)
    assert with_bits[0]['difference_bits_whole'] == [-20.0, True] and with_bits[1] == records[1]
    assert 'difference_bits_whole' not in records[0], "the records themselves are left as they are"
    assert report.threshold_text('difference_bits_whole', -20.0) == "at most 20.0 bits"
    assert report.threshold_text('good_odds', 31.66) == "from 31.7 bits"
    assert report.threshold_text('similarity', 0.8421) == "from 0.842"
    assert report.threshold_text('one_minus_chance', 1 - 3e-10) == "from 1 - 3e-10"


def test_filled_text_is_wrapped_again_and_markup_is_left_alone():
    text = '\n'.join([
        "# A heading that is left alone, however long it is and whatever it holds, because a heading is one line "
        "and stays one line",
        "",
        "A paragraph whose",
        "lines are ragged, because a figure is rarely as long as the name it replaces, and which is long enough "
        "to be cut again.",
        "",
        "1. An item",
        "   with a continuation.",
        "10. Another, whose text is long enough to pass the width of one hundred and ten characters, so that it "
        "is wrapped once.",
        "",
        "- a bullet",
        "  that goes on",
        "| a | table |",
        "```",
        "code   is  left",
        "  as it is",
        "```",
    ])
    assert report.rewrap(text).split('\n') == [
        "# A heading that is left alone, however long it is and whatever it holds, because a heading is one line "
        "and stays one line",
        "",
        "A paragraph whose lines are ragged, because a figure is rarely as long as the name it replaces, and which "
        "is",
        "long enough to be cut again.",
        "",
        "1. An item with a continuation.",
        "10. Another, whose text is long enough to pass the width of one hundred and ten characters, so that it is",
        "    wrapped once.",
        "",
        "- a bullet that goes on",
        "| a | table |",
        "```",
        "code   is  left",
        "  as it is",
        "```",
    ]
    assert report.rewrap(report.rewrap(text)) == report.rewrap(text)
    with pytest.raises(ValueError, match="would be read as markup"):
        report.rewrap("word " * 22 + "1. and a line that would begin a numbered list")


def two_node_result(cells: dict, new: str) -> dict:
    """A two-node result of four queries: `cells` gives each (scheme, mode) its exact answers and its closeness."""
    return {'new_context_each': new, 'cells': [
        {'scheme': scheme, 'mode': mode, 'exact_each': exact, 'closeness_each': closeness}
        for (scheme, mode), (exact, closeness) in cells.items()]}


def test_a_cell_is_compared_with_what_a_node_sends_up_today_query_by_query():
    one = two_node_result({('member', 'top1'): ('1100', '10000 10000 2000 0'),
                           ('family+member', 'top1'): ('1011', '10000 5000 10000 10000')}, new='0011')
    other = two_node_result({('member', 'top1'): ('0000', '0 0 0 0'),
                             ('family+member', 'top1'): ('0001', '0 0 0 10000')}, new='1000')
    whole = report.paired([one, other], 'family+member', 'top1')
    assert (whole['queries'], whole['gained'], whole['lost']) == (8, 3, 1)
    assert (whole['closer'], whole['less_close']) == (3, 1), "the second query of the first result lost closeness"
    assert whole['p_exact'] == feedback.sign_test(3, 1) == 0.625
    assert math.isclose(whole['closeness_change'], (-0.5 + 0.8 + 1.0 + 1.0) / 8)
    new = report.paired([one, other], 'family+member', 'top1', new_only=True)
    assert (new['queries'], new['gained'], new['lost'], new['closer'], new['less_close']) == (3, 2, 0, 2, 0)
    same = report.paired([one, other], *report.BASELINE)
    assert (same['gained'], same['lost'], same['closer'], same['less_close'], same['p_exact']) == (0, 0, 0, 0, 1.0)
    assert report.pair_text(3, 1, 0.625) == "3, 1 (0.625)"
    assert ('member', 'recognized') not in report.cells_of(hierarchy.SCHEMES)
    assert len(report.cells_of(hierarchy.SCHEMES)) == len(hierarchy.SCHEMES) * len(hierarchy.MODES) - 1


def test_the_notes_are_built_from_the_result_files():
    """Every table and every figure of the notes comes from a result file, so building them again changes nothing."""
    assert report.build(PILOT) == (PILOT / 'notes.md').read_text()


def test_run_json_describes_the_result_files():
    described = json.loads((PILOT / 'run.json').read_text())
    assert described['results'] == {name: run.digest(PILOT / name) for name in run.result_files()}
    settings = described['settings']
    assert settings['feedback']['arms'] == list(feedback.ARMS) and settings['feedback']['seeds'] == list(run.SEEDS)
    assert described['kato']['unchanged'] is True, "the results were made with kato/ as it was committed"
    assert len(described['kato']['tree']) == 40
    for seed in run.SEEDS:
        result = json.loads((PILOT / f'feedback_{seed}.json').read_text())
        assert (result['seed'], result['library_patterns'], result['queries']) == (
            seed, run.FEEDBACK_PATTERNS, feedback.QUERIES)
        assert [arm['arm'] for arm in result['arms']] == list(feedback.ARMS)
    stored = separation.read(str(PILOT / 'separation.json.gz'))
    assert (stored['seed'], stored['library_patterns']) == (separation.SEED, run.SEPARATION_PATTERNS)


def test_every_statement_the_notes_make_about_the_results_holds():
    statements = report.claims(report.load(PILOT))
    assert len(statements) > 15
    assert [statement for statement, holds in statements if not holds] == []


def test_notes_are_refused_when_they_say_what_the_results_do_not(tmp_path):
    for name in [*run.result_files(), 'run.json']:
        shutil.copy(PILOT / name, tmp_path / name)
    assert report.build(tmp_path, template="{{fb.queries}} queries") == "400 queries"
    with pytest.raises(KeyError, match="no result gives"):
        report.build(tmp_path, template="{{fb.quarrels}}")

    # A lossy arm that answers more queries right than `all`: the notes say none does.
    path = tmp_path / f'feedback_{run.SEEDS[0]}.json'
    result = json.loads(path.read_text())
    arms = {arm['arm']: arm for arm in result['arms']}
    arms['count:similarity:0.9']['right'] = arms['all']['right'] + 1
    run.write_json(result, path)
    with pytest.raises(ValueError, match="run.json does not describe these result files"):
        report.build(tmp_path)
    described = json.loads((tmp_path / 'run.json').read_text())
    described['results'][path.name] = run.digest(path)
    run.write_json(described, tmp_path / 'run.json')
    with pytest.raises(ValueError, match="seed 1: every arm on the plain stream that does not store the STM"):
        report.build(tmp_path)


# ---------------------------------------------------------------------------------- the real-data run

def test_the_real_notes_are_built_from_the_result_files():
    assert report.build_real(REAL) == (REAL / 'notes.md').read_text()


def test_the_real_run_json_describes_the_result_files_and_the_data():
    described = json.loads((REAL / 'run.json').read_text())
    assert described['suite'] == 'real'
    assert described['results'] == {name: run.digest(REAL / name) for name in run.real_files()}
    assert described['kato']['unchanged'] is True, "the results were made with kato/ as it was committed"
    settings = described['settings']
    assert (settings['learn_cap'], settings['queries']) == (run.REAL_LEARN, run.REAL_QUERIES)
    assert settings['feedback'] == {'sources': list(real.SOURCES), 'arms': list(feedback.REAL_ARMS),
                                    'recall_threshold': feedback.RECALL}
    assert settings['order'] == {'sources': list(real.SOURCES), 'arms': list(order.ARMS)}
    assert settings['hierarchy']['schemes'] == list(hierarchy.SCHEMES)
    assert settings['hierarchy']['gates'] == list(run.HIERARCHY_GATES)

    # The data that was read is the pinned data, and the tables come from one commit of kato-tutorials.
    files = described['data']['files']
    assert set(files) == set(real.SOURCES)
    for key in real.SEQUENCES:
        for download in datasets.DATASETS[key].downloads:
            assert len(files[key][download.filename]) == 64
            if download.sha256:
                assert files[key][download.filename] == download.sha256
    assert len(described['data']['kato_tutorials_commit']) == 40

    for key in real.SOURCES:
        result = json.loads((REAL / f'feedback_{key}.json').read_text())
        assert (result['source'], result['learn_cap']) == (key, run.REAL_LEARN)
        assert [arm['arm'] for arm in result['arms']] == list(feedback.REAL_ARMS)
        assert result['learns'] <= run.REAL_LEARN and 0 < result['queries'] <= run.REAL_QUERIES
        ordered = json.loads((REAL / f'order_{key}.json').read_text())
        assert (ordered['source'], [arm['arm'] for arm in ordered['arms']]) == (key, list(order.ARMS))
    for gate in run.HIERARCHY_GATES:
        for key in run.HIERARCHY_SOURCES:
            result = json.loads((REAL / run.hierarchy_file(key, gate)).read_text())
            assert (result['source'], result['gate'], result['chunk']) == (key, gate, run.HIERARCHY_CHUNK)
            assert {(cell['scheme'], cell['mode']) for cell in result['cells']} == set(report.cells_of(hierarchy.SCHEMES))


def test_every_statement_the_real_notes_make_about_the_results_holds():
    statements = report.real_claims(report.load_real(REAL))
    assert len(statements) > 60
    assert [statement for statement, holds in statements if not holds] == []


def test_real_notes_are_refused_when_they_say_what_the_results_do_not(tmp_path):
    for name in [*run.real_files(), 'run.json']:
        shutil.copy(REAL / name, tmp_path / name)
    assert report.build_real(tmp_path, template="{{real.sources}} data sets") == f"{len(real.SOURCES)} data sets"
    with pytest.raises(KeyError, match="no result gives"):
        report.build_real(tmp_path, template="{{real.quarrels}}")

    # A variation arm whose answers differ from `all`'s: the notes say none does.
    path = tmp_path / 'feedback_hdfs.json'
    result = json.loads(path.read_text())
    next(arm for arm in result['arms'] if arm['arm'] == 'variation:similarity:0.8')['answers_differing_from_all'] = 1
    run.write_json(result, path)
    with pytest.raises(ValueError, match="run.json does not describe these result files"):
        report.build_real(tmp_path)
    described = json.loads((tmp_path / 'run.json').read_text())
    described['results'][path.name] = run.digest(path)
    run.write_json(described, tmp_path / 'run.json')
    with pytest.raises(ValueError, match="every variation arm holds `all`'s patterns and gives `all`'s answers"):
        report.build_real(tmp_path)


# ---------------------------------------------------------------------------------- the design run

def test_the_design_notes_are_built_from_the_result_files():
    assert report_design.build(DESIGN) == (DESIGN / 'notes.md').read_text()


def test_the_design_run_json_describes_the_result_files_and_the_data():
    described = json.loads((DESIGN / 'run.json').read_text())
    assert described['suite'] == 'design'
    assert len(run.design_files()) == len(run.DESIGN_EXPERIMENTS) * len(real.SOURCES) == 45
    assert described['results'] == {name: run.digest(DESIGN / name) for name in run.design_files()}
    assert described['kato']['unchanged'] is True, "the results were made with kato/ as it was committed"
    assert described['data'] == json.loads((REAL / 'run.json').read_text())['data'], "the files the real suite read"
    settings = described['settings']
    assert (settings['learn_cap'], settings['queries'], settings['sources'], settings['recall_threshold']) == (
        run.REAL_LEARN, run.REAL_QUERIES, list(real.SOURCES), feedback.RECALL)
    assert settings['guard'] == {'arms': list(guard.ARMS), 'gates': list(guard.GATES), 'modes': list(guard.MODES)}
    assert settings['online'] == {'stream': online.STREAM, 'gates': list(online.GATES), 'arms': online.arms_of()}
    assert settings['naming'] == {
        'sequence_gates': list(naming.SEQUENCE_GATES), 'chunk_gates': list(naming.CHUNK_GATES),
        'chunk': run.HIERARCHY_CHUNK, 'chunk_sources': list(run.HIERARCHY_SOURCES), 'namings': list(naming.NAMINGS)}
    assert settings['search'] == {'gates': list(search.GATES), 'recall_thresholds': list(search.RECALLS),
                                  'paths': list(search.PATHS)}
    sized = settings['layout']
    assert (sized['gates'], sized['tables'], sized['layouts'], sized['codecs'], sized['first_second']) == (
        list(layout.GATES), list(layout.TABLES), list(layout.LAYOUTS), list(layout.CODECS), layout.FIRST_SECOND)
    # The schema the tables were made from is recorded, not compared: the file may change after a run.
    assert list(sized['schema']) == ['config/clickhouse/init.sql'] and len(sized['schema']['config/clickhouse/init.sql']) == 64

    engines = []
    for key in real.SOURCES:
        guarded = json.loads((DESIGN / f'guard_{key}.json').read_text())
        assert (guarded['source'], [arm['arm'] for arm in guarded['arms']]) == (key, list(guard.ARMS))
        assert 0 < guarded['queries'] <= run.REAL_QUERIES
        assert all(len(arm['right_each']) == guarded['queries'] and arm['right'] == arm['right_each'].count('1')
                   for arm in guarded['arms'])
        followed = json.loads((DESIGN / f'online_{key}.json').read_text())
        assert (followed['source'], [arm['arm'] for arm in followed['arms']]) == (key, online.arms_of())
        assert all(len(arm['right_each']) == followed['stream'] <= online.STREAM for arm in followed['arms'])
        named = json.loads((DESIGN / f'naming_{key}.json').read_text())
        levels = [('sequences', gate) for gate in naming.SEQUENCE_GATES] + [
            ('chunks', gate) for gate in naming.CHUNK_GATES if key in run.HIERARCHY_SOURCES]
        assert (named['source'], [(level['level'], level['gate']) for level in named['levels']]) == (key, levels)
        searched = json.loads((DESIGN / f'search_{key}.json').read_text())
        assert (searched['source'], [families['gate'] for families in searched['gates']]) == (key, list(search.GATES))
        for families in searched['gates']:
            assert [at['recall_threshold'] for at in families['recalls']] == list(search.RECALLS)
            assert all([path['path'] for path in at['paths']] == list(search.PATHS) for at in families['recalls'])
        stored = json.loads((DESIGN / f'layout_{key}.json').read_text())
        assert (stored['source'], stored['codecs'], [families['gate'] for families in stored['gates']]) == (
            key, list(layout.CODECS), list(layout.GATES))
        assert all(list(families['tables']) == list(layout.TABLES) for families in stored['gates'])
        engines.append(stored['engine'])
    assert all(engine == engines[0] for engine in engines) and engines[0]['clickhouse'] and engines[0]['chdb']
    assert 'seconds' not in (DESIGN / 'guard_hdfs.json').read_text() + (DESIGN / 'layout_hdfs.json').read_text()


def test_every_statement_the_design_notes_make_about_the_results_holds():
    statements = report_design.claims(report_design.load(DESIGN))
    assert len(statements) > 250
    assert [statement for statement, holds in statements if not holds] == []
    said = [statement for statement, _holds in statements]
    assert "the design suite read the files the real suite read" in said, "the two suites are compared arm by arm"
    assert "hdfs, count:similarity:0.8: the node of the real suite, by its patterns and its answers" in said


def test_design_notes_are_refused_when_they_say_what_the_results_do_not(tmp_path):
    for name in [*run.design_files(), 'run.json']:
        shutil.copy(DESIGN / name, tmp_path / name)
    assert report_design.build(tmp_path, template="{{design.sources}} data sets") == f"{len(real.SOURCES)} data sets"
    with pytest.raises(KeyError, match="no result gives"):
        report_design.build(tmp_path, template="{{design.quarrels}}")
    with pytest.raises(ValueError, match="would be read as a list item"):
        report_design.build(tmp_path, template="The data sets are\n{{design.sources}}. More follows.")

    # A content name that holds a sequence twice: the notes say none does.
    path = tmp_path / 'naming_hdfs.json'
    result = json.loads(path.read_text())
    result['levels'][0]['content']['sequences_held_more_than_once'] = 1
    run.write_json(result, path)
    with pytest.raises(ValueError, match="run.json does not describe these result files: naming_hdfs.json"):
        report_design.build(tmp_path)
    described = json.loads((tmp_path / 'run.json').read_text())
    described['results'][path.name] = run.digest(path)
    run.write_json(described, tmp_path / 'run.json')
    with pytest.raises(ValueError, match="hdfs, sequences, similarity:0.8: a content name holds no sequence twice"):
        report_design.build(tmp_path)


def test_two_arms_are_compared_query_by_query():
    assert report_design.against('1100', '1010') == (1, 1, 1.0)
    gained, lost, p = report_design.against('1111110', '0000001')
    assert (gained, lost) == (6, 1) and p == feedback.sign_test(6, 1)
    assert (report_design.said(0.6251), report_design.said(0.0001)) == ("p = 0.625", "p < 0.001")
    with pytest.raises(ValueError):
        report_design.against('11', '1')


def test_every_link_of_the_studys_pages_leads_to_a_file():
    pages = [PILOT / 'notes.md', REAL / 'notes.md', DESIGN / 'notes.md', ADR,
             REPO / 'benchmarks' / 'variation_learning' / 'README.md', REPO / 'benchmarks' / 'README.md']
    found = 0
    for page in pages:
        for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", page.read_text()):
            if target.startswith(('http://', 'https://')):
                continue
            assert (page.parent / target).exists(), f"{page.name}: {target}"
            found += 1
    assert found >= 8


def test_the_study_names_no_release():
    """Release numbers belong in CHANGELOG.md; run.json records the code the run was made with, as data."""
    package = REPO / 'benchmarks' / 'variation_learning'
    for path in [PILOT / 'notes.md', REAL / 'notes.md', DESIGN / 'notes.md', ADR, package / 'README.md',
                 package / 'notes_template.md', package / 'notes_real_template.md', package / 'notes_design_template.md']:
        assert kato.__version__ not in path.read_text(), path.name
