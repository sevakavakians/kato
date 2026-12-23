# Environment Variables Reference

Complete reference for all KATO environment variables.

Variables are read in three ways, all of which see values loaded from `.env` by
`kato/env_loader.py`:

1. The Pydantic settings model (`kato/config/settings.py`) — field names map to
   uppercase env var names, case-insensitively.
2. Raw `os.environ` reads in hot paths (pattern search, ClickHouse writer,
   endpoint caches).
3. `kato/config/vectordb_config.py`, which builds the vector database config
   from `KATO_*` variables.

Where both a bare and a `KATO_`-prefixed spelling are listed, prefer the
`KATO_`-prefixed one: the hot paths in `kato/searches/pattern_search.py` read
that spelling directly from the environment.

## Service Configuration

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `SERVICE_NAME` | string | `kato` | Service name identifier |

## Logging Configuration

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `LOG_LEVEL` | string | `INFO` | Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL), in any case |
| `LOG_FORMAT` | string | `human` | Log output format: `json` or `human`. `json` emits structured records including `trace_id` and `duration_ms` |
| `LOG_OUTPUT` | string | `stdout` | Log destination: `stdout`, `stderr`, or a file path |

> **Behaviour change**: logs now go to **stdout** by default. Previously logging
> was initialized via `logging.basicConfig`, which wrote to stderr. Set
> `LOG_OUTPUT=stderr` to restore the old destination.

## Database Configuration

### ClickHouse

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `CLICKHOUSE_HOST` | string | `localhost` | ClickHouse host address |
| `CLICKHOUSE_PORT` | integer | `8123` | ClickHouse HTTP port. KATO uses the HTTP interface (`clickhouse_connect`); the native port, 9000, does not work |
| `CLICKHOUSE_DB` | string | `kato` | ClickHouse database name |
| `CLICKHOUSE_USER` | string | `default` | ClickHouse username |
| `CLICKHOUSE_PASSWORD` | string | `` | ClickHouse password (optional) |
| `CLICKHOUSE_SECURE` | boolean | `false` | Use HTTPS for ClickHouse connection |

### Qdrant

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `QDRANT_HOST` | string | `localhost` | Qdrant host address |
| `QDRANT_PORT` | integer | `6333` | Qdrant HTTP port (1-65535) |
| `QDRANT_GRPC_PORT` | integer | `6334` | Qdrant gRPC port (1-65535) |
| `QDRANT_API_KEY` | string | None | Qdrant API key for authentication |
| `QDRANT_HTTPS` | boolean | `false` | Use HTTPS for Qdrant connection |

Collection names are not configurable: KATO always uses
`vectors_{processor_id}`.

