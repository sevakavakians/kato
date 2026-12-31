"""An in-process node that runs KATO's own matcher and scoring code.

Nothing here re-implements a KATO formula. Matching is
`kato.searches.pattern_search.InformationExtractor.extract_prediction_info`,
the prediction object is `kato.representations.prediction.Prediction`, and
every score is `kato.informatics.prediction_metrics.score_ensemble`. Only the
stores are replaced: dicts instead of ClickHouse and Redis, holding the
counters a learn keeps (`RedisWriter._queue_symbol_stats`):

    symbols:freq                            += count in the pattern, on every learn
    symbols:pmf                             += 1, on the first learn of a pattern
    total_symbols_in_patterns_frequencies   += symbols of the pattern, on every learn
    total_pattern_frequencies               += 1, on every learn
    total_unique_patterns                    = number of patterns

A study needs a node it can build thousands of times and take apart, which a
service cannot offer at that rate. The price is that nothing here measures a
request: no ClickHouse query, no Redis read, no serialisation.

tests/tests/unit/test_variation_learning_study.py holds this node to the worked
examples of docs/research/bayesian-framework-for-kato.md.
"""

from __future__ import annotations

from collections import Counter
from itertools import chain

from kato.informatics.prediction_metrics import NodeStatistics, Observation, score_ensemble
from kato.representations.pattern import Pattern
from kato.representations.prediction import Prediction
from kato.searches.pattern_search import InformationExtractor


def count(events) -> int:
    """Number of symbols in an event-structured list, or in a flat one."""
    if not events:
        return 0
    if isinstance(events[0], list):
        return sum(map(len, events))
    return len(events)


class Node:
    """One node's long-term memory and what a prediction reads from it."""

    def __init__(self) -> None:
        self.data: dict[str, list[list[str]]] = {}      # name -> events
        self.flat: dict[str, list[str]] = {}            # name -> symbols laid out flat
        self.freq: dict[str, int] = {}                  # name -> frequency
        self.sym_freq: Counter = Counter()
        self.sym_pmf: Counter = Counter()
        self.total_symbols = 0
        self.total_freq = 0
        self.extractor = InformationExtractor(use_fast_matcher=True, use_token_matching=True)
        self._stats = None

    # ------------------------------------------------------------------ learning

    @staticmethod
    def name_of(events) -> str:
        """The name KATO gives these events: the node default sorts the symbols of an event."""
        return Pattern([sorted(event) for event in events]).name

    def learn(self, events, times: int = 1, name: str | None = None) -> str | None:
        """Learn `events` `times` times. Returns the pattern's name, or None for fewer than two symbols.

        `name` stores the events under another name than the one KATO gives
        them. Only naming.py passes one, to study a name made of a proto's
        name and a difference: the same events can then be held twice.
        """
        pattern = Pattern([sorted(event) for event in events])
        if len(pattern) <= 1:
            return None
        if name is None:
            name = pattern.name
        new = name not in self.data
        if new:
            self.data[name] = pattern.pattern_data
            self.flat[name] = pattern.flat_data
            self.freq[name] = 0
        counts = Counter(pattern.flat_data)
        for _ in range(times):
            self.freq[name] += 1
            for symbol, n in counts.items():
                self.sym_freq[symbol] += n
            self.total_symbols += len(pattern.flat_data)
            self.total_freq += 1
        if new:
            for symbol in counts:
                self.sym_pmf[symbol] += 1
        self._stats = None
        return name

    def relearn(self, name: str, times: int = 1) -> str | None:
        """One more learn of a stored pattern: what a learn of the same content does."""
        return self.learn(self.data[name], times)

    def stats(self) -> NodeStatistics:
        """The node's counts as the metrics read them; one instance per request, as in KATO."""
        if self._stats is None:
            table = {symbol: {'frequency': frequency, 'pattern_member_frequency': self.sym_pmf[symbol]}
                     for symbol, frequency in self.sym_freq.items()}
            self._stats = (table, self.total_symbols, self.total_freq, len(self.data))
        table, total_symbols, total_freq, patterns = self._stats
        return NodeStatistics(table, total_symbols, total_freq, patterns)

    # ------------------------------------------------------------------ predicting

    def candidates(self, stm, recall: float = 0.1, names=None):
        """(predictions, STM events, state): every stored pattern, or `names`, at or above `recall`, unscored.

        A one-symbol STM takes KATO's single-symbol path: every pattern that
        holds the symbol, whatever its similarity.
        """
        stm = [sorted(event) for event in stm]
        state = list(chain(*stm))
        if not state:
            return [], stm, state
        single = len(state) == 1
        cutoff = 0.0 if single else recall
        out = []
        for name in (self.data if names is None else names):
            flat = self.flat[name]
            if single and state[0] not in flat:
                continue
            info = self.extractor.extract_prediction_info(flat, state, cutoff, 0.0)
            if not info:
                continue
            (_pattern, matching, past, present, missing, extras, similarity,
             blocks, anomalies, weighted_similarity, alignment) = info[:11]
            out.append(Prediction(
                {'name': name, 'pattern_data': self.data[name], 'length': len(flat),
                 'frequency': 1, 'emotives': {}},
                matching, past, present, missing, extras, similarity, blocks,
                fuzzy_matches=anomalies, stm_events=stm,
                weighted_similarity=weighted_similarity, alignment=alignment))
        return out, stm, state

    def score(self, predictions, stm, state):
        """Read the frequencies and set every ensemble score, as `predictPattern` does. Returns (scores, stats)."""
        stats = self.stats()
        if not predictions:
            return None, stats
        for prediction in predictions:
            prediction['frequency'] = self.freq[prediction['name']]
        observation = Observation(stm if any(stm) else [state], stats)
        return score_ensemble(predictions, observation, stats), stats

    def predict(self, stm, recall: float = 0.1, names=None):
        """(predictions, ensemble scores or None, node statistics, state) for one STM."""
        predictions, stm, state = self.candidates(stm, recall, names)
        scores, stats = self.score(predictions, stm, state)
        return predictions, scores, stats, state
