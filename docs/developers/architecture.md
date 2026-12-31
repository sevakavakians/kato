# KATO Architecture Overview

Comprehensive architectural guide for KATO developers.

## System Overview

KATO (Knowledge Abstraction for Traceable Outcomes) is a deterministic memory and prediction system built on modern async Python with FastAPI. It processes multi-modal observations (text, vectors, emotions) and makes temporal predictions while maintaining complete transparency.

### Key Architectural Principles

1. **Deterministic**: Same inputs always produce same outputs
2. **Transparent**: All predictions traceable to learned patterns
3. **Isolated**: Sessions and nodes completely separated
4. **Scalable**: Horizontal scaling via multiple instances
5. **Async**: Non-blocking I/O throughout

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────┐
│                      HTTP Clients                        │
│              (curl, Python, JavaScript, etc.)            │
└────────────────────┬────────────────────────────────────┘
                     │
                     ▼
┌─────────────────────────────────────────────────────────┐
│                   FastAPI Service                        │
│  ┌──────────────────────────────────────────────────┐  │
│  │  REST Endpoints  │  WebSocket  │  Middleware     │  │
│  │  /sessions       │  /ws        │  CORS/Logging   │  │
│  └──────────────────────────────────────────────────┘  │
└────────────────────┬────────────────────────────────────┘
                     │
                     ▼
┌─────────────────────────────────────────────────────────┐
│    KatoProcessor (Per Node, shared by its sessions)    │
│  ┌──────────────┬──────────────┬──────────────┐        │
│  │ Memory       │ Pattern      │ Vector       │        │
│  │ Manager      │ Processor    │ Processor    │        │
│  └──────────────┴──────────────┴──────────────┘        │
└────────┬───────────────────┬───────────────────────────┘
         │                   │
         ▼                   ▼
┌─────────────────┐  ┌─────────────────┐  ┌──────────────┐
│  ClickHouse     │  │    Qdrant       │  │    Redis     │
│   (Patterns)    │  │   (Vectors)     │  │  (Sessions)  │
└─────────────────┘  └─────────────────┘  └──────────────┘
```

## Component Details

### 1. API Layer (FastAPI)

**Location**: `kato/api/`

#### FastAPI Application

```python
# kato/services/kato_fastapi.py
app = FastAPI(
    title="KATO API",
    description="Knowledge Abstraction for Traceable Outcomes with Multi-User Support",
    version=__version__,
    lifespan=lifespan
)
```

**Features**:
- Automatic OpenAPI documentation (FastAPI's defaults: `/docs`, `/redoc`)
- Async request handlers
- Pydantic request/response validation
- CORS middleware (`kato/api/cors.py`)
- A trace ID per request: `trace_middleware` reads `X-Trace-ID` or generates
  one, and returns it in the `X-Trace-ID` response header

#### Endpoints

**Session Management** (`api/endpoints/sessions.py`):
```
POST   /sessions                    # Create session
GET    /sessions/{session_id}       # Get session info
DELETE /sessions/{session_id}       # Delete session
GET    /sessions/{session_id}/config # Read config
POST   /sessions/{session_id}/config # Update config
```

**Operations** (`api/endpoints/sessions.py`):
```
POST   /sessions/{session_id}/observe    # Send observation
POST   /sessions/{session_id}/learn      # Learn pattern
GET    /sessions/{session_id}/predictions # Get predictions
GET    /sessions/{session_id}/stm        # View STM
POST   /sessions/{session_id}/clear-stm  # Clear STM
```

**Health** (`api/endpoints/health.py`):
```
GET    /health                      # Health check
GET    /status                      # System status
```

**Utility** (`api/endpoints/kato_ops.py`):
```
GET    /pattern/{pattern_id}        # One learned pattern
GET    /patterns/count              # Learned patterns of a node
GET    /symbols/stats               # Symbol statistics of a node
```

**Vectors** (`api/endpoints/vectors.py`, read by `searches/vector_reader.py`):
```
GET    /vectors/{name}              # A vector's values by name
GET    /vectors                     # Learned vectors of a node, in pages
GET    /vectors/count               # How many
POST   /vectors/search              # The nearest to a vector, observing nothing
```

#### Request Flow

`observe_in_session()` in `kato/api/endpoints/sessions.py`, shortened (logging,
the mapping of a vector dimension error to a 400, the session save's recovery
hints and the response fields left out):

```python
@router.post("/{session_id}/observe", response_model=ObservationResult)
async def observe_in_session(session_id: str, data: ObservationData, request: Request):
    lock = await app_state.session_manager.get_session_lock(session_id)
    if not lock:
        raise HTTPException(404, detail=f"Session {session_id} not found or expired")

    async with lock:
        session = await app_state.session_manager.get_session(session_id)
        if not session:
            raise HTTPException(404, detail=f"Session {session_id} not found or expired")

        # The node's processor, shared by every session of the node
        processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)

        observation = _observation(data, f"obs-{uuid.uuid4().hex}", 'session')
        result = await processor.observe(
            observation,
            session_state=session,
            config=session.session_config
        )

        session.apply_observe_result(result)
        await _commit_session(session, operation="observe", ...)
        await processor.publish_observed(observation, result, session_id=session_id, ...)

    return ObservationResult(status="okay", session_id=session_id, ...)
