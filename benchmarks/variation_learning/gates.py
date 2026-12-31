"""Gate values: how well does a stored pattern explain the short-term memory a learn is about to store?

Every value is read from fields a prediction already has and from the node's
symbol counts. None of them is a field of the prediction object.

The model is the one behind `bayesian_likelihood` (docs/research/bayesian-framework-for-kato.md):

    W       = sum over matches of log2((1 - e) / q(s))  -  log2(1 / e) x (missing + extras)
    W_self  = sum over the STM's symbols of log2((1 - e) / q(s))

`W_self` is the weight of evidence the STM would earn against a pattern
identical to itself. Their difference is exact:

    W_self - W  =  log2(1 / e) x missing  +  sum over extras of (log2(1 / e) + log2((1 - e) / q(s)))

which is the cost, in the model's bits, of turning the pattern's `present` into
the STM: one penalty to drop a symbol, one penalty and the symbol's own bits to
add one. So `W / W_self`, the evidence ratio, is one minus the size of that
difference as a share of the STM stored whole.

    evidence_ratio          W / W_self
    evidence_ratio_whole    (W - log2(1 / e) x symbols of the pattern in past and future) / W_self
    odds_ratio              good_odds / W_self            the prior added
    similarity              the prediction's own `similarity`
    information_coverage    bits of the matched symbols / bits of the STM's symbols
    information_dice        2 x bits matched / (bits of the STM + bits of `present`)
    information_similarity  2 x bits matched / (bits of the STM + bits of the whole pattern):
                            `similarity` with each symbol counted by its bits instead of as one
    bayesian_posterior      of the candidate with the highest good_odds
    one_minus_chance        1 - chance_posterior of the request
    good_odds               of the candidate with the highest good_odds: in bits, so with no upper end

`evidence_ratio` takes the unobserved past and future of a pattern as given, as
`bayesian_likelihood` does, so any stretch of a longer pattern scores 1.
`evidence_ratio_whole` charges them as missing.
"""

from __future__ import annotations

from benchmarks.variation_learning.node import count
from kato.filters.recall_bounds import compute_recall_bound
from kato.informatics.prediction_metrics import PENALTY_BITS

# Values of one prediction, values that take the whole ensemble, and the one value that is in bits.
PREDICTION_VALUES = ('evidence_ratio_whole', 'evidence_ratio', 'odds_ratio', 'similarity',
                     'information_similarity', 'information_coverage', 'information_dice')
ENSEMBLE_VALUES = ('bayesian_posterior', 'one_minus_chance')
BIT_VALUES = ('good_odds',)
GATE_VALUES = PREDICTION_VALUES + ENSEMBLE_VALUES + BIT_VALUES


def self_bits(state, node) -> tuple[float, float]:
    """(bits of the STM by chance, W_self). Symbols are added in STM order."""
    information = 0.0
    evidence = 0.0
    for symbol in state:
        information += node.rarity_bits[symbol]
        evidence += node.match_bits[symbol]
    return information, evidence


def gate_values(prediction, state, node, own=None) -> dict:
    """The gate values of one scored prediction, with the counts they were made from.

    `own` is `self_bits(state, node)` when the caller has it already.
    """
    information, w_self = own if own is not None else self_bits(state, node)
    w = prediction['bayesian_likelihood']
    outside = count(prediction['past']) + count(prediction['future'])
    matched_information = 0.0
    for symbol in prediction['matches']:
        matched_information += node.rarity_bits[symbol]
    present_information = 0.0
    for event in prediction['present']:
        for symbol in event:
            present_information += node.rarity_bits[symbol]
    both = information + present_information
    pattern_information = present_information
    for part in (prediction['past'], prediction['future']):
        for event in part:
            for symbol in event:
                pattern_information += node.rarity_bits[symbol]
    whole = information + pattern_information
    return {
        'name': prediction['name'],
        'similarity': prediction['similarity'],
        'matches': len(prediction['matches']),
        'missing': count(prediction['missing']),
        'extras': count(prediction['extras']),
        'outside': outside,
        'W': w,
        'G': prediction['good_odds'],
        'posterior': prediction['bayesian_posterior'],
        'I': information,
        'W_self': w_self,
        'evidence_ratio': w / w_self if w_self else 0.0,
        'evidence_ratio_whole': (w - PENALTY_BITS * outside) / w_self if w_self else 0.0,
        'odds_ratio': prediction['good_odds'] / w_self if w_self else 0.0,
        'information_coverage': matched_information / information if information else 0.0,
        'information_dice': 2.0 * matched_information / both if both else 0.0,
        'information_similarity': 2.0 * matched_information / whole if whole else 0.0,
    }


