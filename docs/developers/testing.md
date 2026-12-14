# KATO Testing Guide

## Overview

KATO's tests run from a Python 3.10 virtual environment on the host and connect to
KATO and its stores, which always run in Docker. Run them against the isolated
live-test stack (compose project `kato-livetest`, KATO on 127.0.0.1:18000). Every
suite needs a running KATO, `tests/tests/unit/` included. A run without the
stack's addresses goes to `localhost:8000`, whatever KATO is running there.
Unique processor IDs isolate the tests from each other.

## Prerequisites

### 1. Start the Live-Test Stack
```bash
# Build the working tree and start KATO with its own ClickHouse, Redis and Qdrant
tests/livestack/stack.sh up

# Check it
tests/livestack/stack.sh verify
```

`./run_tests.sh --stack up` does this for you and tears the stack down afterwards.

### 2. Set Up Python Environment
```bash
# Python 3.10, the version of the image and of requirements.lock
python3.10 -m venv venv
source venv/bin/activate

# The pinned runtime set and the test tools
pip install -r requirements.lock -r tests/requirements.txt
```

`./run_tests.sh` creates this venv when it is missing. Remove it when the work is
done: `make clean-venv`.

## Running Tests

### Quick Start
```bash
# Build the working tree, start the live-test stack, run all tests, tear it down
./run_tests.sh --stack up tests/tests/

# Run against a stack that is already up
./run_tests.sh --stack reuse tests/tests/

# Every argument after the options goes to pytest, so several paths, -k, -x and
# node ids all work. Without --stack, run_tests.sh touches no containers and runs
# against KATO_BASE_URL (default localhost:8000); --no-start and --no-stop are
# accepted for compatibility.
```

### Live Tests on the Isolated Stack

`tests/tests/live/` holds tests that drive a real KATO, built from the working
tree and running several uvicorn workers in Docker, against real ClickHouse,
Redis and Qdrant. They read the stores directly to check what happened, and
inject real store faults where a bug needs one. They run only on the isolated
live-test stack (compose project `kato-livetest`, `docker-compose.test.yml`),
which shares no container, network, volume or port with any other stack:

```bash
# Build the working tree, start the stack, run the live tests, tear it down
./run_tests.sh --stack up tests/tests/live/

# Keep the stack running between runs
./run_tests.sh --stack up --keep tests/tests/live/
./run_tests.sh --stack reuse tests/tests/live/test_00_harness_selfcheck.py

# The stack on its own
tests/livestack/stack.sh up --image wt      # or base=<git ref>, or a local image
eval "$(tests/livestack/stack.sh env)"      # point the suite at it
tests/livestack/stack.sh down
```

The stack's ports are 18000 (KATO), 18123 (ClickHouse), 16379 (Redis) and
16333 (Qdrant), all bound to 127.0.0.1. KATO connects to ClickHouse and Redis
as `kato_app`; the tests connect as the admin user, which lets
`tests/tests/fixtures/faults.py` take one privilege away from KATO mid-test:

| Fault | Effect on KATO |
|---|---|
| `faults.clickhouse_revoke("SELECT", "kato.patterns_metadata")` | its next read of that table fails; writes and other tables keep working |
| `faults.clickhouse_user_setting("max_query_size", 8192)` | only its large queries fail |
| `faults.redis_oom()` / `redis_oom(headroom_bytes=N)` | writes that allocate fail (all, or only those larger than about N bytes); reads, EXPIRE and DEL work |
| `faults.redis_deny_writes("kato:session:session-")` | writes to keys with that prefix fail; everything else works |
| `faults.paused("qdrant")`, `faults.stopped("qdrant")` | a hung store, a dead store |

Every fault is undone when its `with` block ends, and the `faults` fixture fails
the test if anything leaked. `tests/tests/live/test_00_harness_selfcheck.py`
proves each mechanism on the running stack.

To show that a live test measures a bug, run it on the unfixed build and on the
fix; it must fail on the first (with a `[BUG-id]` assertion raised by
`expect_fixed`) and pass on the second:

```bash
tests/livestack/red_green.sh --bug B3 tests/tests/live/test_sessions_b03.py
```

The evidence (JUnit XML, KATO logs, image ids) is written to
`logs/test-runs/livetest/`.

#### Equivalence: proving a change altered nothing

