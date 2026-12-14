"""Cross-worker aggregation of the recorder's numbers, in Redis.

Every worker process flushes what it recorded since its last acknowledged
flush, every KATO_MONITOR_FLUSH_SECONDS, in one EVALSHA. The script is
idempotent: each flush carries the worker's sequence number, a repeat is
skipped, and an unacknowledged payload is resent unchanged until it is
acknowledged. A failed or lost flush therefore neither loses nor doubles a
count. Requests never wait on it.

Keys, all under one hash tag ``{kato:mon:<namespace>}`` (PREFIX below):

- ``PREFIX:total``       counters and histograms, every pod (no expiry)
- ``PREFIX:pod:<pod>``   the same for one pod, for /metrics-prom (24 h)
- ``PREFIX:ts10:<n>``    counters per 10 s bucket, and resource samples (65 min)
- ``PREFIX:ts300:<n>``   counters per 5 min bucket, and resource samples (25 h)
- ``PREFIX:w:<worker>``  one worker's gauges (3 flush intervals)
- ``PREFIX:workers``     sorted set of workers by last flush (pruned after 24 h)
- ``PREFIX:seq:<worker>`` the worker's last applied sequence number (24 h)
- ``PREFIX:since``       when the counters started (set once)
- ``PREFIX:cache_gen``   cache generation; POST /cache/invalidate increments it

Hash fields:

- ``c|<name>|<labels>``     counter
- ``h|<name>|<labels>|<i>`` histogram bucket i (0..14), not cumulative
- ``hs|<name>|<labels>``    histogram sum (seconds), ``hn|...`` its count
- ``g|<name>|<labels>``     gauge (worker hashes only)
- ``r|<name>``              resource sample (time buckets only)

Labels are joined with ``,``. Reads take two pipelined round trips and never
SCAN.
"""

from __future__ import annotations

import logging
import os
import socket
import time
import uuid
from collections.abc import Callable
from typing import Any

from kato.monitoring.recorder import N_BUCKETS, RecorderState

logger = logging.getLogger('kato.monitoring.aggregator')

SERIES_FINE = 10        # seconds per fine time bucket
SERIES_FINE_TTL = 3900  # 65 min
SERIES_COARSE = 300     # seconds per coarse time bucket
SERIES_COARSE_TTL = 90000  # 25 h
POD_TTL = 86400
SEQ_TTL = 86400
WORKER_PRUNE_AFTER = 86400

# Histograms whose sum and count also go into the time buckets (for averages
# over time). Bucket counts stay in the totals only.
SERIES_HISTOGRAMS = ('request_seconds', 'store_seconds')

_FLUSH_SCRIPT = """
local p = ARGV[1]
local worker = ARGV[2]
local seq = tonumber(ARGV[3])
local now = tonumber(ARGV[4])
local worker_ttl = tonumber(ARGV[5])
local pod = ARGV[6]
local i = 7

local seqkey = p .. ':seq:' .. worker
local last = tonumber(redis.call('GET', seqkey) or '0')
local applied = 0

local nfields = tonumber(ARGV[i]); i = i + 1
if seq > last then
  local total = p .. ':total'
  local podkey = p .. ':pod:' .. pod
  local fine = p .. ':ts10:' .. math.floor(now / 10)
  local coarse = p .. ':ts300:' .. math.floor(now / 300)
  for _ = 1, nfields do
    local f = ARGV[i]; local v = ARGV[i + 1]; local series = ARGV[i + 2]; i = i + 3
    if string.sub(f, 1, 3) == 'hs|' then
      redis.call('HINCRBYFLOAT', total, f, v)
      redis.call('HINCRBYFLOAT', podkey, f, v)
      if series == '1' then
        redis.call('HINCRBYFLOAT', fine, f, v)
        redis.call('HINCRBYFLOAT', coarse, f, v)
      end
    else
      redis.call('HINCRBY', total, f, v)
      redis.call('HINCRBY', podkey, f, v)
      if series == '1' then
        redis.call('HINCRBY', fine, f, v)
        redis.call('HINCRBY', coarse, f, v)
      end
    end
  end
  redis.call('EXPIRE', podkey, tonumber(ARGV[i]))
  redis.call('EXPIRE', fine, tonumber(ARGV[i + 1]))
  redis.call('EXPIRE', coarse, tonumber(ARGV[i + 2]))
  redis.call('SET', seqkey, seq, 'EX', tonumber(ARGV[i + 3]))
  redis.call('SETNX', p .. ':since', now)
  applied = 1
else
  i = i + 3 * nfields
end
i = i + 4

-- Gauges: always the latest, whether or not the counters were a repeat.
local wkey = p .. ':w:' .. worker
local ngauges = tonumber(ARGV[i]); i = i + 1
if ngauges > 0 then
  local args = {}
  for _ = 1, ngauges do
    table.insert(args, ARGV[i]); table.insert(args, ARGV[i + 1]); i = i + 2
  end
  redis.call('DEL', wkey)
  redis.call('HSET', wkey, unpack(args))
  redis.call('EXPIRE', wkey, worker_ttl)
end

-- Resource samples: one value per time bucket, the latest writer wins.
local nsamples = tonumber(ARGV[i]); i = i + 1
if nsamples > 0 then
  local fine = p .. ':ts10:' .. math.floor(now / 10)
  local coarse = p .. ':ts300:' .. math.floor(now / 300)
  for _ = 1, nsamples do
    redis.call('HSET', fine, ARGV[i], ARGV[i + 1])
    redis.call('HSET', coarse, ARGV[i], ARGV[i + 1])
    i = i + 2
  end
end

redis.call('ZADD', p .. ':workers', now, worker)
redis.call('ZREMRANGEBYSCORE', p .. ':workers', '-inf', now - tonumber(ARGV[i]))
return {applied, redis.call('GET', p .. ':cache_gen') or '0'}
"""