def passes(bound, shared: int, symbols: int, length: int) -> bool:
    """KATO's recall bound for one pattern (kato.filters.recall_bounds), as its ClickHouse query evaluates it.

    `symbols` is the pattern's length, `shared` how many of its symbols the STM holds, `length` the STM's.
    """
    return (bound.min_length <= symbols <= bound.max_length
            and 2 * shared * bound.den >= bound.num * (symbols + length))


def reach(key: str, threshold: float, state: list, node):
    """What a pattern must satisfy to reach `threshold` on the gate value `key`, as a test of two counts.

    Returns `test(symbols of the pattern, symbols of the pattern that the STM holds)`, or None when no test
    is known for `key` and every pattern has to be matched. The test is a necessary condition: it never fails
    a pattern that reaches the threshold. A gate value of one prediction does not depend on the other
    candidates, so a gate asked only about the patterns that pass chooses as a gate asked about all of them.

        similarity              KATO's own recall bound, at the gate's threshold in place of the session's
                                `recall_threshold`.
        evidence_ratio_whole    With M matches, the value times W_self is the bits of the matches less
                                PENALTY_BITS x (symbols of the STM + symbols of the pattern - 2 M). M is at
                                most the smallest of three counts: the STM's symbols, the pattern's, and
                                the pattern's symbols that the STM holds. The bits of M matches are at most
                                those of the STM's M symbols with the most bits.

    Both tests read counts a ClickHouse query can take, as KATO's recall bound does.
    """
    length = len(state)
    if key == 'similarity':
        bound = compute_recall_bound(state, threshold, True)
        if not bound.applied:
            return None
        return lambda symbols, shared: passes(bound, shared, symbols, length)
    if key == 'evidence_ratio_whole':
        _information, w_self = self_bits(state, node)
        if w_self <= 0.0:
            return None
        best = [0.0]
        for bits in sorted((max(node.match_bits[symbol], 0.0) for symbol in state), reverse=True):
            best.append(best[-1] + bits)
        need = threshold * w_self
        need -= 1e-9 * max(1.0, abs(need))        # never tighter than the value's own floating-point arithmetic

        def test(symbols: int, shared: int) -> bool:
            most = min(shared, length, symbols)
            return best[most] + 2.0 * PENALTY_BITS * most - PENALTY_BITS * (length + symbols) >= need

        return test
    return None


def top_by_odds(predictions):
    """The candidate with the highest good_odds; equal odds go to the name that sorts last, as KATO ranks."""
    return max(predictions, key=lambda p: (p['good_odds'], p['name']))


def read_all(predictions, state, node) -> list[dict]:
    """The gate values of every candidate of one request."""
    own = self_bits(state, node)
    return [gate_values(prediction, state, node, own) for prediction in predictions]


def best_of(values: list[dict], key: str) -> dict:
    """The gate values of the candidate with the highest `key`.

    Equal values go to the higher good_odds, then to the name that sorts last:
    a total order, so the choice cannot depend on the order the candidates
    arrive in.
    """
    return max(values, key=lambda v: (v[key], v['G'], v['name']))


def choose(predictions, scores, node, state, key, threshold, allowed=None) -> str | None:
    """The pattern the gate sends this STM to, or None when no candidate reaches `threshold`.

    `allowed`, when given, says which candidates may be chosen. The others are
    left out of the choice only: a value of the whole ensemble
    (`one_minus_chance`) is still the whole ensemble's.
    """
    if not predictions:
        return None
    if key not in GATE_VALUES:
        raise ValueError(f"unknown gate value {key!r}: one of {', '.join(GATE_VALUES)}")
    if allowed is not None:
        predictions = [prediction for prediction in predictions if allowed(prediction)]
        if not predictions:
            return None
    if key in PREDICTION_VALUES:
        chosen = best_of(read_all(predictions, state, node), key)
        return chosen['name'] if chosen[key] >= threshold else None
    top = top_by_odds(predictions)
    if key == 'good_odds':
        value = top['good_odds']
    elif key == 'one_minus_chance':
        value = 1.0 - scores.chance_posterior
    else:
        value = top['bayesian_posterior']
    return top['name'] if value >= threshold else None
