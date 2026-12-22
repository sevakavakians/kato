#!/usr/bin/env python3
"""
Rebuild a node's Redis statistics from its patterns in ClickHouse.

A Redis loss (for example a restart without persistence) takes what KATO keeps
only in Redis: pattern frequencies, symbol statistics, global counters, symbol
affinity and sessions. The patterns themselves, their emotives, metadata and
precomputed metrics (entropy, TF vectors), and the node's retirements, are in
ClickHouse and survive. This script reads every pattern of a node from
ClickHouse and rebuilds, in Redis:

- each pattern's frequency, set to 1 (the real counts are lost);
- the symbol statistics: frequency, pattern-member frequency and the
  symbol-to-pattern index;
- the global counters: patterns, pattern frequencies, symbol occurrences;
- the stats version, so every running KATO worker reloads its cached symbol
  table instead of keeping the one it loaded while the statistics were missing;
- the retirement tombstones (kato.retired_patterns): a retired pattern stays
  out of predictions, and a retired or purged one cannot be learned again.
  A tombstone Redis still holds is kept as it is.

A pattern stored more than once in ClickHouse (a pattern learned again after a
Redis loss is claimed as new and written again) counts once.

Usage:
    # Rehydrate specific kb_ids
    python scripts/rehydrate_redis.py --kb-ids node0_kato,node1_kato,node2_kato,node3_kato

    # Rehydrate ALL kb_ids found in ClickHouse
    python scripts/rehydrate_redis.py --all

    # Dry run (report what would be done without writing)
    python scripts/rehydrate_redis.py --kb-ids node0_kato --dry-run

    # Custom batch size and connections
    python scripts/rehydrate_redis.py --kb-ids node0_kato --batch-size 10000 \
        --clickhouse-host localhost --redis-url redis://localhost:6379

Not restored (only a Redis backup brings them back, see scripts/backup_redis.sh):
    - Pattern frequencies above 1
    - Symbol affinity and its purge ledger
    - Sessions
"""

import argparse
import json
import sys
import time
from collections import Counter

import clickhouse_connect
import redis


def get_clickhouse_client(host: str, port: int, db: str,
                          user: str, password: str) -> clickhouse_connect.driver.Client:
    """Create ClickHouse client connection."""
    return clickhouse_connect.get_client(
        host=host,
        port=port,
        database=db,
        username=user,
        password=password
    )


def get_redis_client(redis_url: str) -> redis.Redis:
    """Create Redis client connection."""
    return redis.from_url(
        redis_url,
        decode_responses=True,
        encoding='utf-8'
    )


def discover_kb_ids(ch_client) -> list[str]:
    """Discover all kb_ids in ClickHouse."""
    result = ch_client.query(
        "SELECT kb_id, COUNT(*) as cnt FROM kato.patterns_data GROUP BY kb_id ORDER BY cnt DESC"
    )
    kb_ids = []
    for row in result.result_rows:
        kb_ids.append(row[0])
        print(f"  Found: {row[0]} ({row[1]:,} patterns)")
    # A node whose patterns were all purged keeps only its tombstones.
    try:
        retired_only = ch_client.query(
            "SELECT DISTINCT kb_id FROM kato.retired_patterns WHERE kb_id NOT IN "
            "(SELECT DISTINCT kb_id FROM kato.patterns_data)"
        ).result_rows
    except Exception as e:
        if 'UNKNOWN_TABLE' not in str(e) and "doesn't exist" not in str(e):
            raise
        retired_only = []
    for (kb_id,) in retired_only:
        kb_ids.append(kb_id)
        print(f"  Found: {kb_id} (retirements only)")
    return kb_ids


