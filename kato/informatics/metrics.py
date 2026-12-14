import logging
from collections import Counter
from functools import reduce
from math import log, log2, log10
from operator import add
from os import environ

from kato import resolve_log_level

logger = logging.getLogger('kato.informatics.metrics')
logger.setLevel(resolve_log_level(environ.get('LOG_LEVEL', 'INFO')))


def average_emotives(record: list[dict[str, float]]) -> dict[str, float]:
    """Average the list of emotive dicts throughout these sequence's observations.

    Averages the emotives in a list (e.g. predictions ensemble or percepts).
    Average is used instead of sum because emotive states are expected to persist
    throughout event updates that shouldn't increase/decrease the perceived emotives.

    Args:
        record: List of emotive dictionaries, e.g. [{'e1': 4, 'e2': 5}, {'e2': 6}, {'e1': 5, 'e3': -4}]

    Returns:
        Dictionary with averaged emotive values for each emotive key.

    Example:
        >>> average_emotives([{'happy': 4, 'sad': 2}, {'happy': 6}, {'sad': 4}])
        {'happy': 5.0, 'sad': 3.0}
    """
    logger.debug(f'average_emotives record: {record}')
    new_dict: dict[str, list[float]] = {}
    for bunch in record:
        logger.debug(bunch)
        for e, v in bunch.items():
            if e not in new_dict:
                new_dict[e] = [v]
            else:
                new_dict[e].append(v)
    avg_dict: dict[str, float] = {}
    for e, v in new_dict.items():
        if len(v) > 0:
            avg_dict[e] = float(sum(v) / len(v))
        else:
            avg_dict[e] = 0.0
    return avg_dict


def accumulate_metadata(metadata_list: list[dict]) -> dict[str, list[str]]:
    """Accumulate metadata dicts into a single dict with unique string list values.

    Merges all metadata dictionaries, converting values to strings and ensuring
    uniqueness within each key's list. This is used for pattern metadata storage
    where we want to track all unique values seen for each metadata key.

    Args:
        metadata_list: List of metadata dictionaries with any value types

    Returns:
        Dictionary mapping each key to a list of unique string values.

    Example:
        >>> accumulate_metadata([{'book': 'title1'}, {'book': 'title2'}, {'book': 'title1'}, {'author': 'Smith'}])
        {'book': ['title1', 'title2'], 'author': ['Smith']}
    """
    logger.debug(f'accumulate_metadata list: {metadata_list}')
    accumulated: dict[str, set[str]] = {}

    for metadata_dict in metadata_list:
        logger.debug(f'Processing metadata dict: {metadata_dict}')
        for key, value in metadata_dict.items():
            # Convert value to string
            str_value = str(value)

            if key not in accumulated:
                accumulated[key] = {str_value}
            else:
                accumulated[key].add(str_value)

    # Convert sets to sorted lists for consistent ordering
    result: dict[str, list[str]] = {}
    for key, value_set in accumulated.items():
        result[key] = sorted(list(value_set))

    logger.debug(f'Accumulated metadata result: {result}')
    return result


def expectation(p: float, num_symbols: int) -> float:
    """Calculate the information expectation for a state with custom base.

    Uses the number of symbols as the logarithm base to normalize entropy
    based on the total possible symbols in the system.

    Args:
        p: Probability value between 0 and 1.
        num_symbols: Total number of unique symbols (used as log base).

    Returns:
        The information expectation value. Returns 0 for invalid inputs
        to maintain numerical stability.

    Example:
        >>> expectation(0.5, 10)
        0.15051499783199057
        >>> expectation(0.25, 4)
        0.25
    """
    try:
        if p > 0 and num_symbols > 1:
            return -p * log(p, num_symbols)
        else:
            return 0
    except (ZeroDivisionError, ValueError) as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"expectation ERROR! p = {p}, num_symbols = {num_symbols}, error = {e}")
        # Return 0 for invalid values instead of raising
        return 0
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.error(f"expectation ERROR! p = {p}, num_symbols = {num_symbols}, error = {e}")
        return 0


def shannon_entropy(symbol_counts: dict[str, int], total: int) -> float:
    """Shannon entropy in bits of a pattern's symbol distribution.

    H = -sum(p * log2(p)) with p = count / total, summed in the iteration order
    of ``symbol_counts`` (a Counter over the pattern's symbols, in pattern
    order). finalize_training and the prediction-time fallback both use it, so a
    pattern reports the same float whether or not it was finalized.

    Example:
        >>> from collections import Counter
        >>> shannon_entropy(Counter(['a', 'b', 'a', 'b']), 4)
        1.0
    """
    entropy = 0.0
    for count in symbol_counts.values():
        if count > 0:
            p = count / total
            entropy -= p * log2(p)
    return entropy


