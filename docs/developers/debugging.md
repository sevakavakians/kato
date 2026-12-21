# Debugging Guide for KATO

Comprehensive guide to debugging KATO during development.

## Overview

Effective debugging strategies for KATO:
1. **Structured Logging** - Trace execution with detailed logs
2. **Interactive Debugging** - Use pdb/debugger for step-through
3. **Service Inspection** - Monitor Docker containers and databases
4. **Request Tracing** - Follow requests through the system
5. **Performance Profiling** - Identify bottlenecks

## Logging

### Log Levels

KATO uses Python's standard logging with configurable levels:

```python
# Environment variable
LOG_LEVEL=DEBUG  # DEBUG, INFO, WARNING, ERROR, CRITICAL

# In code (kato/workers/pattern_processor.py names its logger this way)
import logging
logger = logging.getLogger('kato.pattern_processor')
logger.debug("Detailed debug information")
logger.info("General information")
logger.warning("Warning message")
logger.error("Error occurred", exc_info=True)  # Include traceback
```

### Structured Logging

**Location**: `kato/config/logging_config.py`

`LOG_FORMAT=json` makes every line a JSON object (`StructuredFormatter`) with
`timestamp`, `level`, `logger`, `message`, `module`, `function` and `line`,
plus `trace_id` during a request. A field of your own reaches the JSON only
under `extra_fields`, which the formatter merges in (the form
`log_performance()` in the same file uses):

```python
# Context fields go under extra_fields
logger.info(
    f"Learned pattern PTRN|{name}",
    extra={'extra_fields': {'pattern_name': name, 'kb_id': kb_id}}
)

# Search logs with jq (fromjson? skips lines that are not JSON, such as
# uvicorn's own)
docker logs kato | jq -R 'fromjson? | select(.pattern_name == "7729f0ed56a13a9373fc1b1c17e34f61d4512ab4")'
```

KATO's own log calls set no `extra_fields`, so filter them on `logger`,
`level`, `message` or `trace_id`.

### Viewing Logs

**Container Logs**:
```bash
# View KATO service logs
docker logs kato --tail 100 -f

# View specific service
docker logs kato-clickhouse --tail 50
docker logs kato-qdrant --tail 50
docker logs kato-redis --tail 50

# Filter logs by level
docker logs kato 2>&1 | grep ERROR
docker logs kato 2>&1 | grep "Learned new pattern"   # a DEBUG line: LOG_LEVEL=DEBUG

# Save logs to file
docker logs kato > kato_logs.txt
```

**Application Logs**: KATO logs to stdout by default (`LOG_OUTPUT=stdout`), so
`docker logs` has everything. With `LOG_OUTPUT` set to a file path, the logs go
to that file inside the container instead:
```bash
docker exec -it kato tail -f <the path in LOG_OUTPUT>
```

### Logger Setup

`AppState.__init__()` (`kato/services/kato_fastapi.py`) configures logging once,
from the settings:

```python
configure_logging(
    level=self.settings.logging.log_level,      # LOG_LEVEL, default INFO
    format_type=self.settings.logging.log_format,  # LOG_FORMAT: human (default) or json
    output=self.settings.logging.log_output,    # LOG_OUTPUT: stdout (default), stderr or a file path
)
```

`configure_logging()` (`kato/config/logging_config.py`) puts one handler on the
root logger (`StreamHandler` for stdout/stderr, `FileHandler` for a path, with
no rotation) and sets `urllib3`, `requests` and `qdrant_client` to WARNING.
Change the environment variables and restart KATO to change it.

## Interactive Debugging

### Using pdb (Python Debugger)

**In Tests** (recommended for development). The tests run in the venv and talk
to KATO over HTTP, so a breakpoint in a test stops the test, not KATO. Here in
`test_pattern_name_format` (`tests/tests/unit/test_pattern_hashing.py`):
```python
def test_pattern_name_format(kato_fixture):
    """Test that learned patterns have correct PTRN| prefix."""
    kato_fixture.clear_all_memory()

    # Create and learn a sequence
    sequence = ['test', 'model', 'hash']
    for item in sequence:
        kato_fixture.observe({'strings': [item], 'vectors': [], 'emotives': {}})

    import pdb; pdb.set_trace()   # added: inspect kato_fixture.get_stm()

    pattern_name = kato_fixture.learn()   # a str, "PTRN|<sha1>"

    # Verify format
    assert pattern_name.startswith('PTRN|'), f"Pattern name should start with PTRN|, got: {pattern_name}"

# Run the test against the live-test stack, with -s so pdb gets the terminal
eval "$(tests/livestack/stack.sh env)"
python -m pytest tests/tests/unit/test_pattern_hashing.py::test_pattern_name_format -s
```

