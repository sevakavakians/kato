"""The data of the study: a stream of noisy occurrences, and next-event queries on it.

The library is the ranking benchmark's (benchmarks/ranking/generated.py):
distinct sequences of 2 to 100 events built from shared motifs, with
Zipf-distributed symbols and pattern frequencies. That benchmark learns each
occurrence as it is and passes only its queries through the noise channel.

Here every learned occurrence goes through the channel too. With 5% noise a
symbol most occurrences of a pattern differ from each other in a symbol or
two, so nearly every learn is a new pattern: a node that grows with its data.
The generator knows which library pattern each occurrence came from, so a
stored pattern is a **true variant** of another when both came from the same
one.

Everything is integer arithmetic on a SplitMix64 stream, as in the generator:
the same arguments give the same data on any machine and any Python.
"""

from __future__ import annotations

from benchmarks.ranking.generated import Library, Rng

VOCABULARY = 1000
OCCURRENCES_PER_PATTERN = 4
STM_EVENTS = 5


def library(seed: int, patterns: int) -> Library:
    return Library(seed=seed, vocabulary=VOCABULARY, patterns=patterns,
                   occurrences_per_pattern=OCCURRENCES_PER_PATTERN)


def noisy_stream(made: Library, seed: int, noise_percent: int) -> list:
    """[(library index, events)]: the library's occurrences in order, each through the noise channel.

    An occurrence the noise leaves with fewer than two symbols is not learned by KATO and is left out.
    """
    rng = Rng(seed + 1)
    out = []
    for index in made.occurrences:
        noisy = made._noise(rng, list(made.patterns[index]), noise_percent)
        if sum(len(event) for event in noisy) < 2:
            continue
        out.append((index, [list(event) for event in noisy]))
    return out


def clean_first(made: Library, stream: list) -> list:
    """The stream with the first occurrence of each library pattern replaced by the clean pattern."""
    seen, out = set(), []
    for index, sequence in stream:
        if index not in seen:
            seen.add(index)
            sequence = [list(event) for event in made.patterns[index]]
        out.append((index, sequence))
    return out


def queries(made: Library, seed: int, count: int, noise_percent: int) -> list:
    """[(STM events, the event that followed)]: from the middle of a clean pattern, through the noise."""
    return made.queries(seed + 2, count, kind='mid', stm_events=STM_EVENTS, noise=noise_percent)
