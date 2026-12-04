"""
Fast (RapidFuzz) vs exact (difflib) token matching give the same predictions.

Token-level matching has two modes in kato/searches/pattern_search.py:

- fast  (KATO_USE_FAST_MATCHING=true, the default): RapidFuzz scores every
  candidate with 2 * LCS(pattern, state) / (P + L) and discards those below
  recall_threshold. That score is only a prefilter.
- exact (KATO_USE_FAST_MATCHING=false): no prefilter.

In both, the survivors go through difflib's matching blocks
(kato/informatics/extractor.py, a copy of difflib.SequenceMatcher without the
junk heuristic). The blocks give matches, past/present/future, missing,
extras and fragmentation, and `similarity` is their ratio, 2 * M / (P + L), so
every field comes from one alignment and recall_threshold is applied to it.

The prefilter is safe because difflib's blocks are a common subsequence:
M <= LCS, so a pattern the LCS score rejects can never reach the threshold.
The LCS can be larger (difflib takes the longest block first and can miss
it), which is why the LCS score must not be reported as the similarity.

Before this, the fast mode reported the LCS score as `similarity`, so it
could disagree with `matches` and return patterns the exact mode did not; and
its score / 100 re-check dropped patterns sitting exactly on thresholds such
as 2/3. These tests pin the fix.

No services needed: everything runs in process.
"""

import random

import pytest

from kato.filters.recall_bounds import similarity_upper_bound
from kato.informatics.extractor import SequenceMatcher
from kato.representations.prediction import Prediction
from kato.searches import pattern_search
from kato.searches.pattern_search import (
    InformationExtractor,
    _lcs_ratio_scorer,
    _match_batch,
)

pytestmark = pytest.mark.skipif(
    not pattern_search.RAPIDFUZZ_AVAILABLE,
    reason='the fast matcher needs rapidfuzz',
)

from rapidfuzz import process  # noqa: E402  (after the skip guard)
from rapidfuzz.distance import LCSseq  # noqa: E402

FIELDS = ('similarity', 'matches', 'past', 'present', 'future', 'missing',
          'extras', 'evidence', 'confidence', 'snr', 'fragmentation')


def _extractor(fast, token=True):
    return InformationExtractor(use_fast_matcher=fast, use_token_matching=token)


def _rows(pattern, state, threshold, fast, token=True, weights=None):
    """The searcher's matcher, exactly as causalBeliefAsync calls it."""
    return _match_batch(state, [('p', pattern)], threshold, token, fast,
                        0.0, weights, _extractor(fast, token))


def _predict(pattern_events, stm_events, fast, threshold=0.0):
    """Match one pattern and build its Prediction, as the searcher does."""
    pattern = [s for e in pattern_events for s in e]
    state = [s for e in stm_events for s in e]
    rows = _rows(pattern, state, threshold, fast)
    if not rows:
        return None
    (_pid, _pattern, matches, past, present, missing, extras, similarity,
     blocks, anomalies, weighted, alignment) = rows[0]
    prediction = Prediction(
        {'name': 'p', 'pattern_data': pattern_events, 'length': len(pattern),
         'frequency': 1, 'emotives': {}},
        matches, past, present, missing, extras, similarity, blocks,
        fuzzy_matches=anomalies, stm_events=stm_events,
        weighted_similarity=weighted, alignment=alignment)
    return {k: prediction[k] for k in FIELDS}


def _difflib_matched(pattern, state):
    matcher = SequenceMatcher()
    matcher.set_seq1(pattern)
    matcher.set_seq2(state)
    return sum(block.size for block in matcher.get_matching_blocks())


def _events(text):
    return [[word] for word in text.split()]


def _random_pairs(seed, count):
    rng = random.Random(seed)
    for _ in range(count):
        vocab = rng.choice(['ab', 'abc', 'abcd', 'abcdefgh'])
        pattern = [rng.choice(vocab) for _ in range(rng.randint(1, 12))]
        state = [rng.choice(vocab) for _ in range(rng.randint(1, 8))]
        yield pattern, state


# 16 pattern tokens, 4 STM tokens. The LCS is ['the', 'was'] (2); difflib's
# blocks find only ['was'] (1): its first, longest block is 'was' at pattern 1
# / state 3, which leaves nothing to the right in the state and only 'it' to
# the left in the pattern.
HEADLINE_PATTERN = _events(
    'it was the age of wisdom it was the age of foolishness it was the epoch')
HEADLINE_STM = _events('the best times was')

