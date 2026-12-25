# Design Patterns in KATO

Comprehensive guide to design patterns used throughout the KATO codebase.

## Overview

KATO leverages proven design patterns to achieve:
- **Maintainability**: Clear separation of concerns
- **Testability**: Components can be built and driven in-process, as the benchmarks do
- **Scalability**: Components can be replaced or extended
- **Reliability**: Consistent error handling and state management

Every excerpt below is from the code, shortened where it says so. Signatures
are written out with their bodies left out.

## Core Design Patterns

### 1. Dependency Injection

**Pattern**: Constructor-based dependency injection for loose coupling.

**Location**: Throughout `workers/`, `informatics/` and `storage/`

**Implementation**:
```python
# workers/kato_processor.py, KatoProcessor.__init__(), shortened
class KatoProcessor:
    def __init__(self, name: str, processor_id: str, settings=None, **genome_manifest):
        # Accept settings via dependency injection, fallback to get_settings() for compatibility
        if settings is None:
            settings = get_settings()
        self.settings = settings
        ...
        self.vector_processor = VectorProcessor(self.procs_for_searches, **minimal_manifest)
        self.pattern_processor = PatternProcessor(settings=self.settings, **minimal_manifest)
        ...
        self.memory_manager = MemoryManager(self.pattern_processor, self.vector_processor)
        self.pattern_operations = PatternOperations(
            self.pattern_processor, self.vector_processor,
            self.memory_manager
        )
        self.observation_processor = ObservationProcessor(
            self.vector_processor, self.pattern_processor,
            self.memory_manager, self.pattern_operations,
            self.pattern_processor.sort, self.pattern_processor.max_pattern_length,
            DEFAULT_PROCESS_PREDICTIONS
        )
```

The settings go on down: `PatternProcessor` passes them to
`SuperKnowledgeBase(self.kb_id, settings=self.settings)`. The storage writers
get their client and `kb_id` from the caller:
`ClickHouseWriter(kb_id, clickhouse_client)`, `RedisWriter(kb_id, redis_client)`.

**Benefits**:
- Components can be built outside the service
- Configuration flexibility
- One settings object per process. The processors pass it down; some modules
  call `get_settings()` where they use it instead (`redis_writer.py:349`,
  `pattern_search.py:691`, `pattern_processor.py:55`, `connection_manager.py:88`)

**Example**: the benchmarks build a `PatternProcessor` with injected settings
and drive it in-process (`benchmarks/test_prediction_path.py`):
```python
from kato.config.settings import get_settings
from kato.workers.pattern_processor import PatternProcessor

settings = get_settings()
pp = PatternProcessor(
    settings=settings,
    name=processor_id,
    kb_id=processor_id,
    max_pattern_length=0,
    persistence=7,
    max_predictions=100,
    recall_threshold=0.1,
    use_token_matching=True,
)
```

It needs the stores: run it from the test venv with the live-test stack's
addresses loaded (`eval "$(tests/livestack/stack.sh env)"`).

### 2. Adapter Pattern

**Pattern**: One class per store, so the rest of KATO does not speak each
store's protocol.

**Location**: `storage/` module

**Implementation**: each writer is bound to one node (`kb_id`) and one client,
and exposes KATO operations rather than queries:
```python
# storage/clickhouse_writer.py
class ClickHouseWriter:
    def __init__(self, kb_id: str, clickhouse_client, batch_size: int = None): ...
    def write_pattern(self, pattern_object) -> bool: ...
    def get_pattern_data(self, pattern_name: str, *, strict: bool = False) -> dict[str, Any] | None: ...
    def get_pattern_metadata_batch(self, names: list[str], *, strict: bool = False) -> dict[str, dict]: ...
    def count_patterns(self, *, strict: bool = False) -> int: ...
    def delete_all_patterns(self) -> bool: ...

# storage/redis_writer.py
class RedisWriter:
    def __init__(self, kb_id: str, redis_client): ...
    def increment_frequency(self, pattern_name: str) -> int: ...
    def get_frequency_batch(self, pattern_names: list[str], *, strict: bool = False) -> dict[str, int]: ...
    def batch_update_symbol_stats(self, symbol_counts: dict[str, int], pattern_name: str,
                                  is_new_pattern: bool, total_symbol_count: int) -> None: ...
    def get_global_metadata(self, *, strict: bool = False) -> dict[str, int]: ...
```