### Redis

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `REDIS_URL` | string | None | Redis connection URL (preferred) |
| `REDIS_HOST` | string | None | Redis host (deprecated, use REDIS_URL) |
| `REDIS_PORT` | integer | `6379` | Redis port (deprecated) |
| `REDIS_ENABLED` | boolean | `false` | Enable Redis caching |
| `REDIS_TLS` | boolean | `false` | Use TLS for Redis (upgrades redis:// to rediss://) |
| `REDIS_SOCKET_TIMEOUT` | float | `30.0` | Seconds to wait for a Redis reply before the command fails. Without a limit, a Redis that stops answering holds every request that touches it until it recovers. |
| `REDIS_SOCKET_CONNECT_TIMEOUT` | float | `10.0` | Seconds to wait for a new Redis connection before failing |
| `KATO_DISTRIBUTED_STM_ENABLED` | boolean | `true` | Keep the distributed STM event log (per-node Redis streams of STM operations) |
| `KATO_DISTRIBUTED_STM_MAXLEN` | integer | `1000` | Approximate cap on each node's `stm:events:{kb_id}` stream |
| `KATO_DISTRIBUTED_STM_GLOBAL_MAXLEN` | integer | `1000` | Approximate cap on `stm:global` |

## Filter Pipeline Logging

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `ENABLE_FILTER_METRICS` | boolean | `true` | Log the filter pipeline's per-stage timing and candidate counts (debug log) |

## Session and Node Values

How a session learns and predicts is set per session, at creation or with
`POST /sessions/{session_id}/config` (see the
[Session Configuration Reference](session-configuration.md)), and what a node
stores is set per node with `POST /sessions/{session_id}/node-config`. None of
them is a server setting. KATO refuses to start when one of these variables is
set, as an environment variable or in a `KATO_CONFIG_FILE` `learning` or
`processing` section, and the error names each one and where it is set
("These are not server settings. Unset them to start KATO: ..."):

| Variable | Where it is set |
|----------|-----------------|
| `MAX_PATTERN_LENGTH` | Session: `max_pattern_length` (default 0, manual learning only) |
| `STM_MODE` | Session: `stm_mode` (default `CLEAR`) |
| `RECALL_THRESHOLD` | Session: `recall_threshold` (default 0.1) |
| `MAX_PREDICTIONS` | Session: `max_predictions` (default 100) |
| `PROCESS_PREDICTIONS` | Session: `process_predictions` (default true) |
| `RANK_SORT_ALGO` | Session: `rank_sort_algo` (default `potential`) |
| `KATO_USE_TOKEN_MATCHING`, `USE_TOKEN_MATCHING` | Session: `use_token_matching` (default true) |
| `KATO_FUZZY_TOKEN_THRESHOLD`, `FUZZY_TOKEN_THRESHOLD` | Session: `fuzzy_token_threshold` (default 0.0) |
| `PERSISTENCE` | Node: `max_persistence` (1-100, default 5) |
| `SORT_SYMBOLS` | Node: `sort_symbols` (default true) |
| `INDEXER_TYPE` | Not a setting: a node stores its vectors in its Qdrant collection and matches them by nearest-neighbour search |
| `KATO_VECTOR_DIM` | Not a setting: the first vector a node receives sets its dimension, 1 to 65,536 |

## Performance Configuration

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `USE_FAST_MATCHING` / `KATO_USE_FAST_MATCHING` | boolean | `true` | Use optimized matching algorithms |
| `CONNECTION_POOL_SIZE` | integer | `200` | Max Redis connections **per worker** |
| `REQUEST_TIMEOUT` | float | `30.0` | ClickHouse send/receive timeout in seconds. Does **not** affect Qdrant or Redis, which have their own timeouts |
| `MINHASH_HASH_FUNC` | string | `sha1` | MinHash hash function: `sha1` or `xxhash` (faster). Changing this requires reindexing existing patterns |
| `PROCESS_POOL_CANDIDATE_THRESHOLD` | integer | `0` (off) | Candidate count above which prediction matching fans out to a `ProcessPoolExecutor` instead of a `ThreadPoolExecutor`. Off by default: measured at 6000 candidates, the process pool was **3378 ms** vs **1231 ms** for the thread pool, for byte-identical output — a fresh pool is built per request and every batch is pickled across to it. Set a positive candidate count to re-enable for workloads with heavier per-candidate work |
| `KATO_MAX_PROCESSORS` | integer | `100` | Most nodes whose processor one worker keeps in memory (1-100000). The least recently used is evicted beyond it, memory only, never stored data |
| `KATO_SESSION_SEARCHER_CACHE_SIZE` | integer | `1024` | Most sessions per processor that keep a configured pattern searcher (1-1000000). The least recently used is dropped beyond it |

There is no user-facing batch-size knob. ClickHouse batching is handled
server-side via `async_insert` (`async_insert=1`, `wait_for_async_insert=0`);
the client-side write buffer is deliberately disabled (`DEFAULT_BATCH_SIZE=1`)
because per-worker buffers orphaned rows across uvicorn workers.

## Worker and Concurrency Configuration

These are expanded by the `uvicorn` command in the Dockerfile, and are also read
by the `/concurrency` endpoint to report real capacity.

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `KATO_WORKERS` | integer | `4` | uvicorn worker processes |
| `KATO_LIMIT_CONCURRENCY` | integer | `100` | Max concurrent connections per worker |

Total capacity reported by `/concurrency` is `KATO_LIMIT_CONCURRENCY × KATO_WORKERS`.
Host, port and worker count come from the uvicorn command line — there are no
`HOST`, `PORT` or `WORKERS` environment variables.

## Session Configuration

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `SESSION_TTL` | integer | `3600` | Default session TTL in seconds (60-86400) |
| `SESSION_AUTO_EXTEND` | boolean | `true` | Auto-extend session TTL on access |
| `SESSION_COUNT_CACHE_TTL_SECONDS` | float | `5` | Cache TTL for the session-count endpoint |
| `METRICS_CACHE_TTL_SECONDS` | float | `5` | Cache TTL for the metrics endpoint |

## Monitoring Configuration

The monitoring routes report numbers aggregated across workers through Redis;
see [Monitoring](../operations/monitoring.md#how-kato-collects-its-numbers).

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `KATO_MONITOR_FLUSH_SECONDS` | float | `5` | Seconds between a worker's flushes of its numbers to Redis (minimum 0.2). Also bounds how soon `/cache/invalidate` reaches every worker |
| `KATO_MONITOR_NAMESPACE` | string | `SERVICE_NAME` | Redis namespace of the monitoring keys (`{kato:mon:<namespace>}`), separating deployments that share one Redis |

## Configuration Loading

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `KATO_ENV_FILE` | string | None | Explicit path to a `.env` file |
| `KATO_SKIP_DOTENV` | string | None | Set to `1` to disable `.env` loading entirely |
| `KATO_CONFIG_FILE` | string | None | Path to a YAML/JSON configuration file merged into settings (env vars win). KATO refuses to start when the path names no file |
| `ENVIRONMENT` | string | `development` | Deployment environment (development, testing, production) |
| `DEBUG` | boolean | `false` | Enable debug mode (forced to true when `ENVIRONMENT=development`) |

## Vector Database Configuration

Read by `kato/config/vectordb_config.py`.

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `KATO_VECTOR_DB_BACKEND` | string | `qdrant` | Vector database backend. Only `qdrant` is supported; any other value stops KATO at startup |
| `KATO_SIMILARITY_METRIC` | string | `euclidean` | Similarity metric for vector search |
| `KATO_QUANTIZATION_ENABLED` | boolean | `false` | Enable Qdrant quantization |
| `KATO_QUANTIZATION_TYPE` | string | `scalar` | Quantization type (scalar, product, binary) |
| `KATO_VECTOR_CONFIG_FILE` | string | None | Path to a JSON/YAML vector DB config file, merged under the environment: the vector variables that are set win, the file fills in the rest. KATO refuses to start when the path names no file, or the file cannot be parsed, sets a key KATO does not know, or sets `index` or `vector_dim` (neither is read) |

A vector configuration that fails validation (for example a Qdrant port
outside 1–65535), from the file or the environment, also stops KATO at
startup; it is never replaced by the defaults.

A node's vector dimension is not a setting: the first vector a node receives
sets it, from 1 to 65,536. KATO refuses to start while `KATO_VECTOR_DIM`,
`KATO_GPU_ENABLED` or `KATO_GPU_DEVICES` is set (KATO does no GPU work), or
while a vector config file sets `gpu`, `connection_pool_size`,
`enable_filtering`, `enable_payload`, `enable_async`,
`auto_create_collection`, `qdrant.grpc_port`, `qdrant.collection_name` or
`qdrant.vector_size`: nothing read them. Every node's Qdrant collection is created with HNSW `m=16`,
`ef_construct=128` and `full_scan_threshold=10000`.

## Session-Level Configuration (not environment variables)

Some settings exist only as per-session configuration fields, set through
`POST /sessions/{session_id}/config`. `affinity_emotive` is one of them — there
is no `AFFINITY_EMOTIVE` environment variable.

### Affinity-Weighted Matching

**Known limitation (being fixed).** Affinity-weighted matching (`affinity_emotive` and the metrics `weighted_similarity`, `weighted_evidence`, `weighted_confidence` and `weighted_snr`) is supported, but its metrics are not yet correct. For an STM of two or more symbols only the observed symbols are weighted and the rest of the pattern counts as zero, so the values overstate the match: a pattern one third observed can score a `weighted_evidence` of 1.0. The metrics have not been measured on any data set. Until they are corrected, read the weighted metrics as indicative rather than ranking on them.

When `affinity_emotive` is set in the session configuration, KATO uses per-symbol affinity values to weight the pattern matching similarity calculation. Symbols with high absolute affinity for the chosen emotive are treated as signal; symbols with low or zero affinity are treated as noise and discounted.

**Weight formula**: `w(t) = |aff(t, e)| / freq(t) + epsilon`

Where `aff(t, e)` is the cumulative affinity of symbol `t` for emotive `e`, `freq(t)` is the symbol's learn frequency, and `epsilon = 0.01` is a floor weight. This yields the average emotive intensity per observation — scale-invariant across symbol frequencies.

**Effect on predictions**: When active, the following weighted metrics are added to each prediction:
- `weighted_similarity` — affinity-weighted Dice-Sorensen coefficient
- `weighted_evidence`, `weighted_confidence`, `weighted_snr` — weighted versions of standard metrics

To rank predictions by emotive signal, set `rank_sort_algo` to one of the weighted metrics, for example `weighted_similarity`. The default key, `potential`, does not read them.

**Configuration via API**:
```bash
POST /sessions/{session_id}/config
{"config": {"affinity_emotive": "cost"}}
```

Set to `null` to disable and revert to standard unweighted matching.

## Example Configuration

### Development

```bash
# .env.development
LOG_LEVEL=DEBUG
LOG_FORMAT=human
CLICKHOUSE_HOST=localhost
CLICKHOUSE_PORT=8123
CLICKHOUSE_DB=kato
QDRANT_HOST=localhost
REDIS_URL=redis://localhost:6379/0
```

### Production

```bash
# .env.production
LOG_LEVEL=INFO
LOG_FORMAT=json
CLICKHOUSE_HOST=clickhouse-cluster
CLICKHOUSE_PORT=8123
CLICKHOUSE_DB=kato
QDRANT_HOST=qdrant-cluster
REDIS_URL=redis://redis-cluster:6379/0
SESSION_TTL=7200
CONNECTION_POOL_SIZE=200
KATO_WORKERS=8
KATO_LIMIT_CONCURRENCY=200
```