def restore_retirements(kb_id: str, ch_client, redis_client: redis.Redis, dry_run: bool) -> int:
    """Put back the node's tombstones from kato.retired_patterns; return how many.

    'retired' and 'purged' come back as {"state": ...}, as KATO writes them;
    'active' (un-retired) is not a tombstone. HSETNX: a tombstone Redis still
    holds is at least as far along (a purge in progress keeps its snapshot).
    """
    try:
        rows = ch_client.query(
            "SELECT name, argMax(state, version) AS state FROM kato.retired_patterns "
            "WHERE kb_id = %(kb_id)s GROUP BY name",
            parameters={'kb_id': kb_id},
        ).result_rows
    except Exception as e:
        if 'UNKNOWN_TABLE' in str(e) or "doesn't exist" in str(e):
            # A KATO from before retirements were kept in ClickHouse: none to restore.
            print("         kato.retired_patterns does not exist yet (KATO creates it at startup)")
            return 0
        raise
    tombstones = [(name, state) for name, state in rows if state in ('retired', 'purged')]
    print(f"         Found {len(tombstones):,} retired or purged patterns")
    if dry_run or not tombstones:
        return len(tombstones)
    pipe = redis_client.pipeline(transaction=False)
    for name, state in tombstones:
        pipe.hsetnx(f"{kb_id}:retired_patterns", name, json.dumps({'state': state}, separators=(',', ':')))
    restored = sum(1 for added in pipe.execute() if added)
    print(f"         {restored:,} tombstones restored ({len(tombstones) - restored:,} already in Redis)")
    return len(tombstones)