Vectors go through an abstract interface with one implementation, Qdrant:
```python
# storage/vector_store_interface.py
class VectorStore(ABC):
    @abstractmethod
    async def create_collection(self, collection_name: str, vector_dim: int, **kwargs) -> bool: ...
    @abstractmethod
    async def add_vector(self, collection_name: str, vector_id: str, vector: np.ndarray,
                         payload: dict[str, Any] | None = None) -> bool: ...
    @abstractmethod
    async def search(self, collection_name: str, query_vector: np.ndarray, limit: int = 10,
                     filter: dict[str, Any] | None = None, include_vectors: bool = False,
                     **kwargs) -> list[VectorSearchResult]: ...
    ...

# storage/qdrant_store.py
class QdrantStore(VectorStore): ...
```

`VectorStoreFactory` (`storage/vector_store_factory.py`) registers
`QdrantStore` under `"qdrant"` and selects it by `KATO_VECTOR_DB_BACKEND`. The
configuration accepts only `qdrant` (`SUPPORTED_BACKENDS` in
`config/vectordb_config.py`, which raises for any other backend).

**Benefits**:
- Storage details stay in `storage/`
- A vector backend would be added by implementing `VectorStore`, registering it
  and adding it to `SUPPORTED_BACKENDS`
- Every writer is scoped to one `kb_id`, which keeps nodes isolated

**Usage**: workers reach the writers through the node's knowledge base, and
vectors through the node's `VectorIndexer`:
```python
# informatics/knowledge_base.py, SuperKnowledgeBase.learnPattern()
self.clickhouse_writer.write_pattern(pattern_object)

# workers/vector_processor.py, VectorProcessor.learn_from()
failed = set(self.vector_indexer.assignNewlyLearnedToWorkers(
    list(staged.values())
) or [])
```

### 3. Strategy Pattern

**Pattern**: Configurable algorithms, chosen per session.

**Location**: `filters/`, `searches/pattern_search.py`, `representations/prediction.py`

**Implementation**: the filter pipeline's stages are strategies behind one
abstract base, looked up by name in a registry:
```python
# filters/base.py
class PatternFilter(ABC):
    def __init__(self, config: Any, state: List[str]): ...

    @abstractmethod
    def get_db_query(self) -> str | None: ...        # a ClickHouse-side stage

    @abstractmethod
    def filter_python(self, candidates: Set[str], patterns_cache: Dict[str, Any]) -> Set[str]: ...

# filters/__init__.py
FilterPipelineExecutor.register_filter('jaccard', JaccardFilter)
FilterPipelineExecutor.register_filter('minhash', MinHashFilter)
FilterPipelineExecutor.register_filter('bloom', BloomFilterStage)
FilterPipelineExecutor.register_filter('rapidfuzz', RapidFuzzFilter)
```

A session's `filter_pipeline` lists the stages in order;
`FilterPipelineExecutor.execute_pipeline()` runs them. The default is `[]`.

Three other per-session choices are plain parameters rather than classes:
- `use_token_matching` selects the similarity inside
  `InformationExtractor.extract_prediction_info()`: difflib's matching blocks
  (token-level) or `fuzz.ratio` of the joined strings (character-level).
- `rank_sort_algo` names the field that
  `rank_predictions(predictions, metric, limit)` sorts on (`potential` by
  default).
- `potential_weights` replaces the weights that `score_ensemble()` gives the
  eleven terms of `potential`.

**Benefits**:
- A filter stage is added by subclassing `PatternFilter` and registering it
- Runtime algorithm selection, per session
- Clear separation of algorithm logic

### 4. Repository Pattern

**Pattern**: Abstraction over data access logic.

**Location**: `informatics/knowledge_base.py` and `storage/metadata_router.py`

**Implementation**: `SuperKnowledgeBase` is a node's long-term memory. It holds
the three writers and is the only place that writes a learned pattern to both
stores:
```python
# informatics/knowledge_base.py, SuperKnowledgeBase.__init__(), shortened
self.clickhouse_writer = ClickHouseWriter(self.id, clickhouse_client)
self.redis_writer = RedisWriter(self.id, redis_client)
self.metadata_router = MetadataRouter(
    kb_id=self.id,
    redis_writer=self.redis_writer,
    clickhouse_writer=self.clickhouse_writer,
)
```