def prefix_for(namespace: str) -> str:
    return '{kato:mon:' + namespace + '}'


def default_namespace() -> str:
    return os.environ.get('KATO_MONITOR_NAMESPACE') or os.environ.get('SERVICE_NAME') or 'kato'


def flush_seconds() -> float:
    try:
        return max(0.2, float(os.environ.get('KATO_MONITOR_FLUSH_SECONDS', '5')))
    except ValueError:
        return 5.0


def pod_name() -> str:
    return os.environ.get('HOSTNAME') or socket.gethostname()


def _clean(value: str) -> str:
    return str(value).replace('|', '_').replace(',', '_')


def label_str(labels: tuple[str, ...]) -> str:
    return ','.join(_clean(v) for v in labels)


def counter_field(name: str, labels: tuple[str, ...]) -> str:
    return f'c|{name}|{label_str(labels)}'


def compute_delta(counters: dict, histograms: dict,
                  acked_counters: dict, acked_histograms: dict) -> list[tuple[str, Any, bool]]:
    """(field, delta, also-in-time-series) for everything that moved."""
    fields: list[tuple[str, Any, bool]] = []
    for (name, labels), value in counters.items():
        delta = value - acked_counters.get((name, labels), 0)
        if delta:
            fields.append((counter_field(name, labels), int(delta), True))
    for (name, labels), hist in histograms.items():
        before = acked_histograms.get((name, labels))
        lab = label_str(labels)
        for i in range(N_BUCKETS):
            delta = hist[i] - (before[i] if before else 0)
            if delta:
                fields.append((f'h|{name}|{lab}|{i}', int(delta), False))
        count = hist[N_BUCKETS + 1] - (before[N_BUCKETS + 1] if before else 0)
        if count:
            total = hist[N_BUCKETS] - (before[N_BUCKETS] if before else 0.0)
            series = name in SERIES_HISTOGRAMS
            fields.append((f'hs|{name}|{lab}', repr(float(total)), series))
            fields.append((f'hn|{name}|{lab}', int(count), series))
    return fields


