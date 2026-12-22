# Configuration API

Update session-specific configuration to customize KATO's behavior per session.

## Overview

Session configuration allows dynamic runtime adjustment of:
- Pattern matching thresholds
- Learning parameters
- Processing modes
- Filter pipeline settings

Configuration is **per-session**, meaning each session can have different behavior while sharing learned patterns (LTM) via `node_id`.

## Endpoints

### Update Session Configuration

Update configuration parameters for a specific session.

```http
POST /sessions/{session_id}/config
```

**Request Body**:

```json
{
  "config": {
    "recall_threshold": 0.5,
    "max_predictions": 100,
    "use_token_matching": true,
    "max_pattern_length": 10,
    "stm_mode": "CLEAR",
    "persistence": 5
  }
}
```

**Response** (`200 OK`):

```json
{
  "status": "okay",
  "message": "Configuration updated",
  "session_id": "session-abc123..."
}
```

A key that is not a session setting (a typo, an identity field such as
`node_id`, anything else) is a `400 INVALID_CONFIGURATION` naming it in
`error.context.validation_errors`, with the setting it most resembles:
`{"recal_threshold": 0.5}` answers `"recal_threshold": "Not a session setting;
did you mean recall_threshold?"`. Nothing of a refused request is applied.
Session creation refuses such a key the same way.

**Errors**:

- `404 Not Found`: Session not found
- `400 Bad Request`: a configuration value outside its permitted range, or a
  key that is not a session setting: `sort_symbols`, `sort`, `vector_event_mode`
  and `vector_search_limit` (node values, set with
  [node-config](../../users/api-reference.md#node-configuration)), `indexer_type`
  (not a setting: a node stores its vectors in its Qdrant collection and matches
  them by nearest-neighbour search) and `enable_filter_metrics` (a server
  setting, `ENABLE_FILTER_METRICS`). `validation_errors` names each key and
  where it is set.
- `503 Service Unavailable`: the session could not be saved; retry

**Example**:

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/config \
  -H "Content-Type: application/json" \
  -d '{
    "config": {
      "recall_threshold": 0.7,
      "max_predictions": 50
    }
  }'
```

---

### Get Session Configuration

Retrieve the effective configuration for a session, showing all configurable parameters with their current values (session overrides merged with system defaults).

```http
GET /sessions/{session_id}/config
```

**Response** (`200 OK`):

```json
{
  "session_id": "session-abc123...",
  "config": {
    "max_pattern_length": 0,
    "persistence": 5,
    "recall_threshold": 0.6,
    "stm_mode": "CLEAR",
    "return_vector_search_results": false,
    "max_predictions": 100,
    "process_predictions": true,
    "use_token_matching": true,
    "fuzzy_token_threshold": 0.0,
    "rank_sort_algo": "potential",
    "filter_pipeline": [],
    "jaccard_threshold": 0.3,
    "jaccard_min_overlap": 2,
    "minhash_threshold": 0.7,
    "minhash_bands": 20,
    "minhash_rows": 5,
    "minhash_num_hashes": 100,
    "bloom_false_positive_rate": 0.01,
    "max_candidates_per_stage": 100000
  }
}
```

`persistence` is the session's own value when it set one, otherwise its node's
`max_persistence`.

**Errors**:

- `404 Not Found`: Session not found or expired

**Example**:

```bash
curl http://localhost:8000/sessions/$SESSION_ID/config
```

**Use Cases**:
- View effective configuration (session overrides + defaults)
- Verify configuration updates applied correctly
- Debug configuration issues
- Export session configuration for replication

**Note**: This endpoint returns ALL configurable parameters, even if not explicitly set in the session. Values shown are the effective values used by the processor (session override if set, otherwise system default).

---

## Configuration Parameters

### Learning Configuration

| Parameter | Type | Range | Default | Description |
|-----------|------|-------|---------|-------------|
| `max_pattern_length` | integer | 0+ | 0 | Auto-learn when STM reaches this length (0=manual) |
| `persistence` | integer | 1-100 | the node maximum | How many of each pattern's newest stored emotive entries this session's predictions average, capped at the node maximum (`POST /sessions/{session_id}/node-config`, default 5). Unset, the session reports the node maximum. Does not change what a learn stores |
| `recall_threshold` | float | >0.0-1.0 | 0.1 | Pattern matching sensitivity |
| `stm_mode` | string | CLEAR\|ROLLING | CLEAR | STM mode after auto-learning |

### Processing Configuration

| Parameter | Type | Range | Default | Description |
|-----------|------|-------|---------|-------------|
| `return_vector_search_results` | boolean | true\|false | false | Include vector search diagnostics in observation responses |
| `max_predictions` | integer | 1-10000 | 100 | Maximum predictions to return |
| `use_token_matching` | boolean | true\|false | true | Token-level (true) vs character-level (false). Selects the algorithm only; character-level matching belongs on a node with `sort_symbols` false |
| `fuzzy_token_threshold` | float | 0.0-1.0 | 0.0 | Fuzzy token matching threshold (0.0=disabled) |
| `process_predictions` | boolean | true\|false | true | Whether to process predictions |
| `rank_sort_algo` | string | See [Session Config](../session-configuration.md#prediction-ranking) | potential | Prediction ranking metric |
| `potential_weights` | list of 11 numbers | See [Session Config](../session-configuration.md#potential-weights) | the fitted weights | The weights of `potential`'s eleven terms |

### Filter Pipeline Configuration

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `filter_pipeline` | array[string] | [] | Ordered filter stages |
| `jaccard_threshold` | float | 0.3 | Minimum Jaccard similarity |
| `jaccard_min_overlap` | integer | 2 | Minimum token overlap count |
| `minhash_threshold` | float | 0.7 | LSH Jaccard threshold |
| `minhash_bands` | integer | 20 | Number of LSH bands (higher = faster) |
| `minhash_rows` | integer | 5 | Rows per LSH band (bands × rows = num_hashes) |
| `minhash_num_hashes` | integer | 100 | Total MinHash signature size |
| `bloom_false_positive_rate` | float | 0.01 | Bloom filter FPR |
| `max_candidates_per_stage` | integer | 100000 | Safety limit per filter stage |

Filter timing and counts are logged when the server setting `ENABLE_FILTER_METRICS` is true (the default).

### Node Configuration

`max_persistence`, `sort_symbols`, `vector_event_mode` and `vector_search_limit`
shape what a node stores, so they are set per node with
`POST /sessions/{session_id}/node-config` and every session of the node uses
them. See [Node Configuration](../../users/api-reference.md#node-configuration)
and [Vector modes](../../users/vector-modes.md).

**See**: [../session-configuration.md](../session-configuration.md) for complete reference.

---

## Configuration at Session Creation

Set configuration when creating a session:

```bash
curl -X POST http://localhost:8000/sessions \
  -H "Content-Type: application/json" \
  -d '{
    "node_id": "user_alice",
    "config": {
      "recall_threshold": 0.5,
      "max_pattern_length": 5,
      "use_token_matching": true,
      "rank_sort_algo": "similarity"
    }
  }'
```

**Response** (showing effective configuration with all parameters):

```json
{
  "session_id": "session-abc123...",
  "node_id": "user_alice",
  "session_config": {
    "max_pattern_length": 5,
    "persistence": 5,
    "recall_threshold": 0.5,
    "stm_mode": "CLEAR",
    "max_predictions": 100,
    "process_predictions": true,
    "use_token_matching": true,
    "fuzzy_token_threshold": 0.0,
    "rank_sort_algo": "similarity",
    "filter_pipeline": [],
    "jaccard_threshold": 0.3,
    "jaccard_min_overlap": 2,
    "minhash_threshold": 0.7,
    "minhash_bands": 20,
    "minhash_rows": 5,
    "minhash_num_hashes": 100,
    "bloom_false_positive_rate": 0.01,
    "max_candidates_per_stage": 100000
  }
}
```

**Note**: The response includes all configuration parameters with effective values (session overrides + defaults).

---

## Matching Mode and Symbol Order

`use_token_matching` is a session setting and selects the matching algorithm
only. Symbol order is the node's `sort_symbols`:

- **Token-level matching** (`use_token_matching: true`, the default) compares
  sorted symbols: use it on a node with `sort_symbols` true, the default.
- **Character-level matching** (`use_token_matching: false`) compares events as
  observed: use it on a node that sets `sort_symbols` false.

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/node-config \
  -H "Content-Type: application/json" \
  -d '{"sort_symbols": false}'
```