Its two pattern operations:
- `learnPattern(pattern_object, emotives=None, metadata=None, persistence=None)`:
  a Redis `SETNX` of `{kb_id}:frequency:{name}` claims a new pattern; the
  winner writes the `patterns_data` row (`clickhouse_writer.write_pattern`),
  the emotives and metadata (`metadata_router.upsert_pattern_metadata`) and the
  symbol statistics (`redis_writer.batch_update_symbol_stats(...,
  is_new_pattern=True, ...)`). A re-learn increments the frequency
  (`redis_writer.increment_frequency`, Redis `INCR`), merges the emotives and
  metadata when the learn has any, and updates the symbol statistics too
  (`batch_update_symbol_stats(..., is_new_pattern=False, ...)`). Both branches
  then add the learn's averaged emotives to each symbol's affinity
  (`_update_symbol_affinity`).
- `getPattern(pattern, by="name")`: the `patterns_data` row, the
  `patterns_metadata` emotives and metadata, and the Redis frequency, as one
  dict.

`MetadataRouter` is the single entry point for per-pattern metadata: emotives,
metadata and precomputed metrics from ClickHouse `patterns_metadata`, merged
with the frequency from Redis. A pattern has a frequency, the number of times
it was learned; there is no observation count.

**Benefits**:
- Business logic separated from storage details
- The two-store write order is in one place
- Readers get one dict whatever store each field comes from

### 5. Singleton Pattern

**Pattern**: Single shared instance for configuration and connections.

**Location**: `config/settings.py`, `storage/connection_manager.py`

**Implementation**:
```python
# config/settings.py
_settings: Settings | None = None

def get_settings() -> Settings:
    """Get global settings instance (singleton pattern)."""
    global _settings

    if _settings is None:
        _settings = Settings()
        ...  # log configuration warnings

    return _settings

# Usage throughout codebase
settings = get_settings()  # Always returns same instance
```

```python
# storage/connection_manager.py
class OptimizedConnectionManager:
    def __new__(cls):
        """Singleton pattern to ensure connection reuse."""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance
```

`get_redis_client()` and `get_clickhouse_client()` return that manager's
clients, one of each per process, which the knowledge base and the searchers
use. `get_vector_store()` returns one named `QdrantStore` per process. Not every
client is the manager's: the session manager, the distributed STM log, the
WebSocket broadcaster, the `QdrantStore` and the purge each build their own
(listed under Tight Coupling, in Anti-Patterns to Avoid).

**Benefits**:
- Single source of truth for configuration
- Environment variables parsed only once
- The data path's Redis and ClickHouse connections are pooled once per process

### 6. Factory Pattern

**Pattern**: Object creation abstraction for processors and sessions.

**Location**: `processors/processor_manager.py`, `sessions/redis_session_manager.py`

**Implementation**: `ProcessorManager.get_processor()` builds a node's
`KatoProcessor` on first use and caches it, one per node (shortened):
```python
# processors/processor_manager.py
async def get_processor(self, node_id: str, session_config: SessionConfiguration | None = None) -> KatoProcessor:
    processor_id = self._get_processor_id(node_id)   # the node's kb_id

    # Check if processor exists and is not expired
    if processor_id in self.processors:
        ...
        return processor

    processor = KatoProcessor(
        name=f"Node-{node_id}",
        processor_id=processor_id,
        settings=self.settings
    )

    # Initialize async components
    await processor.initialize_async_components()

    self.processors[processor_id] = {
        'processor': processor,
        'node_id': node_id,
        ...
    }

    # Enforce max processors limit (LRU eviction)
    if len(self.processors) > self.max_processors:
        self._evict_oldest()

    return processor
```

A session holds no processor. `RedisSessionManager.create_session(node_id,
config=None, metadata=None, ttl_seconds=None)` creates a `SessionState`
(session id `session-<uuid hex>-<ms timestamp>`) and saves it to Redis; each
request fetches the node's processor with `get_processor(session.node_id, ...)`.
`VectorStoreFactory.create_store()` builds the vector store.

**Benefits**:
- Centralized creation logic
- Consistent initialization
- One processor per node, shared by its sessions and bounded by an LRU limit

### 7. Observer Pattern

**Pattern**: Event-driven updates to subscribers.

**Location**: `websocket/event_broadcaster.py`, `storage/redis_streams.py`

