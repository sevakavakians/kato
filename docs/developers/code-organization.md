# Code Organization Guide

Complete guide to KATO codebase structure and module organization.

## Project Structure

```
kato/
├── kato/                      # Main package
│   ├── api/                  # FastAPI endpoints and routing
│   ├── config/               # Configuration management
│   ├── exceptions/           # Custom exception classes
│   ├── filters/              # Pattern filtering logic
│   ├── informatics/          # Information theory utilities
│   ├── representations/      # Data representations
│   ├── searches/             # Pattern search algorithms
│   ├── sessions/             # Session management
│   ├── storage/              # Database adapters
│   ├── utils/                # General utilities
│   ├── websocket/            # WebSocket handlers
│   └── workers/              # Core processing logic
├── tests/                    # Test suite
│   ├── fixtures/            # Test fixtures and helpers
│   ├── unit/                # Unit tests
│   ├── integration/         # Integration tests
│   └── api/                 # API endpoint tests
├── docs/                     # Documentation
├── scripts/                  # Utility scripts
├── docker compose.yml        # Docker services
├── Dockerfile               # KATO container image
├── requirements.txt         # Python dependencies
├── requirements.lock        # Locked dependencies
├── pyproject.toml           # Python project config
└── start.sh                # Service startup script
```

## Core Modules

### kato/api/ - API Layer

FastAPI application and endpoint definitions.

```
api/
├── __init__.py
├── main.py                  # FastAPI app initialization
├── dependencies.py          # Dependency injection
├── middleware.py            # Custom middleware
└── endpoints/
    ├── __init__.py
    ├── sessions.py          # Session management endpoints
    └── kato_ops.py          # Utility endpoints
```

**Key Files**:
- **main.py**: App creation, CORS, middleware setup
- **sessions.py**: `/sessions/*` endpoints
- **kato_ops.py**: `/health`, `/status` endpoints

**Example**:
```python
# api/main.py
app = FastAPI(title="KATO API", version="3.0")
app.include_router(sessions_router, prefix="/sessions")
app.include_router(ops_router)
```

### kato/workers/ - Core Processing

Main processing logic and orchestration.

```
workers/
├── __init__.py
├── kato_processor.py        # Main controller
├── memory_manager.py        # STM/LTM management
├── pattern_processor.py     # Pattern learning/matching
├── vector_processor.py      # Vector operations
├── observation_processor.py # Input processing
└── pattern_operations.py    # Pattern utilities
```

**Key Files**:
- **kato_processor.py**: Orchestrates all operations, main entry point
- **memory_manager.py**: Manages short-term and long-term memory
- **pattern_processor.py**: Pattern learning, matching, prediction
- **vector_processor.py**: Vector embedding processing
- **observation_processor.py**: Input validation and processing

**Relationships**:
```
KatoProcessor
├─> MemoryManager (STM operations)
├─> PatternProcessor (learning/matching)
├─> VectorProcessor (vector handling)
└─> ObservationProcessor (input processing)
```

### kato/storage/ - Storage Layer

Database adapters and storage abstractions.

```
storage/
├── __init__.py
├── clickhouse_writer.py     # ClickHouse adapter (pattern storage)
├── qdrant_manager.py        # Qdrant adapter
├── redis_writer.py          # Redis adapter (sessions + metadata)
```

**Key Files**:
- **clickhouse_writer.py**: Pattern storage in ClickHouse with multi-stage filter pipeline
- **qdrant_manager.py**: Vector storage in Qdrant
- **redis_writer.py**: Session management and pattern metadata (frequency, emotives)

**Pattern**:
All storage modules follow adapter pattern with consistent interfaces.

### kato/searches/ - Search and Matching

Pattern search algorithms and vector similarity.

```
searches/
├── __init__.py
├── pattern_search.py        # Main pattern search
├── similarity_calculator.py # Similarity metrics
└── vector_search.py         # Vector similarity search
```

**Key Files**:
- **pattern_search.py**: RapidFuzz-based pattern matching
- **similarity_calculator.py**: Token/character-level similarity
- **vector_search.py**: Qdrant integration for vector search

**Algorithms**:
- Token-level matching (default, 9x faster)
- Character-level matching (fuzzy text)
- Vector cosine similarity

### kato/sessions/ - Session Management

Session lifecycle and state management.

```
sessions/
├── __init__.py
├── session_manager.py       # Session CRUD operations
└── session_config.py        # Session configuration
```

**Key Files**:
- **session_manager.py**: Create, retrieve, update, delete sessions
- **session_config.py**: Per-session configuration management

**Storage**: Redis with TTL-based expiration.

### kato/config/ - Configuration

Centralized configuration using Pydantic.

```
config/
├── __init__.py
├── settings.py              # Main settings (Pydantic)
└── session_config.py        # Session-specific config
```