---

## Configuration Examples

### High-Precision Mode

For applications requiring exact matches:

```json
{
  "config": {
    "recall_threshold": 0.9,
    "use_token_matching": true,
    "rank_sort_algo": "similarity",
    "max_predictions": 10,
    "filter_pipeline": []
  }
}
```

**Use Cases**:
- Security pattern matching
- Exact sequence detection
- High-confidence predictions

### Exploratory Mode

For discovering patterns with loose matching:

```json
{
  "config": {
    "recall_threshold": 0.1,
    "max_predictions": 1000,
    "use_token_matching": false,
    "rank_sort_algo": "potential",
    "filter_pipeline": ["rapidfuzz"]
  }
}
```

**Use Cases**:
- Pattern discovery
- Research and analysis
- Exploring large datasets

### Auto-Learning Mode

For continuous learning from streaming data:

```json
{
  "config": {
    "max_pattern_length": 10,
    "stm_mode": "ROLLING",
    "recall_threshold": 0.3,
    "rank_sort_algo": "evidence",
    "max_predictions": 100
  }
}
```

**Use Cases**:
- Real-time learning
- Streaming data processing
- Sliding window patterns

### Document Analysis Mode

For character-level similarity on text chunks, on a node that sets
`sort_symbols` false:

```json
{
  "config": {
    "use_token_matching": false,
    "recall_threshold": 0.5,
    "max_predictions": 100,
    "rank_sort_algo": "potential"
  }
}
```

**Use Cases**:
- Document similarity
- Natural language processing
- Fuzzy text matching

### Large-Scale Mode

For millions of patterns with scalable filtering:

```json
{
  "config": {
    "filter_pipeline": ["minhash", "bloom", "rapidfuzz"],
    "minhash_threshold": 0.7,
    "minhash_bands": 20,
    "minhash_rows": 5,
    "recall_threshold": 0.3,
    "max_predictions": 100,
    "rank_sort_algo": "potential"
  }
}
```

**Use Cases**:
- Millions of learned patterns
- High-throughput prediction systems
- Scalable similarity search

### Fuzzy Matching Mode

For handling typos and misspellings in user input:

```json
{
  "config": {
    "fuzzy_token_threshold": 0.85,
    "use_token_matching": true,
    "recall_threshold": 0.3,
    "max_predictions": 100,
    "rank_sort_algo": "potential"
  }
}
```

**Use Cases**:
- User input validation with typo tolerance
- OCR text processing with recognition errors
- Search systems with spelling mistake tolerance
- Data quality monitoring and cleaning

**Example**:

```bash
# Create session with fuzzy matching enabled
SESSION_ID=$(curl -s -X POST http://localhost:8000/sessions \
  -H "Content-Type: application/json" \
  -d '{
    "node_id": "fuzzy_user",
    "config": {"fuzzy_token_threshold": 0.85}
  }' | jq -r '.session_id')

# Learn correct spellings
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -d '{"strings": ["apple", "banana", "cherry"]}'
curl -X POST http://localhost:8000/sessions/$SESSION_ID/learn

# Query with typos - still matches!
curl -X POST http://localhost:8000/sessions/$SESSION_ID/clear-stm
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -d '{"strings": ["apple", "bannana", "chery"]}'  # Typos!

# Get predictions - check fuzzy_matches field for fuzzy matches
curl http://localhost:8000/sessions/$SESSION_ID/predictions | jq '.[0].fuzzy_matches'
# Output: [{"observed": "bannana", "expected": "banana", "similarity": 0.93}, ...]
# The observed tokens also appear in .anomalies: ["bannana", "chery"]
```