**Implementation**: WebSocket clients on `/ws/events` are the subscribers of
`EventBroadcaster`. The session manager publishes `session.created` and
`session.destroyed` events to it (shortened):
```python
# sessions/redis_session_manager.py, create_session()
broadcaster = get_event_broadcaster()
event = {
    "event_type": "session.created",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "data": {
        "session_id": session_id,
        "node_id": node_id,
        "created_at": session.created_at.isoformat()
    }
}
await broadcaster.broadcast_event(event)
```

With Redis, `broadcast_event()` publishes the event on a pub/sub channel, and
every worker delivers what it receives to the WebSocket connections it holds.

The endpoints also log each node's STM operations (observe, learn, autolearn,
clear) to Redis streams, `stm:events:{kb_id}` and `stm:global`, through the
processor's `publish_observed`, `publish_learned` and `publish_cleared`; any
worker can read them (`kato/storage/redis_streams.py`).

**Benefits**:
- Decoupled event handling
- Events reach the clients of every worker
- A failed broadcast does not fail the request that raised it

### 8. Facade Pattern

**Pattern**: Simplified interface over complex subsystems.

**Location**: `workers/kato_processor.py`

**Implementation**: the core operations (observe, learn, predict, clear-all,
pattern reads) go through `KatoProcessor`, which delegates to its components
and keeps no session state of its own (shortened):
```python
class KatoProcessor:
    def get_pattern(self, pattern_id):
        """Retrieve pattern information by pattern ID - delegates to pattern operations"""
        return self.pattern_operations.get_pattern(pattern_id)

    def clear_all_memory(self):
        """Clear all memory - delegates to memory manager"""
        self.memory_manager.clear_all_memory(self.pattern_processor, self.vector_processor)

    async def learn(self, *, session_state: 'SessionState',
                    config: SessionConfiguration | None = None) -> str:
        stm = [list(event) for event in session_state.stm]
        return self.pattern_operations.learn_pattern_from(
            stm,
            session_state.emotives_accumulator,
            session_state.metadata_accumulator,
        )

    async def observe(self, observation: dict, *, session_state: 'SessionState',
                      config: SessionConfiguration) -> dict:
        new_emotives_acc, _ = MemoryManager.process_emotives(
            session_state.emotives_accumulator,
            observation.get('emotives', {})
        )
        new_metadata_acc = MemoryManager.process_metadata(
            session_state.metadata_accumulator,
            observation.get('metadata', {})
        )
        result = await self.observation_processor.process_observation(
            observation,
            config=config,
            stm=session_state.stm,
            emotives=new_emotives_acc,
            metadata=new_metadata_acc,
            vector_staging_ttl=session_state.ttl_seconds,
        )
        ...
        return new_state   # stm, time, accumulators, percept_data, predictions, ...

    async def get_predictions(self, *, session_state: 'SessionState',
                              config: SessionConfiguration,
                              unique_id: str = None) -> PredictionResult:
        if unique_id:
            # Retrieve stored predictions from database (no state needed)
            return PredictionResult(self.pattern_operations.get_predictions(unique_id), [])

        # Generate new predictions from the session's STM (no processor state involved)
        return await self.pattern_operations.get_predictions_with_config(
            stm=session_state.stm,
            config=config
        )
```

The facade is not complete. Several endpoints reach past it into the
components:
- retire, un-retire and purge call `processor.pattern_processor.retire_patterns`,
  `un_retire_patterns` and `purge_retired_patterns` (`api/endpoints/sessions.py:727`,
  `:838`, `:889-892`; the purge also passes `processor.vector_processor.vector_indexer`)
- the retired-pattern filter of a session's stored predictions and of
  cognition data, `processor.pattern_processor.filter_retired_predictions`
  (`sessions.py:731`, `:896`, `:1360`)
- the node's configuration and maximum persistence, through
  `processor.pattern_processor.superkb` (`sessions.py:182`, `:749`) and its
  `clickhouse_writer` (`:801`)
- the symbol endpoints, through `processor.pattern_processor.superkb.redis_writer`
  (`api/endpoints/kato_ops.py:210`, `:241`, `:280`)

**Benefits**:
- Simple API for external consumers
- Internal complexity hidden
- The core operations can be refactored without changing the endpoints

### 9. Request Pipeline (No Command Objects)

**Pattern**: KATO has no command classes. The endpoints that change a session
(observe, learn, retire, purge) follow one shape: take the session's lock,
read the session, get the node's processor, make one stateless processor call,
apply its result to the session, save it (`_commit_session`).

