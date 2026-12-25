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
  "vectors": [[0.1, 0.2, ..., 0.768]],  # Optional: embeddings, any dimension from 1 to 65,536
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
# kato/api/endpoints/sessions.py::observe_in_session(), shortened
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
    await _commit_session(session, operation="observe", ...)   # saved to Redis
```

## Stage 2: Observation Processing

### Accumulators

**Location**: `workers/kato_processor.py::KatoProcessor.observe()`

`observe()` is stateless: it takes the session's state and returns the new
state. It first folds this observation's emotives and metadata into the
session's accumulators, so that an auto-learned pattern is stored with them,
then hands the STM and accumulators to the observation processor:

```python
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
   strings (`process_strings()`). Each list is sorted when the node's
   `sort_symbols` is true. `sort_symbols`, `vector_event_mode` and
   `vector_search_limit` are the node's (`SuperKnowledgeBase.node_config()`,
   set with `POST /sessions/{session_id}/node-config`), because they decide the
   symbols of the event and so the name of a pattern learned from it.
3. Combines them, vector symbols first: `combined_symbols = v_identified + symbols`.
4. Appends the event to the STM (see STM Update below).
5. Computes predictions over the new STM, if `process_predictions` is on.
6. Checks for auto-learning (`check_auto_learning()`).

### Vector Processing Detail

**Location**: `workers/observation_processor.py::process_vectors()`, which calls
`workers/vector_processor.py::VectorProcessor.process()` (the work is in
`_process()`)

`_process()`, shortened (argument checks, the diagnostics, and the call with a
`vector_search_limit` other than the default left out):

```python
self._check_dimensions(vector_data)   # the node's dimension, set by its first vector

vector_data = [array(v) for v in vector_data]
percept_vector = reduce(lambda x,y: x+y, vector_data)   # one vector per observation
percept_vector = VectorObject(percept_vector)            # name: VCTR|<sha1 of the vector>
if vector_event_mode == VECTOR_EVENT_MODE_SELF_ONLY:
    self._stage(percept_vector, staging_ttl)
    return [percept_vector.name], diagnostics

nearest_vectors = self.vector_indexer.findNearestPoints(percept_vector)   # Qdrant
self._stage(percept_vector, staging_ttl)
if nearest_vectors:
    if percept_vector.name not in nearest_vectors:
        nearest_vectors += [percept_vector.name]
    symbols = sorted(set(nearest_vectors))
else:
    symbols = [percept_vector.name]
```

The observation's vectors are summed into one vector. `_stage()` keeps it in
Redis (`{kb_id}:vector_staging:{name}`, `kato/storage/vector_staging.py`); it
reaches Qdrant only when a learn names it (`VectorProcessor.learn_from()`). The
symbols are its own name and, in the default `neighbors_plus_self` mode, the
names of the nearest vectors already stored.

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

Appending never drops an event: the STM grows until a learn, up to a cap. When
the session is saved, `SessionState.enforce_limits()`
(`kato/sessions/session_manager.py`) keeps its newest `max_stm_size` events
(1000), and the newest 1000 entries of each accumulator. `STM_MODE` only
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
STM to keep. Shortened (logging, the `max_pattern_length <= 0` return and the
mode check left out):

```python
stm_length = len(stm)
if stm_length < max_pattern_length:
    return None, stm, False, None

refused_pattern = None
try:
    pattern_name = self.pattern_operations.learn_pattern_from(
        stm, emotives, metadata, persistence=persistence) or None
except RetiredPatternError as e:
    pattern_name = None
    refused_pattern = f"PTRN|{e.context['pattern_name']}"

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
      │     Redis symbol statistics: symbols:freq, symbols:pmf (+1 pattern),
      │       symbol_to_patterns, global counters (+1 unique pattern)
      │     Redis affinity: averaged emotives, per symbol
      └─ re-learn
            Redis INCR {kb_id}:frequency:{name}
            ClickHouse kato.patterns_metadata, if this learn has emotives or
              metadata: emotives appended (the newest entries kept, at most
              the node's max_persistence), metadata merged by set union
            Redis symbol statistics: symbols:freq, global counters
            Redis affinity: averaged emotives, per symbol
```