```

### 2. Core Processing Layer

**Location**: `kato/workers/`

#### KatoProcessor

**File**: `kato/workers/kato_processor.py`

Main controller coordinating all operations. It holds no session state: each
call takes the session's state and configuration and returns the result. The
signatures (bodies left out):

```python
class KatoProcessor:
    def __init__(self, name: str, processor_id: str, settings=None, **genome_manifest):
        # Builds, in this order: vector_processor, pattern_processor,
        # memory_manager, pattern_operations, observation_processor

    async def observe(self, observation: dict, *, session_state: 'SessionState',
                      config: SessionConfiguration) -> dict:
        # Returns the new stm, time, accumulators, percept_data, predictions,
        # auto_learned_pattern, ... ; the endpoint saves them to the session

    async def learn(self, *, session_state: 'SessionState',
                    config: SessionConfiguration | None = None) -> str:
        # Returns "PTRN|<hash>", or "" when the STM held fewer than two symbols

    async def get_predictions(self, *, session_state: 'SessionState',
                              config: SessionConfiguration,
                              unique_id: str = None) -> PredictionResult:
        # predictions, future_potentials, chance_posterior, ends_here
```

**Lifecycle**:
1. One per node, not per session: `ProcessorManager.get_processor(node_id, ...)`
   (`kato/processors/processor_manager.py`) builds it on the node's first
   request, with `processor_id` set to the node's `kb_id`
2. Cached in each worker's memory and shared by every session of the node
   (LRU, at most `KATO_MAX_PROCESSORS`, default 100)
3. Evicted when idle for the session TTL (`SESSION_TTL`, default 3600 seconds)
   or pushed out by the LRU limit; eviction deletes no stored data

#### MemoryManager

**File**: `kato/workers/memory_manager.py`

Stateless helpers. It holds no STM and no emotives: the STM is the session's
(`SessionState.stm`, saved in Redis at `kato:session:{session_id}`), handed to
the processors with each request and returned updated. Its methods (bodies
left out):

```python
class MemoryManager:
    def __init__(self, pattern_processor, vector_processor): ...

    @staticmethod
    def increment_time(current_time: int) -> int: ...

    @staticmethod
    def process_emotives(emotives_accumulator: list[dict[str, float]],
                         new_emotives: dict[str, float]
                         ) -> tuple[list[dict[str, float]], dict[str, float]]:
        # A new accumulator with new_emotives appended, and the average

    @staticmethod
    def process_metadata(metadata_accumulator: list[dict[str, Any]],
                         new_metadata: dict[str, Any]) -> list[dict[str, Any]]: ...

    @staticmethod
    def build_percept_data(strings, vectors, emotives, path, metadata) -> dict[str, Any]: ...

    def clear_all_memory(self, pattern_processor, vector_processor) -> None:
        # clear-all: the node's patterns and vectors (long-term memory)
