# KATO Configuration Guide

Complete reference for all KATO configuration options and environment variables.

## Table of Contents
- [Environment Variables Overview](#environment-variables-overview)
- [Core Configuration](#core-configuration)
- [Database Configuration](#database-configuration)
- [Session and Node Values](#session-and-node-values)
- [Learning Configuration](#learning-configuration)
- [Processing Configuration](#processing-configuration)
- [Node Configuration](#node-configuration)
- [Performance Configuration](#performance-configuration)
- [API Configuration](#api-configuration)
- [Logging Configuration](#logging-configuration)
- [Session Configuration](#session-configuration)
- [Environment & Deployment](#environment--deployment)
- [Docker Compose Examples](#docker compose-configuration-examples)
- [Configuration Profiles](#configuration-profiles)
- [Runtime Configuration Updates](#runtime-configuration-updates)
- [Best Practices](#configuration-best-practices)
- [Troubleshooting](#troubleshooting-configuration-issues)

## Environment Variables Overview

KATO uses environment variables for configuration. These can be set in:
- Docker Compose files
- Shell environment
- `.env` files
- Container runtime parameters
- Configuration files (JSON/YAML via KATO_CONFIG_FILE)

## Core Configuration

### SERVICE_NAME
- **Type**: String
- **Default**: `kato`
- **Description**: Service name identifier, used as the base processor id and in logs
- **Example**: `kato`, `kato-production`

**Processor identity**: there is no `PROCESSOR_ID` or `PROCESSOR_NAME`
environment variable. A processor's id is the session's `node_id`, supplied per
request; database isolation follows from that, not from configuration.

## Database Configuration

### CLICKHOUSE_HOST
- **Type**: String
- **Default**: `localhost`
- **Description**: ClickHouse database host for pattern storage
- **Example**: `kato-clickhouse`, `192.168.1.100`

### CLICKHOUSE_PORT
- **Type**: Integer
- **Default**: `8123`
- **Range**: `1` to `65535`
- **Description**: ClickHouse HTTP port
- **Example**: `8123`

### CLICKHOUSE_DB
- **Type**: String
- **Default**: `kato`
- **Description**: ClickHouse database name
- **Example**: `kato`, `kato_production`

### QDRANT_HOST
- **Type**: String
- **Default**: `localhost`
- **Description**: Qdrant vector database host
- **Example**: `qdrant`, `192.168.1.100`

### QDRANT_PORT
- **Type**: Integer
- **Default**: `6333`
- **Range**: `1` to `65535`
- **Description**: Qdrant vector database HTTP port
- **Example**: `6333`

### QDRANT_GRPC_PORT
- **Type**: Integer
- **Default**: `6334`
- **Range**: `1` to `65535`
- **Description**: Qdrant vector database gRPC port
- **Example**: `6334`
- **Notes**: Used for high-performance vector operations

### REDIS_HOST
- **Type**: String
- **Default**: `None` (optional)
- **Description**: Redis host for caching and session storage
- **Example**: `redis`, `localhost`, `192.168.1.101`

### REDIS_PORT
- **Type**: Integer
- **Default**: `6379`
- **Range**: `1` to `65535`
- **Description**: Redis port number
- **Example**: `6379`

### REDIS_ENABLED
- **Type**: Boolean
- **Default**: `false`
- **Description**: Enable Redis caching layer
- **Options**: `true`, `false`
- **Notes**: Improves performance for frequently accessed patterns

### REDIS_URL
- **Type**: String (Redis connection URL)
- **Default**: Constructed from REDIS_HOST and REDIS_PORT
- **Description**: Full Redis connection URL (alternative to HOST/PORT)
- **Example**: `redis://redis:6379`, `redis://localhost:6379/0`
- **Notes**: Used in docker compose for session management

## Session and Node Values

The settings in the next three sections are not environment variables. How a
session learns and predicts is set per session, at creation
(`POST /sessions` with `config`) or with `POST /sessions/{session_id}/config`;
the defaults below apply to a session that sets nothing. What a node stores is
set per node with `POST /sessions/{session_id}/node-config` and shared by every
session of the node. KATO refuses to start when one of these variables is set,
as an environment variable or in a `KATO_CONFIG_FILE` `learning` or
`processing` section: `MAX_PATTERN_LENGTH`, `STM_MODE`, `RECALL_THRESHOLD`,
`MAX_PREDICTIONS`, `PROCESS_PREDICTIONS`, `RANK_SORT_ALGO`,
`KATO_USE_TOKEN_MATCHING` (or `USE_TOKEN_MATCHING`),
`KATO_FUZZY_TOKEN_THRESHOLD` (or `FUZZY_TOKEN_THRESHOLD`), `PERSISTENCE`,
`SORT_SYMBOLS`, `INDEXER_TYPE` and `KATO_VECTOR_DIM`. The error names each one and where it is set:

```
These are not server settings. Unset them to start KATO: RECALL_THRESHOLD (set per session: recall_threshold in POST /sessions or POST /sessions/{session_id}/config); ...
```

## Learning Configuration

Session settings.

### max_pattern_length
- **Type**: Integer
- **Default**: `0`
- **Range**: `0` to unlimited
- **Description**: Auto-learn after N observations (0 = manual learning only)
- **Example**: `0` (manual), `10` (auto-learn after 10), `50`
- **Notes**: When reached, triggers automatic pattern learning. STM behavior depends on `stm_mode`

### stm_mode
- **Type**: String (Literal)
- **Default**: `CLEAR`
- **Options**: `CLEAR`, `ROLLING`
- **Description**: Short-term memory mode after auto-learning
- **Example**: `CLEAR`, `ROLLING`
- **Notes**: 
  - `CLEAR`: Traditional behavior - STM completely cleared after auto-learn
  - `ROLLING`: STM maintained as sliding window for continuous learning

**`stm_mode` Behavior Details:**
- **CLEAR Mode**: When `max_pattern_length` is reached, the pattern is learned and STM is emptied
- **ROLLING Mode**: When `max_pattern_length` is reached, the pattern is learned but STM is maintained as a sliding window of size (`max_pattern_length` - 1), enabling continuous learning of overlapping patterns

### persistence
A session's read window for emotives. The window each pattern stores is the
node's `max_persistence` (see [Node Configuration](#node-configuration)).

**How the emotives window works:**
- Each pattern keeps a window of emotive entries, one per observation that carried emotives
- Each learn trims the window to the node maximum: the node's own `max_persistence` (`POST /sessions/{session_id}/node-config`, 1-100), or 5 when the node has none. The learning session's `persistence` does not change what is stored
- When a pattern is re-learned with new emotive values, oldest values drop off
- A session's `persistence` limits how many of the newest stored entries its predictions average: min(session `persistence`, node maximum). A session that has not set its own adopts and reports the node maximum
- The node maximum can be raised or lowered without clearing the node; reads follow it at once, each later learn trims to it, and stored windows are not rewritten. It is stored in ClickHouse (`kato.node_config`), and `clear-all` keeps it

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/node-config \
  -H "Content-Type: application/json" \
  -d '{"max_persistence": 10}'
```

**Choosing a window (node maximum, or a session's read window):**
- **Low values (1-5)**: Fast adaptation, quick forgetting of old emotives
- **Medium values (5-10)**: Balanced memory and adaptation (default range)
- **High values (10-20)**: Longer memory, slower adaptation to changes
- **Very high (20+)**: Extended historical context, resistant to change

### recall_threshold
- **Type**: Float
- **Default**: `0.1`
- **Range**: greater than `0.0`, up to `1.0` (`0.0` is refused)
- **Description**: Pattern matching sensitivity threshold
- **Examples**:
  - `0.01-0.1`: Very permissive (include most partial matches)
  - `0.3`: Permissive
  - `0.5`: Moderate filtering
  - `0.7`: Strict
  - `0.9`: Very strict
  - `1.0`: Exact matches only
- **Notes**:
  - Acts as rough filter, not exact decimal precision
  - **Avoid exact boundaries**: Similarity scores may vary slightly depending on whether RapidFuzz is installed
    - With RapidFuzz (faster): Character-level Levenshtein distance on joined strings
    - Without RapidFuzz (fallback): Token-level matching on list elements
    - Typical difference: < 0.03 (e.g., 0.5714 vs 0.6000)
    - **Recommendation**: Use thresholds with safety margins (e.g., 0.5 instead of 0.6) to ensure consistent behavior

## Processing Configuration

Session settings. The vector indexer is not configurable: a node stores its
vectors in its Qdrant collection and matches them by nearest-neighbour search.

### max_predictions
- **Type**: Integer
- **Default**: `100`
- **Range**: `1` to `10000`
- **Description**: Maximum number of predictions to return
- **Example**: `10`, `50`, `100`, `1000`
- **Notes**: Limits response payload size

### process_predictions
- **Type**: Boolean
- **Default**: `true`
- **Description**: Enable prediction processing
- **Options**: `true`, `false`
- **Notes**: Can be disabled for observation-only mode

### use_token_matching
- **Type**: Boolean
- **Default**: `true`
- **Description**: Use token-level (vs character-level) pattern matching
- **Options**:
  - `true` (default): Token-level matching - EXACT difflib compatibility, 9x speedup
  - `false`: Character-level matching - 75x speedup, ~0.03 score difference
- **Performance Trade-off**:
  - Token-level: correct for tokenized text, exact similarity requirements
  - Character-level: document chunks only, where fuzzy matching is acceptable
- **Notes**:
  - It selects the matching algorithm only. Character-level matching compares
    events as observed, so it belongs on a node that sets `sort_symbols` false

### fuzzy_token_threshold
- **Type**: Float
- **Default**: `0.0`
- **Range**: `0.0` to `1.0`
- **Description**: Fuzzy token matching threshold (`0.0` disables fuzzy matching)

### rank_sort_algo
- **Type**: String
- **Default**: `potential`
- **Description**: Metric to use for ranking predictions
- **Options**: every numeric metric of a prediction
  - `potential`: Weighted sum of eleven match terms (default)
  - `good_odds`: Posterior log-odds of the pattern against chance, in bits
  - `similarity`: Base pattern similarity score
  - `evidence`: Proportion of pattern observed
  - `confidence`: Match quality in current context
  - `snr`: Signal-to-noise ratio
  - `frequency`: Pattern occurrence count
  - `fragmentation`: Pattern cohesion measure
  - `bayesian_posterior`, `bayesian_prior`, `bayesian_likelihood`: Probability of the pattern, its share of the node's learns, and the weight of evidence for it
  - `predictive_information`: The prediction's part of the information about the next event
  - `confluence`: How far the pattern is from a chance co-occurrence
  - `entropy`, `normalized_entropy`, `global_normalized_entropy`: Information content of the pattern
  - `tfidf_score`, `itfdf_similarity`: TF-IDF measures
  - `event_cohesion`, `onset_alignment`: Position of the observation in the pattern
  - `weighted_similarity`, `weighted_evidence`, `weighted_confidence`, `weighted_snr`: Affinity-weighted metrics (need `affinity_emotive`). Known limitation: overstated for multi-symbol STMs (being fixed)
- **Example**: `potential`, `good_odds`, `similarity`
- **Notes**:
  - Controls how predictions are sorted in the response: highest value first, equal values by pattern name
  - Can be changed at runtime via `/sessions/{session_id}/config` endpoint
  - Different metrics optimize for different use cases (match quality vs predictive power vs frequency)
  - What each metric measures and how it performs as a ranking key: [Prediction Object Reference](../reference/prediction-object.md#metrics-at-a-glance)

### potential_weights
- **Type**: List of eleven finite numbers
- **Default**: unset (the fitted weights)
- **Description**: The weights of the eleven terms of `potential`, for this session. They also shape `future_potentials`, `ends_here` and `predictive_information`, whatever `rank_sort_algo` is
- **Notes**:
  - Can be changed at runtime via `/sessions/{session_id}/config`; `null` restores the fitted weights
  - Changes no learned pattern and no other session of the node
  - Order of the terms and valid values: [Session Configuration](../reference/session-configuration.md#potential-weights). How to choose weights: [Setting Your Own Weights](../research/potential-function.md#setting-your-own-weights)

## Node Configuration

What a node stores, set through any of its sessions with
`POST /sessions/{session_id}/node-config` and read with
`GET /sessions/{session_id}/node-config`. Every session of the node uses these
values. Only the fields sent change, and `null` resets a field to its default.
The response gives the four values and `sources` (per field, `"node"` or
`"default"`). They are stored in ClickHouse `kato.node_config`, and `clear-all`
keeps them.

| Field | Default | Description |
|-------|---------|-------------|
| `max_persistence` | `5` | 1-100. How many emotive entries each pattern keeps |
| `sort_symbols` | `true` | Sort symbols alphabetically within each event. A node used with character-level matching sets `false` |
| `vector_event_mode` | `neighbors_plus_self` | Or `self_only`: the symbols of a vector event |
| `vector_search_limit` | `3` | 1-100. Nearest stored vectors per vector event |

`sort_symbols`, `vector_event_mode` and `vector_search_limit` decide the
symbols of each event, which are part of a learned pattern's name. A change
applies to later observations: the same events learned afterwards become a new
pattern, and patterns learned before keep theirs.

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/node-config \
  -H "Content-Type: application/json" \
  -d '{"sort_symbols": false}'
```

## Performance Configuration

### ENABLE_FILTER_METRICS
- **Type**: Boolean
- **Default**: `true`
- **Description**: Log the filter pipeline's per-stage timing and candidate counts (debug log)

### USE_FAST_MATCHING / KATO_USE_FAST_MATCHING
- **Type**: Boolean
- **Default**: `true`
- **Description**: Use optimized fast matching algorithms
- **Options**: `true`, `false`
- **Notes**: Significantly improves pattern matching speed

### MINHASH_HASH_FUNC
- **Type**: String
- **Default**: `sha1`
- **Options**: `sha1`, `xxhash`
- **Description**: Hash function used for MinHash signatures
- **Notes**: `xxhash` is faster but changes the signatures — existing patterns
  must be reindexed. Falls back to SHA-1 with a warning if `xxhash` is not
  installed.

### CONNECTION_POOL_SIZE
- **Type**: Integer
- **Default**: `200`
- **Range**: `1` to `1000`
- **Description**: Maximum Redis connections **per worker**
- **Notes**: Total connections ≈ `CONNECTION_POOL_SIZE × KATO_WORKERS`

### REQUEST_TIMEOUT
- **Type**: Float
- **Default**: `30.0`
- **Range**: `1.0` to `300.0`
- **Description**: ClickHouse send/receive timeout in seconds
- **Notes**: Does not affect Qdrant or Redis, which have their own timeouts

### Batching

There is no batch-size variable. ClickHouse batching is server-side via
`async_insert` (`async_insert=1`, `wait_for_async_insert=0`), which batches
across all uvicorn workers; the client-side write buffer is deliberately
disabled because per-worker buffers orphaned rows across workers.

## API Configuration

The HTTP server is not configured through environment variables. Host, port and
worker count come from the `uvicorn` command line in the Dockerfile, CORS is
applied unconditionally with `allow_origins=["*"]`, the `/docs` and `/redoc`
endpoints are always enabled, and there is no request-size limit setting. There
are no `HOST`, `PORT`, `WORKERS`, `CORS_ENABLED`, `CORS_ORIGINS`,
`DOCS_ENABLED` or `MAX_REQUEST_SIZE` variables.

The two knobs that do exist are expanded by the Dockerfile `CMD`:

### KATO_WORKERS
- **Type**: Integer
- **Default**: `4`
- **Description**: Number of uvicorn worker processes
- **Notes**: Also read by `/concurrency` when reporting real capacity

### KATO_LIMIT_CONCURRENCY
- **Type**: Integer
- **Default**: `100`
- **Description**: Maximum concurrent connections per worker
- **Notes**: `/concurrency` reports total capacity as
  `KATO_LIMIT_CONCURRENCY × KATO_WORKERS`

## Logging Configuration

### LOG_LEVEL
- **Type**: String (enum)
- **Default**: `INFO`
- **Options**: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`
- **Description**: Controls logging verbosity
- **Notes**: Use `DEBUG` for development, `INFO` or `WARNING` for production

### LOG_FORMAT
- **Type**: String (enum)
- **Default**: `human`
- **Options**: `json`, `human`
- **Description**: Log output format
- **Notes**: Use `json` for log aggregation systems; JSON records include
  `trace_id` and `duration_ms`

### LOG_OUTPUT
- **Type**: String
- **Default**: `stdout`
- **Description**: Log output destination
- **Example**: `stdout`, `stderr`, `/var/log/kato.log`
- **Notes**: Defaults to stdout. Earlier versions logged to stderr through
  `logging.basicConfig`; set `LOG_OUTPUT=stderr` to restore that.

## Session Configuration

### SESSION_TTL
- **Type**: Integer
- **Default**: `3600`
- **Description**: Session time-to-live in seconds
- **Example**: `1800` (30 min), `3600` (1 hour), `7200` (2 hours)
- **Notes**: Controls how long user sessions remain active

### SESSION_AUTO_EXTEND
- **Type**: Boolean
- **Default**: `true`
- **Description**: Extend the session TTL on each access (sliding window)

### SESSION_COUNT_CACHE_TTL_SECONDS
- **Type**: Float
- **Default**: `5`
- **Description**: Cache TTL for the session-count endpoint

### METRICS_CACHE_TTL_SECONDS
- **Type**: Float
- **Default**: `5`
- **Description**: Cache TTL for the metrics endpoint

## Environment & Deployment

### ENVIRONMENT
- **Type**: String (enum)
- **Default**: `development`
- **Options**: `development`, `testing`, `production`
- **Description**: Deployment environment
- **Notes**: Affects default settings and behavior

### DEBUG
- **Type**: Boolean
- **Default**: `false` (true in development)
- **Description**: Enable debug mode
- **Options**: `true`, `false`
- **Notes**: Automatically true when ENVIRONMENT=development

### KATO_CONFIG_FILE
- **Type**: String (file path)
- **Default**: `None`
- **Description**: Path to configuration file (YAML or JSON)
- **Example**: `/etc/kato/config.yaml`, `./config.json`
- **Notes**: File settings are overridden by environment variables. A path
  that names no file, a file that cannot be parsed or is not one mapping of
  settings, and unknown keys cause startup to fail.

### KATO_ENV_FILE
- **Type**: String (file path)
- **Default**: `None`
- **Description**: Explicit `.env` file to load instead of the discovered one

### KATO_SKIP_DOTENV
- **Type**: String
- **Default**: unset
- **Description**: Set to `1` to disable `.env` loading entirely

### Vector Database Variables

Read by `kato/config/vectordb_config.py`: `KATO_VECTOR_DB_BACKEND`,
`KATO_SIMILARITY_METRIC`, `KATO_QUANTIZATION_ENABLED`,
`KATO_QUANTIZATION_TYPE`, and `KATO_VECTOR_CONFIG_FILE`
(a JSON/YAML file of vector settings). The vector configuration is the
defaults, then the file, then every vector variable that is set: the
environment wins where both set something, as for `KATO_CONFIG_FILE`, so a
file that tunes quantization or the metric need not repeat `QDRANT_HOST`.

KATO never starts on a vector configuration it cannot use, and never swaps
in defaults for one. It refuses to start, with an error naming the file and
the problem, when `KATO_VECTOR_CONFIG_FILE` names no file, when the file
cannot be parsed, is not one mapping of settings, or sets a key KATO does not
know, and when the configuration fails validation (for example a Qdrant port
outside 1–65535), whether it came from the file or the environment.

A node's vector dimension is not a setting: the first vector a node receives
sets it, from 1 to 65,536. KATO refuses to start while `KATO_VECTOR_DIM` is
set, or while a vector config file sets `index` or `vector_dim`. Every node's
Qdrant collection is created with HNSW `m=16`, `ef_construct=128` and
`full_scan_threshold=10000`.

Nothing ever read these either, so they also stop KATO at startup, named with
the reason: `KATO_GPU_ENABLED` and `KATO_GPU_DEVICES` (KATO does no GPU work;
Qdrant runs the vector searches), and a vector config file's `gpu`,
`connection_pool_size`, `enable_filtering`, `enable_payload`, `enable_async`,
`auto_create_collection` (a node's collection is always created with its
first vector), `qdrant.grpc_port` (the gRPC port is `QDRANT_GRPC_PORT`),
`qdrant.collection_name` (each node has its own collection, `vectors_<kb_id>`)
and `qdrant.vector_size` (the first vector sets the dimension).

## Docker Compose Configuration Examples

### Primary Instance (Manual Learning)
```yaml
environment:
  - SERVICE_NAME=kato-primary
  - CLICKHOUSE_HOST=kato-clickhouse
  - CLICKHOUSE_PORT=8123
  - CLICKHOUSE_DB=kato
  - QDRANT_HOST=qdrant
  - QDRANT_PORT=6333
  - REDIS_URL=redis://redis:6379
  - SESSION_TTL=3600
  - LOG_LEVEL=INFO
```

### Testing Instance (Debug Mode)
```yaml
environment:
  - SERVICE_NAME=kato-testing
  - CLICKHOUSE_HOST=kato-clickhouse
  - CLICKHOUSE_PORT=8123
  - CLICKHOUSE_DB=kato
  - QDRANT_HOST=qdrant
  - QDRANT_PORT=6333
  - REDIS_URL=redis://redis:6379
  - SESSION_TTL=1800
  - LOG_LEVEL=DEBUG
```

### Analytics Instance (Auto-Learning)
```yaml
environment:
  - SERVICE_NAME=kato-analytics
  - CLICKHOUSE_HOST=kato-clickhouse
  - CLICKHOUSE_PORT=8123
  - CLICKHOUSE_DB=kato
  - QDRANT_HOST=qdrant
  - QDRANT_PORT=6333
  - REDIS_URL=redis://redis:6379
  - SESSION_TTL=7200
  - LOG_LEVEL=INFO
```

The learning settings of each instance's clients go in their session configs,
for example `{"max_pattern_length": 50, "recall_threshold": 0.5, "max_predictions": 200}`
for the analytics instance's sessions. A longer emotives window is set on each
node, through any of its sessions:
```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/node-config \
  -H "Content-Type: application/json" \
  -d '{"max_persistence": 10}'
```

## Configuration Profiles

### Development Profile
```bash
export SERVICE_NAME=kato-dev
export ENVIRONMENT=development
export LOG_LEVEL=DEBUG
export LOG_FORMAT=human
```

### Production Profile
```bash
export SERVICE_NAME=kato-prod
export ENVIRONMENT=production
export LOG_LEVEL=WARNING
export LOG_FORMAT=json
export REDIS_ENABLED=true
```

### Testing Profile
```bash
export SERVICE_NAME=kato-test
export ENVIRONMENT=testing
export LOG_LEVEL=INFO
export KATO_USE_FAST_MATCHING=true
```

## Runtime Configuration Updates

Configuration can be updated at runtime using session-based endpoints:

### Updatable Parameters
- `recall_threshold` - Pattern matching sensitivity
- `max_predictions` - Maximum number of predictions returned
- `persistence` - How many of each pattern's newest emotive entries the session's predictions average (capped at the node maximum, set per node with `POST /sessions/{session_id}/node-config`)
- `stm_mode` - Short-term memory mode (CLEAR/ROLLING)
- `process_predictions` - Enable/disable prediction processing
- `rank_sort_algo` - Prediction ranking metric
- `potential_weights` - Weights of the eleven terms of `potential`
- `use_token_matching` - Pattern matching mode (token vs character level)
- `fuzzy_token_threshold` - Fuzzy token matching threshold
- `affinity_emotive` - Emotive used for affinity-weighted matching (session-only; there is no `AFFINITY_EMOTIVE` environment variable)

### Example Update Request
```bash
curl -X POST http://localhost:8000/sessions/{session_id}/config \
  -H "Content-Type: application/json" \
  -d '{
    "config": {
      "recall_threshold": 0.5,
      "max_predictions": 50,
      "persistence": 10,
      "rank_sort_algo": "similarity"
    }
  }'
```

**Note**: Configuration changes only affect the specific session. Each session maintains independent configuration. Node values (`max_persistence`, `sort_symbols`, `vector_event_mode`, `vector_search_limit`) are set with `POST /sessions/{session_id}/node-config` and apply to every session of the node; a session config that sends one gets a 400.

### Ranking Algorithm Selection

The `rank_sort_algo` parameter allows you to optimize predictions for different use cases:

```bash
# Prioritize overall potential (default - balanced approach)
curl -X POST http://localhost:8000/sessions/{session_id}/config \
  -H "Content-Type: application/json" \
  -d '{"config": {"rank_sort_algo": "potential"}}'

# Prioritize pattern similarity (best matches)
curl -X POST http://localhost:8000/sessions/{session_id}/config \
  -H "Content-Type: application/json" \
  -d '{"config": {"rank_sort_algo": "similarity"}}'

# Prioritize frequent patterns (most common)
curl -X POST http://localhost:8000/sessions/{session_id}/config \
  -H "Content-Type: application/json" \
  -d '{"config": {"rank_sort_algo": "frequency"}}'

# Rank by bits of evidence against chance (every term explainable)
curl -X POST http://localhost:8000/sessions/{session_id}/config \
  -H "Content-Type: application/json" \
  -d '{"config": {"rank_sort_algo": "good_odds"}}'
```

## Configuration Best Practices

### 1. Node Isolation
Isolation is per `node_id`, supplied when a session is created — not through
configuration:
```bash
# Each tenant/test run gets its own node_id
curl -X POST http://localhost:8000/sessions \
  -H "Content-Type: application/json" \
  -d '{"node_id": "test_'"$(uuidgen)"'"}'
```

### 2. Environment-Specific Settings
Adjust configuration based on deployment environment:

**Development**:
- LOG_LEVEL=DEBUG
- LOG_FORMAT=human
- Sessions: `max_pattern_length` 5-10 (quick learning), `recall_threshold` 0.1 (see all matches)

**Production**:
- LOG_LEVEL=WARNING or ERROR
- LOG_FORMAT=json
- Sessions: `max_pattern_length` 0 or a high value, `recall_threshold` 0.3-0.5 (filter noise)

### 3. Performance Tuning
For high-throughput scenarios:
- Session `max_predictions` 20-50 (limit response size)
- KATO_WORKERS / KATO_LIMIT_CONCURRENCY sized to the host
- CONNECTION_POOL_SIZE tuned against Redis `maxclients` (per worker)
- `filter_pipeline` per session (e.g. `['minhash', 'bloom']`) to prune candidates on large nodes
- REDIS_ENABLED=true (enable caching)

### 4. Memory Management
For long-running instances:
- Session `max_pattern_length` > 0 (prevent unbounded STM growth)
- Node `max_persistence` 5-10 (limit emotives history; `POST /sessions/{session_id}/node-config`)
- Session `max_predictions` sized to the response payload you can afford

## Troubleshooting Configuration Issues

### Issue: Database Conflicts
**Symptom**: Unexpected patterns appearing, test contamination
**Solution**: Ensure each instance or test run uses a unique `node_id`

### Issue: No Predictions Generated
**Symptom**: Empty prediction lists
**Causes**:
- Session `recall_threshold` too high (try 0.1)
- Session `process_predictions` false
- STM has < 2 strings

### Issue: Too Many Predictions
**Symptom**: Large response payloads, slow API
**Solution**: 
- Reduce the session's `max_predictions`
- Increase the session's `recall_threshold`
- Tighten the session's filter pipeline thresholds

### Issue: Auto-Learning Not Triggering
**Symptom**: STM grows unbounded
**Solution**: 
- Set the session's `max_pattern_length` above 0; it is the only auto-learn trigger

### Issue: Patterns Not Matching
**Symptom**: Known patterns not found
**Causes**:
- The node's `sort_symbols` changed between learning and matching
- Session `recall_threshold` too high
- Different `node_id` (different knowledge base)

### Issue: Poor Performance
**Symptom**: Slow responses, high latency
**Solution**:
- Enable KATO_USE_FAST_MATCHING=true
- Enable REDIS_ENABLED=true
- Increase CONNECTION_POOL_SIZE (per worker)
- Increase KATO_WORKERS / KATO_LIMIT_CONCURRENCY

## Validation Rules

1. **Session and node values as environment variables** (`RECALL_THRESHOLD`, `MAX_PATTERN_LENGTH`, `PERSISTENCE`, `SORT_SYMBOLS`, `INDEXER_TYPE` and the others in [Session and Node Values](#session-and-node-values)): must not be set; KATO refuses to start when one is
2. **Session `recall_threshold`**: Must be greater than 0.0 and at most 1.0
3. **Session `max_pattern_length`**: Must be >= 0
4. **Session `max_predictions`**: Must be between 1 and 10000. Node `max_persistence` and `vector_search_limit`: between 1 and 100
5. **SESSION_TTL**: Must be between 60 and 86400
6. **CONNECTION_POOL_SIZE**: Must be between 1 and 1000
7. **REQUEST_TIMEOUT**: Must be between 1.0 and 300.0
8. **ENVIRONMENT**: Must be `development`, `testing` or `production`
9. **ENVIRONMENT**: Must be valid option (development/testing/production)