Every key and column: [Database Schema Reference](../reference/database-schema.md).

## Stage 4: Pattern Matching

### Prediction Request

```http
GET /sessions/{session_id}/predictions
```

### Entry Points

Two requests predict, and both end in `PatternProcessor.predictPattern()`
(`workers/pattern_processor.py`):

- **Observe**: `ObservationProcessor.process_observation()` calls
  `PatternProcessor.predict_from(working_stm, unique_id, ...)` when
  `process_predictions` is on. The predictions are also stored in Redis at
  `{kb_id}:prediction:{unique_id}` for `SESSION_TTL`, the server's session
  TTL (not the session's own `ttl_seconds`; `redis_writer.py:349`), which
  `GET /predictions?unique_id=...` reads back.
- **GET /predictions**: `KatoProcessor.get_predictions()` →
  `PatternOperations.get_predictions_with_config()` →
  `PatternProcessor.get_predictions_async(stm, config)`.

Both flatten the STM into `state` (`list(chain(*stm))`) and call
`_predict_with_config(state, stm_events, config)`. It resolves the session's
`PredictionSettings` (`_prediction_settings(config)`: the session's
`PatternSearcher`, `max_predictions`, `rank_sort_algo`, `potential_weights`,
`use_token_matching`, `persistence`) and awaits `predictPattern(state, stm_events=..., settings=...)`.
`predictPattern()` runs `_drain_then_predict()` on a thread (`run_in_thread`).
It makes recently learned rows queryable
(`clickhouse_writer.ensure_visible(..., flush_client_buffer=False)`, which gives
up after 2 seconds with a 503), then runs `_predict_pattern()`.

### Candidate Selection

**Location**: `workers/pattern_processor.py::_predict_pattern()`, shortened
(logging and error handling left out):

```python
if len(state) == 1:
    causal_patterns = self._single_symbol_candidates(
        state[0], settings, stm_events=stm_events)
else:
    # Compute and set affinity weights on pattern searcher before matching
    searcher.affinity_weights = self._compute_affinity_weights(state, searcher=searcher)

    causal_patterns = searcher.causalBelief(
        state, self.target_class_candidates, stm_events, max_workers, batch_size)
...
causal_patterns = self.filter_retired_predictions(causal_patterns)
```

**One symbol**: `_single_symbol_candidates()` skips the filter pipeline. It
selects every pattern that holds the symbol, in any event, and applies no
recall threshold:

```sql
SELECT name, pattern_data, length
FROM kato.patterns_data
WHERE kb_id = %(kb_id)s AND has(token_set, %(symbol)s)
```

**Two or more symbols**: `PatternSearcher.causalBelief()`
(`searches/pattern_search.py`):

1. `getCandidatesViaFilterPipeline(state)` runs
   `FilterPipelineExecutor.execute_pipeline()` (`filters/executor.py`). The
   session's `filter_pipeline` names the stages (`minhash`, `jaccard`, `bloom`,
   `rapidfuzz`). Empty, the default, it runs `_get_all_patterns()`: every
   pattern of the node, less those a recall bound (`filters/recall_bounds.py`)
   proves cannot reach `recall_threshold`. The rows are kept in the executor's
   `patterns_cache`.
2. `_match_and_build()` splits the candidates into batches of `batch_size`
   (100) and matches them with `_match_batch()` on a thread pool (a process
   pool only when `PROCESS_POOL_CANDIDATE_THRESHOLD` is set and exceeded).
3. `_build_predictions()` builds a `Prediction` for each match.
4. Matches below `recall_threshold` and retired patterns are dropped.

### Similarity Calculation

**Location**: `searches/pattern_search.py::_match_batch()` and
`InformationExtractor.extract_prediction_info()`

**Token-Level Matching** (default): RapidFuzz's LCS score (`_lcs_ratio_scorer`)
only discards candidates that cannot reach the threshold. The similarity comes
from difflib's matching blocks of the flattened pattern and the flattened STM,
and so do `matches`, `past`, `present`, `future`, `missing` and `extras`:

```python
# InformationExtractor.extract_prediction_info(), shortened
matcher = difflib.SequenceMatcher()
matcher.set_seq1(pattern)
matcher.set_seq2(state)
matching_blocks = matcher.get_matching_blocks()
...
similarity = matcher.ratio()
if similarity < cutoff:
    return None
```

**Character-Level Matching** (fuzzy, `use_token_matching: false`): the
similarity is RapidFuzz's `fuzz.ratio` of the joined strings; the other fields
still come from the token-level matching blocks:

```python
# InformationExtractor.extract_prediction_info()
pattern_str = ' '.join(pattern)
state_str = ' '.join(state)
similarity = fuzz.ratio(pattern_str, state_str) / 100.0
```

## Stage 5: Prediction Generation

### Prediction Structure

**Location**: `representations/prediction.py::Prediction`, a `dict`. Its
constructor, shortened:

```python
class Prediction(dict):
    "Pattern prediction."
    def __init__(self, _pattern, matching_intersection, past, present, missing, extras, similarity, number_of_blocks, fuzzy_matches=None, stm_events=None, weighted_similarity=None, alignment=None):
        super().__init__(self)
        self['type'] = 'prototypical'
        self['name'] = _pattern['name']
        self['frequency'] = _pattern['frequency']
        ...
        self['matches'] = matching_intersection
        ...
        self['potential'] = float(0)
        self['evidence'] = float(len(self['matches'])/_pattern["length"]) if _pattern["length"] > 0 else 0.0
        self['similarity'] = similarity
        self['fragmentation'] = float(number_of_blocks - 1)
        ...
        if alignment is not None and stm_events:
            pattern_positions, state_positions = alignment
            (self['past'], self['present'], self['future'],
             self['missing'], self['extras']) = segment_by_alignment(
                sequence, stm_events, pattern_positions, state_positions)
        ...
        __present_length__ = sum([len(_event) for _event in self['present']])
        self['confidence'] = float(len(self['matches'])/__present_length__) if __present_length__ > 0 else 0.0
```

- `past`, `present`, `future`: the pattern's events before, containing and
  after the matches; `present` holds whole events
- `missing`: unobserved symbols, one list per `present` event
- `extras`: unexpected symbols, one list per STM event
- `evidence`: the share of the pattern's symbols that matched; `confidence`:
  the share of `present`'s symbols that matched

`frequency` is a placeholder (1) until `_predict_pattern()` reads it.

### Scoring and Ranking

**Location**: `workers/pattern_processor.py::_predict_pattern()`, after
candidate selection:

1. `_attach_frequencies(causal_patterns)`: every candidate's frequency, from
   `{kb_id}:frequency:{name}` in Redis (`MGET`, 5000 names at a time).
2. `score_ensemble(causal_patterns, observation, node, potential_weights)`
   (`informatics/prediction_metrics.py`) sets `bayesian_prior`,
   `bayesian_likelihood`, `good_odds`, `potential`, `bayesian_posterior` and
   `predictive_information` on every candidate, and returns
   `future_potentials`, `chance_posterior` and `ends_here`. `potential` is a
   weighted sum of eleven terms (`potential()`), with the session's
   `potential_weights` or, when it set none, `POTENTIAL_WEIGHTS`.
3. `rank_predictions(predictions, settings.rank_sort_algo,
   settings.max_predictions)` (`representations/prediction.py`) sorts on the
   ranking key, then the pattern name, and cuts to `max_predictions`.
4. For the predictions returned: emotives and metadata from ClickHouse
   `patterns_metadata` (`searcher.attach_pattern_metadata()`), the emotives
   averaged over the newest `persistence` entries (at most the node's
   `max_persistence`), and `entropy`,
   `normalized_entropy`, `global_normalized_entropy`, `itfdf_similarity`,
   `confluence` and `tfidf_score`. `pattern_data` is removed.

A session that ranks by one of the metrics of step 4 gets it computed for every
candidate before step 3.

### Response Format

