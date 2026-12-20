# Data Flow Through KATO

Detailed walkthrough of how data flows through the KATO system from observation to prediction.

## Overview

KATO processes data through five main stages:

1. **Input Reception** - FastAPI receives and validates requests
2. **Observation Processing** - Input data is normalized and added to STM
3. **Pattern Learning** - STM contents are converted to stored patterns
4. **Pattern Matching** - Current STM is matched against learned patterns
5. **Prediction Generation** - Matching patterns are formatted as predictions

## Complete Data Flow Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                      HTTP Client                            │
│          POST /sessions/{id}/observe                        │
│          {"strings": ["hello", "world"], ...}               │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              FastAPI Layer (api/endpoints/)                 │
│  ┌────────────────────────────────────────────────────────┐ │
│  │ 1. Pydantic validates request schema                   │ │
│  │ 2. Load the session (STM, accumulators) from Redis     │ │
│  │ 3. Get the node's KatoProcessor (processor manager)    │ │
│  └────────────────────────────────────────────────────────┘ │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│         KatoProcessor (workers/kato_processor.py)           │
│  ┌────────────────────────────────────────────────────────┐ │
│  │ observe(observation, session_state, config) -> dict    │ │
│  │   ├─> MemoryManager.process_emotives()                 │ │
│  │   ├─> MemoryManager.process_metadata()                 │ │
│  │   ├─> ObservationProcessor.process_observation()       │ │
│  │   └─> Return the new session state                     │ │
│  └────────────────────────────────────────────────────────┘ │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│     ObservationProcessor (workers/observation_processor.py) │
│  ┌────────────────────────────────────────────────────────┐ │
│  │ 1. Validate input (strings, vectors, emotives)         │ │
│  │ 2. Process vectors -> vector names (VectorProcessor)   │ │
│  │ 3. Sort each list's symbols (if sort_symbols)          │ │
│  │ 4. Append [vector names + strings] to the STM          │ │
│  │ 5. Predict, then check the auto-learn trigger          │ │
│  │ 6. Return the updated STM                              │ │
│  └────────────────────────────────────────────────────────┘ │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│            Session state (saved to Redis)                   │
│  ┌────────────────────────────────────────────────────────┐ │
│  │ stm: [                                                 │ │
│  │   ["coffee", "morning"],    # Event 1                  │ │
│  │   ["commute", "train"],     # Event 2                  │ │
│  │   ["arrive", "work"]        # Event 3 (just added)     │ │
│  │ ]                                                      │ │
│  │                                                        │ │
│  │ emotives_accumulator: [                                │ │
│  │   {"energy": -0.2}, {"energy": 0.0}, {"energy": 0.5}   │ │
│  │ ]                                                      │ │
│  └────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

## Stage 1: Observation Input

### HTTP Request Format

```python
POST /sessions/{session_id}/observe

{
  "strings": ["hello", "world"],
  "vectors": [[0.1, 0.2, ..., 0.768]],  # Optional: 768-dim embeddings
  "emotives": {"joy": 0.8, "energy": 0.5},  # Optional: emotional context
  "metadata": {"source": "chat", "user_id": "123"}  # Optional: tags
}
```

### Pydantic Validation

```python
# kato/api/schemas/observation.py
Vector = Annotated[list[float], Field(min_length=1, max_length=MAX_VECTOR_DIMENSION)]

class ObservationData(BaseModel):
    strings: list[str] = Field(default_factory=list, description="String symbols to observe")
    vectors: list[Vector] = Field(default_factory=list, ...)
    emotives: dict[str, float] = Field(default_factory=dict, description="Emotional values")
    metadata: dict[str, Any] = Field(default_factory=dict, ...)
```

