"""Redis memory, as the monitor samples it.

Redis holds what KATO cannot recompute: pattern frequencies, retirements and
sessions. With `maxmemory-policy noeviction` (config/redis.conf) a full Redis
refuses writes, and KATO answers 503 until it has room. Under any other policy
a full Redis evicts keys to make room, and that data is lost without an error.
Each worker samples `INFO memory` with its resources, and /health reports a
Redis near its limit and a policy that evicts.
"""

from __future__ import annotations

from typing import Any

# /health reports Redis memory from this share of maxmemory.
WARN_PERCENT = 90.0
NON_EVICTING_POLICY = 'noeviction'


def parse_info(info: dict[str, Any]) -> dict[str, Any]:
    """The fields of `INFO memory` the monitor reports.

    percent is None when Redis has no maxmemory (no limit, nothing evicted).
    """
    used = int(info.get('used_memory', 0))
    maximum = int(info.get('maxmemory', 0))
    return {
        'used_bytes': used,
        'max_bytes': maximum,
        'percent': (100.0 * used / maximum) if maximum else None,
        'policy': str(info.get('maxmemory_policy', '')),
    }


def near_limit(sample: dict[str, Any] | None) -> bool:
    return bool(sample) and sample['percent'] is not None and sample['percent'] >= WARN_PERCENT


def evicting(sample: dict[str, Any] | None) -> bool:
    """True when a full Redis would drop keys: a limit with an evicting policy."""
    return bool(sample) and bool(sample['max_bytes']) and sample['policy'] != NON_EVICTING_POLICY


def issues(sample: dict[str, Any] | None) -> list[str]:
    """The /health issues for a Redis memory sample (none without a sample)."""
    found = []
    if near_limit(sample):
        found.append(f"Redis memory at {sample['percent']:.0f}% of maxmemory: at 100% Redis "
                     f"refuses writes and KATO answers 503")
    if evicting(sample):
        found.append(f"Redis maxmemory-policy {sample['policy']} evicts keys when Redis is full: "
                     f"pattern frequencies, retirements and sessions can be lost (set noeviction)")
    return found
