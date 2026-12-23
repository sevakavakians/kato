# Performance Profiling and Optimization

Comprehensive guide to profiling and optimizing KATO performance.

## Overview

Performance optimization areas in KATO:
1. **Pattern Matching** - Most CPU-intensive operation
2. **Database Queries** - Main I/O bottleneck
3. **Vector Operations** - Memory and computation intensive
4. **Session Management** - Concurrent request handling
5. **Memory Usage** - STM and cache management

## Performance Targets

### Expected Performance Metrics

```
Operation              Target Latency    Throughput
----------------------------------------------------
Observation            < 10ms            > 500 req/s
Pattern Learning       < 100ms           > 50 req/s
Pattern Matching       < 200ms           > 25 req/s
Vector Processing      < 50ms/vector     > 100 vectors/s
Session Creation       < 20ms            > 200 req/s
```

These are goals, not measurements. To measure, use the harnesses in
`benchmarks/` ([`benchmarks/README.md`](../../benchmarks/README.md)) and compare
a run against a run of your own on the same machine.

## Profiling Tools

The examples below drive KATO's classes in-process from the test venv, as the
benchmarks do, so they need no change to KATO's source and no local KATO
server. Load the live-test stack's addresses first
(`eval "$(tests/livestack/stack.sh env)"`) and build a processor:

```python
from kato.config.settings import get_settings
from kato.workers.pattern_processor import PatternProcessor

pp = PatternProcessor(settings=get_settings(), name="test_profile", kb_id="test_profile_kato",
                      max_pattern_length=0, max_predictions=100,
                      recall_threshold=0.1, use_token_matching=True)
pp.learn_from([["a"], ["b"], ["c"]], [], [])
pp.superkb.clickhouse_writer.flush_async_insert_queue()   # make the row queryable

state, stm_events = ["a", "b"], [["a"], ["b"]]
settings = pp._prediction_settings(None)   # the node defaults
```

`predictPattern()` does its work in `_predict_pattern()`, on a thread
(`run_in_thread`). cProfile and line_profiler see only the thread they run
in, so the examples call `_predict_pattern()` directly. That thread still hands
work to others: for an STM of two or more symbols, `causalBelief()` →
`_match_and_build()` runs `_match_batch()` on a `ThreadPoolExecutor`
(`kato/searches/pattern_search.py:931-942`), and the calling thread only waits
for the results (`_collect_batch_results()`, `:220-237`). A one-symbol STM
does the same in `_single_symbol_candidates()` above 100 candidates. To profile
the matching, call `_match_batch()` directly (see cProfile below), or use
py-spy, which samples every thread. Clear the node afterwards
(`POST /sessions/{session_id}/clear-all` on a session for node
`test_profile`).

### 1. cProfile (Built-in Profiler)

**Basic Profiling**:
```python
import cProfile
import pstats
from pstats import SortKey

# Profile a function
profiler = cProfile.Profile()
profiler.enable()

# Code to profile (pp, state, stm_events, settings as above)
pp._predict_pattern(state, stm_events, None, 100, settings)

profiler.disable()

# Print results
stats = pstats.Stats(profiler)
stats.strip_dirs()
stats.sort_stats(SortKey.CUMULATIVE)
stats.print_stats(20)  # Top 20 functions
```

**Output**: one row per function, with the columns `ncalls`, `tottime`,
`percall`, `cumtime`, `percall` and `filename:lineno(function)`, sorted by
cumulative time. The matching of a two-symbol STM shows only as the wait in
`_collect_batch_results()`.

**Profile the Matching**: `_match_batch()` is the function the thread pool
runs. Call it in the profiling thread with the searcher's own settings:
```python
from kato.searches.pattern_search import _match_batch

searcher = settings.searcher
candidates = list(searcher.getCandidatesViaFilterPipeline(state))   # filter pipeline
items = searcher._batch_items(candidates)   # (pattern_id, flattened pattern) pairs

profiler = cProfile.Profile()
profiler.enable()
_match_batch(state, items, searcher.recall_threshold, searcher.use_token_matching,
             searcher.use_fast_matching, searcher._fuzzy_token_threshold(),
             None, searcher.extractor)   # None: no affinity weights
profiler.disable()
pstats.Stats(profiler).sort_stats(SortKey.CUMULATIVE).print_stats(20)
```

