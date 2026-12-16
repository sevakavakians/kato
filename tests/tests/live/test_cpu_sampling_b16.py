"""B16: sampling CPU metrics does not block the event loop.

Before the fix, every resource sample called psutil.cpu_percent(interval=0.1),
slept 0.1 s without blocking, and called it again: two ~100 ms stalls of the
worker's event loop, every ~10 s, delaying every request the worker served.

The test looks for that rhythm, not for slow requests as such. Probed every
55 ms, a request caught in a 100 ms stall takes ~50-105 ms -- the range of the
host's own noise (64-93 ms, now and then more), so "at most one request over
60 ms" failed most live runs on builds without the bug (backlog item 88). Two
things tell the bug from noise:

- Probed every ~10 ms, a stall delays the first request sent into it by at
  least ~85 ms, so every stall shows over SLOW_MS.
- The stalls come back with every sample, which the monitor takes on its 1 s
  tick every RESOURCE_SAMPLE_SECONDS (10 s): about every 10-11 s. Noise does
  not repeat on that period.

So the test fails when slow requests form a chain of at least three episodes,
each one PERIOD_S after the previous: three samples in a row stalling the
worker. Proven red on a build with the blocking sampling put back, and green
on main.
"""

import statistics
import time

import pytest
from fixtures.livestack import expect_fixed, pin_all_workers

pytestmark = [pytest.mark.live, pytest.mark.bug("B16")]

SLOW_MS = 80              # a stall delays the first request sent into it by >= ~85 ms
PROBE_GAP_S = 0.01        # time between a response and the next request
DURATION_S = 40           # three samples fit with room to spare (~10-11 s apart)
EPISODE_S = 0.5           # slow requests this close belong to one stall (a sample's two)
PERIOD_S = (9.5, 11.5)    # one sample to the next: RESOURCE_SAMPLE_SECONDS on a 1 s tick
CHAIN = 3                 # samples in a row that stall the worker


def episode_starts(slow_times: list[float]) -> list[float]:
    """Slow requests grouped into episodes; each episode's first time."""
    starts: list[float] = []
    last = None
    for t in sorted(slow_times):
        if last is None or t - last > EPISODE_S:
            starts.append(t)
        last = t
    return starts


def longest_periodic_chain(starts: list[float]) -> list[float]:
    """The longest run of episodes, each PERIOD_S after the one before it.

    Episodes in between (noise) do not break a run: it may skip them.
    """
    chains: list[list[float]] = []
    for j, t in enumerate(starts):
        best = [t]
        for i in range(j):
            gap = t - starts[i]
            if PERIOD_S[0] <= gap <= PERIOD_S[1] and len(chains[i]) + 1 > len(best):
                best = chains[i] + [t]
        chains.append(best)
    return max(chains, key=len, default=[])


def test_a_worker_answers_promptly_through_metric_collections(live_stack):
    workers = pin_all_workers(live_stack.base_url, live_stack.workers())
    worker = next(iter(workers.values()))
    for other in list(workers.values())[1:]:
        other.close()
    samples: list[tuple[float, float]] = []
    try:
        began = time.monotonic()
        while time.monotonic() - began < DURATION_S:
            started = time.monotonic()
            assert worker.request("GET", "/health").status_code == 200
            samples.append((started - began, (time.monotonic() - started) * 1000))
            time.sleep(PROBE_GAP_S)
    finally:
        worker.close()

    # Dense enough that a 100 ms stall cannot fall between two requests.
    assert len(samples) >= DURATION_S / 0.04, f"only {len(samples)} requests in {DURATION_S} s"

    slow = [(round(t, 1), round(ms)) for t, ms in samples if ms > SLOW_MS]
    chain = longest_periodic_chain(episode_starts([t for t, _ in slow]))
    expect_fixed("B16", len(chain) < CHAIN,
                 f"the worker stalled about every 10 s: slow-request episodes at "
                 f"{[round(t, 1) for t in chain]} s ({len(slow)} of {len(samples)} requests "
                 f"over {SLOW_MS} ms, median {statistics.median(ms for _, ms in samples):.0f} ms; "
                 f"slowest {sorted(slow, key=lambda s: s[1])[-6:]})")


@pytest.mark.parametrize("starts, expected", [
    ([1.0, 11.4, 21.9], 3),              # three samples in a row
    ([1.0, 4.0, 11.2, 15.0, 21.5], 3),   # noise in between does not break the run
    ([1.0, 11.0, 31.0], 2),              # a missed sample breaks it
    ([1.0, 2.0, 3.0, 4.0], 1),           # noise close together
    ([], 0),
])
def test_periodic_chain(starts, expected):
    assert len(longest_periodic_chain(starts)) == expected


def test_episodes_group_a_samples_two_stalls():
    assert episode_starts([10.0, 10.2, 20.6, 20.9, 25.0]) == [10.0, 20.6, 25.0]