# (name, pattern events, STM events, LCS, difflib M)
CASES = [
    ('headline_lcs_beats_greedy', HEADLINE_PATTERN, HEADLINE_STM, 2, 1),
    ('identical', _events('a b c d'), _events('a b c d'), 4, 4),
    ('prefix_with_extras', _events('a b c d e'), _events('a x b c'), 3, 3),
    ('shifted_block', _events('a b c d x'), _events('x a b c d'), 4, 4),
    ('multi_symbol_events', [['a', 'b'], ['c'], ['d', 'e']],
     [['a', 'c'], ['e', 'q']], 3, 3),
    ('greedy_takes_long_block', _events('b c d a x y'), _events('a x y b c d e'), 3, 3),
    ('blocks_combine_to_lcs', _events('x a y b z'), _events('a b z x y'), 3, 3),
]
IDS = [c[0] for c in CASES]


# ── One alignment for every field, in both modes ─────────────────────────────

@pytest.mark.parametrize('name,pattern,stm,lcs,difflib_m', CASES, ids=IDS)
def test_case_table_lcs_and_difflib_counts(name, pattern, stm, lcs, difflib_m):
    flat_p = [s for e in pattern for s in e]
    flat_s = [s for e in stm for s in e]
    assert LCSseq.similarity(flat_p, flat_s) == lcs
    assert _difflib_matched(flat_p, flat_s) == difflib_m


@pytest.mark.parametrize('name,pattern,stm,lcs,difflib_m', CASES, ids=IDS)
def test_fast_and_exact_give_identical_predictions(name, pattern, stm, lcs, difflib_m):
    fast = _predict(pattern, stm, fast=True)
    exact = _predict(pattern, stm, fast=False)
    assert fast == exact          # every field, similarity included, to the bit


@pytest.mark.parametrize('name,pattern,stm,lcs,difflib_m', CASES, ids=IDS)
def test_similarity_agrees_with_matches(name, pattern, stm, lcs, difflib_m):
    total = sum(map(len, pattern)) + sum(map(len, stm))
    for fast in (True, False):
        p = _predict(pattern, stm, fast=fast)
        assert len(p['matches']) == difflib_m
        assert p['similarity'] == 2.0 * len(p['matches']) / total


def test_headline_case_values():
    for fast in (True, False):
        p = _predict(HEADLINE_PATTERN, HEADLINE_STM, fast=fast)
        assert p['similarity'] == pytest.approx(0.1)   # 2 * 1 / (16 + 4), not 2 * 2 / 20
        assert p['matches'] == ['was']
        assert p['past'] == [['it']]
        assert p['present'] == [['was']]
        assert p['missing'] == [[]]
        assert p['extras'] == [['the'], ['best'], ['times'], []]
        assert p['evidence'] == pytest.approx(1 / 16)
        assert p['confidence'] == 1.0
        assert p['snr'] == pytest.approx(-0.2)         # (2 - 3) / (2 + 3)
        assert p['fragmentation'] == 0.0


@pytest.mark.parametrize('threshold,kept', [(0.1, True), (0.15, False), (0.2, False)])
def test_headline_case_is_gated_on_the_reported_similarity(threshold, kept):
    """The LCS score (0.2) passes the prefilter at 0.15; the pattern is still dropped."""
    pattern = [s for e in HEADLINE_PATTERN for s in e]
    state = [s for e in HEADLINE_STM for s in e]
    assert bool(_rows(pattern, state, threshold, fast=True)) is kept
    assert bool(_rows(pattern, state, threshold, fast=False)) is kept


@pytest.mark.parametrize('threshold', [0.1, 0.2, 0.25, 0.3, 1 / 3, 0.5, 0.6, 2 / 3, 0.75])
def test_fast_and_exact_keep_the_same_patterns(threshold):
    for pattern, state in _random_pairs(int(threshold * 1000), 3000):
        fast = _rows(pattern, state, threshold, fast=True)
        exact = _rows(pattern, state, threshold, fast=False)
        assert fast == exact, (pattern, state)


def test_pattern_exactly_on_a_two_thirds_threshold_is_kept():
    """2 * 1 / 3 meets recall_threshold 2/3; the LCS score / 100 is one ulp below it."""
    threshold = 2 / 3
    pattern, state = ['s0', 'x0'], ['s0']
    assert _lcs_ratio_scorer(state, pattern) / 100.0 < threshold
    for fast in (True, False):
        rows = _rows(pattern, state, threshold, fast=fast)
        assert rows and rows[0][7] == threshold


