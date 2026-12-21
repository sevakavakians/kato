"""The per-process monitor: drains the recorder, samples resources, flushes.

One Monitor per worker process (get_monitor()). Its loop runs every second on
the event loop:

- drains the recorder's queue into cumulative values;
- every RESOURCE_SAMPLE_SECONDS, samples CPU, memory and disk (psutil, never
  blocking: cpu_percent(interval=None) reads the time since the last sample)
  and Redis's memory (INFO memory, on the async client; see redis_memory);
- every flush interval, sends the delta and this worker's gauges to Redis,
  and applies a cache generation that POST /cache/invalidate raised.

Without Redis (no aggregator, or Redis failing) the routes report this
worker's own numbers, marked scope "worker".
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from collections.abc import Callable
from typing import Any

import psutil

from kato.monitoring import recorder, redis_memory
from kato.monitoring.aggregator import Aggregator, label_str
from kato.monitoring.recorder import RecorderState

logger = logging.getLogger('kato.monitoring.monitor')

RESOURCE_SAMPLE_SECONDS = 10
RESOURCES = ('kato_cpu_usage_percent', 'kato_memory_usage_percent', 'kato_disk_usage_percent')


class Monitor:
    def __init__(self) -> None:
        self.state = RecorderState()
        self.aggregator: Aggregator | None = None
        self.started_at = time.time()
        self.resources: dict[str, float] = {}
        # Latest Redis INFO memory sample (redis_memory.parse_info), or None.
        self.redis_memory: dict[str, Any] | None = None
        self._redis_getter: Callable[[], Any] | None = None
        self._redis_info_denied = False
        self._fresh_sample = False
        self._gauge_providers: dict[str, Callable[[], dict[tuple[str, ...], float]]] = {}
        self._on_cache_generation: list[Callable[[int], int]] = []
        self.cache_generation: int | None = None
        self.cache_generation_applied_at: float | None = None
        self._task: asyncio.Task | None = None

    # -- wiring --------------------------------------------------------------

    def use_redis(self, client_getter: Callable[[], Any]) -> None:
        """Aggregate across workers through this async Redis client, and
        sample its memory."""
        self.aggregator = Aggregator(self.state, client_getter)
        self._redis_getter = client_getter

    def register_gauges(self, name: str, provider: Callable[[], dict[tuple[str, ...], float]]) -> None:
        """A gauge family, evaluated at every flush: {labels: value}."""
        self._gauge_providers[name] = provider

    def on_cache_generation(self, callback: Callable[[int], int]) -> None:
        """Called with the new generation; returns how many entries it dropped."""
        self._on_cache_generation.append(callback)

    @property
    def interval(self) -> float:
        return self.aggregator.interval if self.aggregator else 5.0

    # -- loop ----------------------------------------------------------------

    async def start(self) -> None:
        if self._task is not None:
            return
        psutil.cpu_percent(interval=None)  # prime: the first reading is meaningless
        self._sample_resources()
        self._task = asyncio.create_task(self._loop(), name='kato-monitor')

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        # Last flush, so a stopping worker's counts are not lost.
        self.state.drain()
        with contextlib.suppress(Exception):
            await self.flush()

    async def _loop(self) -> None:
        next_sample = time.monotonic() + RESOURCE_SAMPLE_SECONDS
        next_redis_sample = time.monotonic()  # Redis's limit and policy: known from the first tick
        next_flush = time.monotonic() + self.interval
        while True:
            try:
                await asyncio.sleep(1)
                self.state.drain()
                now = time.monotonic()
                if now >= next_sample:
                    self._sample_resources()
                    next_sample = now + RESOURCE_SAMPLE_SECONDS
                if now >= next_redis_sample:
                    await self._sample_redis_memory()
                    next_redis_sample = now + RESOURCE_SAMPLE_SECONDS
                if now >= next_flush:
                    await self.flush()
                    next_flush = time.monotonic() + self.interval
            except asyncio.CancelledError:
                raise
            except Exception as e:  # the monitor must never take the worker down
                logger.warning('Monitor loop error: %s', e)

    def _sample_resources(self) -> None:
        try:
            self.resources = {
                'kato_cpu_usage_percent': float(psutil.cpu_percent(interval=None)),
                'kato_memory_usage_percent': float(psutil.virtual_memory().percent),
                'kato_disk_usage_percent': float(psutil.disk_usage('/').percent),
            }
            self._fresh_sample = True
        except Exception as e:
            logger.debug('Resource sample failed: %s', e)

    async def _sample_redis_memory(self) -> None:
        """Sample Redis's INFO memory; log when it nears its limit or would evict."""
        client = self._redis_getter() if self._redis_getter else None
        if client is None or self._redis_info_denied:
            return
        try:
            info = await client.info('memory')
        except Exception as e:
            if 'NOPERM' in str(e):
                # INFO is in Redis's @dangerous ACL category.
                self._redis_info_denied = True
                self.redis_memory = None
                logger.warning("Redis memory is not monitored: KATO's Redis user may not run INFO "
                               "(grant +INFO): %s", e)
            else:
                logger.debug('Redis memory sample failed: %s', e)
            return
        previous, self.redis_memory = self.redis_memory, redis_memory.parse_info(info)
        sample = self.redis_memory
        if redis_memory.near_limit(sample) and not redis_memory.near_limit(previous):
            logger.warning("Redis memory at %.0f%% of maxmemory (%d of %d bytes): at 100%% Redis "
                           "refuses writes and KATO answers 503",
                           sample['percent'], sample['used_bytes'], sample['max_bytes'])
        elif redis_memory.near_limit(previous) and not redis_memory.near_limit(sample):
            logger.info("Redis memory back under %.0f%% of maxmemory", redis_memory.WARN_PERCENT)
        if redis_memory.evicting(sample) and not redis_memory.evicting(previous):
            logger.warning("Redis maxmemory-policy is %s: a full Redis evicts keys, and pattern "
                           "frequencies, retirements and sessions can be lost. Set noeviction.",
                           sample['policy'])

    # -- flush ---------------------------------------------------------------

    def gauges(self) -> dict[str, float]:
        """This worker's gauges, as aggregator hash fields."""
        fields: dict[str, float] = {}
        for (name, labels), value in self.state.levels.items():
            fields[f'g|{name}|{label_str(labels)}'] = value
        for family, provider in self._gauge_providers.items():
            try:
                for labels, value in provider().items():
                    fields[f'g|{family}|{label_str(labels)}'] = float(value)
            except Exception as e:
                logger.debug('Gauge %s failed: %s', family, e)
        for name, value in self.resources.items():
            fields[f'g|resource|{name}'] = value
        if self.redis_memory is not None:
            fields['g|redis_memory|used_bytes'] = self.redis_memory['used_bytes']
            fields['g|redis_memory|max_bytes'] = self.redis_memory['max_bytes']
        agg = self.aggregator
        fields['g|monitor|queued'] = recorder.queued()
        fields['g|monitor|dropped'] = recorder.dropped()
        fields['g|monitor|flush_failures'] = agg.failures if agg else 0
        fields['g|monitor|pid'] = os.getpid()
        fields['g|monitor|started_at'] = self.started_at
        if self.cache_generation is not None:
            fields['g|cache_generation|'] = self.cache_generation
        return fields

    async def flush(self) -> None:
        if self.aggregator is None:
            return
        samples = self.resources if self._fresh_sample else None
        generation = await self.aggregator.flush(self.gauges(), samples)
        if generation is None:
            return
        self._fresh_sample = False
        if self._apply_cache_generation(generation):
            # Report the new generation, and the invalidation it counted, now
            # rather than a flush interval later, so /cache/stats shows every
            # worker that has applied it.
            self.state.drain()
            await self.aggregator.flush(self.gauges())

    def _apply_cache_generation(self, generation: int) -> bool:
        """Drop this worker's caches for a new generation; True if it did."""
        if self.cache_generation is None:
            self.cache_generation = generation  # baseline: nothing to undo at start
            return False
        if generation <= self.cache_generation:
            return False
        dropped = 0
        for callback in self._on_cache_generation:
            try:
                dropped += int(callback(generation) or 0)
            except Exception as e:
                logger.warning('Cache invalidation callback failed: %s', e)
        self.cache_generation = generation
        self.cache_generation_applied_at = time.time()
        recorder.inc('cache', ('invalidation', 'applied'))
        recorder.inc('cache', ('invalidation', 'entries_dropped'), dropped)
        logger.info('Applied cache generation %d: dropped %d cache entries', generation, dropped)
        return True

    # -- reads ---------------------------------------------------------------

    def invalidate_locally(self) -> int:
        """Clear this worker's caches now (no Redis to reach the others)."""
        self.cache_generation = (self.cache_generation or 0) + 1
        dropped = 0
        for callback in self._on_cache_generation:
            dropped += int(callback(self.cache_generation) or 0)
        self.cache_generation_applied_at = time.time()
        recorder.inc('cache', ('invalidation', 'applied'))
        recorder.inc('cache', ('invalidation', 'entries_dropped'), dropped)
        return dropped

    async def view(self, pod: str | None = None, series_minutes: int = 0) -> dict[str, Any]:
        """Aggregated numbers when Redis answers, else this worker's own."""
        self.state.drain()
        if self.aggregator is not None:
            data = await self.aggregator.read(pod=pod, series_minutes=series_minutes)
            if data is not None:
                data['scope'] = 'pod' if pod else 'cluster'
                return data
        return self.local_view()

    def local_view(self) -> dict[str, Any]:
        """This worker's numbers in the aggregator's field format."""
        from kato.monitoring.aggregator import compute_delta
        counters, histograms = self.state.snapshot()
        totals: dict[str, float] = {}
        for field, value, _series in compute_delta(counters, histograms, {}, {}):
            totals[field] = float(value)
        worker = self.aggregator.worker if self.aggregator else f'local:{os.getpid()}'
        return {
            'totals': totals,
            'workers': {worker: self.gauges()},
            'since': self.started_at,
            'cache_generation': self.cache_generation or 0,
            'series': None,
            'scope': 'worker',
        }


_monitor: Monitor | None = None


def get_monitor() -> Monitor:
    global _monitor
    if _monitor is None:
        _monitor = Monitor()
    return _monitor