A refactor or clean-up should leave KATO's answers and stored data exactly as
they were. `tests/livestack/equivalence.py` checks that on the live stack.

**What it runs:** the fixed API scenario in `tests/livestack/equivalence_scenario.py`, about 350 steps spread over every worker, once against each of two builds. It covers:
- six session-config profiles;
- strings, vectors, emotives and metadata;
- learn, auto-learn and observe-sequence;
- predictions, finalize-training, retire, purge and clear-all;
- error paths.

**What it compares:**
- every response;
- the ClickHouse rows, Redis keys and Qdrant points of the scenario's nodes.

Volatile fields (timestamps, session and observation ids, timings) are normalised first.

```bash
tests/livestack/equivalence.py --base base=main --fix wt --wave <name>
tests/livestack/equivalence.py --base wt --null-run     # a build against itself: must be identical
```

**Intended differences:** list them in `tests/livestack/equivalence_allow/<name>.py`, each with its reason. An entry that matches nothing fails the check too.

**Running it:**
- Run it alone: it swaps the stack's KATO image and restores it afterwards.
- One comparison takes 1–2 minutes once both images are built.
- The evidence goes to `logs/test-runs/equivalence/`.
- `tests/tests/live/test_equivalence_selfcheck.py` checks the harness itself.

### Running Specific Tests
```bash
# With the live-test stack up (tests/livestack/stack.sh up)

# Run unit tests only
./run_tests.sh --stack reuse tests/tests/unit/

# Run integration tests only
./run_tests.sh --stack reuse tests/tests/integration/

# Run API tests only
./run_tests.sh --stack reuse tests/tests/api/

# Run a specific test file
./run_tests.sh --stack reuse tests/tests/unit/test_sorting_behavior.py

# Run with verbose output
./run_tests.sh --stack reuse -v tests/tests/unit/
```

### Direct pytest Usage
```bash
# Activate virtual environment
source venv/bin/activate

# Load the live-test stack's addresses (KATO_BASE_URL=http://127.0.0.1:18000)
eval "$(tests/livestack/stack.sh env)"

# Run all tests
python -m pytest tests/tests/ -v

# Run with specific options
python -m pytest tests/tests/unit/ -v --tb=short  # Short traceback
python -m pytest tests/tests/unit/ -v --tb=long   # Full traceback
python -m pytest tests/tests/unit/ -x             # Stop on first failure
python -m pytest tests/tests/unit/ --lf           # Run last failed tests

# Run specific test by name
python -m pytest tests/tests/unit/ -k "test_alphanumeric_sorting"

# Run tests in parallel (requires pytest-xdist)
python -m pytest tests/tests/unit/ -n auto
```

## Test Architecture

### How It Works

1. **Services Run in Docker**: ClickHouse, Redis, Qdrant, and the KATO service run in containers
2. **Tests Run Locally**: Python tests execute in your local environment
3. **Connection via HTTP**: Tests connect to KATO service on port 8000
4. **Automatic Isolation**: Each test gets a unique session_id for complete database isolation

### Test Isolation

Each test automatically receives a unique session_id that ensures:
- **ClickHouse Isolation**: kb_id partitioning per session
- **Redis Isolation**: Key namespacing per session
- **Qdrant Isolation**: Collection name = `vectors_{session_id}`
- **No Cross-Contamination**: Tests cannot affect each other
- **Parallel Safety**: Tests can run concurrently without issues

Example session_id format: `test_sorting_behavior_1699123456789_a1b2c3d4`

### Test Fixture

The main test fixture (`kato_fixture`) provides a clean interface:

```python
def test_example(kato_fixture):
    # Clear all memory for this processor
    kato_fixture.clear_all_memory()
    
    # Send observation
    result = kato_fixture.observe({
        'strings': ['hello', 'world'],
        'vectors': [],
        'emotives': {'joy': 0.8}
    })
    
    # Learn pattern
    pattern = kato_fixture.learn()
    
    # Get predictions
    predictions = kato_fixture.get_predictions()
```

## Test Organization

```
tests/tests/
├── unit/                 # Unit tests for individual components
│   ├── test_observations.py
│   ├── test_predictions.py
│   ├── test_sorting_behavior.py
│   └── ...
├── integration/          # End-to-end workflow tests
│   ├── test_pattern_learning.py
│   ├── test_vector_e2e.py
│   ├── test_worker_topology.py   # Per-KATO_WORKERS containers (see below)
│   └── ...
├── api/                  # FastAPI endpoint tests
│   └── test_fastapi_endpoints.py
├── performance/          # Performance and stress tests
│   └── test_high_load.py
└── fixtures/            # Test fixtures and helpers
    ├── kato_fixtures.py
    └── test_helpers.py
```