def test_fast_keeps_everything_exact_keeps_on_the_boundary():
    for threshold in (1 / 3, 2 / 3):
        for total in range(2, 40):
            for m in range(1, total // 2 + 1):
                if 2.0 * m / total != threshold:
                    continue
                state = [f's{i}' for i in range(m)]
                pattern = state + [f'x{i}' for i in range(total - 2 * m)]
                assert _rows(pattern, state, threshold, fast=False), (m, total)
                assert _rows(pattern, state, threshold, fast=True), (m, total)


def test_weighted_similarity_equals_similarity_under_equal_weights():
    pattern = [s for e in HEADLINE_PATTERN for s in e]
    state = [s for e in HEADLINE_STM for s in e]
    weights = dict.fromkeys(set(pattern) | set(state), 1.0)
    row = _rows(pattern, state, 0.0, fast=True, weights=weights)[0]
    assert row[7] == pytest.approx(0.1)
    assert row[10] == pytest.approx(row[7])


def test_fuzzy_tokens_count_matches_outside_the_blocks():
    """With fuzzy_token_threshold > 0, matches is per-token and ignores order.

    Similarity stays the ratio of the exact blocks: fuzzy matches do not raise it.
    """
    info = _extractor(True).extract_prediction_info(['a', 'b'], ['b', 'a'], 0.0,
                                                    fuzzy_token_threshold=0.9)
    matches, similarity = info[1], info[6]
    assert sorted(matches) == ['a', 'b']
    assert similarity == pytest.approx(0.5)        # one exact block: 2 * 1 / 4


# ── The prefilter ────────────────────────────────────────────────────────────

def test_token_scorer_receives_lists_not_joined_strings():
    seen = []

    def spy(query, choice, **kwargs):
        seen.append((type(query), type(choice), sorted(kwargs)))
        return _lcs_ratio_scorer(query, choice, **kwargs)

    process.extract(['the', 'was'], {'p': ['the', 'x', 'was']}, scorer=spy,
                    score_cutoff=0, limit=None)
    assert seen == [(list, list, ['score_cutoff'])]


def test_token_lcs_counts_tokens_not_characters():
    # Joined strings would share 'ab c' (4 characters); the tokens share 'ab'.
    assert _lcs_ratio_scorer(['ab', 'cd'], ['ab', 'ce']) == pytest.approx(50.0)


def test_lcs_is_never_below_difflib_blocks():
    """What makes the prefilter safe: M <= LCS. Integers, no floats."""
    strictly_greater = 0
    for pattern, state in _random_pairs(20261203, 20000):
        lcs = LCSseq.similarity(pattern, state)
        m = _difflib_matched(pattern, state)
        assert lcs >= m, (pattern, state)
        strictly_greater += lcs > m
    # Not rare: on these small alphabets about one pair in ten.
    assert strictly_greater > 0


def test_recall_bound_is_safe_for_the_reported_similarity():
    """The ClickHouse bound caps 2*LCS/T, so it caps difflib's 2*M/T as well."""
    for pattern, state in _random_pairs(424242, 20000):
        m = _difflib_matched(pattern, state)
        bound = similarity_upper_bound(pattern, set(state), len(state))
        assert 2 * m * bound.denominator <= bound.numerator * (len(pattern) + len(state))


# ── Paths and modes this change leaves alone ─────────────────────────────────

def test_character_mode_fast_and_exact_are_different_metrics():
    """Character mode is unchanged: fast is fuzz.ratio on joined strings,
    exact falls back to token difflib. Neither bounds the other.
    """
    pattern, state = ['a', 'q', 'q'], ['q']
    exact = _extractor(False, token=False).extract_prediction_info(pattern, state, 0.0)[6]
    fast = _extractor(True, token=False).extract_prediction_info(pattern, state, 0.0)[6]
    assert exact == pytest.approx(0.5)       # tokens: 2 * 1 / 4
    assert fast == pytest.approx(2 / 6)      # 'a q q' vs 'q': 2 * 1 / 6
    assert _rows(pattern, state, 0.5, fast=False, token=False)
    assert not _rows(pattern, state, 0.5, fast=True, token=False)


def test_single_symbol_state_scores_the_same_in_both_modes():
    """_single_symbol_candidates always builds a fast extractor with cutoff 0.0.

    It calls extract_prediction_info directly, not _match_batch; the result
    is the same in both modes.
    """
    rng = random.Random(11)
    for _ in range(500):
        pattern = [rng.choice('abcde') for _ in range(rng.randint(1, 8))]
        symbol = rng.choice(pattern)
        # As _single_symbol_candidates calls it.
        fast = _extractor(True).extract_prediction_info(
            pattern, [symbol], cutoff=0.0, fuzzy_token_threshold=0.0, weights=None)
        exact = _extractor(False).extract_prediction_info(
            pattern, [symbol], cutoff=0.0, fuzzy_token_threshold=0.0, weights=None)
        assert fast == exact