**Validation Rules**:
- `strings`: List of any strings (can be empty)
- `vectors`: Any dimension from 1 to 65,536 (an empty or larger vector is refused with 422); all vectors of one observation share one dimension, and it must match the node's (set by the first vector sent to the node)
- `emotives`: Keys are emotive names, values any number. There is no range check: the schema and `ObservationProcessor.validate_observation()` only check that keys are strings and values are numbers. The -1.0 to 1.0 range is a convention, not enforced
- `metadata`: Arbitrary JSON-serializable tags

### Session Lookup

```python
# kato/api/endpoints/sessions.py::observe_in_session()
session = await app_state.session_manager.get_session(session_id)
if not session:
    raise HTTPException(404, detail=f"Session {session_id} not found or expired")

# The node's processor, shared by every session of the node
processor = await app_state.processor_manager.get_processor(session.node_id, session.session_config)

result = await processor.observe(
    observation,
    session_state=session,
    config=session.session_config
)
session.apply_observe_result(result)
```

## Stage 2: Observation Processing

### Accumulators

**Location**: `workers/kato_processor.py::KatoProcessor.observe()`

`observe()` is stateless: it takes the session's state and returns the new
state. It first folds this observation's emotives and metadata into the
session's accumulators, so that an auto-learned pattern is stored with them,
then hands the STM and accumulators to the observation processor:

```python
new_emotives_acc, new_current_emotives = MemoryManager.process_emotives(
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
new_stm = result['stm']
```

If an auto-learn fired, `observe()` resets both accumulators, as a manual learn
does. It returns the new STM, time, accumulators, percept data and predictions;
the endpoint saves them to the session.

### Symbol Processing

**Location**: `workers/observation_processor.py::process_observation()` (async)

`process_observation()` works on a copy of the session's STM and returns the
updated STM. Nothing is stored on the processor, which every session of the
node shares. In order, it:

1. Validates the observation (`validate_observation()`).
2. Turns vectors into `VCTR|` symbols (`process_vectors()`) and copies the
   strings (`process_strings()`). Each list is sorted when the session's
   `sort_symbols` is true.
3. Combines them, vector symbols first: `combined_symbols = v_identified + symbols`.
4. Appends the event to the STM (see STM Update below).
5. Computes predictions over the new STM, if `process_predictions` is on.
6. Checks for auto-learning (`check_auto_learning()`).

### Vector Processing Detail

**Location**: `workers/vector_processor.py::process_vectors()`

```python
def process_vectors(self, vectors: list[list[float]], node_id: str) -> list[str]:
    """Convert vector embeddings to symbolic names."""

    vector_names = []
    for vector in vectors:
        # Validate dimensions: the node's, set by the first vector sent to it
        if len(vector) != node_dimension:
            raise VectorDimensionError(
                f"this node's vectors have {node_dimension} dimensions, got {len(vector)}")

        # Generate hash-based name
        vector_hash = self._hash_vector(vector)
        vector_name = f"VCTR|{vector_hash}"

        # Store in Qdrant
        self.qdrant_manager.upsert_vector(
            collection_name=f"vectors_{node_id}",
            vector=vector,
            payload={"vector_name": vector_name}
        )

        vector_names.append(vector_name)

    return vector_names
```

### STM Update

**Location**: `workers/observation_processor.py::process_observation()`

There is no separate STM method. The event is appended to the request's working
copy of the STM, which `process_observation()` returns:

```python
working_stm: list[list[str]] = [list(event) for event in stm]
...
if vector_data or string_data:
    # Add current symbols to STM
    if combined_symbols:
        working_stm.append(list(combined_symbols))
```

Appending never drops an event: the STM grows until a learn. `STM_MODE` only
matters after an auto-learn (below): `CLEAR` empties the STM, `ROLLING` keeps
its last `max_pattern_length - 1` events. A manual learn always clears it.

## Stage 3: Pattern Learning

### Learning Trigger

**Manual Learning**:
```http
POST /sessions/{session_id}/learn
```