### Worker-Topology Tests

`tests/tests/integration/test_worker_topology.py` covers behaviour that lives
inside a single uvicorn worker process — WebSocket event delivery and the
per-process `/sessions/count` cache. Rather than test against the shared
service (where the outcome depends on which worker happens to accept a
connection), each test is parametrized over `KATO_WORKERS` ∈ {1, 2, 4}: a
module-scoped fixture launches a throwaway `kato:latest` container per value
on the compose network, copying the running `kato` container's environment so
only the variable under test differs. Each container also gets its own
throwaway Redis: the WebSocket events channel and the active-sessions index are
shared by every KATO process on a Redis, so on the shared one the tests would
also see every other test's sessions. With their own Redis they see only their
own traffic, however many tests run in parallel.

Determinism comes from three things: the fixture verifies the worker count
from uvicorn's `Started server process [pid]` lines; `/health` and the
WebSocket `state.snapshot` carry `worker_pid`, so a test proves it holds
clients on at least two distinct workers before asserting an event reaches all
of them; and `/sessions/count` is read only after its cache TTL. A cross-worker
delivery gap therefore fails on every run, with the missed worker pids in the
assertion message.

Requirements: docker CLI, the `kato:latest` and `redis:7.4.12-alpine` images,
and the compose `kato` container running (`./start.sh start`). The module skips
itself otherwise. Override the images or reference container with
`KATO_TOPOLOGY_IMAGE` / `KATO_TOPOLOGY_REDIS_IMAGE` /
`KATO_TOPOLOGY_REFERENCE_CONTAINER`.

Tests that must check shared, global state on the shared service, such as
`/sessions/count` in `test_session_management.py`, use the churn-proof checks
in `tests/tests/fixtures/session_index.py`. They check exact membership of
their own sessions in the active-sessions index, and that every worker's count
equals the index size, read in a window of a few milliseconds in which the
index did not move. They pass under parallel runs and still fail when a worker
serves a stale or wrong count.

## Current Test Status

### Test Suite Statistics (as of 2025-09-04)
- **Total Tests**: 185
- **Passing**: 184 (99.5%)
- **Skipped**: 1 (cyclic pattern test - feature out of scope)
- **Failed**: 0

### Test Categories
- **Unit Tests**: 143 tests - Core component functionality
- **Integration Tests**: 19 tests - End-to-end workflows including vector processing
- **API Tests**: 18 tests - FastAPI endpoint validation (including WebSocket)
- **Performance Tests**: 5 tests - Stress testing and scalability

### Recent Migration to FastAPI
The test suite was successfully updated following the architectural migration from REST/ZMQ to FastAPI:
- All endpoint URLs updated (removed session_id prefixes)
- Response format changes handled (e.g., 'observed' → 'okay')
- Field name updates (e.g., 'stm_size' → 'stm_length')
- Async/sync boundary issues resolved
- WebSocket testing added with websocket-client dependency

## Writing Tests

### Basic Test Structure
```python
import pytest
from fixtures.kato_fixtures import kato_fixture

def test_my_feature(kato_fixture):
    """Test description."""
    # Setup
    kato_fixture.clear_all_memory()
    
    # Execute
    kato_fixture.observe({'strings': ['test'], 'vectors': [], 'emotives': {}})
    
    # Assert
    stm = kato_fixture.get_short_term_memory()
    assert len(stm) == 1
    assert stm[0] == ['test']
```

### Testing Best Practices

1. **Always Clear Memory**: Start each test with `clear_all_memory()`
2. **Use Unique Data**: Avoid reusing test data across tests
3. **Test One Thing**: Each test should verify a single behavior
4. **Descriptive Names**: Use clear, descriptive test function names
5. **Document Edge Cases**: Add comments explaining non-obvious test cases

## Debugging Tests

### Local Debugging
```python
def test_with_debugging(kato_fixture):
    # Add print statements
    print(f"Processor ID: {kato_fixture.session_id}")
    
    # Use breakpoints
    import pdb; pdb.set_trace()
    
    # Inspect responses
    result = kato_fixture.observe({'strings': ['test'], 'vectors': [], 'emotives': {}})
    print(f"Observation result: {result}")
```