**Location**: `api/endpoints/sessions.py`

**Implementation**: `learn_in_session()`, shortened (the learn receipt and the
recovery hints left out):
```python
@router.post("/{session_id}/learn", response_model=LearnResult)
async def learn_in_session(session_id: str):
    manager = app_state.session_manager
    lock = await manager.get_session_lock(session_id)
    if not lock:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")
    async with lock:
        session = await manager.get_session(session_id)
        if not session:
            raise HTTPException(404, detail=f"Session {session_id} not found or expired")
        if not session.stm:
            raise HTTPException(400, detail="Cannot learn from empty STM")
        processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)
        ...
        pattern_name = await processor.learn(session_state=session, config=session.session_config)
        ...
        session.apply_learn_result()
        await _commit_session(session, operation="learn", ...)
        await processor.publish_learned(session_id=session_id, pattern_name=pattern_name,
                                        events_learned=learned_event_count)
    return LearnResult(status="learned", pattern_name=pattern_name, ...)
```

Not every endpoint has that shape (`api/endpoints/sessions.py`):
- `clear-stm` and `clear-all` take no session lock. They read the session and
  clear its STM with `session_manager.clear_session_stm()` (`:910-929`,
  `:932-956`).
- `finalize-training` takes no lock and saves no session (`:661-691`).
- `GET /predictions` reads the session before it takes the lock, and saves
  nothing (`:1239-1299`).
- `un-retire` takes the lock and saves nothing (`:810-846`).
- `observe-sequence` makes several processor calls under one lock: an observe
  per observation, and learns after each or at the end (`:1080`, `:1100`,
  `:1142`).

**Benefits**:
- The endpoints that change a session handle its state the same way
- Typed errors keep their HTTP status (`kato/exceptions/handlers.py`)
- The session lock orders a session's requests within a worker

### 10. Staged Construction (No Builder)

**Pattern**: KATO has no builder class. A `Prediction` is a `dict`, built in one
constructor call from the matcher's output and then filled in, in stages, by
`PatternProcessor._predict_pattern()`.

**Location**: `representations/prediction.py`, `workers/pattern_processor.py`

**Implementation**:
```python
# searches/pattern_search.py, PatternSearcher._build_predictions_batch(), shortened
pred = Prediction(
    pattern_data,              # name, pattern_data, length; frequency 1, emotives {} for now
    matching_intersection,
    past, present,
    missing,
    extras,
    similarity,
    number_of_blocks,
    fuzzy_matches=anomalies,
    stm_events=stm_events,
    weighted_similarity=weighted_similarity,
    alignment=alignment,
)
```

The constructor computes the fields that need only the match: `past`,
`present`, `future`, `missing`, `extras`, `evidence`, `confidence`, `snr`,
`fragmentation`. Then `_predict_pattern()`, for every candidate:
1. `_attach_frequencies()` sets `frequency` (Redis).
2. `score_ensemble()` sets `bayesian_prior`, `bayesian_likelihood`,
   `good_odds`, `potential`, `bayesian_posterior` and `predictive_information`.
3. `rank_predictions()` ranks and cuts to `max_predictions`.

And for the predictions returned (for every candidate, before step 3, when the
session ranks by a metric of `PATTERN_METRICS`): `attach_pattern_metadata()` sets `emotives`
and `metadata`, and the loop after it sets `entropy`, `normalized_entropy`,
`global_normalized_entropy`, `itfdf_similarity`, `confluence` and
`tfidf_score`, and removes `pattern_data`.

**Benefits**:
- Fields that need every candidate are set only once every candidate exists
- Nothing is cut before it is scored, so no value depends on `max_predictions`
- The expensive per-prediction reads cover only what is returned, unless the
  session ranks by one of those metrics (`PATTERN_METRICS`: `entropy`,
  `normalized_entropy`, `global_normalized_entropy`, `tfidf_score`,
  `itfdf_similarity`, `confluence`); then every candidate gets its metadata and
  metrics before the ranking (`pattern_processor.py:67-70`, `:1662-1664`,
  `:1748-1749`)

## Architectural Patterns

### Layered Architecture

**Pattern**: Clear separation of concerns across layers.