**In KATO's Code**: KATO runs in Docker, where a breakpoint has no terminal.
Drive the class in-process from the test venv instead, as the benchmarks do,
and step into it with `pdb.runcall()`; no source file changes. With the
live-test stack's addresses loaded (`eval "$(tests/livestack/stack.sh env)"`):
```python
import pdb

from kato.config.settings import get_settings
from kato.workers.pattern_processor import PatternProcessor

pp = PatternProcessor(settings=get_settings(), name="test_debug", kb_id="test_debug_kato",
                      max_pattern_length=0, max_predictions=100,
                      recall_threshold=0.1, use_token_matching=True)

# Stops at the first line of PatternProcessor.learn_from()
pdb.runcall(pp.learn_from, [["hello"], ["world"]], [], [])
```

The pattern's name is the SHA1 of its events (`Pattern.__init__` in
`kato/representations/pattern.py`):
`sha1((f'{self.pattern_data}').encode(), usedforsecurity=False).hexdigest()`.
Clear the node afterwards (`POST /sessions/{session_id}/clear-all` on a session
for node `test_debug`).

### pdb Commands

```
# Navigation
n        # Next line
s        # Step into function
c        # Continue execution
r        # Return from function
q        # Quit debugger

# Inspection
p var    # Print variable
pp var   # Pretty-print variable
l        # List source code
w        # Show stack trace
a        # Show function arguments

# Breakpoints
b 42              # Set breakpoint at line 42
b function_name   # Set breakpoint at function
b                 # List all breakpoints
cl 1              # Clear breakpoint 1
```

### VS Code Debugger

**Configuration** (`.vscode/launch.json`):
```json
{
  "version": "0.2.0",
  "configurations": [
    {
      "name": "KATO Tests",
      "type": "python",
      "request": "launch",
      "module": "pytest",
      "args": [
        "tests/tests/unit/test_pattern_hashing.py",
        "-v",
        "-s"
      ],
      "console": "integratedTerminal",
      "env": {
        "PYTHONPATH": "${workspaceFolder}",
        "KATO_BASE_URL": "http://127.0.0.1:18000"
      }
    },
    {
      "name": "KATO Service",
      "type": "python",
      "request": "attach",
      "connect": {
        "host": "localhost",
        "port": 5678
      },
      "pathMappings": [
        {
          "localRoot": "${workspaceFolder}",
          "remoteRoot": "/app"
        }
      ]
    }
  ]
}
```

**Attach to Running Container**:
```python
# Install debugpy in container
pip install debugpy

# Add to kato/services/kato_fastapi.py
import debugpy
debugpy.listen(("0.0.0.0", 5678))
# debugpy.wait_for_client()  # Optional: pause until debugger attaches

# In docker compose.yml, expose port
services:
  kato:
    ports:
      - "8000:8000"
      - "5678:5678"  # Debugger port
```

Every uvicorn worker imports `kato_fastapi.py`, and only one process can listen
on port 5678: set `KATO_WORKERS=1` while you attach. Code under `kato/` is in
the image, so rebuild it after adding these lines.

### PyCharm Debugger

1. **Set Breakpoint**: Click left gutter in editor
2. **Run Test in Debug Mode**: Right-click test → Debug
3. **Attach to Process**: Run → Attach to Process → Select Python process

## Request Tracing

### Trace ID Propagation

**Implementation** (`kato/services/kato_fastapi.py`):
```python
@app.middleware("http")
async def trace_middleware(request: Request, call_next):
    """Middleware to handle trace ID generation and header management"""
    # Get or generate trace ID
    trace_id = request.headers.get('X-Trace-ID', generate_trace_id())
    # Kept on the request so the unhandled-error handler, which runs outside
    # this middleware, can return it too.
    request.state.trace_id = trace_id

    # Set trace context for the request
    with trace_context(trace_id):
        response = await call_next(request)

        # Add trace ID to response headers for debugging
        response.headers['X-Trace-ID'] = trace_id

        return response
```

`generate_trace_id()` returns `kato-<uuid hex>`. `trace_context()` sets a
context variable that the log formatters read, so every line logged during the
request carries the ID with no change to the log call: in full under `trace_id`
with `LOG_FORMAT=json`, its first 8 characters in brackets with the default
`human` format. An unhandled error's response carries it too.

**Usage**:
```bash
# Make request with trace ID
curl -H "X-Trace-ID: my-debug-trace" \
  -H "Content-Type: application/json" \
  http://localhost:8000/sessions/abc/observe \
  -d '{"strings": ["test"]}'

# Search logs for this trace (LOG_FORMAT=json; the human format keeps only
# "[my-debug]")
docker logs kato | grep "my-debug-trace"
```

