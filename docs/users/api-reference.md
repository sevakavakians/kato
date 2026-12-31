# KATO API Reference

Complete API documentation for the KATO FastAPI service.

## Base URLs

- KATO Service: `http://localhost:8000`

## Interactive Documentation

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## ⚠️ IMPORTANT: Session-Based API Required

**As of Phase 3 (2025-10-06), all core KATO operations require session-based endpoints.**

Direct endpoints (`/observe`, `/learn`, `/predictions`, etc.) have been **permanently removed**. This migration ensures:
- ✅ Proper state isolation between users
- ✅ Multi-user support with concurrent access
- ✅ Configuration per session
- ✅ Redis-backed session persistence

See [API Migration Guide](migration-guides/api-migration.md) for migration instructions.

## Core Endpoints

### Health Check

```http
GET /health
```

Returns the health of the worker that answers (its status, uptime and process
id) and the number of active sessions.

**Response:**
```json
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

`status` is `healthy`, `degraded` or `unhealthy`; `issues` says why when it is
not `healthy`. Every field: [Health API](../reference/api/health.md#health-check).

### Status

```http
GET /status
```

Returns the sessions held in Redis (the same count `/health` reports), the
sessions every worker created and deleted, and the processor counts summed over
every worker, with each worker's own counts. The processor list and
`uptime_seconds` are the answering worker's. Full response:
[Health API](../reference/api/health.md#system-status).

### Session Management

#### Create Session

```http
POST /sessions
```

Creates a new isolated session for a user or application.

**Request Model: `CreateSessionRequest`**
```json
{
  "node_id": "user_alice",              // Required: Node identifier
  "config": {                            // Optional: Session-specific configuration
    "recall_threshold": 0.5,
    "max_predictions": 100
  },
  "ttl_seconds": 3600,                   // Optional: Session TTL (default: the server's SESSION_TTL)
  "metadata": {}                         // Optional: Custom metadata
}
```

**Response Model: `SessionResponse`**
```json
{
  "session_id": "session-abc123...",
  "node_id": "user_alice",
  "created_at": "2025-11-11T12:00:00Z",
  "expires_at": "2025-11-11T13:00:00Z",
  "ttl_seconds": 3600,
  "metadata": {},
  "session_config": {                      // The full effective configuration: the request's config merged with the server defaults
    "recall_threshold": 0.5,
    "max_predictions": 100,
    ...
  }
}
```

### Observe (Session-Based)

```http
POST /sessions/{session_id}/observe
```

Processes an observation and adds it to the session's short-term memory.

**Request Model: `ObservationData`**
```json
{
  "strings": ["hello", "world"],      // Required: String symbols to observe
  "vectors": [[0.1, 0.2, ...]],      // Optional: any dimension, one per node
  "emotives": {"joy": 0.8},          // Optional: Dict[str, float] - emotional/utility values
  "metadata": {"book": "Alice"},     // Optional: Dict[str, Any] - contextual tags/attributes
  "unique_id": "obs-123"              // Optional: Tracking identifier
}
```

**Response Model: `ObservationResult`**
```json
{
  "status": "okay",
  "session_id": "default",
  "auto_learned_pattern": "abc123def456...",  // If auto-learning triggered
  "auto_learn_refused_pattern": null,  // Set if auto-learn fired on a retired pattern
  "time": 43,
  "unique_id": "obs-123"
}
```

**Notes:**
- Vectors are converted to symbolic representations (e.g., `VCTR|<hash>`)
- Symbols within events are sorted alphabetically when the node's `sort_symbols` is true (the default; see [Node Configuration](#node-configuration))
- Auto-learning triggers when STM length reaches the session's `max_pattern_length` (if above 0)

### Get Short-Term Memory (Session-Based)

```http
GET /sessions/{session_id}/stm
```

Returns the session's current short-term memory state.

**Response Model: `STMResponse`**
```json
{
  "stm": [
    ["hello", "world"],
    ["foo", "bar"]
  ],
  "session_id": "primary"
}
```

### Learn (Session-Based)

```http
POST /sessions/{session_id}/learn
```

Learns a pattern from the session's current short-term memory.

**Response Model: `LearnResult`**
```json
{
  "pattern_name": "7f3a2b1c4d5e6f7890123456789abcdef0123456",
  "session_id": "default",
  "message": "Learned pattern 7f3a2b1c4d5e6f7890123456789abcdef0123456 from 2 events"
}
```

**Notes:**
- Emotives accumulated in STM are averaged and stored with the pattern
- Pattern emotives are maintained as rolling window arrays (size = the node maximum: the node's `max_persistence`, default 5, see [Node Configuration](#node-configuration)), whatever the learning session's `persistence`
- When patterns are re-learned, oldest emotive values drop off
- Metadata accumulated in STM is merged with unique string lists (set-union)
- Pattern metadata persists indefinitely and accumulates across re-learning
- Returns no predictions if STM has < 1 string
- Pattern name format: plain SHA1 hash (no `PTRN|` prefix)
- Clears STM after learning

### Get Predictions (Session-Based)

```http
GET /sessions/{session_id}/predictions
GET /sessions/{session_id}/predictions?unique_id=<observation_id>
```

Returns predictions based on the session's current STM, or, with `unique_id` (from an observe response), the predictions stored when that observation was made (kept for the session TTL; 404 when none are stored).

**Response Model: `PredictionsResponse`**

The example is a node that has learned `login, browse, checkout` five times, `login, browse, logout` three times and `login, reset_password, logout` twice, with `login` and `browse` observed. The first of the three predictions is shown; values are rounded to four decimals.

```json
{
  "predictions": [
    {
      "name": "a629167ef78bdb4dee0784c40fe2b39a4ffd207d",
      "type": "prototypical",
      "frequency": 5,
      "matches": ["login", "browse"],
      "missing": [[], []],
      "extras": [[], []],
      "anomalies": [],
      "fuzzy_matches": [],
      "past": [],
      "present": [["login"], ["browse"]],
      "future": [["checkout"]],
      "sequence": [["login"], ["browse"], ["checkout"]],
      "evidence": 0.6667,
      "confidence": 1.0,
      "similarity": 0.8,
      "snr": 1.0,
      "fragmentation": 0.0,
      "event_cohesion": 1.0,
      "onset_alignment": 1.0,
      "emotives": {},
      "metadata": {},
      "potential": 17.1968,
      "good_odds": 2.3439,
      "bayesian_prior": 0.5,
      "bayesian_likelihood": 3.3439,
      "bayesian_posterior": 0.5548,
      "predictive_information": 1.0627,
      "confluence": 5.0768,
      "entropy": 1.585,
      "normalized_entropy": 0.6826,
      "global_normalized_entropy": 0.3955,
      "itfdf_similarity": 1.0,
      "tfidf_score": 0.5744,
      "weighted_similarity": null,
      "weighted_evidence": null,
      "weighted_confidence": null,
      "weighted_snr": null
    }
  ],
  "future_potentials": [             // Probability of each next event, over every candidate
    {"next_event": ["checkout"], "probability": 0.5859, "supporting_patterns": 1},
    {"next_event": ["logout"], "probability": 0.414, "supporting_patterns": 1},
    {"next_event": ["reset_password"], "probability": 0.0001, "supporting_patterns": 1}
  ],
  "ends_here": 0.0,                  // Probability that no event follows
  "chance_posterior": 0.1093,        // Probability that no learned pattern explains the STM better than chance
  "session_id": "primary",
  "count": 3
}
```

### Clear STM (Session-Based)

```http
POST /sessions/{session_id}/clear-stm
```

Clears the session's short-term memory only.

**Response Model: `StatusResponse`**
```json
{
  "status": "okay",
  "message": "stm-cleared",
  "session_id": "primary"
}
```

### Clear All Memory (Session-Based)

```http
POST /sessions/{session_id}/clear-all
```

Clears all session memory: the session's STM, and the node's learned patterns,
metadata and vectors. It deletes every vector in the node's Qdrant collection
and keeps the collection itself, so its vector dimension is unchanged. A node
that has never learned has no collection yet: clear-all deletes the dimension
its first vector recorded, and the next vector sent sets it again. It keeps
the node's maximum persistence (see [Node Configuration](#node-configuration)):
that is the node's configuration, not its memory. If the vectors cannot be
deleted, the call fails instead of reporting success.

**Response Model: `StatusResponse`**
```json
{
  "status": "okay",
  "message": "all-cleared",
  "session_id": "primary"
}
```

### Retire Patterns

```http
POST /sessions/{session_id}/patterns/retire
```

Hides learned patterns from every read path without deleting them. Node-scoped,
durable, idempotent and reversible.

**Request Body:**
```json
{"pattern_ids": ["abc123def456789012345678901234567890abcd"]}
```

1–1000 IDs, with or without the `PTRN|` prefix. A malformed ID is a `422`.

**Response Model: `RetirePatternsResponse`**
```json
{
  "status": "okay",
  "session_id": "primary",
  "node_id": "my-node",
  "requested": 1,
  "retired": ["abc123def456789012345678901234567890abcd"],
  "already_retired": []
}
```

Learning a sequence whose pattern is retired returns `409` with code
`RETIRED_PATTERN`, from `/learn` and from `observe-sequence`'s `learn_at_end` and
`learn_after_each`. Auto-learn is not refused with an error: the observation is
applied and `auto_learn_refused_pattern` names the pattern that was not learned.
See [pattern retirement](pattern-retirement.md#re-learning-a-retired-pattern).

### Un-Retire Patterns

```http
POST /sessions/{session_id}/patterns/un-retire
```

Removes tombstones, making the patterns visible and learnable again. Same request
body as retire.

**Response Model: `UnRetirePatternsResponse`**
```json
{
  "status": "okay",
  "session_id": "primary",
  "node_id": "my-node",
  "requested": 1,
  "un_retired": ["abc123def456789012345678901234567890abcd"],
  "not_retired": []
}
```

### Purge Patterns

```http
POST /sessions/{session_id}/patterns/purge
```

Permanently deletes retired patterns and subtracts their contribution to the
node's statistics. **Irreversible.** Only a retired pattern can be purged.

**Request Body:**
```json
{"pattern_ids": ["abc123def456789012345678901234567890abcd"], "max_patterns": 1000}
```

Both fields are optional. Omit `pattern_ids` to purge every retired pattern on the
node; `max_patterns` (1–10000, default 1000) bounds one call.

**Response Model: `PurgePatternsResponse`**
```json
{
  "status": "completed",
  "session_id": "primary",
  "node_id": "my-node",
  "purged": ["abc123def456789012345678901234567890abcd"],
  "failed": {},
  "remaining": 0
}
```

`status` is `nothing_to_purge` when there is nothing to do: no retired pattern
is waiting, or every ID named is already purged. `status` is `partial` when some IDs could not be purged, with a reason per ID in
`failed`; purge is resumable, so re-issuing the call retries them. `remaining`
counts retired patterns still awaiting a purge.

The tombstone survives a purge, so learning the same sequence still returns `409`
until it is un-retired. Purging also invalidates the node's precomputed entropy
metrics; predictions stay correct, and `finalize-training` restores the
precomputation. See [pattern retirement and purging](pattern-retirement.md).

### Node Configuration

```http
GET  /sessions/{session_id}/node-config
POST /sessions/{session_id}/node-config
```

The configuration of the session's node. These values shape what the node
stores, so every session of the node uses them and no session sets them for
itself. Node-scoped, like retirement: the configuration applies to every
session of the node_id and outlives the session that set it. It is stored in
ClickHouse (`kato.node_config`), so `clear-all` keeps it and Redis loss does not
affect it.

| Field | Range | Default | Meaning |
|---|---|---|---|
| `max_persistence` | 1–100 | 5 | How many emotive entries each pattern keeps. Every learn (learn endpoint, auto-learn, observe-sequence) trims the pattern's stored window to it, whatever the learning session's `persistence`. A session's `persistence` only limits how many of the newest stored entries its predictions average: min(session `persistence`, node maximum). |
| `sort_symbols` | true or false | true | Sort the symbols within each observed event. A node used with character-level matching sets false, so events keep their observed order. |
| `vector_event_mode` | `neighbors_plus_self` or `self_only` | `neighbors_plus_self` | The symbols of a vector event: the observed vector and its nearest stored vectors, or the observed vector alone. |
| `vector_search_limit` | 1–100 | 3 | How many nearest stored vectors a vector event takes. |

**Request Body (POST):** only the fields sent change; `null` resets a field to
its default. A value out of range, or a field not listed, is a `422`.
```json
{"max_persistence": 10, "sort_symbols": false}
```

**Response Model: `NodeConfigResponse`** (both methods)
```json
{
  "status": "okay",
  "session_id": "primary",
  "node_id": "my-node",
  "max_persistence": 10,
  "sort_symbols": false,
  "vector_event_mode": "neighbors_plus_self",
  "vector_search_limit": 3,
  "sources": {
    "max_persistence": "node",
    "sort_symbols": "node",
    "vector_event_mode": "default",
    "vector_search_limit": "default"
  }
}
```

The four values are the ones in effect; `sources` says, per field, `node` when
the node set it and `default` when the node uses the default.

There are no server settings for these values: KATO refuses to start when the
`PERSISTENCE` or `SORT_SYMBOLS` environment variable is set. A session config
that sends `sort_symbols`, `vector_event_mode` or `vector_search_limit` gets a
`400` naming the field.

`sort_symbols`, `vector_event_mode` and `vector_search_limit` decide the symbols
of each event, which are part of a learned pattern's name. A change applies to
later observations: the same events learned afterwards become a new pattern,
and patterns learned before keep theirs.

`max_persistence` can be raised or lowered at any time without clearing the node:
- reads follow it at once;
- each later learn of a pattern trims that pattern's window to it;
- stored windows are not rewritten when it changes, so after a lower and then
  a raise, a pattern not learned in between still holds entries beyond the
  lowered value and its averages can use them again; a pattern learned while
  the maximum was lower lost those entries.

## Advanced Endpoints

### Get Pattern

```http
GET /pattern/{pattern_id}
```

Retrieves a specific pattern by ID. A retired pattern is returned too, with
`"retired": true`. An ID the node has no pattern for is a `404`. A store that
cannot be read (ClickHouse or Redis) is a `503 STORAGE_ERROR`, safe to repeat.

**Parameters:**
- `pattern_id`: Pattern identifier (with or without `PTRN|` prefix; send the `|` as `%7C`)
- `node_id` (query, optional): the node; else the `X-Node-ID` header, else the default node

**Response Model: `PatternResponse`**: the pattern is in `pattern.pattern`.
`emotives` is the rolling window, one object per observation that carried
emotives, and `metadata` holds each key's values as a sorted set union.
```json
{
  "pattern": {
    "status": "okay",
    "pattern": {
      "name": "PTRN|afd6d60dae412df84351dde7ecfd8c223ddc3557",
      "pattern_data": [["login"], ["view_dashboard"], ["logout"]],
      "length": 3,
      "frequency": 3,
      "emotives": [{"confidence": 0.8}, {"confidence": 0.85}, {"confidence": 0.9}],
      "metadata": {"source": ["mobile", "web"]},
      "retired": false
    }
  },
  "node_id": "user_alice_kato"
}
```

The 404 is `NOT_FOUND`, message `"Pattern <pattern_id> not found"`. Field by
field: [Utility Operations API](../reference/api/utility.md#get-pattern-by-id).

### Vectors

```http
GET /vectors/{name}?node_id={node_id}
GET /vectors?node_id={node_id}
GET /vectors/count?node_id={node_id}
POST /vectors/search?node_id={node_id}
```

Read the vectors a node has learned, without a session and without changing
anything: one vector's values by its `VCTR|` name, a page of them, their number,
and the nearest to a given vector. A search is bounded by `limit`, by
`max_distance` or by both; at least one is required:

```json
{"vector": [6.0, 3.0, 5.0, 1.8], "limit": 5, "max_distance": 1.5}
```

Fields, metrics and errors: [Vectors API](../reference/api/vectors.md).

### Symbol Statistics and Affinity

```http
GET /symbols/stats?node_id={node_id}
GET /symbols/affinity?node_id={node_id}
GET /symbols/{symbol}/affinity?node_id={node_id}
```

Read what a node has learned about each symbol. Without `node_id`, the
`X-Node-ID` header names the node, else `default_node`.

- `/symbols/stats`: per symbol, `frequency` (its occurrences in every learn,
  repeats of a pattern included) and `pattern_member_frequency` (how many
  distinct patterns contain it).
- `/symbols/affinity`: per symbol, the running sum of the averaged emotives it
  was learned with, e.g. `{"world": {"joy": 1.6}}`. Symbols learned only without
  emotives have no entry.
- `/symbols/{symbol}/affinity`: one symbol's affinity; `{}` for a symbol with
  none. URL-encode the symbol; a `/` in it may be encoded (`%2F`) or not.

Retire leaves these values unchanged, purge subtracts the pattern's share, and
clear-all empties them. A store that cannot be read is a `503 STORAGE_ERROR`,
safe to repeat. Details and examples: [Utility Operations API](../reference/api/utility.md#get-symbol-statistics).

### Update Session Config

```http
POST /sessions/{session_id}/config
```

Updates session configuration parameters.

**Request Body:**
```json
{
  "config": {
    "recall_threshold": 0.5,
    "max_predictions": 50,
    "persistence": 10,
    "max_pattern_length": 4,
    "stm_mode": "ROLLING",
    "rank_sort_algo": "similarity"
  }
}
```

**Rolling Window Example:**
```json
{
  "config": {
    "max_pattern_length": 3,
    "stm_mode": "ROLLING"
  }
}
```
This enables continuous learning where every new observation after reaching 3 events will trigger pattern learning while maintaining a sliding window of the last 2 events.

**Available Configuration Parameters:**
- `recall_threshold`: Pattern matching threshold (>0.0-1.0)
- `max_predictions`: Maximum predictions to return
- `persistence`: How many of each pattern's newest stored emotive entries this session's predictions average (1-100). Capped at the node maximum (see [Node Configuration](#node-configuration)); unset, or at or above the maximum, reads the maximum. A session that has not set its own `persistence` reports the node maximum. Does not change what a learn stores
- `max_pattern_length`: Auto-learn threshold (0 = manual only)
- `stm_mode`: Short-term memory mode ('CLEAR' or 'ROLLING')
- `rank_sort_algo`: Prediction ranking metric. Any numeric metric of a prediction: 'potential' (default), 'good_odds', 'similarity', 'evidence', 'confidence', 'snr', 'fragmentation', 'frequency', 'bayesian_posterior', 'bayesian_prior', 'bayesian_likelihood', 'predictive_information', 'confluence', 'entropy', 'normalized_entropy', 'global_normalized_entropy', 'tfidf_score', 'itfdf_similarity', 'event_cohesion', 'onset_alignment', 'weighted_similarity', 'weighted_evidence', 'weighted_confidence', 'weighted_snr'
- `potential_weights`: The weights of `potential`'s eleven terms, a list of eleven finite numbers. `null` restores the fitted defaults. Also shapes `future_potentials`, `ends_here` and `predictive_information` (see [Session Configuration](../reference/session-configuration.md#potential-weights))
- `process_predictions`: Enable/disable prediction processing (true/false)
- And others (see Configuration guide)

**Response:**
```json
{
  "status": "okay",
  "message": "Configuration updated",
  "session_id": "abc123"
}
```

### Get Session Config

```http
GET /sessions/{session_id}/config
```

Retrieves effective configuration for a session (session overrides merged with system defaults).

**Response:**
```json
{
  "session_id": "abc123",
  "config": {
    "recall_threshold": 0.1,
    "max_predictions": 100,
    "rank_sort_algo": "potential"
  }
}
```

### Get Percept Data

```http
GET /sessions/{session_id}/percept-data
```

Returns the session's last observation (input perception).

**Response:**
```json
{
  "percept_data": {
    "strings": ["last", "observation"],
    "vectors": [],
    "emotives": {},
    "path": ["source-path"],
    "metadata": {}
  },
  "session_id": "session-...",
  "node_id": "user_alice"
}
```

### Get Cognition Data

```http
GET /sessions/{session_id}/cognition-data
```

Returns the session's current cognitive state.

**Response:**
```json
{
  "cognition_data": {
    "predictions": [...],
    "emotives": {"current": 0.5},
    "symbols": ["active", "symbols"],
    "command": "last-command",
    "metadata": {},
    "path": [],
    "strings": [],
    "vectors": [],
    "short_term_memory": [["stm", "events"]],
    "time": 2
  },
  "session_id": "session-...",
  "node_id": "user_alice"
}
```

### Get Metrics

```http
GET /metrics
```

Returns processor performance metrics.

**Response:**
```json
{
  "timestamp": 1790859484.95,
  "databases": {"clickhouse": {}, "qdrant": {}, "redis": {}},
  "performance": {
    "total_requests": 0,
    "total_errors": 0,
    "error_rate": 0.0,
    "average_response_time": 0.0
  },
  "rates": {"requests_per_second": 0.0, "requests_per_minute": 0.0, "errors_per_minute": 0.0},
  "resources": {"cpu_percent": 0.0, "memory_percent": 0.0, "disk_percent": 0.0},
  "sessions": {"active": 0, "total_created": 0, "total_deleted": 0, "operations_total": 0},
  "processor_manager": {
    "total_processors": 0,
    "max_processors": 0,
    "eviction_ttl_seconds": 0,
    "processors": []
  },
  "active_sessions": null,
  "uptime_seconds": null,
  "error": null
}
```

These are service-wide counters, not per-session. `active_sessions` and
`uptime_seconds` may be `null`; use `GET /sessions/count` and `GET /health`
respectively for those. Fetch the endpoint on a running service for the current
shape rather than relying on this sample.

## WebSocket Endpoint

```http
WS /ws
```

Establishes WebSocket connection for real-time bidirectional communication.

### Message Types

#### Observe
```json
{
  "type": "observe",
  "payload": {
    "strings": ["hello"],
    "vectors": [],
    "emotives": {},
    "metadata": {"source": "chat"}
  }
}
```

#### Get STM
```json
{
  "type": "get_stm",
  "payload": {}
}
```

#### Get Predictions
```json
{
  "type": "get_predictions",
  "payload": {
    "unique_id": "optional-id"
  }
}
```

#### Learn
```json
{
  "type": "learn",
  "payload": {}
}
```

#### Clear STM
```json
{
  "type": "clear_stm",
  "payload": {}
}
```

#### Clear All
```json
{
  "type": "clear_all",
  "payload": {}
}
```

#### Ping
```json
{
  "type": "ping",
  "payload": {}
}
```

### Response Format

All WebSocket responses follow this format:
```json
{
  "type": "response_type",
  "data": {
    // Response data
  }
}
```

## Error Responses

Every error has one body, `{"error": {"code", "message", "context"}}`: branch
on `code`; `context` names what the error is about (`{}` when nothing more).
The codes and their `context`: [Error Codes](../reference/error-codes.md#codes).

- **KATO errors** add `type`, `recoverable`, `timestamp` and, for some,
  `recovery_suggestions`. For example `STORAGE_ERROR` (503) and
  `RETIRED_PATTERN` (409):
  ```json
  {
    "error": {
      "type": "StorageError",
      "code": "STORAGE_ERROR",
      "message": "Could not read pattern afd6d60dae412df84351dde7ecfd8c223ddc3557 of user_alice_kato: ...",
      "recoverable": true,
      "context": {"storage_type": "clickhouse", "operation": "read patterns_data", "resource_id": "user_alice_kato"},
      "timestamp": 1797538912.307153,
      "recovery_suggestions": {"actions": ["Retry the same request; it is safe to repeat", "..."],
                               "retry_recommended": true, "retry_delay_seconds": 1.0}
    }
  }
  ```
- **Unknown or expired session** on any session path (404):
  `{"error": {"code": "SESSION_NOT_FOUND", "message": "Session ... not found or expired", "context": {"session_id": "..."}}}`
- **Request validation** (422), one entry per problem:
  `{"error": {"code": "VALIDATION_ERROR", "message": "Request validation failed", "context": {"validation_errors": [{"loc": ["body", "strings"], "field": "body.strings", "message": "Input should be a valid list", "type": "list_type", "input": "hello"}]}}}`
- **Vector dimension mismatch** (400): `VECTOR_DIMENSION_ERROR`, with
  `expected_dimension` and `actual_dimension` in `context`
- **Invalid configuration** (400): `INVALID_CONFIGURATION`, with
  `validation_errors` (setting -> reason) in `context`
- **Other errors** have a code that follows the status, for example
  `BAD_REQUEST` (400, `"Cannot learn from empty STM"`), `NOT_FOUND` (404,
  `"Pattern <pattern_id> not found"`) and `METHOD_NOT_ALLOWED` (405)

Common HTTP status codes:
- `400`: Bad Request - invalid configuration, vector dimension mismatch, empty STM
- `404`: Not Found - session, pattern or path not found
- `409`: Conflict - learning a retired pattern (`RETIRED_PATTERN`)
- `422`: Unprocessable Entity - the request body fails validation
- `500`: Internal Server Error - part of the request was applied (`DATA_CONSISTENCY_ERROR`), or an unexpected error
- `503`: Service Unavailable - a store could not answer (`STORAGE_ERROR`); safe to repeat

Every case, with examples: [Error Codes Reference](../reference/error-codes.md).

## Data Types

### ObservationData
- `strings`: List[str] - String symbols to observe
- `vectors`: List[List[float]] - Optional vectors of any dimension (one dimension per node)
- `emotives`: Dict[str, float] - Optional emotional values
- `metadata`: Dict[str, Any] - Optional contextual tags/attributes (stored as unique string lists)
- `unique_id`: Optional[str] - Tracking identifier

### Prediction Fields
- `name`: Pattern identifier (plain SHA1 hash)
- `type`: Prediction type (always "prototypical")
- `frequency`: Number of times pattern learned
- `matches`: Symbols matching observation (flat list)
- `missing`: Symbols in pattern but not observed (event-aligned with present)
- `extras`: Observed symbols not in pattern (event-aligned with STM)
- `anomalies`: Flat list of every deviating symbol — missing, then extras, then fuzzy-observed tokens
- `fuzzy_matches`: Fuzzy token matches with similarity scores (when fuzzy matching enabled)
- `past`: Events before first match
- `present`: All events from first to last match (complete events)
- `future`: Events after last match
- `evidence`: Proportion of pattern observed: `len(matches) / pattern_length` (0-1)
- `confidence`: Ratio of matches to present length: `len(matches) / total_present_length` (0-1)
- `similarity`: Overall pattern similarity (0-1)
- `snr`: Signal-to-noise ratio (-1 to 1)
- `fragmentation`: Pattern cohesion measure (0-n)
- `event_cohesion`: How much of each observed event sits together in one pattern event (0-1)
- `onset_alignment`: How early in the pattern the observed symbols occur (0-1)
- `entropy`: Shannon entropy of the pattern's symbols
- `normalized_entropy`: The pattern's entropy over the largest entropy the node's vocabulary allows (0-1)
- `global_normalized_entropy`: Entropy using global symbol probabilities
- `confluence`: How far the pattern is from a chance co-occurrence of its symbols, in bits (unbounded)
- `itfdf_similarity`: One minus the distance between the STM and `present`, the distance scaled by the pattern's share of the candidates' frequency (0-1)
- `tfidf_score`: TF-IDF pattern distinctiveness (0-~2.0)
- `potential`: Default ranking score: a weighted sum of eleven match terms (unbounded; higher is better)
- `good_odds`: Posterior log-odds of the pattern against chance, in bits: `log2(bayesian_prior) + bayesian_likelihood` (unbounded; above 0 beats chance)
- `bayesian_prior`: The pattern's share of every learn in the node: `frequency / total_pattern_frequencies` (0-1)
- `bayesian_likelihood`: Weight of evidence the observation gives for the pattern over chance, in bits (unbounded)
- `bayesian_posterior`: P(pattern|observation); with `chance_posterior`, sums to 1.0 over every candidate (0-1)
- `predictive_information`: The prediction's part of what the STM tells about the next event, in bits (unbounded; 0 with no future)
- `emotives`: Emotional/utility values (averaged from pattern)
- `weighted_similarity`: Known limitation: overstated for multi-symbol STMs (being fixed). Affinity-weighted similarity (null when disabled)
- `weighted_evidence`: Known limitation: overstated for multi-symbol STMs (being fixed). Affinity-weighted evidence (null when disabled)
- `weighted_confidence`: Known limitation: overstated for multi-symbol STMs (being fixed). Affinity-weighted confidence (null when disabled)
- `weighted_snr`: Known limitation: overstated for multi-symbol STMs (being fixed). Affinity-weighted SNR (null when disabled)

Formulas, ranges and what each metric is for: [Prediction Object Reference](../reference/prediction-object.md).

### Ensemble Fields (beside the predictions)
- `future_potentials`: The probability of each next event the candidates propose, most probable first. Each entry:
  - `next_event`: The event, a list of symbols
  - `probability`: The probability that this event comes next (the entries and `ends_here` sum to 1.0)
  - `supporting_patterns`: Number of candidates whose next event this is
- `ends_here`: The probability that no event follows (0-1): the share of the candidates' weight held by patterns that end where the observation ends. `null` when there is no candidate
- `chance_posterior`: The probability that no learned pattern explains the STM better than chance (0-1). `1.0` when nothing matched, `null` when no prediction was computed

All three are computed over every candidate above the recall threshold, not only the returned predictions.

## Reading the Scores

The numbers below are from the example response above: `login` and `browse` observed, against three learned patterns.

| Pattern (times learned) | Match | `potential` | `good_odds` | `bayesian_posterior` | Next event |
|---|---|---|---|---|---|
| `login, browse, checkout` (5) | both symbols | 17.20 | 2.34 bits | 0.555 | `checkout` |
| `login, browse, logout` (3) | both symbols | 16.85 | 1.61 bits | 0.333 | `logout` |
| `login, reset_password, logout` (2) | `login` only; `browse` is an extra | 8.11 | -5.13 bits | 0.003 | `reset_password` |

### Which prediction first: `potential`

Predictions arrive ranked by `potential`, a weighted sum of eleven terms: how alike the observation and the matched part of the pattern are, whether the newest event is explained, how recent the matches are, how much is missing or extra, how broken up the match is, and how often the pattern was learned.

- The first two patterns match identically. They differ only in frequency, which enters with its default weight as `0.680 * ln(frequency)`: 5 learns against 3 is worth 0.35.
- The third matches one symbol of two and leaves the newest event unexplained. That costs 9 points.

A session can replace the weights with `potential_weights`; see [Setting Your Own Weights](../research/potential-function.md#setting-your-own-weights).

### What comes next: `future_potentials`

```json
"future_potentials": [
  {"next_event": ["checkout"], "probability": 0.5859, "supporting_patterns": 1},
  {"next_event": ["logout"], "probability": 0.414, "supporting_patterns": 1},
  {"next_event": ["reset_password"], "probability": 0.0001, "supporting_patterns": 1}
]
```

Each candidate votes with weight `e^potential`: for its next event, or for `ends_here` when its pattern has ended. Each sum is divided by the total. Patterns that agree on the next event add up, so the list answers "what comes next" better than the top prediction alone, and `probability` is a usable confidence: a difference of 1.0 in `potential` is a factor of `e` in weight.

**Best Practice**: Read the next event from `future_potentials[0]`, and use its `probability` to decide whether to act on it.

### Nothing follows: `ends_here`

`ends_here` (0.0 here, since all three patterns go on) is the probability that no event follows: the share of the weight held by patterns that end where the observation ends. With the probabilities above it adds up to 1. When it is larger than the top `probability`, the patterns that fit the observation have nothing left to propose.

### How sure, in bits: `good_odds`

`good_odds` says how many times more probable the observation is under the pattern than under chance, as a base-2 logarithm, counting how often the pattern was learned. Above 0 the pattern beats chance. Here the first pattern is at 2.34 bits (about 5 to 1 in its favour) and the third at -5.13 bits (35 to 1 against).

`bayesian_posterior` turns those odds into probabilities over the candidates and chance together: 0.555, 0.333 and 0.003, with 0.109 left for chance.

### "I don't know": `chance_posterior`

`chance_posterior` (0.109 here) is the probability that none of the learned patterns explains the observation better than chance. When nothing matches, `predictions` is empty and `chance_posterior` is 1.0. When something matches weakly, predictions come back with a `chance_posterior` near 1.0: treat that the same way.

### How much the observation tells: `predictive_information`

In bits. The values of a request add up to the information the STM carries about the next event, measured against chance: 1.063 + 0.544 - 0.001 = 1.606 bits here. A context that pins the next event down to one rare event carries many bits; one that leaves several common events open carries few. A prediction with no `future` has 0.

### Decision-Making Guidelines

1. **Primary Ranking**: Predictions are sorted by `potential` (descending) by default
2. **Next Event**: Take it from `future_potentials`, with `probability` as the confidence
3. **Abstaining**: Decline to answer when `chance_posterior` is high or the top `probability` is low. When `ends_here` exceeds the top `probability`, the answer is that nothing follows
4. **Explaining a Score**: `good_odds`, `bayesian_prior` and `bayesian_likelihood` break a match into how often the pattern was learned and how strongly the observation supports it, in bits

For the formulas and what each metric is for, see the [Prediction Object Reference](../reference/prediction-object.md).

## Notes

1. **Pattern Naming**: Pattern names are plain SHA1 hashes of pattern data (the `PTRN|` prefix only appears in display/repr output)
2. **Minimum Prediction Requirement**: STM must contain at least 1 string to generate predictions (single-symbol uses optimized fast path)
3. **Sorting**: Symbols within events are sorted alphabetically when the node's `sort_symbols` is true (default)
4. **Auto-Learning**: Triggers when STM reaches the session's `max_pattern_length` (if > 0)
5. **Recall Threshold**: Controls pattern matching sensitivity. Must be greater than 0.0 (a threshold of 0 accepts every pattern regardless of similarity and is rejected); values near 0 are very permissive, 1.0 means exact matches only
6. **Dynamic Calculation**: Predictive information is calculated at prediction time using ensemble statistics