def term_frequencies(symbol_counts: dict[str, int], total: int) -> dict[str, float]:
    """A pattern's TF vector: each symbol's share of the pattern, count / total.

    Example:
        >>> from collections import Counter
        >>> term_frequencies(Counter(['a', 'b', 'a', 'c']), 4)
        {'a': 0.5, 'b': 0.25, 'c': 0.25}
    """
    return {symbol: count / total for symbol, count in symbol_counts.items()}


def global_normalized_entropy(state: list[str], symbol_probabilities: dict[str, float], total_symbols: int) -> float:
    """Calculate the global normalized entropy using global symbol probabilities.

    Extended normalized entropy calculation that uses cached symbol probabilities
    from the knowledge base rather than local state frequencies.

    Args:
        state: List of symbols in the current state.
        symbol_probabilities: Dictionary mapping symbols to their global probabilities.
        total_symbols: Total number of unique symbols in the system.

    Returns:
        The global normalized entropy value.

    Example:
        >>> global_normalized_entropy(['a', 'b', 'a'], {'a': 0.5, 'b': 0.3, 'c': 0.2}, 3)
        0.6442358590725441
    """
    # sorted(), not set iteration order: floating-point addition is not
    # associative, so summing the same terms in a different order can differ in
    # the last bit. Set iteration order is not part of the contract, which made
    # this metric return 0.6586558556598887 or ...888 for identical input across
    # runs. Sorting fixes the order, so the value is reproducible. The set is one
    # pattern's symbols, so the sort is negligible.
    # float(): expectation() returns int 0 for a zero-probability symbol, so a
    # pattern made only of unseen symbols would otherwise report int 0.
    symbols: set[str] = set(state)
    return float(sum(
        [expectation(symbol_probabilities.get(symbol, 0), total_symbols) for
         symbol in sorted(symbols)]))


def normalized_entropy(state: list[str], total_symbols: int) -> float:
    """Calculate the normalized entropy of a state.

    Measures the complexity/entropy of a pattern based on symbol distribution.
    Protected against empty states and division by zero.

    Args:
        state: List of symbols representing the current state.
        total_symbols: Total number of unique symbols in the system.

    Returns:
        The normalized entropy value. Returns 0.0 for empty states.

    Raises:
        ZeroDivisionError: If an unexpected division by zero occurs.

    Example:
        >>> normalized_entropy(['a', 'b', 'a', 'c'], 4)
        0.75
        >>> normalized_entropy([], 4)
        0.0
    """
    if not state or len(state) == 0:
        return 0.0
    try:
        state_length = len(state)
        if state_length == 0:  # Extra protection
            return 0.0
        # Optimized: Use Counter to count symbols once (O(N) instead of O(N²))
        symbol_counts = Counter(state)
        return float(sum([expectation(count / state_length, total_symbols) for count in symbol_counts.values()]))
    except ZeroDivisionError as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"ZeroDivisionError in normalized_entropy: state={state}, len(state)={len(state) if state else 'N/A'}, total_symbols={total_symbols}, error={e}")
        raise


def conditionalProbability(state: list[str], symbol_probabilities: dict[str, float]) -> float:
    """Calculate the conditional probability of a state given symbol probabilities.

    Computes the joint probability of all symbols in the state by multiplying
    their individual probabilities (using log space for numerical stability).

    Args:
        state: List of symbols in the state.
        symbol_probabilities: Dictionary mapping symbols to their probabilities.

    Returns:
        The conditional probability of the state. Returns 0 for empty states.
        Uses 1e-10 as default probability for missing symbols to avoid log(0).

    Example:
        >>> round(conditionalProbability(['a', 'b'], {'a': 0.5, 'b': 0.3, 'c': 0.2}), 12)
        0.15
        >>> conditionalProbability(['x'], {'a': 0.5, 'b': 0.5})
        1e-10
    """
    # Handle missing symbols by using a small default probability
    probs: list[float] = []
    for symbol in state:
        prob = symbol_probabilities.get(symbol, 1e-10)  # Small default probability
        if prob > 0:
            probs.append(log10(prob))
        else:
            probs.append(log10(1e-10))  # Avoid log(0)
    return 10**reduce(add, probs) if probs else 0


