"""Lock-free recording of monitoring events, per process.

Hot paths (every request, every store call, every cache lookup) only append a
tuple to a deque. ``collections.deque.append`` and ``popleft`` are atomic in
CPython, so the event loop and the threads that store calls run on can record
without a lock. A drain, run every second by the monitor's loop, folds the
queued events into cumulative counters and fixed-bucket histograms. The
aggregator ships what changed since its last acknowledged flush to Redis.

Three kinds of record:

- counters: ``inc(name, labels, n)``. Cumulative, flushed as deltas.
- histograms: ``observe(name, labels, seconds)``. 14 buckets from 1 ms to 30 s
  plus +Inf, with a running sum and count. Flushed as deltas.
- levels: ``level(name, labels, delta)``. A counter whose cumulative value is a
  current level, such as calls in flight. Reported as a gauge, never flushed
  as a delta.

Labels are a tuple of strings. Each metric name uses one fixed label layout,
documented in LABELS below.

When more than MAX_QUEUED events are waiting, new ones are dropped and counted
(``dropped()``), so an undercount is visible rather than silent.
"""

from __future__ import annotations

import bisect
import collections
import itertools
from collections.abc import Iterable

# Upper bounds, in seconds, of the histogram buckets. A 15th bucket is +Inf.
BUCKETS: tuple[float, ...] = (0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1,
                              0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)
N_BUCKETS = len(BUCKETS) + 1

MAX_QUEUED = 200_000

# The label layout of every metric this module records.
LABELS: dict[str, tuple[str, ...]] = {
    'requests': ('op', 'status'),                 # counter
    'request_seconds': ('op',),                   # histogram
    'store_calls': ('store', 'client', 'op'),     # counter
    'store_errors': ('store', 'client', 'op'),    # counter
    'store_seconds': ('store', 'client'),         # histogram
    'store_inflight': ('store',),                 # level
    'cache': ('cache', 'event'),                  # counter
    'sessions': ('event',),                       # counter
}

_COUNTER, _HISTOGRAM, _LEVEL = 0, 1, 2

_events: collections.deque = collections.deque()
_dropped = itertools.count()


def _queue(event: tuple) -> None:
    if len(_events) >= MAX_QUEUED:
        next(_dropped)
        return
    _events.append(event)


def inc(name: str, labels: tuple[str, ...] = (), n: int = 1) -> None:
    """Add n to a counter."""
    _queue((_COUNTER, name, labels, n))


def observe(name: str, labels: tuple[str, ...], seconds: float) -> None:
    """Record one duration in a histogram."""
    _queue((_HISTOGRAM, name, labels, seconds))


def level(name: str, labels: tuple[str, ...], delta: int) -> None:
    """Move a level (a current value, e.g. calls in flight) by delta."""
    _queue((_LEVEL, name, labels, delta))


def dropped() -> int:
    """Events dropped because the queue was full, since the process started."""
    # itertools.count has no read; its repr carries the next value.
    return int(repr(_dropped)[6:-1])


def queued() -> int:
    """Events waiting for the next drain."""
    return len(_events)


class RecorderState:
    """Cumulative values of everything recorded in this process."""

    def __init__(self) -> None:
        self.counters: dict[tuple[str, tuple[str, ...]], int] = collections.defaultdict(int)
        # [bucket counts (N_BUCKETS)..., sum, count]
        self.histograms: dict[tuple[str, tuple[str, ...]], list[float]] = {}
        self.levels: dict[tuple[str, tuple[str, ...]], int] = collections.defaultdict(int)

    def drain(self, budget: int | None = None) -> int:
        """Fold queued events into the cumulative values; returns how many."""
        events = _events
        popleft = events.popleft
        counters, histograms, levels = self.counters, self.histograms, self.levels
        done = 0
        while events and (budget is None or done < budget):
            try:
                kind, name, labels, value = popleft()
            except IndexError:  # emptied by another drain between the check and the pop
                break
            key = (name, labels)
            if kind == _COUNTER:
                counters[key] += value
            elif kind == _HISTOGRAM:
                hist = histograms.get(key)
                if hist is None:
                    hist = histograms[key] = [0] * N_BUCKETS + [0.0, 0]
                hist[bisect.bisect_left(BUCKETS, value)] += 1
                hist[N_BUCKETS] += value
                hist[N_BUCKETS + 1] += 1
            else:
                levels[key] += value
            done += 1
        return done

    def snapshot(self) -> tuple[dict, dict]:
        """Copies of the counters and histograms, for the aggregator's delta."""
        return dict(self.counters), {k: list(v) for k, v in self.histograms.items()}


def histogram_quantile(q: float, buckets: Iterable[float]) -> float | None:
    """The q-quantile (0..1) of a histogram's per-bucket counts, in seconds.

    Linear within the bucket that holds it, as Prometheus does. The +Inf bucket
    reports the last finite bound. None when the histogram is empty.
    """
    counts = list(buckets)[:N_BUCKETS]
    total = sum(counts)
    if total <= 0:
        return None
    rank = q * total
    cumulative = 0.0
    lower = 0.0
    for i, count in enumerate(counts):
        if count and cumulative + count >= rank:
            if i >= len(BUCKETS):
                return BUCKETS[-1]
            upper = BUCKETS[i]
            return lower + (upper - lower) * ((rank - cumulative) / count)
        cumulative += count
        lower = BUCKETS[i] if i < len(BUCKETS) else lower
    return BUCKETS[-1]


def _reset_for_tests() -> None:
    """Empty the queue and the drop counter (unit tests only)."""
    global _dropped
    _events.clear()
    _dropped = itertools.count()