def rehydrate_kb_id(kb_id: str, ch_client, redis_client: redis.Redis,
                    batch_size: int, dry_run: bool) -> dict:
    """
    Rehydrate all Redis metadata for a single kb_id.

    Returns summary dict with counts and timing.
    """
    start = time.perf_counter()
    print(f"\n{'='*70}")
    print(f"Rehydrating: {kb_id}")
    print(f"{'='*70}")

    # Check existing Redis state
    existing_freq_count = sum(1 for _ in redis_client.scan_iter(
        match=f"{kb_id}:frequency:*", count=1000
    ))
    if existing_freq_count > 0:
        print(f"  WARNING: {existing_freq_count} frequency keys already exist for {kb_id}")
        print("  These will be overwritten with frequency=1")

    # Step 1: Query all patterns from ClickHouse
    print("\n  [1/4] Querying patterns from ClickHouse...")
    result = ch_client.query(
        "SELECT name, pattern_data FROM kato.patterns_data WHERE kb_id = %(kb_id)s",
        parameters={'kb_id': kb_id}
    )

    # One entry per pattern name. A pattern learned again after a Redis loss is
    # claimed as new and written again, so it can have several rows; counting
    # rows would count it more than once in the pattern-member frequencies and
    # the number of patterns.
    unique: dict[str, list] = {}
    for name, pattern_data in result.result_rows:
        unique.setdefault(name, pattern_data)
    patterns = list(unique.items())
    pattern_count = len(patterns)
    duplicate_rows = len(result.result_rows) - pattern_count
    print(f"         Found {pattern_count:,} patterns")
    if duplicate_rows:
        print(f"         ({duplicate_rows:,} duplicate rows of those patterns, each counted once)")

    # Retirements first: a node whose patterns are all purged has no patterns
    # left, and its tombstones are what stop them being learned again.
    print("\n  [+] Restoring retirements from ClickHouse...")
    retirements = restore_retirements(kb_id, ch_client, redis_client, dry_run)

    if pattern_count == 0:
        print(f"  SKIP: No patterns found for {kb_id}")
        return {'kb_id': kb_id, 'patterns': 0, 'retirements': retirements, 'status': 'skipped'}

    if dry_run:
        print(f"  DRY RUN: Would rehydrate {pattern_count:,} patterns")
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        return {
            'kb_id': kb_id, 'patterns': pattern_count,
            'status': 'dry_run', 'time_ms': elapsed
        }

    # Step 2: Write frequency metadata + accumulate symbol stats
    print("\n  [2/4] Writing frequency metadata and accumulating symbol stats...")
    total_symbol_occurrences = 0
    # Global accumulators
    symbol_freq = Counter()       # symbol -> total occurrences across all patterns
    symbol_pmf = Counter()        # symbol -> count of patterns containing this symbol
    symbol_to_patterns = {}       # symbol -> set of pattern names

    for batch_start in range(0, pattern_count, batch_size):
        batch_end = min(batch_start + batch_size, pattern_count)
        batch = patterns[batch_start:batch_end]

        pipe = redis_client.pipeline(transaction=False)

        for pattern_name, pattern_data in batch:
            # Write frequency = 1
            pipe.set(f"{kb_id}:frequency:{pattern_name}", 1)

            # Accumulate symbol stats
            all_symbols = [s for event in pattern_data for s in event]
            symbol_counts = Counter(all_symbols)
            total_symbol_occurrences += len(all_symbols)

            for symbol, count in symbol_counts.items():
                symbol_freq[symbol] += count
                if symbol not in symbol_to_patterns:
                    symbol_to_patterns[symbol] = set()
                symbol_to_patterns[symbol].add(pattern_name)

            # Count unique symbols per pattern (for pmf)
            for symbol in symbol_counts:
                symbol_pmf[symbol] += 1

        pipe.execute()
        progress = min(batch_end, pattern_count)
        print(f"         {progress:,}/{pattern_count:,} patterns processed", end='\r')

    print(f"         {pattern_count:,}/{pattern_count:,} patterns processed")
    unique_symbols = len(symbol_freq)
    print(f"         {unique_symbols:,} unique symbols found")

    # Step 3: Write symbol stats to Redis
    print("\n  [3/4] Writing symbol stats...")
    symbol_list = list(symbol_freq.keys())
    for batch_start in range(0, len(symbol_list), batch_size):
        batch_end = min(batch_start + batch_size, len(symbol_list))
        batch_symbols = symbol_list[batch_start:batch_end]

        pipe = redis_client.pipeline(transaction=False)
        for symbol in batch_symbols:
            # Symbol frequency (total occurrences)
            pipe.hset(f"{kb_id}:symbols:freq", symbol, symbol_freq[symbol])
            # Pattern member frequency (how many patterns contain this symbol)
            pipe.hset(f"{kb_id}:symbols:pmf", symbol, symbol_pmf[symbol])
            # Symbol-to-patterns mapping
            if symbol in symbol_to_patterns:
                members = list(symbol_to_patterns[symbol])
                # Write in sub-batches to avoid huge SADD commands
                for i in range(0, len(members), 1000):
                    pipe.sadd(f"{kb_id}:symbol_to_patterns:{symbol}", *members[i:i+1000])

        pipe.execute()
        progress = min(batch_end, len(symbol_list))
        print(f"         {progress:,}/{len(symbol_list):,} symbols written", end='\r')

    print(f"         {len(symbol_list):,}/{len(symbol_list):,} symbols written")

    # Step 4: Write global metadata, and move the stats version. Every KATO
    # worker caches its symbol table against {kb_id}:stats:version. After the
    # loss the version reads 0, and a worker that served a request since then
    # holds the empty table at version 0; without a new version it would keep
    # it until the next learn. Learns stamp the version with time.time_ns(), so
    # this one is newer than any version a worker can hold.
    print("\n  [4/4] Writing global metadata...")
    stats_version = time.time_ns()
    pipe = redis_client.pipeline(transaction=False)
    pipe.set(f"{kb_id}:global:total_unique_patterns", pattern_count)
    pipe.set(f"{kb_id}:global:total_pattern_frequencies", pattern_count)
    pipe.set(f"{kb_id}:global:total_symbols_in_patterns_frequencies", total_symbol_occurrences)
    pipe.set(f"{kb_id}:stats:version", stats_version)
    pipe.execute()
    print(f"         total_unique_patterns = {pattern_count:,}")
    print(f"         total_pattern_frequencies = {pattern_count:,}")
    print(f"         total_symbols_in_patterns_frequencies = {total_symbol_occurrences:,}")
    print(f"         stats:version = {stats_version} (running workers reload their symbol tables)")

    elapsed = round((time.perf_counter() - start) * 1000, 2)
    elapsed_sec = elapsed / 1000

    print(f"\n  DONE: {kb_id}")
    print(f"    Patterns:  {pattern_count:,}")
    print(f"    Symbols:   {unique_symbols:,}")
    print(f"    Time:      {elapsed_sec:.1f}s")

    return {
        'kb_id': kb_id,
        'patterns': pattern_count,
        'symbols': unique_symbols,
        'duplicate_rows': duplicate_rows,
        'retirements': retirements,
        'status': 'completed',
        'time_ms': elapsed
    }