## Database Debugging

### ClickHouse Inspection

```bash
# Connect to ClickHouse
docker exec -it kato-clickhouse clickhouse-client

# Use database
USE kato

# Show tables
SHOW TABLES

# Query a node's patterns (kb_id is the node id plus "_" and SERVICE_NAME)
SELECT name, pattern_data, length FROM patterns_data WHERE kb_id = 'test_app_kato' LIMIT 5

# Find specific pattern (the bare SHA1, no PTRN| prefix)
SELECT * FROM patterns_data WHERE kb_id = 'test_app_kato' AND name = '7729f0ed56a13a9373fc1b1c17e34f61d4512ab4'

# Its emotives and metadata (latest version)
SELECT argMax(emotives, version), argMax(metadata, version) FROM patterns_metadata
WHERE kb_id = 'test_app_kato' AND name = '7729f0ed56a13a9373fc1b1c17e34f61d4512ab4' GROUP BY name

# Count patterns
SELECT count() FROM patterns_data WHERE kb_id = 'test_app_kato'

# Show table structure
DESCRIBE patterns_data

# Explain query (performance debugging)
EXPLAIN SELECT * FROM patterns_data WHERE kb_id = 'test_app_kato' AND length = 3

# View query log
SELECT * FROM system.query_log ORDER BY event_time DESC LIMIT 10
```

### Qdrant Inspection

```bash
# Check collections (one per node: vectors_{kb_id})
curl http://localhost:6333/collections

# Get collection info (its points_count included)
curl http://localhost:6333/collections/vectors_test_app_kato

# Count vectors
curl -X POST http://localhost:6333/collections/vectors_test_app_kato/points/count \
  -H 'Content-Type: application/json' \
  -d '{"exact": true}'

# Search vectors (debugging); each payload holds the point's vctr_name
curl -X POST http://localhost:6333/collections/vectors_test_app_kato/points/search \
  -H 'Content-Type: application/json' \
  -d '{
    "vector": [0.1, 0.2, ...],
    "limit": 5,
    "with_payload": true
  }'

# Get specific point (its id is uuid5(NAMESPACE_DNS, vctr_name))
curl http://localhost:6333/collections/vectors_test_app_kato/points/{point_id}
```

### Redis Inspection

```bash
# Connect to Redis
docker exec -it kato-redis redis-cli

# List all keys
KEYS *

# List session keys
KEYS kato:session:session-*

# Get session data (one JSON string: stm, accumulators, session_config, ...)
GET kato:session:session-<uuid hex>-<ms timestamp>

# Check TTL
TTL kato:session:session-<uuid hex>-<ms timestamp>

# A node's pattern keys ({kb_id}:...)
GET test_app_kato:frequency:7729f0ed56a13a9373fc1b1c17e34f61d4512ab4
HGETALL test_app_kato:symbols:freq
MGET test_app_kato:global:total_pattern_frequencies test_app_kato:global:total_unique_patterns

# Monitor all commands (debugging)
MONITOR

# Get info
INFO
INFO memory
INFO stats
```

## Common Issues and Solutions

### Issue: Request Timeout

**Symptoms**:
- HTTP 504 Gateway Timeout
- Slow response times

**Debug Steps**: time the real steps of a prediction in-process, without
editing them. `benchmarks/profiler.py` wraps methods with timers at run time, as
`benchmarks/test_prediction_path.py` does. From the test venv, with the
live-test stack's addresses loaded (`eval "$(tests/livestack/stack.sh env)"`):
```python
import asyncio

from benchmarks.profiler import TimingCollector, instrument_class, perf_timer
from kato.config.settings import get_settings
from kato.searches.pattern_search import PatternSearcher
from kato.workers.pattern_processor import PatternProcessor

collector = TimingCollector()
undo = [
    instrument_class(PatternSearcher, {
        'getCandidatesViaFilterPipeline': 'predict.candidates',   # filter pipeline
        '_match_and_build': 'predict.match',                      # matching, Prediction objects
        'attach_pattern_metadata': 'predict.metadata',            # emotives of the returned ones
    }, collector),
    instrument_class(PatternProcessor, {
        '_attach_frequencies': 'predict.frequencies',             # Redis MGETs
    }, collector),
]

pp = PatternProcessor(settings=get_settings(), name="test_timing", kb_id="test_timing_kato",
                      max_pattern_length=0, max_predictions=100,
                      recall_threshold=0.1, use_token_matching=True)
pp.learn_from([["a"], ["b"], ["c"]], [], [])

with perf_timer('predict.total', collector):
    asyncio.run(pp.predictPattern(["a", "b"], stm_events=[["a"], ["b"]]))

collector.print_summary()
for uninstrument in undo:
    uninstrument()
```