class Aggregator:
    """Flushes one worker process's numbers into Redis, exactly once each."""

    def __init__(self, state: RecorderState, client_getter: Callable[[], Any],
                 namespace: str | None = None, interval: float | None = None):
        self.state = state
        self._client_getter = client_getter
        self.namespace = namespace or default_namespace()
        self.prefix = prefix_for(self.namespace)
        self.interval = interval or flush_seconds()
        self.pod = pod_name()
        # The nonce keeps a restarted worker that reuses its pid (common in
        # containers) from inheriting the old worker's sequence numbers.
        self.worker = f'{self.pod}:{os.getpid()}:{uuid.uuid4().hex[:8]}'
        self.seq = 0
        self._acked_counters: dict = {}
        self._acked_histograms: dict = {}
        self._pending: tuple[int, dict, dict, list] | None = None
        self._sha: str | None = None
        self.flushes = 0
        self.failures = 0
        self.consecutive_failures = 0
        self.last_flush_at: float | None = None
        self.last_error: str | None = None
        self.cache_generation: int | None = None

    def client(self):
        return self._client_getter()

    async def _eval(self, client, args: list) -> list:
        if self._sha is None:
            self._sha = await client.script_load(_FLUSH_SCRIPT)
        try:
            return await client.evalsha(self._sha, 1, self.prefix, *args)
        except Exception as e:
            if 'NOSCRIPT' not in str(e):
                raise
            self._sha = await client.script_load(_FLUSH_SCRIPT)
            return await client.evalsha(self._sha, 1, self.prefix, *args)

    async def flush(self, gauges: dict[str, Any] | None = None,
                    samples: dict[str, float] | None = None) -> int | None:
        """Send this worker's unacknowledged delta and gauges.

        Returns the cluster's cache generation, or None when the flush failed
        or there is no Redis. A failed flush keeps its payload and resends it
        unchanged next time, so a lost reply is never counted twice.
        """
        client = self.client()
        if client is None:
            return None
        if self._pending is None:
            counters, histograms = self.state.snapshot()
            fields = compute_delta(counters, histograms,
                                   self._acked_counters, self._acked_histograms)
            self._pending = (self.seq + 1, counters, histograms, fields)
        seq, counters, histograms, fields = self._pending

        now = time.time()
        args: list[Any] = [self.prefix, self.worker, seq, repr(now),
                           max(3, int(self.interval * 3 + 0.999)), self.pod, len(fields)]
        for field, value, series in fields:
            args.extend((field, value, '1' if series else '0'))
        args.extend((POD_TTL, SERIES_FINE_TTL, SERIES_COARSE_TTL, SEQ_TTL))
        gauges = gauges or {}
        args.append(len(gauges))
        for field, value in gauges.items():
            args.extend((field, value))
        samples = samples or {}
        args.append(len(samples))
        for name, value in samples.items():
            args.extend((f'r|{name}', repr(float(value))))
        args.append(WORKER_PRUNE_AFTER)

        try:
            result = await self._eval(client, args)
        except Exception as e:
            self.failures += 1
            self.consecutive_failures += 1
            self.last_error = f'{type(e).__name__}: {e}'
            if self.consecutive_failures in (1, 10) or self.consecutive_failures % 100 == 0:
                logger.warning('Monitor flush failed (%d in a row), will resend: %s',
                               self.consecutive_failures, self.last_error)
            return None

        self._acked_counters, self._acked_histograms = counters, histograms
        self.seq = seq
        self._pending = None
        self.flushes += 1
        self.consecutive_failures = 0
        self.last_flush_at = now
        try:
            generation = int(result[1])
        except (TypeError, ValueError, IndexError):
            generation = 0
        return generation

    # -- reads ---------------------------------------------------------------

    async def read(self, pod: str | None = None, series_minutes: int = 0) -> dict[str, Any] | None:
        """Totals (or one pod's), the live workers' gauges, since and generation.

        With series_minutes, also the fine time buckets of that many recent
        minutes (in the first round trip). Two pipelined round trips. None when
        there is no Redis or it fails.
        """
        client = self.client()
        if client is None:
            return None
        now = time.time()
        live_after = now - max(3.0, self.interval * 3)
        buckets = self._bucket_numbers(series_minutes, SERIES_FINE, now) if series_minutes else []
        try:
            pipe = client.pipeline(transaction=False)
            pipe.hgetall(self.prefix + (f':pod:{pod}' if pod else ':total'))
            pipe.zrangebyscore(self.prefix + ':workers', live_after, '+inf')
            pipe.get(self.prefix + ':since')
            pipe.get(self.prefix + ':cache_gen')
            for n in buckets:
                pipe.hgetall(self.prefix + f':ts10:{n}')
            results = await pipe.execute()
            totals, workers, since, generation = results[:4]
            series = [(float(n * SERIES_FINE), _decode(r))
                      for n, r in zip(buckets, results[4:], strict=True) if r]
            workers = [_text(w) for w in workers]
            pipe = client.pipeline(transaction=False)
            for worker in workers:
                pipe.hgetall(self.prefix + f':w:{worker}')
            gauges = await pipe.execute() if workers else []
        except Exception as e:
            logger.warning('Monitor read failed: %s', e)
            return None
        return {
            'totals': _decode(totals),
            'workers': {w: _decode(g) for w, g in zip(workers, gauges, strict=True) if g},
            'since': float(_text(since)) if since else None,
            'cache_generation': int(_text(generation)) if generation else 0,
            'series': series if series_minutes else None,
        }

    @staticmethod
    def _bucket_numbers(minutes: int, width: int, now: float) -> list[int]:
        last = int(now // width)
        first = int((now - minutes * 60) // width) + 1
        return list(range(first, last + 1))

    async def read_series(self, minutes: int) -> list[tuple[float, dict[str, float]]] | None:
        """Time buckets covering the last `minutes`, oldest first (one round trip)."""
        client = self.client()
        if client is None:
            return None
        width, tag = (SERIES_FINE, 'ts10') if minutes <= 60 else (SERIES_COARSE, 'ts300')
        buckets = self._bucket_numbers(minutes, width, time.time())
        try:
            pipe = client.pipeline(transaction=False)
            for n in buckets:
                pipe.hgetall(self.prefix + f':{tag}:{n}')
            results = await pipe.execute()
        except Exception as e:
            logger.warning('Monitor series read failed: %s', e)
            return None
        return [(float(n * width), _decode(r)) for n, r in zip(buckets, results, strict=True) if r]

    async def bump_cache_generation(self) -> int | None:
        client = self.client()
        if client is None:
            return None
        return int(await client.incr(self.prefix + ':cache_gen'))


def _text(value: Any) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


def _decode(mapping: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    for key, value in (mapping or {}).items():
        try:
            out[_text(key)] = float(_text(value))
        except ValueError:
            continue
    return out