**Profile Entire Script**: one of the benchmark drivers, for example the learn
path (synchronous, so cProfile sees all of it):
```bash
python -m cProfile -o profile.stats -m benchmarks.bottleneck_runner --path learning --quick

# Analyze results
python -c "import pstats; p = pstats.Stats('profile.stats'); p.sort_stats('cumulative').print_stats(30)"
```

### 2. line_profiler (Line-by-Line Profiling)

**Installation**:
```bash
pip install line_profiler
```

**Usage**: register the real methods with a `LineProfiler` and call through it;
no decorator in the source.
```python
from line_profiler import LineProfiler

from kato.searches.pattern_search import PatternSearcher
from kato.workers.pattern_processor import PatternProcessor

profiler = LineProfiler()
profiler.add_function(PatternProcessor._predict_pattern)   # selection, scoring, ranking
profiler.add_function(PatternSearcher.causalBelief)        # filter pipeline, matching

# Execute code (pp, state, stm_events, settings as above)
profiler.runcall(pp._predict_pattern, state, stm_events, None, 100, settings)

profiler.print_stats()
```

`causalBelief()` runs only for an STM of two or more symbols; a one-symbol STM
goes to `_single_symbol_candidates()`, which you can add the same way.

**Output**: per function, a table with the columns `Line #`, `Hits`, `Time`,
`Per Hit`, `% Time` and `Line Contents`, one row per line of the function.

### 3. memory_profiler (Memory Usage)

**Installation**:
```bash
pip install memory_profiler
```

**Usage**: wrap the method to measure and drive it in-process, as the
benchmarks drive `PatternProcessor`. No source file changes. Run it from the
test venv with the live-test stack's addresses loaded
(`eval "$(tests/livestack/stack.sh env)"`):
```python
# memprof_learn.py, run from the repository root
from memory_profiler import profile

from kato.config.settings import get_settings
from kato.workers.pattern_processor import PatternProcessor

PatternProcessor.learn_from = profile(PatternProcessor.learn_from)

pp = PatternProcessor(settings=get_settings(), name="test_memprof", kb_id="test_memprof_kato",
                      max_pattern_length=0, persistence=5, max_predictions=100,
                      recall_threshold=0.1, use_token_matching=True)
pp.learn_from([["login"], ["view_dashboard"], ["logout"]], [{"confidence": 0.8}], [{"source": "web"}])
```

Clear the node afterwards (`POST /sessions/{session_id}/clear-all` on a session
for node `test_memprof`).