**Auto-Learning** (when the session's `max_pattern_length > 0`):

**Location**: `workers/observation_processor.py::check_auto_learning()`, run on
every observation. It is stateless: it gets the session's STM and returns the
STM to keep.

```python
stm_length = len(stm)
if stm_length < max_pattern_length:
    return None, stm, False, None

pattern_name = self.pattern_operations.learn_pattern_from(
    stm, emotives, metadata, persistence=persistence) or None

if stm_mode == 'ROLLING' and stm_length > 1:
    # ROLLING: keep the last N-1 events, so the window slides on
    window_size = max_pattern_length - 1
    new_stm = stm[-window_size:] if len(stm) > window_size else stm[1:]
    return pattern_name, list(new_stm), True, refused_pattern

return pattern_name, [], True, refused_pattern   # CLEAR (the default)
```

A pattern retired on the node is not learned again (`refused_pattern` names
it), and the STM still moves on as its mode says.

### Learning Process

**Location**: `workers/pattern_processor.py::learn_from()` (called through `PatternOperations.learn_pattern_from()`)

```python
def learn_from(self, stm, emotives, metadata, persistence=None) -> str | None:
    pattern = Pattern(list(stm))      # name: SHA1 of the events, a bare hash
    if len(pattern) <= 1:             # Pattern.__len__ counts symbols, not events
        return None                   # fewer than two symbols: nothing is learned

    x = self.superkb.learnPattern(    # KnowledgeBase: ClickHouse + Redis
        pattern,
        emotives=list(emotives),      # one entry per observation, never averaged
        metadata=accumulate_metadata(metadata) if metadata else {},
        persistence=persistence,      # how many emotive entries the pattern keeps
    )
    if x:                             # a new pattern: make it searchable
        self.patterns_searcher.assignNewlyLearnedToWorkers(
            0, pattern.name, pattern.flat_data
        )
    self.query_manager.invalidate_caches()   # symbol statistics changed
    return pattern.name
```

The threshold is on symbols, not events: `[["hello", "world"]]` is learned, and
is a different pattern from `[["hello"], ["world"]]`. The learn endpoint reports
the name as `PTRN|<hash>`; storage uses the bare hash.

### Pattern Storage Flow

**Location**: `informatics/knowledge_base.py::learnPattern()`

```
Pattern (name, pattern_data, length)
      ↓
Retired on this node? ──yes──> RetiredPatternError (409); nothing is written
      ↓ no
Redis SETNX {kb_id}:frequency:{name} = 1   (one worker wins a new pattern)
      ├─ new pattern
      │     ClickHouse kato.patterns_data: one row (name without 'PTRN|',
      │       pattern_data, length, token_set, MinHash/LSH signatures)
      │     ClickHouse kato.patterns_metadata: emotives window and metadata
      │     Redis symbol statistics: symbols:freq, symbols:pmf (+1 pattern)
      │     Redis affinity: averaged emotives, per symbol
      └─ re-learn
            Redis INCR {kb_id}:frequency:{name}
            ClickHouse kato.patterns_metadata: emotives appended (the newest
              `persistence` entries kept), metadata merged by set union
            Redis symbol statistics: symbols:freq
            Redis affinity: averaged emotives, per symbol
```

Every key and column: [Database Schema Reference](../reference/database-schema.md).

## Stage 4: Pattern Matching

### Prediction Request

```python
GET /sessions/{session_id}/predictions
```

### Matching Process

**Location**: `searches/pattern_search.py::search_patterns()`

```python
def search_patterns(
    self,
    query_stm: list[list[str]],
    threshold: float,
    max_predictions: int
) -> list[Prediction]:
    """Find patterns matching current STM."""

    # Step 1: Candidate retrieval
    candidates = self._get_candidates(query_stm)

    # Step 2: Similarity calculation
    scored_patterns = []
    for pattern in candidates:
        similarity = self._calculate_similarity(
            pattern.events,
            query_stm,
            use_token_matching=self.use_token_matching
        )

        if similarity >= threshold:
            scored_patterns.append((pattern, similarity))

    # Step 3: Ranking
    ranked = self._rank_patterns(scored_patterns)

    # Step 4: Format predictions
    predictions = []
    for pattern, similarity in ranked[:max_predictions]:
        prediction = self._format_prediction(pattern, query_stm, similarity)
        predictions.append(prediction)

    return predictions
```

### Candidate Retrieval

```python
def _get_candidates(self, query_stm: list[list[str]]) -> list[Pattern]:
    """Retrieve candidate patterns from storage."""

    # ClickHouse query with multi-stage filter pipeline
    # Stage 1: MinHash/LSH bloom filter for fast rejection
    # Stage 2: Length-based filtering
    # Stage 3: Token overlap filtering
    candidates = self.clickhouse_client.search_patterns(
        query_stm=query_stm,
        kb_id=self.kb_id,
        min_length=len(query_stm)
    )

    return candidates
```

### Similarity Calculation

**Token-Level Matching** (Default):
```python
def _token_similarity(pattern_event: list[str], query_event: list[str]) -> float:
    """Calculate token overlap similarity."""
    pattern_set = set(pattern_event)
    query_set = set(query_event)

    intersection = pattern_set & query_set
    union = pattern_set | query_set

    return len(intersection) / len(union) if union else 0.0
```

**Character-Level Matching** (Fuzzy):
```python
def _character_similarity(pattern_str: str, query_str: str) -> float:
    """Calculate string similarity using RapidFuzz."""
    from rapidfuzz import fuzz

    return fuzz.ratio(pattern_str, query_str) / 100.0
```

## Stage 5: Prediction Generation

### Prediction Structure

**Location**: `representations/prediction.py::Prediction`

```python
class Prediction:
    """Structured prediction output."""

    # Temporal alignment with pattern
    past: list[list[str]]      # Events before first match
    present: list[list[str]]   # Events containing matches (complete events)
    future: list[list[str]]    # Events after last match

    # Comparison with STM
    missing: list[list[str]]   # Unobserved symbols (aligned with present)
    extras: list[list[str]]    # Unexpected symbols (aligned with STM)

    # Metrics
    similarity: float          # Overall similarity score
    potential: float          # Ranking score (weighted sum of eleven match terms)
    good_odds: float          # Posterior log-odds against chance, in bits
    confidence: float         # Evidence-based confidence
    evidence: float           # Share of the pattern observed
```

### Prediction Formatting

```python
def _format_prediction(
    self,
    pattern: Pattern,
    query_stm: list[list[str]],
    similarity: float
) -> Prediction:
    """Format pattern as prediction."""

    # Find matching region
    match_start, match_end = self._find_match_region(pattern.events, query_stm)

    # Extract temporal components
    past = pattern.events[:match_start]
    present = pattern.events[match_start:match_end+1]
    future = pattern.events[match_end+1:]

    # Calculate missing/extras
    missing = self._calculate_missing(present, query_stm)
    extras = self._calculate_extras(query_stm, present)

    # Calculate metrics
    potential = self._calculate_potential(pattern)
    confidence = self._calculate_confidence(pattern)
    evidence = pattern.observation_count / self.max_observations

    return Prediction(
        past=past,
        present=present,
        future=future,
        missing=missing,
        extras=extras,
        similarity=similarity,
        potential=potential,
        confidence=confidence,
        evidence=evidence,
        pattern_name=pattern.pattern_name
    )
```

### Response Format

```json
{
  "predictions": [
    {
      "past": [["coffee"], ["morning"]],
      "present": [["commute", "train"]],
      "future": [["arrive", "work"]],
      "missing": [["bus"]],
      "extras": [[]],
      "similarity": 0.85,
      "potential": 14.21,
      "good_odds": 6.3,
      "confidence": 0.91,
      "evidence": 0.15,
      "pattern_name": "PTRN|abc123"
    }
  ],
  "future_potentials": [
    {"next_event": ["arrive", "work"], "probability": 1.0, "supporting_patterns": 1}
  ],
  "ends_here": 0.0,
  "chance_posterior": 0.012,
  "stm": [["commute", "train"]],
  "stm_length": 1
}
```

Every candidate above the recall threshold is scored before the list is ranked
and cut to `max_predictions`, so `future_potentials`, `ends_here`, `chance_posterior` and
each returned prediction's values do not depend on the cut. The fields and
their formulas are in the
[Prediction Object Reference](../reference/prediction-object.md).

## Data Flow Optimization Points

### 1. Vector Processing

**Optimization**: Hash-based deduplication
```python
# Store only unique vectors
vector_cache = {}
for vector in vectors:
    vector_hash = self._hash_vector(vector)
    if vector_hash not in vector_cache:
        self.qdrant_manager.upsert_vector(...)
        vector_cache[vector_hash] = vector_name
```

### 2. Pattern Matching

**Optimization**: Bloom filters for fast rejection
```python
# Quick check before expensive similarity calculation
if not self.bloom_filter.might_contain(query_tokens):
    continue  # Skip this pattern
```

### 3. Database Queries

**Optimization**: Index-based candidate retrieval
```sql
-- ClickHouse: patterns_data is partitioned by kb_id and ordered by
-- (kb_id, length, name); the filter stages prune on length, token_set,
-- MinHash LSH bands and token overlap (see filter-pipeline-guide.md)
```

### 4. Caching

**Optimization**: Redis cache for frequent predictions
```python
# Cache prediction results
cache_key = f"predictions:{session_id}:{stm_hash}"
cached = redis.get(cache_key)
if cached:
    return json.loads(cached)
```

## Error Handling Flow

### Observation Errors

The endpoint turns a vector of the wrong dimension into a 400; other typed KATO
errors keep their HTTP status through the exception handlers
(`kato/exceptions/handlers.py`):

```python
# kato/api/endpoints/sessions.py::observe_in_session()
try:
    result = await processor.observe(
        observation,
        session_state=session,
        config=session.session_config
    )
except VectorDimensionError as e:
    raise _vector_dimension_error(e) from e   # 400
```

- A malformed body (wrong types, an empty or oversized vector) is refused by
  Pydantic with 422.
- `StorageError` answers 503, `RetiredPatternError` 409,
  `DataConsistencyError` 500.

### Learning Errors

- An empty STM: `POST /sessions/{id}/learn` answers 400 ("Cannot learn from
  empty STM").
- Fewer than two symbols: not an error. A pattern needs at least two
  **symbols**, not events (`PatternProcessor.learn_from()`; `Pattern.__len__`
  counts symbols), so one event of two symbols is learned. With one symbol
  nothing is stored, `learn_pattern_from()` returns `""`, and the endpoint
  still answers 200 with `status: "learned"` and `pattern_name: ""`, and still
  clears the STM.
- The same data learned again: not an error. The pattern's name is the SHA1 of
  its data, so it is the same pattern; its frequency is incremented and its
  emotives and metadata merged (`SuperKnowledgeBase.learnPattern()`).
- A pattern retired on the node: `RetiredPatternError`, 409.

## Performance Metrics

### Typical Flow Timings

```
Observation Processing:  5-15ms
  ├─ Validation:         1ms
  ├─ Vector processing:  2-5ms
  ├─ STM update:         1ms
  └─ Response:           1ms

Pattern Learning:        50-200ms
  ├─ Hash generation:    5ms
  ├─ ClickHouse write:   20-80ms
  ├─ Redis metadata:     5-20ms
  └─ Index update:       5-50ms

Pattern Matching:        100-500ms
  ├─ Candidate retrieval: 50-200ms
  ├─ Similarity calc:     30-200ms
  ├─ Ranking:            10-50ms
  └─ Formatting:         10-50ms
```

## Related Documentation

- [Architecture Overview](architecture.md)
- [Design Patterns](design-patterns.md)
- [Performance Profiling](performance-profiling.md)
- [Database Management](database-management.md)