**Key Files**:
- **settings.py**: All environment variables (server settings only; session and node values live in `session_config.py`, and a variable naming one stops startup)
  - `ServiceConfig`, `LoggingConfig`, `DatabaseConfig`
  - `LearningConfig`, `ProcessingConfig`, `PerformanceConfig`
  - `SessionConfig`, `APIConfig`

**Usage**:
```python
from kato.config import get_settings

settings = get_settings()
clickhouse_host = settings.database.clickhouse_host
log_filter_metrics = settings.processing.enable_filter_metrics
```

### kato/informatics/ - Information Theory

Information-theoretic calculations and metrics.

```
informatics/
├── __init__.py
├── extractor.py             # Sequence matching (alignment of a pattern and the STM)
├── knowledge_base.py        # Knowledge base operations
├── metrics.py               # Entropy functions, emotive and metadata accumulation
└── prediction_metrics.py    # Prediction scores that read the node's counts
```

**Key Files**:
- **extractor.py**: Sequence matcher behind `matches`, `missing`, `extras` and the past / present / future split
- **metrics.py**: Normalized entropy, global normalized entropy, emotive averaging, metadata accumulation
- **prediction_metrics.py**: `potential`, `good_odds`, the Bayesian fields, `future_potentials`, `ends_here`, `predictive_information`, `confluence`, `tfidf_score` and `itfdf_similarity`, as pure functions of a prediction's match fields, the STM and the node's counts

**Usage**:
```python
from kato.informatics.prediction_metrics import NodeStatistics, Observation, score_ensemble

node = NodeStatistics(symbol_table, total_symbol_occurrences, total_pattern_frequency, pattern_count)
observation = Observation(stm_events, node)

# Sets bayesian_prior, bayesian_likelihood, good_odds, potential, bayesian_posterior
# and predictive_information on every candidate, and returns the ensemble's figures.
scores = score_ensemble(candidates, observation, node)
scores.future_potentials     # probability of each next event
scores.ends_here             # probability that no event follows
scores.chance_posterior      # probability that no learned pattern explains the STM
```

### kato/representations/ - Data Models

Core data structures and representations.

```
representations/
├── __init__.py
├── pattern.py               # Pattern class
├── vector_object.py         # Vector representation
└── prediction.py            # Prediction structure
```

**Key Classes**:
```python
# Pattern representation (pattern.py): a pattern's events and identity
class Pattern:
    def __init__(self, pattern_data):
        self.pattern_data = list(pattern_data)                 # events, each a list of symbols
        self.length = sum(len(x) for x in self.pattern_data)   # symbols, not events
        self.name = sha1(f'{self.pattern_data}'.encode()).hexdigest()  # bare hash, no PTRN|

# Prediction structure (prediction.py): one matched pattern, as a dict
class Prediction(dict):
    def __init__(self, _pattern, matching_intersection, past, present, missing, extras,
                 similarity, number_of_blocks, fuzzy_matches=None, stm_events=None,
                 weighted_similarity=None, alignment=None): ...
```

A `Pattern` holds no frequency, emotives or metadata: those are stored beside
it (Redis and ClickHouse's `patterns_metadata`) and read when a prediction is
built. `repr()` shows the name as `PTRN|<hash>`; storage uses the bare hash. A
`Prediction`'s keys (`past`, `present`, `future`, `missing`, `extras`,
`similarity`, `potential` and the other metrics) are listed in the
[Prediction Object Reference](../reference/prediction-object.md).

### kato/exceptions/ - Exception Hierarchy

Custom exception classes.

```
exceptions/
├── __init__.py
└── kato_exceptions.py       # All custom exceptions
```

**Hierarchy**:
```python
KatoException (base)
├── PatternNotFoundError
├── SessionExpiredError
├── InvalidInputError
├── StorageError
│   ├── ClickHouseError
│   ├── QdrantError
│   └── RedisError
└── ProcessingError
    ├── LearningError
    └── PredictionError
```

### kato/utils/ - Utilities

General-purpose utility functions.

```
utils/
├── __init__.py
├── hashing.py               # SHA1 hashing for pattern names
├── sorting.py               # Alphanumeric sorting
├── validation.py            # Input validation
└── logging_utils.py         # Logging helpers
```

### kato/filters/ - Pattern Filtering

Pattern filtering and selection logic.

```
filters/
├── __init__.py
├── threshold_filter.py      # Threshold-based filtering
└── ranking_filter.py        # Ranking and sorting
```

### kato/websocket/ - WebSocket Support

Real-time communication handlers (optional feature).

```
websocket/
├── __init__.py
└── handler.py               # WebSocket connection handler
```

## Test Organization

### tests/ Structure