```

The event is appended to the STM in
`ObservationProcessor.process_observation()`, on a copy of the session's STM
that it returns:

```python
working_stm: list[list[str]] = [list(event) for event in stm]
...
if combined_symbols:
    working_stm.append(list(combined_symbols))
```

**STM Structure**:
```python
# Example STM
stm = [
    ["coffee", "morning"],      # Event 1
    ["commute", "train"],       # Event 2
    ["arrive", "work"]          # Event 3
]
```

#### PatternProcessor

**File**: `kato/workers/pattern_processor.py`

Handles pattern learning and matching. It owns the node's
`SuperKnowledgeBase` (`self.superkb`) and a `PatternSearcher`. The entry points
(bodies left out):

```python
class PatternProcessor:
    def learn_from(self, stm: list[list[str]], emotives: list[dict[str, float]],
                   metadata: list[dict[str, Any]], persistence: int | None = None) -> str | None:
        # Pattern(list(stm)); None if it holds fewer than two symbols (not
        # events); else self.superkb.learnPattern(...) and the bare hash

    async def predict_from(self, stm: list[list[str]], current_unique_id: str,
                           trigger_predictions: bool = True,
                           config: SessionConfiguration | None = None) -> list[dict[str, Any]]:
        # Predictions during observe; also stored in Redis under the unique_id

    async def get_predictions_async(self, stm: list[list[str]], config=None) -> PredictionResult:
        # GET /predictions

    async def predictPattern(self, state: list[str], stm_events: list[list[str]] | None = None,
                             max_workers: int | None = None, batch_size: int = 100,
                             settings: PredictionSettings | None = None) -> PredictionResult:
        # Both of the above end here; the work runs in _predict_pattern on a thread
```

#### VectorProcessor

**File**: `kato/workers/vector_processor.py`

Processes vector embeddings. The entry points (bodies left out):

```python
class VectorProcessor:
    def process(self, vector_data, vector_event_mode=DEFAULT_VECTOR_EVENT_MODE,
                vector_search_limit=DEFAULT_VECTOR_SEARCH_LIMIT, staging_ttl=None):
        # 1. Check dimensions (the node's, set by the first vector sent to it)
        # 2. Sum the observation's vectors into one VectorObject, named
        #    VCTR|<sha1> from its content
        # 3. neighbors_plus_self (default): look up the nearest stored vectors
        #    (VectorIndexer.findNearestPoints) and add their names;
        #    self_only: no search, just its own name
        # 4. Stage it in Redis ({kb_id}:vector_staging:{name}); not in Qdrant yet
        # 5. Return the VCTR| symbols

    def learn_from(self, stm) -> None:
        # At learn: index into Qdrant the staged vectors this STM names
        # (VectorIndexer.assignNewlyLearnedToWorkers)

    def refresh_staged(self, stm, ttl_seconds=None) -> None:
        # At observe: keep the STM's staged vectors from expiring
```

### 3. Storage Layer

**Location**: `kato/storage/`

#### ClickHouse (Pattern Storage)

**File**: `kato/storage/clickhouse_writer.py`

**Table Structure** (main tables; every column is in
[Database Schema](../reference/database-schema.md)):
```
ClickHouse database `kato`, every table partitioned by kb_id
├── patterns_data                  # One row per pattern
│   ├── kb_id, name (String)       # Node isolation key; SHA1 hash, no PTRN| prefix
│   ├── pattern_data (Array(Array(String)))  # The events
│   ├── length (UInt32)            # Symbol count, not event count
│   └── token_set, minhash_sig, lsh_bands, ...  # Filter-pipeline columns
└── patterns_metadata              # ReplacingMergeTree(version); read with argMax
    ├── kb_id, name (String)
    ├── emotives (String)          # JSON list, one entry per observation, <= the node's max_persistence
    ├── metadata (String)          # JSON dict of sorted unique value lists
    └── entropy, tf_vector, ...    # Pre-computed metrics; version, updated_at