**Recommended Thresholds**:
- `0.80`: Moderate tolerance (1-2 character errors)
- `0.85`: **Recommended** - balanced fuzzy matching
- `0.90`: Conservative (single character variations)
- `0.95`: Very strict (minimal fuzzy matching)

---

## Dynamic Configuration Updates

Update configuration mid-session:

```bash
# Start with default config
SESSION_ID=$(curl -X POST http://localhost:8000/sessions \
  -d '{"node_id": "user_alice"}' | jq -r '.session_id')

# Process some observations
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe-sequence \
  -d '{"observations": [...]}'

# Update config for stricter matching
curl -X POST http://localhost:8000/sessions/$SESSION_ID/config \
  -d '{"config": {"recall_threshold": 0.8}}'

# Future predictions use new threshold
curl http://localhost:8000/sessions/$SESSION_ID/predictions
```

---

## Validation

KATO validates all configuration parameters:

| Parameter | Validation | Error |
|-----------|------------|-------|
| `recall_threshold` | 0.0 < x ≤ 1.0 | Invalid recall_threshold |
| `persistence` | 1 ≤ x ≤ 100 | Invalid persistence |
| `max_pattern_length` | x ≥ 0 | Invalid max_pattern_length |
| `max_predictions` | 1 ≤ x ≤ 10000 | Invalid max_predictions |

**Example Error**:

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/config \
  -d '{"config": {"recall_threshold": 1.5}}'

# Error: Invalid recall_threshold: 1.5 (must be >0.0-1.0)
```

---

## Best Practices

### 1. Choose Matching Mode Appropriately

```python
# Token-level: Discrete events, exact matching (node sort_symbols: True, the default)
{"use_token_matching": True}

# Character-level: Text similarity, fuzzy matching (node sort_symbols: False)
{"use_token_matching": False}
```

### 2. Tune recall_threshold for Use Case

```python
# Permissive (more predictions, lower quality)
{"recall_threshold": 0.1}

# Balanced (default)
{"recall_threshold": 0.3}

# Strict (fewer predictions, higher quality)
{"recall_threshold": 0.8}
```

### 3. Set max_predictions for Performance

```python
# Fast response, top predictions only
{"max_predictions": 10}

# Moderate
{"max_predictions": 100}

# Comprehensive analysis
{"max_predictions": 1000}
```

### 4. Use persistence for Emotive Windows

```python
# Short-term emotives
{"persistence": 2}

# Medium-term (the default node maximum, 5)
{"persistence": 5}

# Long-term history (needs a node maximum of 100)
{"persistence": 100}
```

A session's `persistence` (1-100) sets how many of each pattern's newest stored emotive entries its predictions average: min(session `persistence`, node maximum). It does not change what is stored. Sessions that do not set it read and report the node maximum, and a value at or above the maximum reads the maximum.

The node maximum is how many entries each pattern of the node keeps: every learn trims the stored window to it, whatever the learning session's `persistence`. It is 5 unless the node sets its own with `POST /sessions/{session_id}/node-config` `{"max_persistence": N}` (1-100; `null` resets it to 5). It is stored in ClickHouse (`kato.node_config`), and `clear-all` keeps it. It applies to every session of the node_id and can be raised or lowered at any time without clearing the node: reads follow it at once, each later learn of a pattern trims to it, and stored windows are not rewritten. See the [API reference](../../users/api-reference.md#node-configuration).

---

## See Also

- [Session Configuration Reference](../session-configuration.md) - Complete parameter documentation
- [Session Management API](sessions.md) - Create and manage sessions
- [Pattern Matching Research](../../research/pattern-matching.md) - Matching algorithms
- [Filter Pipeline Configuration](../../research/pattern-matching.md#filter-pipeline)