### View Service Logs
```bash
# View KATO service logs
docker logs kato --tail 50

# View ClickHouse logs
docker logs kato-clickhouse --tail 50

# Follow logs in real-time
docker logs -f kato
```

### Common Issues and Solutions

#### Services Not Running
```bash
# Check if services are up
docker compose ps

# If not running, start them
./start.sh start

# Check health
curl http://localhost:8000/health
```

#### Port Conflicts
```bash
# Check if ports are in use
lsof -i :8000
lsof -i :27017
lsof -i :6333
lsof -i :6379

# Stop conflicting services or change ports in docker compose.yml
```

#### Test Failures After Code Changes
```bash
# The image holds the code: rebuild the working tree into the stack, then test
./run_tests.sh --stack up tests/tests/
```

For systematic troubleshooting of test failures, see the [Test Troubleshooting Guide](../operations/troubleshooting.md) which provides a step-by-step process for identifying and fixing test issues.

#### Database Issues
```bash
# Clean restart with fresh databases
docker compose down
docker volume prune -f  # WARNING: Removes all unused volumes
./start.sh start
```

## Performance Testing

### Multi-Worker Throughput and Integrity (opt-in)

`tests/tests/performance/test_multi_worker_throughput.py` is skipped unless
`KATO_PERF=1`. It launches its own `kato:latest` containers at `KATO_WORKERS=1`
and `4` (via the `KatoTopology` helper from the worker-topology tests) and runs
the parallel-training shape against each: `KATO_PERF_THREADS` client threads
(default 8), one session per thread, all on one `node_id`, `KATO_PERF_ROUNDS`
rounds (default 30) of learn-a-unique-pattern plus learn-a-shared-pattern.

It reports learns/s and the 4-vs-1 speedup, asserts the 4-worker run is
faster, and — more importantly — asserts integrity under real contention:
every distinct pattern appears exactly once in ClickHouse, the shared pattern's
frequency is exactly `threads × rounds` (no lost `INCR`s), Redis and ClickHouse
agree on the pattern count, and `clear-all` afterwards leaves nothing behind.

```bash
KATO_PERF=1 python -m pytest tests/tests/performance/test_multi_worker_throughput.py -s
```

### Running Performance Tests
```bash
# Run performance test suite
./run_tests.sh --stack up tests/tests/performance/

# Monitor resource usage during tests
docker stats
```

### Load Testing Example
```python
def test_high_throughput(kato_fixture):
    """Test KATO can handle high request volume."""
    import time
    
    start = time.time()
    for i in range(1000):
        kato_fixture.observe({
            'strings': [f'test_{i}'],
            'vectors': [],
            'emotives': {}
        })
    
    elapsed = time.time() - start
    requests_per_second = 1000 / elapsed
    
    assert requests_per_second > 100  # Expect > 100 req/s
    print(f"Throughput: {requests_per_second:.2f} req/s")
```

## Continuous Integration

The workflow is `.github/workflows/ci.yml`. On every pull request and push to
`main` it runs ruff, bandit and pip-audit, then starts ClickHouse, Redis and
Qdrant as service containers, KATO on the runner, and the unit tests against
them, all on Python 3.10.

## Test Coverage

### Current Status
- **Total Tests**: 143+ unit tests
- **Test Categories**: Unit, Integration, API, Performance
- **Key Areas Covered**:
  - Pattern learning and recall
  - Temporal segmentation
  - Vector operations
  - Multi-modal processing
  - Recall threshold behavior
  - Edge cases and error handling

### Running Coverage Report
```bash
# Install coverage tool
pip install pytest-cov

# Run tests with coverage
python -m pytest tests/tests/unit/ --cov=kato --cov-report=html

# View coverage report
open htmlcov/index.html  # macOS
xdg-open htmlcov/index.html  # Linux
```

## Summary

The KATO testing system provides:
- **Fast Feedback**: Local Python execution for quick iteration
- **Easy Debugging**: Direct access with print/breakpoint debugging
- **Complete Isolation**: Each test gets its own session_id
- **Parallel Execution**: Tests can run concurrently
- **No Container Overhead**: Tests run directly, containers only for services

Remember: Always start services with `./start.sh` before running tests!