```

`kato.node_config` holds each node's own configuration: its maximum emotives
window (`max_persistence`, default 5), `sort_symbols`, `vector_event_mode` and
`vector_search_limit`. `clear-all` keeps it.

A pattern's frequency is not in ClickHouse: it is the Redis counter
`{kb_id}:frequency:{name}`.

**Pattern Rows**:
```sql
SELECT pattern_data, length FROM kato.patterns_data
WHERE kb_id = 'my_app_kato' AND name = '995add588a1bba8084176e9dd90b66f2a713cd74'
-- [['coffee','morning'],['commute','train'],['arrive','work']]  6

SELECT argMax(emotives, version), argMax(metadata, version) FROM kato.patterns_metadata
WHERE kb_id = 'my_app_kato' AND name = '995add588a1bba8084176e9dd90b66f2a713cd74'
GROUP BY name
-- [{"energy": -0.2}, {"energy": 0.0}, {"energy": 0.5}]  {}
```

**Key Operations**: a `ClickHouseWriter` is bound to one `kb_id` when it is
built (`ClickHouseWriter(kb_id, clickhouse_client)`), so its methods take no
`kb_id`:
```python
# Store a new pattern's patterns_data row (server-side async insert)
clickhouse_writer.write_pattern(pattern_object)

# Read one pattern's row: {'name', 'pattern_data', 'length'} or None
row = clickhouse_writer.get_pattern_data(name, strict=True)

# Count the node's patterns
count = clickhouse_writer.count_patterns(strict=True)

# Emotives, metadata and precomputed metrics from patterns_metadata
rows = clickhouse_writer.get_pattern_metadata_batch(names, strict=True)
```

Candidates for a prediction are not read through the writer: the filter
pipeline (`FilterPipelineExecutor` in `kato/filters/executor.py`) queries
`patterns_data` itself.

A learn goes through `SuperKnowledgeBase.learnPattern()`
(`kato/informatics/knowledge_base.py`), which writes both stores:

1. Refuse a pattern retired on the node (`RetiredPatternError`, 409).
2. Claim the pattern with Redis `SETNX {kb_id}:frequency:{name} 1`. Only one
   worker wins the claim for a new pattern.
3. New pattern: `clickhouse_writer.write_pattern(pattern_object)`, then the
   emotives and metadata through `metadata_router.upsert_pattern_metadata(...)`,
   then `redis_writer.batch_update_symbol_stats(..., is_new_pattern=True, ...)`
   and the symbols' affinity.
4. Known pattern (a re-learn): `redis_writer.increment_frequency(name)` (Redis
   `INCR`), the emotives and metadata merged into the stored ones when this
   learn has any, and `batch_update_symbol_stats(..., is_new_pattern=False, ...)`.
   No new `patterns_data` row.

#### Qdrant (Vector Store)

**Files**: `kato/searches/vector_search_engine.py` (`VectorIndexer`,
`VectorSearchEngine`), `kato/storage/qdrant_store.py` (`QdrantStore`)

**Collection Structure**:
```
Qdrant Server
├── vectors_my_app_kato        # One collection per node: vectors_{kb_id}
│   ├── Point 1 (vector + payload)
│   ├── Point 2
│   └── ...
└── vectors_other_app_kato
    └── ...