**Output** (one run; the docstring's lines are left out):
```
Line #    Mem usage    Increment  Occurrences   Line Contents
=============================================================
   313    116.1 MiB    116.1 MiB           1       def learn_from(
   ...
   344    116.1 MiB      0.0 MiB           1           pattern = Pattern(list(stm))
   345    116.1 MiB      0.0 MiB           1           if len(pattern) <= 1:  # Pattern.__len__ counts symbols, not events
   346                                                     return None
   347
   348    116.5 MiB      0.4 MiB           2           x = self.superkb.learnPattern(
   349    116.1 MiB      0.0 MiB           1               pattern,
   350    116.1 MiB      0.0 MiB           1               emotives=list(emotives),
   351    116.1 MiB      0.0 MiB           1               metadata=accumulate_metadata(metadata) if metadata else {},
   352    116.1 MiB      0.0 MiB           1               persistence=persistence,
   353                                                 )
   354    116.5 MiB      0.0 MiB           1           if x:
   ...
   357    116.5 MiB      0.0 MiB           2               self.patterns_searcher.assignNewlyLearnedToWorkers(
   ...
   363    116.5 MiB      0.0 MiB           1           self.query_manager.invalidate_caches()
   364    116.5 MiB      0.0 MiB           1           return pattern.name
```

### 4. py-spy (Sampling Profiler)

**Installation**: KATO runs in Docker, so py-spy goes into the container, and
the container needs the `SYS_PTRACE` capability to attach to a process. In a
development override of `docker-compose.yml`:
```yaml
services:
  kato:
    cap_add:
      - SYS_PTRACE
```
```bash
docker exec -u root -it kato pip install py-spy   # the image runs as user 10001
```

**Live Profiling** (no code changes): each uvicorn worker is its own process.
`GET /health` names the one that answered (`worker_pid`); `py-spy` can also
follow them all from the parent with `--subprocesses`.
```bash
# Profile running process
docker exec -u root -it kato py-spy top --pid <worker_pid>

# Generate flame graph (30 seconds, every worker)
docker exec -u root -it kato py-spy record -o /tmp/profile.svg --duration 30 --subprocesses --pid 1   # uvicorn is PID 1
docker cp kato:/tmp/profile.svg ./profile.svg
```

**Flame Graph**:
- Wide bars = more time spent
- Depth = call stack depth
- Interactive SVG for drilling down

### 5. pytest-benchmark (Performance Tests)

**Installation** (into the test venv; it is not in KATO's requirements):
```bash
pip install pytest-benchmark
```

**Usage**: a test you would write, for example in
`tests/tests/performance/test_my_benchmark.py`, with the `kato_fixture`
fixtures:
```python
def test_pattern_matching_benchmark(benchmark, kato_fixture):
    """Benchmark pattern matching performance."""
    # Setup
    for i in range(100):
        kato_fixture.observe({'strings': [f'token_{i}'], 'vectors': [], 'emotives': {}})
    kato_fixture.learn()

    kato_fixture.clear_stm()
    kato_fixture.observe({'strings': ['token_0'], 'vectors': [], 'emotives': {}})

    # Benchmark (get_predictions returns the list of predictions)
    predictions = benchmark(kato_fixture.get_predictions)

    # Assertions
    assert len(predictions) > 0

# Run benchmarks against the live-test stack
eval "$(tests/livestack/stack.sh env)"
python -m pytest tests/tests/performance/test_my_benchmark.py --benchmark-only

# Compare with previous runs
python -m pytest tests/tests/performance/test_my_benchmark.py --benchmark-autosave
python -m pytest tests/tests/performance/test_my_benchmark.py --benchmark-compare
```

**Output**: a table per test with `Min`, `Max`, `Mean`, `StdDev` and `Median`
time, among other columns. For end-to-end prediction latency by corpus size,
`benchmarks/test_service_scaling.py` is the repository's own harness.

## Database Optimization

### ClickHouse Optimization

**Check Query Performance**:
```bash
# Connect to ClickHouse
docker exec -it kato-clickhouse clickhouse-client

# View query log
SELECT
    query,
    query_duration_ms,
    read_rows,
    result_rows
FROM system.query_log
WHERE type = 'QueryFinish'
  AND query_duration_ms > 100
ORDER BY query_duration_ms DESC
LIMIT 10;
```

`config/clickhouse/users.xml` sets `log_queries_min_query_duration_ms` to 1000
for the `default` profile, which KATO's queries run under, so `system.query_log`
holds only queries that took one second or more. To see faster ones, lower that
setting in `users.xml`.

**Optimize Table Structure**:
```sql
-- ClickHouse uses columnar storage optimized for analytical queries
-- Multi-stage filter pipeline handles billion-scale patterns efficiently

-- Check table statistics
SELECT
    table,
    formatReadableSize(total_bytes) AS total_size,
    formatReadableQuantity(total_rows) AS total_rows
FROM system.tables
WHERE database = 'kato';

-- Analyze query plan
EXPLAIN SELECT * FROM kato.patterns_data WHERE kb_id = 'my_app_kato' AND length = 3;
```

**Monitor Performance**:
```sql
-- View active queries
SELECT
    query_id,
    user,
    query,
    elapsed
FROM system.processes;

-- Candidate queries against patterns_data: rows read and returned
SELECT
    event_time,
    query_duration_ms,
    read_rows,
    result_rows
FROM system.query_log
WHERE type = 'QueryFinish'
  AND query LIKE '%patterns_data%'
ORDER BY event_time DESC
LIMIT 10;
```

With `LOG_LEVEL=DEBUG`, KATO logs what the filter pipeline did
(`kato/filters/executor.py`). With the default empty `filter_pipeline`, that is
one line per prediction, `Retrieved N candidate patterns (recall bound
applied=..., reason=..., ...ms)` (`executor.py:159`). Only when a session sets a
`filter_pipeline` does it log a line per stage, `Filter '<name>': N candidates
(...ms)`, built from the stage's own count and time (`executor.py:327-330`,
with `ENABLE_FILTER_METRICS=true`, the default).

### Qdrant Optimization

**HNSW Configuration**: KATO creates a node's collection (`vectors_{kb_id}`) on
the node's first learned vector, with these settings
(`QdrantStore.create_collection()` in `kato/storage/qdrant_store.py`; no
environment variable changes them):
```python
hnsw_config = HnswConfigDiff(
    m=kwargs.get('hnsw_m', 16),
    ef_construct=kwargs.get('hnsw_ef_construct', 128),
    full_scan_threshold=kwargs.get('full_scan_threshold', 10000)
)
```

The distance is `KATO_SIMILARITY_METRIC` (default `euclidean`). To try other
HNSW settings on an existing collection, change them through Qdrant's own API:
```bash
curl -X PATCH http://localhost:6333/collections/vectors_my_app_kato \
  -H 'Content-Type: application/json' \
  -d '{"hnsw_config": {"m": 32, "ef_construct": 200}}'
```

**Benchmarking**: a script you would run against Qdrant directly. The query
vectors must have the node's dimension (`dim`):
```python
import time
import numpy as np
from qdrant_client import QdrantClient

client = QdrantClient(host="localhost", port=6333)

def benchmark_vector_search(collection_name, dim, num_queries=100):
    """Benchmark vector search performance."""
    timings = []

    for _ in range(num_queries):
        query_vector = np.random.rand(dim).tolist()

        start = time.time()
        results = client.search(
            collection_name=collection_name,
            query_vector=query_vector,
            limit=100
        )
        timings.append(time.time() - start)

    print(f"Collection: {collection_name}")
    print(f"  Mean: {np.mean(timings)*1000:.2f}ms")
    print(f"  Median: {np.median(timings)*1000:.2f}ms")
    print(f"  P95: {np.percentile(timings, 95)*1000:.2f}ms")
    print(f"  P99: {np.percentile(timings, 99)*1000:.2f}ms")
```

### Redis Optimization

**Connection Pooling**: the pattern data path (knowledge base, searchers) uses
one synchronous Redis client per worker
(`OptimizedConnectionManager._create_redis_connection()` in
`kato/storage/connection_manager.py`), at most `CONNECTION_POOL_SIZE` (200)
connections:
```python
self._redis_client = redis.from_url(
    redis_url,
    max_connections=self.settings.performance.connection_pool_size,
    retry_on_timeout=True,
    ...
)
```

`CONNECTION_POOL_SIZE` caps only that client. A worker has others, each with
its own pool:
- the session manager's async client, at most 50 connections
  (`kato/sessions/redis_session_manager.py:168-173`)
- the distributed STM log's async client, shared by the nodes' managers, at
  most 20 connections (`kato/storage/redis_streams.py:458-462`; a manager given
  no client builds its own, `:159`)
- the WebSocket event broadcaster's pub/sub client
  (`kato/websocket/event_broadcaster.py:107`)

**Pipeline Operations**: a learn sends its symbol statistics in one pipeline
(`RedisWriter.batch_update_symbol_stats()` in `kato/storage/redis_writer.py`,
shortened):
```python
pipe = self.client.pipeline(transaction=False)

for symbol, count in symbol_counts.items():
    pipe.hincrby(f"{self.kb_id}:symbols:freq", symbol, count)
    pipe.sadd(f"{self.kb_id}:symbol_to_patterns:{symbol}", pattern_name)
    if is_new_pattern:
        pipe.hincrby(f"{self.kb_id}:symbols:pmf", symbol, 1)

pipe.incrby(f"{self.kb_id}:global:total_symbols_in_patterns_frequencies", total_symbol_count)
pipe.incrby(f"{self.kb_id}:global:total_pattern_frequencies", 1)
...
pipe.execute()
```

A learn with emotives then sends the affinity updates in a second pipeline,
`batch_update_symbol_affinity()` (`redis_writer.py:1229-1258`), and the
pattern's affinity ledger in a script after it (`accrue_affinity_ledger()`).

Predictions read every candidate's frequency with `MGET`, 5000 names at a time
(`PatternProcessor._attach_frequencies()`).

## Code Optimization

### 1. Pattern Matching Optimization

**Pick the Matching Mode** (session config `use_token_matching`):
- `true` (the default): token-level. RapidFuzz's LCS score drops the
  candidates that cannot reach `recall_threshold`, and difflib's matching
  blocks give the similarity and every other field. Use it for tokenized
  sequences.
- `false`: character-level. The similarity is `fuzz.ratio` of the joined
  strings. Use it for document chunks.

The code of both is in `InformationExtractor.extract_prediction_info()`
(`kato/searches/pattern_search.py`); see
[Pattern Matching](../research/pattern-matching.md) for the trade-offs.

**Cut the Candidates**: with the default empty `filter_pipeline`, every pattern
of the node is a candidate (less those the recall bound drops). A session
`filter_pipeline` cuts them before matching; see the
[Filter Pipeline Guide](../reference/filter-pipeline-guide.md).

### 2. RapidFuzz Optimization

**Use RapidFuzz**: it is in `requirements.txt`, so the image and the test venv
have it. Without it, matching falls back to difflib alone and logs a warning
at import (`kato/searches/pattern_search.py`):
```python
try:
    from rapidfuzz import fuzz, process
    from rapidfuzz.distance import LCSseq
    RAPIDFUZZ_AVAILABLE = True
except ImportError:
    RAPIDFUZZ_AVAILABLE = False
    logging.warning("⚠️  RapidFuzz not installed! Performance will be significantly degraded.")
    logging.warning("   Install with: pip install rapidfuzz>=3.0.0")
    logging.warning("   Falling back to slower difflib implementation.")
```

`KATO_USE_FAST_MATCHING=false` turns RapidFuzz off for the matching of an STM
of two or more symbols (the LCS prefilter, and `fuzz.ratio` in character mode).
It does not turn it off everywhere: fuzzy token matching still uses it when
the session's `fuzzy_token_threshold` is above 0 (`pattern_search.py:388-391`),
the single-symbol path builds its matcher with `use_fast_matcher=True`
(`pattern_processor.py:1336-1339`), and the `rapidfuzz` filter stage ignores
the flag (`kato/filters/rapidfuzz_filter.py:18-22`, `:80`, `:117`).

To compare the two libraries on your machine:
```python
import time
from rapidfuzz import fuzz
from difflib import SequenceMatcher

s1 = "the quick brown fox jumps over the lazy dog"
s2 = "the quack brown fox jumped over the lazy cat"

# RapidFuzz
start = time.time()
for _ in range(10000):
    score = fuzz.ratio(s1, s2)
print(f"RapidFuzz: {time.time() - start:.3f}s")

# difflib
start = time.time()
for _ in range(10000):
    score = SequenceMatcher(None, s1, s2).ratio()
print(f"difflib: {time.time() - start:.3f}s")
```

### 3. Caching

What KATO caches, each in a worker's memory:
- **The node's symbol table**: `OptimizedQueryManager.get_all_symbols_optimized()`
  (`kato/storage/aggregation_pipelines.py`) keeps it and reloads it when
  `{kb_id}:stats:version` in Redis has changed, which every learn and purge
  rewrites.
- **One `PatternSearcher` per session**: `PatternProcessor._prediction_settings()`
  reuses it until the session's configuration changes, at most
  `KATO_SESSION_SEARCHER_CACHE_SIZE` (1024) of them.
- **The `/metrics` response**, for `METRICS_CACHE_TTL_SECONDS` (5).

A pattern's name is not cached: `Pattern.__init__` computes the SHA1 of its
events every time (`kato/representations/pattern.py`). Predictions are not
cached either; `{kb_id}:prediction:{unique_id}` keeps one observation's
predictions for `GET /predictions?unique_id=...`.

### 4. Async Operations

**Keep Blocking Work off the Event Loop**: ClickHouse and Redis reads, matching
and scoring are blocking, so `predictPattern()` runs them on a thread
(`kato/workers/pattern_processor.py`):
```python
# Everything else is blocking: ClickHouse and Redis reads, and matching
# and scoring that take seconds of CPU on a large node. On the event loop
# it would stall every other request on this worker, health checks
# included, for the whole prediction.
return await run_in_thread(
    self._predict_pattern, state, stm_events, max_workers, batch_size, settings)
```

`run_in_thread()` (`kato/searches/pattern_search.py`) waits for the thread
even when the request is cancelled, so the session's next request cannot reach
its `PatternSearcher` while the old thread still uses it. The learn
(`KatoProcessor.learn`, and the auto-learn in `check_auto_learning`), the
observe path's read of the node configuration, and the pattern, retire,
un-retire, clear-all and finalize-training endpoints use it too: none of them
makes a store call on the event loop. Learns therefore run concurrently on one
worker, so they share no write buffer: `ClickHouseWriter.write_pattern`
inserts each row from its own call at the default `batch_size=1`.

An observe's vector step is async end to end instead: `ObservationProcessor`
awaits `VectorProcessor.process_async`, which awaits the node's dimension and
the nearest vectors (`VectorIndexer.expected_dimension_async`,
`find_nearest_results_async`, `VectorSearchEngine.search`). The Qdrant store
runs each client call on an executor, so nothing there holds the event loop.
The `*_sync` wrappers remain for callers without a loop; never call them from
a coroutine. Inside the thread,
`_match_and_build()` matches batches of candidates on a thread pool.

### 5. Batch Processing

**Batch Database Writes**: `ClickHouseWriter` does not buffer
(`DEFAULT_BATCH_SIZE = 1`). Each `write_pattern()` is an insert with
`async_insert=1, wait_for_async_insert=0`, and ClickHouse batches the inserts of
every worker on the server side. Redis writes are batched per learn in a
pipeline (see [Redis Optimization](#redis-optimization)).

**Batch Observations**: `POST /sessions/{session_id}/observe-sequence` takes a
list of observations in one request, with `learn_after_each`, `learn_at_end`
and `clear_stm_between`. When loading a corpus, set the session's
`process_predictions` to `false`: otherwise every observation runs a prediction
over the whole node (see [`benchmarks/README.md`](../../benchmarks/README.md)).

## Memory Optimization

### Monitor Memory Usage

```python
import psutil
import tracemalloc

def log_memory_usage():
    """Log current memory usage."""
    process = psutil.Process()
    mem_info = process.memory_info()

    # extra_fields is what KATO's JSON log formatter merges into the line
    logger.info(
        "Memory usage",
        extra={'extra_fields': {
            "rss_mb": mem_info.rss / 1024 / 1024,
            "vms_mb": mem_info.vms / 1024 / 1024,
            "percent": process.memory_percent()
        }}
    )

# Track allocations
tracemalloc.start()

# ... run code ...

snapshot = tracemalloc.take_snapshot()
top_stats = snapshot.statistics('lineno')

for stat in top_stats[:10]:
    print(f"{stat.filename}:{stat.lineno}: {stat.size / 1024:.1f} KB")
```

### STM Management

The STM is not in KATO's memory: it is the session's, saved in Redis at
`kato:session:{session_id}` and handed to the processor with each request.
What bounds it:
- A learn empties it (`SessionState.apply_learn_result()`), and so does
  `POST /sessions/{session_id}/clear-stm`.
- Auto-learn (session `max_pattern_length` > 0) learns when the STM reaches
  that length. `stm_mode: "CLEAR"` (the default) then empties it; `"ROLLING"`
  keeps its last `max_pattern_length - 1` events
  (`ObservationProcessor.check_auto_learning()`).
- Every session save keeps at most the newest `max_stm_size` events (1000)
  (`SessionState.enforce_limits()` in `kato/sessions/session_manager.py`).

### Cache Size Limits

The caches each worker keeps, and their limits:
- **Processors**, one per node: `KATO_MAX_PROCESSORS` (100), least recently
  used evicted first; an idle one is evicted after `SESSION_TTL` (3600)
  (`ProcessorManager` in `kato/processors/processor_manager.py`).
- **`PatternSearcher`s**, one per session: `KATO_SESSION_SEARCHER_CACHE_SIZE`
  (1024), least recently used evicted first. After each request,
  `release_request_data()` drops the pattern rows the request loaded, so a
  cached searcher holds only its configuration.
- **The symbol table**, one per processor: the node's whole
  `{kb_id}:symbols:freq` and `{kb_id}:symbols:pmf`, reloaded when
  `{kb_id}:stats:version` changes.

`GET /cache/stats` reports them.

## Load Testing

### Using Locust

**Installation**:
```bash
pip install locust
```

**Load Test Script** (`locustfile.py`):
```python
from locust import HttpUser, task, between
import random
import uuid

class KatoUser(HttpUser):
    wait_time = between(1, 3)  # Wait 1-3 seconds between requests

    def on_start(self):
        """Create session on start."""
        response = self.client.post("/sessions", json={
            "node_id": f"load_test_user_{uuid.uuid4().hex[:8]}"
        })
        self.session_id = response.json()['session_id']

    @task(3)  # Weight: 3x more observations than learning
    def observe(self):
        """Observe data."""
        self.client.post(
            f"/sessions/{self.session_id}/observe",
            json={
                "strings": [f"token_{random.randint(0, 100)}"],
                "vectors": [],
                "emotives": {}
            }
        )

    @task(1)
    def learn(self):
        """Learn pattern (400 when the STM is empty)."""
        self.client.post(f"/sessions/{self.session_id}/learn")

    @task(2)
    def predict(self):
        """Get predictions."""
        self.client.get(f"/sessions/{self.session_id}/predictions")

# Run load test
# locust -f locustfile.py --host=http://localhost:8000
```

**Run Load Test**:
```bash
# Command line
locust -f locustfile.py --host=http://localhost:8000 --users 100 --spawn-rate 10

# Web UI (better visualization)
locust -f locustfile.py --host=http://localhost:8000
# Open http://localhost:8089
```

## Performance Monitoring

### Prometheus Metrics

KATO serves Prometheus text format at `GET /metrics-prom`: the numbers of the
pod that answers, for one scrape target per pod
(`kato/api/endpoints/monitoring.py`; the exposition is `prometheus_text()` in
`kato/monitoring/reports.py`). KATO does not use `prometheus_client`. The
families:

| Metric | Type | Labels |
|---|---|---|
| `kato_requests_total` | counter | `op`, `status` |
| `kato_request_duration_seconds` | histogram | `op` |
| `kato_store_calls_total` | counter | `store`, `client`, `op` |
| `kato_store_errors_total` | counter | `store`, `client`, `op` |
| `kato_store_duration_seconds` | histogram | `store`, `client` |
| `kato_cache_events_total` | counter | `cache`, `event` |
| `kato_sessions_total` | counter | `event` |
| `kato_store_inflight` | gauge | `store` |
| `kato_processors` | gauge | `kind` |
| `kato_cache_entries` | gauge | `cache` |
| `kato_monitor_dropped_events_total` | gauge | |
| `kato_workers` | gauge | |

```bash
curl -s http://localhost:8000/metrics-prom | grep '^kato_requests_total'
```

How the numbers are collected: [Monitoring](../operations/monitoring.md#how-kato-collects-its-numbers).

### Grafana Dashboard

Query Prometheus metrics and visualize:
- Request rate (req/s): `kato_requests_total`
- Latency percentiles (p50, p95, p99): `kato_request_duration_seconds`
- Error rate: `kato_requests_total` by `status`
- Database query times: `kato_store_duration_seconds`
- Sessions created and deleted: `kato_sessions_total`
- Cached processors: `kato_processors`

CPU, memory and the active session count are not in `/metrics-prom`; `GET /metrics`
and `GET /stats` report them.

## Related Documentation

- [Debugging Guide](debugging.md)
- [Architecture Overview](architecture.md)
- [Database Management](database-management.md)
- [Testing Guide](testing.md)