def main():
    parser = argparse.ArgumentParser(
        description="Rebuild a node's Redis statistics from its patterns in ClickHouse"
    )
    parser.add_argument(
        '--kb-ids',
        help='Comma-separated list of kb_ids to rehydrate (e.g., node0_kato,node1_kato)'
    )
    parser.add_argument(
        '--all', action='store_true',
        help='Rehydrate ALL kb_ids found in ClickHouse'
    )
    parser.add_argument(
        '--dry-run', action='store_true',
        help='Report what would be done without writing to Redis'
    )
    parser.add_argument(
        '--batch-size', type=int, default=5000,
        help='Number of patterns per Redis pipeline batch (default: 5000)'
    )
    parser.add_argument(
        '--clickhouse-host', default='localhost',
        help='ClickHouse host (default: localhost)'
    )
    parser.add_argument(
        '--clickhouse-port', type=int, default=8123,
        help='ClickHouse HTTP port (default: 8123)'
    )
    parser.add_argument(
        '--clickhouse-db', default='kato',
        help='ClickHouse database (default: kato)'
    )
    parser.add_argument(
        '--clickhouse-user', default='default',
        help='ClickHouse user (default: default)'
    )
    parser.add_argument(
        '--clickhouse-password', default='',
        help='ClickHouse password (default: empty)'
    )
    parser.add_argument(
        '--redis-url', default='redis://localhost:6379',
        help='Redis URL (default: redis://localhost:6379)'
    )

    args = parser.parse_args()

    if not args.kb_ids and not args.all:
        parser.error("Must specify --kb-ids or --all")

    print("=" * 70)
    print("KATO Redis Rehydration Tool")
    print("=" * 70)

    # Connect to ClickHouse
    print(f"\nConnecting to ClickHouse at {args.clickhouse_host}:{args.clickhouse_port}...")
    ch_client = get_clickhouse_client(
        host=args.clickhouse_host,
        port=args.clickhouse_port,
        db=args.clickhouse_db,
        user=args.clickhouse_user,
        password=args.clickhouse_password
    )
    print("  Connected")

    # Connect to Redis
    print(f"Connecting to Redis at {args.redis_url}...")
    redis_client = get_redis_client(args.redis_url)
    redis_client.ping()
    print("  Connected")

    # Determine kb_ids to process
    if args.all:
        print("\nDiscovering kb_ids in ClickHouse...")
        kb_ids = discover_kb_ids(ch_client)
    else:
        kb_ids = [k.strip() for k in args.kb_ids.split(',')]
        print(f"\nTarget kb_ids: {kb_ids}")

    if not kb_ids:
        print("No kb_ids to process. Exiting.")
        sys.exit(0)

    if args.dry_run:
        print("\n*** DRY RUN MODE - No data will be written ***")

    # Process each kb_id
    total_start = time.perf_counter()
    results = []
    for kb_id in kb_ids:
        result = rehydrate_kb_id(
            kb_id=kb_id,
            ch_client=ch_client,
            redis_client=redis_client,
            batch_size=args.batch_size,
            dry_run=args.dry_run
        )
        results.append(result)

    total_elapsed = time.perf_counter() - total_start

    # Summary
    print(f"\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    total_patterns = sum(r.get('patterns', 0) for r in results)
    total_symbols = sum(r.get('symbols', 0) for r in results)
    print(f"  kb_ids processed:  {len(results)}")
    print(f"  Total patterns:    {total_patterns:,}")
    print(f"  Total symbols:     {total_symbols:,}")
    print(f"  Total time:        {total_elapsed:.1f}s")

    for r in results:
        status = r.get('status', 'unknown')
        print(f"  {r['kb_id']}: {status} ({r.get('patterns', 0):,} patterns)")

    if not args.dry_run:
        print("\nRedis statistics rebuilt from ClickHouse.")
        print("NOTE: Every frequency is set to 1; the real counts are only in a Redis backup.")
        print("NOTE: Patterns, emotives, metadata and precomputed metrics are in ClickHouse, untouched.")
        print("NOTE: Retirements restored from ClickHouse. Not restored: symbol affinity, sessions.")


if __name__ == '__main__':
    main()