On a running KATO with `LOG_LEVEL=DEBUG`, the default empty `filter_pipeline`
logs one line per prediction, `Retrieved N candidate patterns (...)`
(`kato/filters/executor.py:159`). A session that sets a `filter_pipeline` also
gets a line per stage, `Filter '<name>': N candidates (...ms)`, with
`ENABLE_FILTER_METRICS=true` (the default; `executor.py:327-330`).

**Solutions**:
- Cut the candidates: a session `filter_pipeline` (the default, `[]`, matches
  every pattern of the node); see
  [Filter Pipeline Guide](../reference/filter-pipeline-guide.md)
- Raise `recall_threshold`: fewer patterns match, and the recall bound drops
  more of them in ClickHouse
- Run `POST /sessions/{session_id}/finalize-training` after training, so the
  entropy and TF metrics are read instead of computed
- `max_predictions` saves only the work after the ranking cut: every candidate
  is scored before it

### Issue: Memory Leak

**Symptoms**:
- Increasing memory usage over time
- OOM (Out of Memory) errors

**Debug Steps**:
```python
# Track memory usage
import tracemalloc
import psutil

# Start tracking
tracemalloc.start()

# ... run operations ...

# Get memory snapshot
snapshot = tracemalloc.take_snapshot()
top_stats = snapshot.statistics('lineno')

for stat in top_stats[:10]:
    print(stat)

# Check process memory
process = psutil.Process()
print(f"Memory: {process.memory_info().rss / 1024 / 1024:.2f} MB")
```

**Solutions**:
- Session STM is in Redis, not in KATO's memory; each save keeps at most its
  newest 1000 events (`SessionState.max_stm_size`)
- Bound the per-worker caches: `KATO_MAX_PROCESSORS` (processors, one per node)
  and `KATO_SESSION_SEARCHER_CACHE_SIZE` (one `PatternSearcher` per session)
- Profile with `memory_profiler` (see [Performance Profiling](performance-profiling.md))

### Issue: Database Connection Lost

**Symptoms**:
- Requests answer 503 with a `StorageError` naming the store and the operation
  (`storage_type`: `clickhouse`, `redis` or `qdrant`)
- `... health check failed: ...` warnings in the KATO log

**Debug Steps**:
```bash
# Check if services are running
docker compose ps

# Check service logs
docker logs kato-clickhouse --tail 50
docker logs kato-qdrant --tail 50

# Test connections manually
# ClickHouse
docker exec -it kato-clickhouse clickhouse-client --query "SELECT 1"

# Qdrant
curl http://localhost:6333/collections

# Redis
docker exec -it kato-redis redis-cli PING
```

**Solutions**:
- Bring the store back up, then retry: a 503 `StorageError` is marked
  recoverable
- `OptimizedConnectionManager` (`kato/storage/connection_manager.py`) checks a
  connection's health again when it is used and its last check is older than
  `health_check_interval` (30 seconds), and creates a client that is missing
- `GET /connection-pools` shows each store connection's health as this worker
  last checked it:
```bash
curl -s http://localhost:8000/connection-pools | jq .health
```

### Issue: Inconsistent Test Results

**Symptoms**:
- Tests pass sometimes, fail other times
- Different results on different runs

**Debug Steps**:
```python
# Add deterministic sorting
def test_predictions_are_deterministic(kato_fixture):
    """Ensure predictions are deterministic."""
    kato_fixture.clear_all_memory()

    # Setup
    for _ in range(3):
        kato_fixture.observe({'strings': ['a', 'b'], 'vectors': [], 'emotives': {}})
    kato_fixture.learn()

    # Get predictions twice
    kato_fixture.clear_stm()
    kato_fixture.observe({'strings': ['a', 'b'], 'vectors': [], 'emotives': {}})

    predictions1 = kato_fixture.get_predictions()
    predictions2 = kato_fixture.get_predictions()

    # Should be identical
    assert predictions1 == predictions2, "Predictions are non-deterministic!"
```

**Solutions**:
- Use deterministic sorting (alphanumeric)
- Seed random number generators
- Clear databases between tests
- Use unique `session_id` per test

## Performance Debugging

### Enable Query Profiling

**ClickHouse**:
```sql
-- Enable query logging
SET log_queries = 1;

-- View query log
SELECT * FROM system.query_log
WHERE query_duration_ms > 100
ORDER BY event_time DESC
LIMIT 10;

-- Check slow queries
SELECT query, query_duration_ms
FROM system.query_log
WHERE type = 'QueryFinish'
ORDER BY query_duration_ms DESC
LIMIT 10;
```