The response for the [worked example](../reference/prediction-object.md#worked-example)
of the Prediction Object Reference: a node has learned
`login, browse, checkout` five times, `login, browse, logout` three times and
`login, reset_password, logout` twice, and the session has observed `login`,
then `browse`. Shortened: the first prediction and some of its fields, with
the values rounded as the worked example gives them. The response's top-level
`processor_id`, `time` and `unique_id` (`kato/api/schemas/prediction.py:59-63`)
are left out too.

```json
{
  "predictions": [
    {
      "name": "a629167ef78bdb4dee0784c40fe2b39a4ffd207d",
      "frequency": 5,
      "matches": ["login", "browse"],
      "past": [],
      "present": [["login"], ["browse"]],
      "future": [["checkout"]],
      "missing": [[], []],
      "extras": [[], []],
      "similarity": 0.8,
      "evidence": 0.6666666666666666,
      "confidence": 1.0,
      "snr": 1.0,
      "good_odds": 2.34,
      "bayesian_posterior": 0.555,
      "potential": 17.20
    }
  ],
  "future_potentials": [
    {"next_event": ["checkout"], "probability": 0.5859, "supporting_patterns": 1},
    {"next_event": ["logout"], "probability": 0.414, "supporting_patterns": 1},
    {"next_event": ["reset_password"], "probability": 0.0001, "supporting_patterns": 1}
  ],
  "ends_here": 0.0,
  "chance_posterior": 0.1093,
  "session_id": "session-<uuid hex>-<ms timestamp>",
  "count": 3
}
```

`name` is the bare SHA1 of the pattern's events. Every candidate above the
recall threshold is scored before the list is ranked and cut to
`max_predictions`, so `future_potentials`, `ends_here`, `chance_posterior` and
each returned prediction's values do not depend on the cut. The fields and
their formulas are in the
[Prediction Object Reference](../reference/prediction-object.md).

## Data Flow Optimization Points

### 1. Vector Processing

**Optimization**: content-addressed names. A vector's name is the SHA1 of its
content (`vector_name()` in `representations/vector_object.py`), and its Qdrant
point id is `uuid5(NAMESPACE_DNS, name)`. The same vector observed again, by any
session, has the same staging key and the same point, so it is stored once.

### 2. Pattern Matching

**Optimization**: cheap rejection before difflib. With RapidFuzz installed,
`_match_batch()` passes the candidates to `process.extract()` with the LCS
prefilter and a `score_cutoff`, so only the candidates that can reach the
threshold get the difflib pass:

```python
# searches/pattern_search.py::_match_batch()
score_cutoff = recall_threshold * 100 - 1e-6
matches = process.extract(query, choices, scorer=scorer,
                          score_cutoff=score_cutoff, limit=None)
```

A one-symbol STM skips the filter pipeline (`_single_symbol_candidates()`).

### 3. Database Queries

**Optimization**: Index-based candidate retrieval
```sql
-- ClickHouse: patterns_data is partitioned by kb_id and ordered by
-- (kb_id, length, name); the filter stages prune on length, token_set,
-- MinHash LSH bands and token overlap (see filter-pipeline-guide.md)
```

### 4. Caching

**Optimization**: two things are cached in each worker, and reused only while
they are current:
- The node's symbol table: `OptimizedQueryManager.get_all_symbols_optimized()`
  reloads it when `{kb_id}:stats:version` has changed.
- One `PatternSearcher` per session (`PatternProcessor._prediction_settings()`),
  rebuilt when the session's configuration changes.

Predictions are not cached. `{kb_id}:prediction:{unique_id}` holds the
predictions of one observation, for `GET /predictions?unique_id=...`; it is not
read when predicting.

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

### Where the Time Goes

Measured numbers, and the tools that measure them, are in
[`benchmarks/README.md`](../../benchmarks/README.md):
`benchmarks/test_service_scaling.py` times predictions end to end over the HTTP
API, and `benchmarks/bottleneck_runner.py` breaks the learn and predict paths
down in-process. Compare a run against a run of your own on the same machine.

## Related Documentation

- [Architecture Overview](architecture.md)
- [Design Patterns](design-patterns.md)
- [Performance Profiling](performance-profiling.md)
- [Database Management](database-management.md)