```
┌─────────────────────────────────────┐
│  API Layer (FastAPI)                │  ← HTTP requests
│  - Request validation               │
│  - Response formatting              │
│  - Error handling                   │
└──────────────┬──────────────────────┘
               │
┌──────────────▼──────────────────────┐
│  Service Layer (KatoProcessor)      │  ← Business logic
│  - Orchestration                    │
│  - Workflow coordination            │
│  - Session state in, result out     │
└──────────────┬──────────────────────┘
               │
┌──────────────▼──────────────────────┐
│  Domain Layer (Workers)             │  ← Core logic
│  - Pattern processing               │
│  - Memory management                │
│  - Vector operations                │
└──────────────┬──────────────────────┘
               │
┌──────────────▼──────────────────────┐
│  Data Access Layer (Storage)        │  ← Database operations
│  - ClickHouseWriter                 │
│  - QdrantStore                      │
│  - RedisWriter                      │
└─────────────────────────────────────┘
```

### Hexagonal Architecture (Ports and Adapters)

**Pattern**: Application core independent of external systems.

```
         ┌─────────────────────────┐
         │   Application Core      │
         │   (workers/)            │
         │                         │
         │  - KatoProcessor        │
         │  - PatternProcessor     │
         │  - MemoryManager        │
         └───────────┬─────────────┘
                     │
        ┌────────────┼────────────┐
        │            │            │
   ┌────▼───┐   ┌───▼────┐   ┌───▼────┐
   │ HTTP   │   │Storage │   │Vector  │
   │ Port   │   │ Port   │   │ Port   │
   └────┬───┘   └───┬────┘   └───┬────┘
        │           │            │
   ┌────▼───┐   ┌───▼────────┐   ┌───▼────┐
   │FastAPI │   │ClickHouse  │   │Qdrant  │
   │Adapter │   │  Adapter   │   │Adapter │
   └────────┘   └────────────┘   └────────┘
```

## Anti-Patterns to Avoid

### ❌ God Object
**Bad**: Single class doing everything: one processor class that also writes
to ClickHouse, searches vectors and computes metrics.

**Good**: Separation of concerns. `KatoProcessor` holds components and
delegates to them (`workers/kato_processor.py`):
```python
self.vector_processor = VectorProcessor(self.procs_for_searches, **minimal_manifest)
self.pattern_processor = PatternProcessor(settings=self.settings, **minimal_manifest)
...
self.memory_manager = MemoryManager(self.pattern_processor, self.vector_processor)
self.pattern_operations = PatternOperations(
    self.pattern_processor, self.vector_processor,
    self.memory_manager
)
```
Storage is in `SuperKnowledgeBase` and the writers, vector search in
`VectorIndexer`, metrics in `informatics/prediction_metrics.py`.

### ❌ Tight Coupling
**Bad**: Direct dependencies on concrete classes: a component that builds its
own database connection.

**Good**: Receive what you use. A writer is given its client; the knowledge
base takes them from the shared connection manager
(`informatics/knowledge_base.py`, `SuperKnowledgeBase.__init__()`):
```python
clickhouse_client = get_clickhouse_client()
redis_client = get_redis_client()
...
self.clickhouse_writer = ClickHouseWriter(self.id, clickhouse_client)
self.redis_writer = RedisWriter(self.id, redis_client)
```
Vector stores go further: callers depend on the abstract `VectorStore`.

Some components still build their own clients:
- `RedisSessionManager` (`sessions/redis_session_manager.py:168`, an async
  client, at most 50 connections)
- `DistributedSTMManager` and the shared distributed-STM client
  (`storage/redis_streams.py:159`, `:458`, at most 20 connections each)
- `EventBroadcaster` (`websocket/event_broadcaster.py:107`, for pub/sub)
- `QdrantStore` (`storage/qdrant_store.py:110`, its own `QdrantClient`)
- the purge (`workers/pattern_processor.py:776`, a ClickHouse client of its
  own from `build_clickhouse_client(name='purge')`)

### ❌ Circular Dependencies
**Bad**: Modules importing each other at import time.

**Good**: KATO breaks the cycles that would otherwise exist in two ways. A
type needed only for annotations is imported under `TYPE_CHECKING`
(`workers/kato_processor.py`):
```python
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kato.sessions.session_manager import SessionState
```
And the endpoints import the application state inside the function, at call
time (`api/endpoints/sessions.py`):
```python
from kato.services.kato_fastapi import app_state
```

## Related Documentation

- [Code Organization](code-organization.md)
- [Architecture Overview](architecture.md)
- [Adding Endpoints](adding-endpoints.md)
- [Testing Guide](testing.md)