```
tests/
├── __init__.py
├── conftest.py              # Pytest configuration
├── fixtures/
│   ├── __init__.py
│   ├── kato_fixtures.py    # KATO test fixtures
│   └── test_helpers.py     # Test helper functions
├── unit/                    # Unit tests (fast, isolated)
│   ├── test_observations.py
│   ├── test_patterns.py
│   ├── test_predictions.py
│   ├── test_memory.py
│   └── test_sessions.py
├── integration/             # Integration tests (full stack)
│   ├── test_workflow.py
│   ├── test_persistence.py
│   └── test_multi_modal.py
└── api/                     # API endpoint tests
    ├── test_session_endpoints.py
    ├── test_observation_endpoints.py
    └── test_prediction_endpoints.py
```

### Test Patterns

**Unit Test Example**:
```python
# tests/unit/test_observations.py
def test_observe_single_string(kato_processor):
    """Test observing single string."""
    result = kato_processor.observe({"strings": ["test"]})
    assert result["strings"] == ["test"]
    assert kato_processor.get_stm_length() == 1
```

**Integration Test Example**:
```python
# tests/integration/test_workflow.py
def test_full_learn_predict_workflow(kato_client):
    """Test complete workflow."""
    # Observe
    kato_client.observe(["hello", "world"])
    kato_client.observe(["foo", "bar"])

    # Learn
    pattern = kato_client.learn()
    assert pattern["pattern_name"].startswith("PTRN|")

    # Predict
    kato_client.clear_stm()
    kato_client.observe(["hello", "world"])
    predictions = kato_client.get_predictions()
    assert len(predictions["predictions"]) > 0
```

## Module Dependencies

### Import Graph

```
api/
 └─> workers/ (KatoProcessor)
      └─> storage/ (SuperKnowledgeBase, QdrantManager)
      └─> searches/ (PatternSearcher)
      └─> informatics/ (metrics)
      └─> representations/ (Pattern, Prediction)
      └─> config/ (Settings)
```

**Rules**:
1. API layer depends on workers
2. Workers depend on storage and searches
3. Storage modules are independent
4. No circular dependencies

### Import Best Practices

```python
# Good - absolute imports
from kato.workers.kato_processor import KatoProcessor
from kato.storage.super_knowledge_base import SuperKnowledgeBase

# Good - module-level imports
from kato.workers import KatoProcessor
from kato.storage import SuperKnowledgeBase

# Avoid - relative imports for clarity
from ..workers import KatoProcessor  # Less clear
```

## Configuration Files

### Project-Level Config

**pyproject.toml**:
```toml
[tool.black]
line-length = 100
target-version = ['py310']

[tool.pytest.ini_options]
testpaths = ["tests"]
python_files = ["test_*.py"]

[tool.ruff]
line-length = 100
select = ["E", "F", "I"]
```

**requirements.txt**:
```
fastapi==0.104.1
uvicorn[standard]==0.24.0
clickhouse-connect==0.6.0
qdrant-client==1.6.4
redis==5.0.1
pydantic==2.5.0
rapidfuzz==3.5.2
```

## Naming Conventions

### Files and Modules

- **Modules**: `lowercase_with_underscores.py`
- **Classes**: `PascalCase`
- **Functions**: `lowercase_with_underscores()`
- **Constants**: `UPPERCASE_WITH_UNDERSCORES`

### Directory Structure Patterns

- **Plural for collections**: `workers/`, `searches/`, `exceptions/`
- **Singular for singletons**: `config/`, `utils/`
- **Verb-based for operations**: `filters/`, `searches/`

## Extension Points

### Adding New Functionality

**New API Endpoint**:
1. Add endpoint to `api/endpoints/`
2. Create request/response models (Pydantic)
3. Implement logic in `workers/`
4. Add tests in `tests/api/`

**New Storage Backend**:
1. Create adapter in `storage/`
2. Implement storage interface
3. Update configuration in `config/`
4. Add connection management

**New Search Algorithm**:
1. Create module in `searches/`
2. Implement search interface
3. Integrate with `PatternProcessor`
4. Add performance tests

## Code Navigation Tips

### Finding Functionality

**Want to understand...**
- Pattern learning → `workers/pattern_processor.py::learn_from()`
- Pattern matching → `searches/pattern_search.py::search()`
- Session creation → `sessions/session_manager.py::create_session()`
- API routing → `api/main.py` + `api/endpoints/`
- Configuration → `config/settings.py`

### IDE Navigation

**VS Code**:
- `Cmd+P`: Quick file open
- `Cmd+Shift+O`: Symbol in file
- `F12`: Go to definition
- `Shift+F12`: Find all references

**PyCharm**:
- `Cmd+Shift+O`: Find file
- `Cmd+O`: Find class
- `Cmd+B`: Go to declaration
- `Cmd+Alt+F7`: Find usages

## Related Documentation

- [Architecture Overview](architecture.md)
- [Development Setup](development-setup.md)
- [Code Style Guide](code-style.md)
- [Adding Endpoints](adding-endpoints.md)