```

**Vector Point**:
```python
{
    "id": "fbff3e7f-4c49-5059-87ce-a3f350041520",
    "vector": [0.1, 0.2, 0.3, 0.4],  # the node's dimension (any, 1 to 65,536)
    "payload": {
        "vctr_name": "VCTR|86eaca9a763848a9df5c27e289aa1432f9f88863",
        "values_f64": "mpmZmZmZuT+amZmZmZnJPzMzMzMzM9M/mpmZmZmZ2T8="  # the exact values, base64
    }
}
```

The point id is `uuid5(NAMESPACE_DNS, vctr_name)`, so the same vector always
gets the same id.

**Key Operations** (`VectorIndexer`, one per node, built with
`processor_id=kb_id`):
```python
# At learn: index the staged vectors; returns the names that failed
failed = vector_indexer.assignNewlyLearnedToWorkers(new_vectors)

# At observe: the names of the k nearest stored vectors
names = vector_indexer.findNearestPoints(percept_vector, k=vector_search_limit)
```

#### Redis (Session Store)

**File**: `kato/sessions/redis_session_manager.py` (`RedisSessionManager`)

**Data Structure** (session keys; the node's pattern keys are listed in
[Database Schema](../reference/database-schema.md#redis)):
```
Redis
├── kato:session:{session_id}            # The whole session, one JSON string (STM included)
├── kato:session:_active_index           # SET of session ids, created and not deleted
└── kato:learn_receipt:{session_id}      # The session's last learn, for a safe retry
```

**Session Data** (some of its fields):
```python
{
    "session_id": "session-<uuid hex>-<ms timestamp>",
    "node_id": "my_app",
    "created_at": "<ISO timestamp>",
    "last_accessed": "<ISO timestamp>",
    "expires_at": "<ISO timestamp>",
    "ttl_seconds": 3600,
    "stm": [["coffee", "morning"], ["commute", "train"]],
    "emotives_accumulator": [{"energy": -0.2}, {"energy": 0.0}],
    "metadata_accumulator": [],
    "time": 2,
    "session_config": {"recall_threshold": 0.3, "max_predictions": 100, ...}
}
```

**Key Operations** (all async):
```python
# Create session
session = await session_manager.create_session(node_id, config=config, ttl_seconds=ttl)

# Get session (None if missing or expired)
session = await session_manager.get_session(session_id)

# A new TTL, counted from now
await session_manager.extend_session(session_id, ttl_seconds)

# Delete session
await session_manager.delete_session(session_id)
```

### 4. Search and Matching

**Location**: `kato/searches/`

#### Pattern Search

**File**: `kato/searches/pattern_search.py`

**Algorithm**:
1. **Candidate Retrieval**: `PatternSearcher.getCandidatesViaFilterPipeline()`
   runs `FilterPipelineExecutor.execute_pipeline()` against ClickHouse. With
   the default empty `filter_pipeline`, that is every pattern of the node except
   those a recall bound proves cannot reach `recall_threshold`. A one-symbol STM
   skips the pipeline: `PatternProcessor._single_symbol_candidates()` selects
   every pattern whose `token_set` holds the symbol.
2. **Similarity Calculation and Threshold Filtering**: `_match_batch()` on a
   thread pool, then `InformationExtractor.extract_prediction_info()` for each
   candidate; patterns below `recall_threshold` are dropped.
3. **Prediction Building**: `Prediction` objects (past/present/future,
   missing/extras, evidence, confidence, snr, ...) in
   `PatternSearcher._build_predictions_batch()`.
4. **Scoring and Ranking** (in `PatternProcessor._predict_pattern`): read every
   candidate's frequency, score every candidate (`score_ensemble`), sort by the
   session's `rank_sort_algo` (`potential` by default), cut to `max_predictions`
5. **Finishing**: emotives and metadata of the returned predictions
   (`attach_pattern_metadata`), then their entropy and TF-IDF metrics. When
   `rank_sort_algo` is one of those stored metrics (entropy,
   normalized_entropy, global_normalized_entropy, tfidf_score,
   itfdf_similarity, confluence), every candidate gets them first and the
   ranking and cut come after

**Token-Level Matching** (Default): RapidFuzz's LCS score
(`_lcs_ratio_scorer`) only discards candidates that cannot reach the threshold.
The similarity, and every other field, comes from difflib's matching blocks of
the flattened pattern and the flattened STM:
```python
# kato/searches/pattern_search.py, InformationExtractor.extract_prediction_info()
matcher = difflib.SequenceMatcher()
matcher.set_seq1(pattern)
matcher.set_seq2(state)
matching_blocks = matcher.get_matching_blocks()
...
if similarity is None:
    similarity = matcher.ratio()
    if similarity < cutoff:
        return None