`SET log_queries = 1` applies to your own `clickhouse-client` session only.
`config/clickhouse/users.xml` sets `log_queries_min_query_duration_ms` to 1000
for the `default` profile, which KATO's queries run under, so `system.query_log`
holds only queries that took one second or more. To see faster ones, lower that
setting in `users.xml`.

### Benchmark Specific Operations

The repository's benchmarks are in `benchmarks/` (see
[`benchmarks/README.md`](../../benchmarks/README.md)). For a quick test of your
own, pytest-benchmark works with the fixtures; it is not in the venv's
requirements, so `pip install pytest-benchmark` first. A test you would write,
for example in `tests/tests/performance/test_my_benchmark.py`:

```python
def test_pattern_matching_performance(benchmark, kato_fixture):
    """Benchmark pattern matching."""
    # Setup
    for i in range(100):
        kato_fixture.observe({'strings': [f'token_{i}'], 'vectors': [], 'emotives': {}})
    kato_fixture.learn()

    kato_fixture.clear_stm()
    kato_fixture.observe({'strings': ['token_0'], 'vectors': [], 'emotives': {}})

    # Benchmark (get_predictions returns the list of predictions)
    predictions = benchmark(kato_fixture.get_predictions)

    assert len(predictions) > 0
    print(f"Median time: {benchmark.stats.median:.4f}s")

# Run against the live-test stack
eval "$(tests/livestack/stack.sh env)"
python -m pytest tests/tests/performance/test_my_benchmark.py --benchmark-only
```

### Profile with cProfile

cProfile sees only the thread that runs it, and `predictPattern()` does its
work in `_predict_pattern()` on another thread. Profile `_predict_pattern()`
itself, in-process from the test venv (`pp` built as in
[Interactive Debugging](#interactive-debugging)):

```python
import cProfile
import pstats

state, stm_events = ["a", "b"], [["a"], ["b"]]
settings = pp._prediction_settings(None)   # the node defaults

# Profile code
profiler = cProfile.Profile()
profiler.enable()

# Run operation
pp._predict_pattern(state, stm_events, None, 100, settings)

profiler.disable()

# Print stats
stats = pstats.Stats(profiler)
stats.sort_stats('cumulative')
stats.print_stats(20)  # Top 20 functions
```

`predictPattern()` also calls `ensure_visible()` first, so a pattern learned a
moment before is queryable. Call
`pp.superkb.clickhouse_writer.flush_async_insert_queue()` before profiling right
after a learn.

This still misses the matching of an STM of two or more symbols:
`causalBelief()` → `_match_and_build()` runs `_match_batch()` on a
`ThreadPoolExecutor` (`kato/searches/pattern_search.py:931-942`), and the
profiled thread only waits for the results (`_collect_batch_results()`,
`:220-237`). Profile `_match_batch()` directly, as in
[Performance Profiling](performance-profiling.md#1-cprofile-built-in-profiler),
or use py-spy, which samples every thread.

## Debugging Tools

### HTTPie for API Testing

```bash
# Install
pip install httpie

# Create session
http POST localhost:8000/sessions node_id=test_app

# Observe
http POST localhost:8000/sessions/abc123/observe \
  strings:='["hello", "world"]' \
  vectors:='[]' \
  emotives:='{}'

# Get predictions
http GET localhost:8000/sessions/abc123/predictions
```

### jq for Log Parsing

With `LOG_FORMAT=json`. `fromjson?` skips the lines that are not JSON (uvicorn's
own):

```bash
# Filter JSON logs
docker logs kato | jq -R 'fromjson? | select(.level == "ERROR")'

# Extract specific fields
docker logs kato | jq -R 'fromjson? | {timestamp: .timestamp, message: .message, trace_id: .trace_id}'

# Count errors by logger
docker logs kato | jq -rR 'fromjson? | select(.level == "ERROR") | .logger' | sort | uniq -c
```

### Watch for Live Updates

```bash
# Watch active sessions
watch -n 1 'curl -s localhost:8000/sessions/count | jq'

# Monitor ClickHouse queries
watch -n 2 'docker exec kato-clickhouse clickhouse-client --query "SELECT query, elapsed, read_rows FROM system.processes WHERE query NOT LIKE '\''%system.processes%'\''"'
```

## Related Documentation

- [Testing Guide](testing.md)
- [Performance Profiling](performance-profiling.md)
- [Architecture Overview](architecture.md)
- [Code Organization](code-organization.md)
