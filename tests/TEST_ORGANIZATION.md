# Test Organization

## Standalone Tests (No KATO Services Required)

These tests can run without KATO services:

1. **tests/test_optimizations_standalone.py**
   - Tests for optimization modules (FastSequenceMatcher, RollingHash, NGramIndex, InvertedIndex)
   - Performance comparisons
   - No API or database dependencies

## KATO-Dependent Tests (Require Running Services)

These tests require KATO services (ClickHouse, Redis, Qdrant, KATO API):

### Unit Tests (tests/tests/unit/)
- test_memory_management.py
- test_observations.py
- test_predictions.py
- test_prediction_edge_cases.py
- test_prediction_fields.py
- test_sorting_behavior.py
- test_determinism_preservation.py
- test_pattern_hashing.py
- test_recall_threshold_values.py
- test_recall_threshold_sequences.py
- test_recall_threshold_edge_cases.py

### Integration Tests (tests/tests/integration/)
- test_sequence_learning.py
- test_multimodal_processing.py
- test_learning_patterns.py
- test_pattern_transitions.py
- test_vector_processing.py

### API Tests (tests/tests/api/)
- test_rest_endpoints.py
- test_processor_state.py
- test_api_error_handling.py

### Performance Tests (tests/tests/performance/)
- test_stress_tests.py
- test_large_scale_operations.py

## Test Execution Strategies

Tests run from a Python 3.10 venv against KATO and its stores in Docker, on the
isolated live-test stack (compose project `kato-livetest`, KATO on 127.0.0.1:18000).

### Run All Tests (Default)
```bash
./run_tests.sh --stack up tests/tests/   # builds the working tree, starts and stops the stack
```

### Run Against a Stack That Is Already Up
```bash
tests/livestack/stack.sh up
./run_tests.sh --stack reuse tests/tests/unit/
```

### Keep the Stack Running After Tests
```bash
./run_tests.sh --stack up --keep tests/tests/
```

## Service Requirements

### Required Services
1. **ClickHouse** (clickhouse) - For long-term pattern storage
2. **Redis** (redis-cache) - For caching and fast lookups
3. **Qdrant** (qdrant) - For vector similarity search
4. **KATO API** (kato-api) - The main KATO service

### Service Management Commands
```bash
tests/livestack/stack.sh up       # Start the live-test stack
tests/livestack/stack.sh down     # Stop it
tests/livestack/stack.sh verify   # Check its status
```