```

**Character-Level Matching** (Fuzzy): the similarity is RapidFuzz's
`fuzz.ratio` of the joined strings:
```python
# kato/searches/pattern_search.py, InformationExtractor.extract_prediction_info()
pattern_str = ' '.join(pattern)
state_str = ' '.join(state)
similarity = fuzz.ratio(pattern_str, state_str) / 100.0
```

### 5. Configuration System

**Location**: `kato/config/`

#### Settings Hierarchy

**File**: `kato/config/settings.py`

```python
class Settings(BaseSettings):
    """Main settings class combining all configuration sections."""
    service: ServiceConfig = Field(default_factory=ServiceConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    learning: LearningConfig = Field(default_factory=LearningConfig)
    processing: ProcessingConfig = Field(default_factory=ProcessingConfig)
    performance: PerformanceConfig = Field(default_factory=PerformanceConfig)
    session: SessionConfig = Field(default_factory=SessionConfig)
    # ... and environment, debug, config_file
```

**Loading Priority**:
1. Environment variables (highest)
2. `.env` file (`kato/env_loader.py` loads it into the environment)
3. Default values (lowest)

**Example**:
```python
from kato.config.settings import get_settings

settings = get_settings()
print(settings.database.clickhouse_host)  # CLICKHOUSE_HOST, default localhost
print(settings.processing.enable_filter_metrics)  # ENABLE_FILTER_METRICS, default True
```

## Data Flow

### Observation Flow

```
1. Client sends observation
   ↓
2. FastAPI validates request (Pydantic ObservationData)
   ↓
3. observe_in_session() takes the session lock, reads the session from Redis
   and gets the node's processor (ProcessorManager.get_processor)
   ↓
4. KatoProcessor.observe(observation, session_state=session, config=...)
   ├─→ MemoryManager.process_emotives() / process_metadata()   (accumulators)
   └─→ ObservationProcessor.process_observation(observation, config, stm=session.stm, ...)
       ├─→ validate_observation()
       ├─→ process_vectors() → VectorProcessor.process()   (VCTR| symbols)
       ├─→ process_strings()   (sorted when the node's sort_symbols is true)
       ├─→ append [vector symbols + strings] to a copy of the STM
       ├─→ PatternProcessor.predict_from()   (if process_predictions)
       └─→ check_auto_learning()   (if max_pattern_length > 0)
   ↓
5. session.apply_observe_result(result); the session is saved to Redis
   ↓
6. Response returned to client
```

### Learning Flow

```
1. Client calls POST /sessions/{session_id}/learn
   ↓
2. learn_in_session(): 400 if the STM is empty
   ↓
3. KatoProcessor.learn(session_state=session, config=...)
   └─→ PatternOperations.learn_pattern_from(stm, emotives, metadata)
       ├─→ VectorProcessor.learn_from(stm)   (index the STM's staged vectors in Qdrant)
       └─→ PatternProcessor.learn_from(stm, emotives, metadata)
           ├─→ Pattern(list(stm))   (name: SHA1 of the events)
           ├─→ fewer than two symbols: returns None, nothing is learned
           │   (learn_pattern_from then answers the name "")
           └─→ SuperKnowledgeBase.learnPattern()   (ClickHouse + Redis)
   ↓
4. session.apply_learn_result() clears the STM and accumulators; saved to Redis
   ↓
5. pattern_name ("PTRN|<hash>") returned to client
```

### Prediction Flow

```
1. Client calls GET /sessions/{session_id}/predictions
   ↓
2. KatoProcessor.get_predictions(session_state=session, config=...)
   └─→ PatternOperations.get_predictions_with_config(stm, config)
     └─→ PatternProcessor.get_predictions_async(stm, config)
       └─→ predictPattern(state, stm_events, settings=...)   → _predict_pattern() on a thread
           ├─→ candidates: _single_symbol_candidates() for one symbol,
           │   else PatternSearcher.causalBelief()
           │     ├─→ filter pipeline (ClickHouse)
           │     ├─→ match, drop below recall_threshold
           │     └─→ build Prediction objects (past/present/future, missing/extras)
           ├─→ drop retired patterns
           ├─→ read every candidate's frequency (Redis)
           ├─→ score every candidate (score_ensemble: potential, good_odds,
           │   posteriors, future_potentials)
           ├─→ rank by rank_sort_algo and cut to max_predictions
           └─→ emotives (averaged) and metadata of the returned predictions
   ↓
3. Predictions returned to client
```

## Scaling Architecture

### Horizontal Scaling

**Multiple KATO Instances**:
```
┌─────────────┐
│ Load        │
│ Balancer    │
└──────┬──────┘
       │
   ┌───┴───┬───────┬───────┐
   ▼       ▼       ▼       ▼
┌──────┐┌──────┐┌──────┐┌──────┐
│KATO 1││KATO 2││KATO 3││KATO 4│
└──┬───┘└──┬───┘└──┬───┘└──┬───┘
   └───┬───┴───┬───┴───┬───┘
       ▼       ▼       ▼
   ┌────────────────────────┐
   │  Shared ClickHouse/Qdrant/Redis │
   └────────────────────────┘
```

**Session Affinity**:
- Session state is in Redis, so any instance or worker can serve a session's
  request; no sticky sessions are needed
- One writer per session: the session lock is an `asyncio.Lock` held in each
  worker's memory, so it does not order two workers' requests to one session

### Database Scaling

**ClickHouse**:
- Distributed tables for horizontal scaling
- Partitioning by `kb_id` for node isolation
- Replication for high availability

**Qdrant**:
- Clustering for capacity
- Sharding by collection

**Redis**:
- Redis Cluster for capacity
- Sentinel for high availability

## Security Architecture

### Data Isolation

**Node-Level Isolation**:
- Each `kb_id` gets separate ClickHouse partition
- Separate Qdrant collections
- No cross-node data leakage

**Session-Level Isolation**:
- Redis key namespacing
- TTL-based automatic cleanup

### API Security

```python
# kato/services/kato_fastapi.py; the policy is in kato/api/cors.py
# (ALLOW_ORIGINS = ["*"], ALLOW_CREDENTIALS = False, ALLOW_METHODS = ["*"],
# ALLOW_HEADERS = ["*"])
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOW_ORIGINS,
    allow_credentials=CORS_ALLOW_CREDENTIALS,
    allow_methods=CORS_ALLOW_METHODS,
    allow_headers=CORS_ALLOW_HEADERS,
)
```

KATO itself has no rate limiting and no API key authentication; put them in
front of it if a deployment needs them.

## Performance Considerations

### Optimization Points

1. **ClickHouse Indexing & Partitioning**:
   ```sql
   -- config/clickhouse/init.sql, shortened
   CREATE TABLE IF NOT EXISTS kato.patterns_data (
       kb_id String,
       name String,
       pattern_data Array(Array(String)),
       length UInt32,
       token_set Array(String),
       ...
   ) ENGINE = MergeTree()
   PARTITION BY kb_id                -- Physical isolation per node (enables DROP PARTITION)
   ORDER BY (kb_id, length, name)    -- Partition pruning + range queries
   SETTINGS index_granularity = 8192;

   -- Skip indexes: idx_length (minmax), idx_token_bloom (bloom_filter(0.01) on
   -- token_set), idx_token_count (minmax)
   ```

2. **Qdrant HNSW** (`QdrantStore.create_collection()` in
   `kato/storage/qdrant_store.py`):
   ```python
   hnsw_config = HnswConfigDiff(
       m=kwargs.get('hnsw_m', 16),
       ef_construct=kwargs.get('hnsw_ef_construct', 128),
       full_scan_threshold=kwargs.get('full_scan_threshold', 10000)
   )
   ```

3. **Shared Connections**: `OptimizedConnectionManager`
   (`kato/storage/connection_manager.py`, a singleton) holds one Redis and one
   ClickHouse client per process, and every processor uses them
   (`get_redis_client()`, `get_clickhouse_client()`). The ClickHouse client is
   `clickhouse_connect.get_client(...)`, built without a ClickHouse session so
   that threads can query it concurrently. Vectors go through one shared
   `QdrantStore` per process (`get_vector_store()` in
   `kato/storage/vector_store_factory.py`), which creates its `QdrantClient`
   on first use.

4. **Caching**:
   - The node's symbol table (`OptimizedQueryManager.get_all_symbols_optimized`),
     reloaded when `{kb_id}:stats:version` changes
   - One `PatternSearcher` per session, reused until the session's configuration
     changes (LRU, `KATO_SESSION_SEARCHER_CACHE_SIZE`, default 1024)
   - Each observe that predicts stores its predictions in Redis under the
     observation's `unique_id`, for `GET /sessions/{session_id}/predictions?unique_id=`;
     they are never reused to skip computing predictions. Vector search results
     are not cached

## Monitoring and Observability

### Structured Logging

`LOG_FORMAT=json` selects `StructuredFormatter` (`kato/config/logging_config.py`):
one JSON object per line with `timestamp`, `level`, `logger`, `message`,
`module`, `function` and `line`, plus `trace_id` (the request's `X-Trace-ID`)
when one is set, and `exception` when the record carries one. A caller's own
fields reach the JSON under `extra_fields`, as `log_performance()` writes them:

```python
# kato/config/logging_config.py, log_performance()
logger.log(level, message, extra={'extra_fields': extra_fields})
```

`LOG_FORMAT=human` (the default) selects `HumanReadableFormatter`.

### Metrics Endpoint

```
GET /metrics

{
  "resources": {"cpu_percent": 12.5, "memory_percent": 41.2, "disk_percent": 63.0},
  "performance": {"total_requests": 10000, "total_errors": 3, "average_response_time": 8.4},
  "sessions": {"active": 56, "total_created": 1234, "total_deleted": 1178},
  "processor_manager": {"total_processors": 3, "max_processors": 100},
  "uptime_seconds": 3600.5
}
```

Learned-pattern counts are not part of `/metrics`; query `GET /patterns/count`
(node-scoped) instead.

### Health Checks

```
GET /health

{
  "status": "healthy",
  "processor_status": "healthy",
  "service_name": "kato",
  "uptime_seconds": 106.64813423156738,
  "issues": [],
  "metrics_collected": 63,
  "last_collection": 1797800611.179679,
  "active_sessions": 51,
  "timestamp": "2026-12-20T21:03:35.829199+00:00",
  "worker_pid": 10
}
```

The answering worker's own view (`kato/api/endpoints/health.py`), except
`active_sessions`, which counts the sessions of every worker (the Redis set
`kato:session:_active_index`). It does not
say whether ClickHouse, Qdrant or Redis is reachable; `GET /connection-pools`
reports the health of the store connections.

## Related Documentation

- **Full Architecture Diagram**: [ARCHITECTURE_DIAGRAM.md](../../ARCHITECTURE_DIAGRAM.md)
- **Code Organization**: [code-organization.md](code-organization.md)
- **Data Flow**: [data-flow.md](data-flow.md)
- **Design Patterns**: [design-patterns.md](design-patterns.md)
