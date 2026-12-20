# KATO Test Suite

This directory contains the complete test suite for KATO. For comprehensive testing documentation, please refer to the main testing documentation:

**📖 [Complete Testing Documentation](../docs/developers/testing.md)**

## Test Infrastructure: Docker Container

When you run the test suite, a single KATO container is automatically started via docker compose.yml:

### **kato** (Port 8000)
- **Purpose**: All testing and development
- **Configuration**:
  - `LOG_LEVEL=INFO`: Standard logging
  - Session values (max_pattern_length 0, recall_threshold 0.1, ...) and node
    values (max_persistence 5, sort_symbols true, ...) take their defaults;
    tests set them per session or per node through the API
- **Use Case**: Interactive development, automated testing, API testing

### Test Isolation

Even with a single container, tests maintain complete isolation through:
1. **Unique processor_id per test**: Each test gets its own kb_id: its own ClickHouse partition, Redis keys and Qdrant collection
2. **Session isolation**: Each test creates its own session with isolated STM
3. **No shared state**: Tests can run in parallel without interference

### Container Management

```bash
# Start the container
./start.sh start

# Check container status
./start.sh status

# View logs
docker logs kato --tail 50

# Stop all containers
./start.sh stop
```

## Quick Start

### Using Local Python Testing

```bash
# Set up virtual environment (first time only)
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install -r tests/requirements.txt

# Run all tests against the running services (touches no containers)
./run_tests.sh

# Live tests on the isolated stack (see docs/developers/testing.md)
./run_tests.sh --stack up tests/tests/live/

# OR use pytest directly
python -m pytest tests/ -v
```

### Run Specific Test Categories

```bash
# Run specific test suites
./run_tests.sh tests/tests/unit/          # Unit tests only
./run_tests.sh tests/tests/integration/   # Integration tests only
./run_tests.sh tests/tests/api/          # API tests only
./run_tests.sh tests/tests/performance/  # Performance tests

# Run specific test file
python -m pytest tests/tests/unit/test_observations.py -v

# Run with pytest options
python -m pytest tests/ -v -x   # Verbose, stop on first failure
python -m pytest tests/ -s       # Show print output
python -m pytest tests/ --pdb    # Drop into debugger on failure
```

## Test Statistics

**Current Coverage**: 287 test functions across 19 test files
- Unit tests: tests/tests/unit/ (143 tests)
- Integration tests: tests/tests/integration/ (19 tests)
- API tests: tests/tests/api/ (18+ tests)
- Performance tests: tests/tests/performance/ (5 tests)
- V2 tests: tests/tests/v2/ (additional tests)
- **Pass Rate**: 286/287 passing (99.65%)
- **Skipped**: 1 test (cyclic pattern test - feature out of scope)
- Execution time: ~100 seconds (full suite)

## Directory Structure

```
tests/
├── tests/
│   ├── fixtures/          # Shared test fixtures and helpers
│   │   ├── kato_fixtures.py   # KATO test fixtures
│   │   ├── hash_helpers.py    # Hash verification utilities
│   │   └── test_helpers.py    # Sorting and assertion helpers
│   ├── unit/              # Unit tests
│   ├── integration/       # Integration tests
│   ├── api/              # API endpoint tests
│   └── performance/      # Performance tests
├── scripts/              # Utility scripts for testing
│   ├── analyze_tests.py     # Test analysis utilities
│   ├── check_tests.py       # Test validation
│   └── simple_analyze.py    # Simple test analyzer
├── run_tests.sh      # Simple test runner script
├── requirements-test.txt     # Test dependencies
├── pytest.ini               # Pytest configuration
├── conftest.py          # Pytest fixtures configuration
└── TEST_ORGANIZATION.md # Test organization details
```

## Key KATO Behaviors to Remember

When writing or debugging tests, keep these behaviors in mind:

1. **Alphanumeric Sorting**: Strings are sorted within events
   - Input: `['zebra', 'apple']` → Stored: `['apple', 'zebra']`

2. **Minimum Pattern Length**: At least 2 strings total required for predictions

3. **Deterministic Hashing**: All patterns use `PTRN|<sha1_hash>` format

4. **Temporal Fields in Predictions**:
   - `past`: Events before first match
   - `present`: ALL events containing matching symbols (complete events included)
   - `future`: Events after last match
   - `missing`: Symbols in present events but not observed
   - `extras`: Observed symbols not in pattern

5. **Recall Threshold**: Heuristic filter (0.0-1.0)
   - 0.0 = Return all patterns
   - 1.0 = Perfect matches only
   - Default: 0.1 (permissive)

## Writing New Tests

```python
from fixtures.kato_fixtures import kato_fixture
from fixtures.test_helpers import sort_event_strings

def test_example(kato_fixture):
    """Test description."""
    kato_fixture.clear_all_memory()
    
    # Remember: strings will be sorted within the event
    result = kato_fixture.observe({
        'strings': ['zebra', 'apple'],  # Will be stored as ['apple', 'zebra']
        'vectors': [],
        'emotives': {}
    })
    assert result['status'] == 'observed'
    
    # Test gets unique processor_id for isolation
    # ClickHouse partition and Redis keys: test_example_<timestamp>_<uuid>_kato
    # Qdrant: vectors_test_example_<timestamp>_<uuid>
```

## Debugging Tips

```bash
# Run single test with verbose output
python -m pytest tests/tests/unit/test_observations.py::test_observe_single_string -vv

# Drop into debugger on failure
python -m pytest tests/tests/unit/ --pdb

# Show all print statements
python -m pytest tests/tests/unit/ -s

# Check KATO logs during test
docker logs kato --tail 20

# Run tests against a live-test stack that is already up
./run_tests.sh --stack reuse tests/
```

## More Information

For detailed information about:
- Setting up your environment
- Understanding test fixtures
- Debugging test failures
- Adding new test categories
- CI/CD integration

Please see **[docs/developers/testing.md](../docs/developers/testing.md)**