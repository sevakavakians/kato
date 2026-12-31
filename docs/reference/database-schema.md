# Database Schema Reference

Complete field-level reference for all data stored across KATO's three databases. For architectural context, see [Hybrid Architecture](../developers/hybrid-architecture.md).

---

## ClickHouse

Database: `kato`. Every pattern table is partitioned by `kb_id` for node isolation; `node_config` holds one row set per `kb_id` instead.

### `patterns_data` (main pattern storage)

Engine: `MergeTree()`, partitioned by `kb_id`, ordered by `(kb_id, length, name)`, granularity 8192.

One row per pattern. The engine keeps duplicate rows, and after a Redis loss or an eviction ClickHouse still holds the patterns Redis forgot. So when a learn takes a pattern for new (Redis has no frequency for it) but the pattern has a `patterns_metadata` row (every learn writes one), the learn looks for its `patterns_data` row by the sorting key and writes none if it is there. A pattern with no metadata row is new to ClickHouse too and is written without the lookup. A node can still hold a second, identical row of a pattern, written by an older KATO that did not check. Every reader counts names, not rows: predictions, `GET /patterns/count`, `finalize-training`, `scripts/rehydrate_redis.py` and `scripts/check_store_parity.py`; a purge deletes every row of the name.

| Field | Type | Description | Example |
|---|---|---|---|
| `kb_id` | String | Knowledge base / node identifier (partition key) | `"node_weather_bot"` |
| `name` | String | Pattern identifier (SHA1 hash, no `PTRN\|` prefix) | `"7729f0ed56a13a9373fc1b1c17e34f61d4512ab4"` |
| `pattern_data` | Array(Array(String)) | Nested array of token events (the learned sequence) | `[["hello","world"], ["how","are","you"]]` |
| `length` | UInt32 | Total token count across all events (precomputed) | `5` |
| `token_set` | Array(String) | Flattened unique tokens (for Jaccard similarity) | `["are","hello","how","world","you"]` |
| `token_count` | UInt32 | Distinct token count (precomputed) | `5` |
| `minhash_sig` | Array(UInt32) | MinHash signature (100 hash values for LSH) | `[283741, 9182, 44012, ...]` |
| `lsh_bands` | Array(UInt64) | LSH band hashes (20 bands x 5 rows each) | `[8827361, 1923847, ...]` |
| `first_token` | String | First token in the pattern. Not read by prediction: single-symbol selection filters on `token_set` | `"hello"` |
| `last_token` | String | Last token in the pattern (suffix filtering) | `"you"` |
| `created_at` | DateTime | Creation timestamp (default: `now()`) | `2026-03-27 10:00:00` |
| `updated_at` | DateTime | Last update timestamp (default: `now()`) | `2026-03-27 10:00:00` |

**Secondary indexes:**

| Index | Column | Type | Granularity |
|---|---|---|---|
| `idx_length` | `length` | MinMax | 4 |
| `idx_token_bloom` | `token_set` | Bloom filter (0.01 FPR) | 4 |
| `idx_token_count` | `token_count` | MinMax | 4 |

**Source**: [`config/clickhouse/init.sql`](../../config/clickhouse/init.sql)

---

### `lsh_buckets` (LSH lookup optimization)

Engine: `MergeTree()`, partitioned by `kb_id`, ordered by `(kb_id, band_hash, pattern_name)`.

| Field | Type | Description | Example |
|---|---|---|---|
| `kb_id` | String | Knowledge base / node identifier (partition key) | `"node_weather_bot"` |
| `band_index` | UInt8 | Band number (0-19) | `3` |
| `band_hash` | UInt64 | Hash of the band (for quick LSH lookups) | `8827361` |
| `pattern_name` | String | Pattern name (reference to `patterns_data.name`) | `"7729f0ed..."` |

---

### `pattern_stats` (monitoring)

Engine: `MergeTree()`, partitioned by `kb_id`, ordered by `(kb_id, date)`.

| Field | Type | Description | Example |
|---|---|---|---|
| `kb_id` | String | Knowledge base / node identifier (partition key) | `"node_weather_bot"` |
| `date` | Date | Statistics date | `2026-03-27` |
| `total_patterns` | UInt64 | Total pattern count for this kb_id | `1542` |
| `avg_length` | Float64 | Average pattern length | `4.7` |
| `avg_token_count` | Float64 | Average distinct token count per pattern | `3.2` |
| `min_length` | UInt32 | Minimum pattern length | `2` |
| `max_length` | UInt32 | Maximum pattern length | `18` |

---

### `patterns_metadata` (per-pattern KV sidecar)

Engine: `ReplacingMergeTree(version)`, partitioned by `kb_id`, ordered by `(kb_id, name)`.

Holds the per-pattern KV data that was previously stored in Redis (emotives, metadata, pre-computed entropy/TF metrics). Moved to ClickHouse to bound Redis RAM use under large training workloads. Re-learn writes a new row; `ReplacingMergeTree` dedupes by `(kb_id, name)` on background merge using `version` as the version column. Readers MUST use `argMax(field, version) GROUP BY name` to get the latest values rather than the `FINAL` modifier. `version` is a strictly-monotonic `time.time_ns()` stamp set by the writer, so a later write to the same `(kb_id, name)` always wins — even within the same wall-clock second. (An earlier design used a `DateTime updated_at` version that tied at 1-second resolution and could return a stale row on rapid re-learns.)

| Field | Type | Description | Example |
|---|---|---|---|
| `kb_id` | String | Knowledge base / node identifier (partition key) | `"node_weather_bot"` |
| `name` | String | Pattern SHA1 hash (matches `patterns_data.name`) | `"7729f0ed..."` |
| `emotives` | String (JSON list) | Rolling-window list of emotive dicts (default `'[]'`) | `[{"joy": 0.8}]` |
| `metadata` | String (JSON dict) | Set-union accumulator of tags/sources (default `'{}'`) | `{"source": "chat"}` |
| `entropy` | Nullable(Float64) | Pre-computed Shannon entropy (populated by finalize-training) | `2.317` |
| `normalized_entropy` | Nullable(Float64) | Pre-computed normalized entropy | `0.891` |
| `global_normalized_entropy` | Nullable(Float64) | Pre-computed global normalized entropy | `0.654` |
| `tf_vector` | String (JSON dict) | Pre-computed term-frequency vector (default `'{}'`) | `{"hello": 0.5}` |
| `version` | UInt64 | Monotonic `time.time_ns()` version column for ReplacingMergeTree | `1781794460247359332` |
| `updated_at` | DateTime64(3) | Informational last-write timestamp (NOT the version) | `2026-05-20 10:00:00.123` |

**Source**: [`config/clickhouse/init.sql`](../../config/clickhouse/init.sql), [`kato/storage/clickhouse_writer.py`](../../kato/storage/clickhouse_writer.py)

---

### `node_config` (per-node configuration)

Engine: `ReplacingMergeTree(version)`, ordered by `kb_id`, not partitioned.

A node's own configuration, one row per change; each row holds every field, so
a change to one field rewrites the others with their current values. Readers
take the newest row with `argMax(tuple(field, ...), version)` and read each field
with `tupleElement(..., N)`: a NULL field is a reset to its default, and a plain
`argMax` skips NULL values, which would bring back the value the reset replaced.
`clear-all` drops the node's pattern partitions
and leaves this table alone: it is the node's configuration, not its memory.
It is not in Redis, so Redis loss and the Redis rehydrate script do not affect
it. KATO creates the table at startup when `init.sql` has not.

| Field | Type | Description | Example |
|---|---|---|---|
| `kb_id` | String | Knowledge base / node identifier | `"node_weather_bot"` |
| `max_persistence` | Nullable(UInt8) | The node's maximum emotives window (1-100), set with `POST /sessions/{session_id}/node-config`; `NULL` means the default, 5 | `10` |
| `sort_symbols` | Nullable(Bool) | Sort symbols within each observed event; `NULL` means the default, true | `false` |
| `vector_event_mode` | Nullable(String) | Symbols of a vector event: `neighbors_plus_self` or `self_only`; `NULL` means `neighbors_plus_self` | `"self_only"` |
| `vector_search_limit` | Nullable(UInt8) | Nearest stored vectors per vector event (1-100); `NULL` means the default, 3 | `10` |
| `version` | UInt64 | Monotonic `time.time_ns()` version column for ReplacingMergeTree | `1781794460247359332` |
| `updated_at` | DateTime64(3) | Informational last-write timestamp (not the version) | `2026-05-20 10:00:00.123` |

**Source**: [`config/clickhouse/init.sql`](../../config/clickhouse/init.sql), [`kato/storage/clickhouse_writer.py`](../../kato/storage/clickhouse_writer.py)

---


### `retired_patterns` (durable retirements)

Engine: `ReplacingMergeTree(version)`, partitioned by `kb_id`, ordered by
`(kb_id, name)`.

The durable copy of each node's retirement tombstones. Redis
(`{kb_id}:retired_patterns`) stays what the read paths use. Retire,
un-retire and the last step of a purge write a row here before they change
Redis, so a retirement the API confirmed survives a Redis loss:
`scripts/rehydrate_redis.py` puts the tombstones back from this table. One row
per change; readers take `argMax(state, version)` per name. A purge's
intermediate states stay in Redis (they track its progress on the Redis
counters): this table holds `retired` until the purge marks the pattern
`purged`. `clear-all` drops the node's partition, as it drops the Redis
tombstones. Tombstones a node held only in Redis (written before this table
existed) are copied here the first time KATO opens the node. KATO creates the
table at startup when `init.sql` has not.

| Field | Type | Description | Example |
|---|---|---|---|
| `kb_id` | String | Knowledge base / node identifier | `"node_weather_bot"` |
| `name` | String | Pattern name (bare SHA1) | `"7729f0ed..."` |
| `state` | LowCardinality(String) | `retired`, `purged`, or `active` (un-retired) | `"retired"` |
| `version` | UInt64 | `time.time_ns()` of the change; the newest wins | `1797889124566027575` |
| `updated_at` | DateTime64(3) | When the row was written (informational) | `2026-12-21 16:45:24.566` |
## Redis

All keys are namespaced by `kb_id` (except sessions and caches). Keys without explicit TTL are persistent.

### Pattern metadata

Pattern frequency is stored in Redis to preserve atomic `INCR` semantics. Emotives / metadata / pre-computed metrics live exclusively in [`patterns_metadata`](#patterns_metadata-per-pattern-kv-sidecar) (ClickHouse); the Redis → ClickHouse migration is complete and the dual-write/dual-read scaffolding has been removed.

| Key pattern | Redis type | Fields / Value | Example |
|---|---|---|---|
| `{kb_id}:frequency:{pattern_name}` | STRING | Integer count of the pattern's learns: `SETNX` to 1 on the first, atomic `INCR` on each re-learn | `"42"` |

**Source**: [`kato/storage/redis_writer.py`](../../kato/storage/redis_writer.py), [`kato/storage/metadata_router.py`](../../kato/storage/metadata_router.py)

---

### Symbol statistics

Per-symbol aggregates updated at learn time. No TTL (persistent).

| Key pattern | Redis type | Fields / Value | Description | Example |
|---|---|---|---|---|
| `{kb_id}:symbols:freq` | HASH | `{symbol}` -> total occurrences | Frequency-weighted: if symbol appears 3x in pattern with freq=2, increments by 6 | `{"hello": "156", "world": "89"}` |
| `{kb_id}:symbols:pmf` | HASH | `{symbol}` -> pattern count | How many patterns contain this symbol (counted once per pattern) | `{"hello": "12", "world": "8"}` |
| `{kb_id}:symbol_to_patterns:{symbol}` | SET | Pattern name members | Fast lookup: which patterns contain this symbol | `{"7729f0ed...", "a3b1c2d4..."}` |
| `{kb_id}:affinity:{symbol}` | HASH | `{emotive}` -> cumulative sum | Running sum of averaged emotive values across all learns containing this symbol. Updated atomically via `HINCRBYFLOAT`. Accumulates on re-learn (not idempotent). | `{"joy": "3.6", "fear": "1.2", "utility": "25.0"}` |

---

### Global counters

Aggregate statistics per knowledge base. No TTL (persistent).

| Key pattern | Redis type | Description | Example |
|---|---|---|---|
| `{kb_id}:global:total_symbols_in_patterns_frequencies` | STRING | Sum of all symbol frequency values | `"4821"` |
| `{kb_id}:global:total_pattern_frequencies` | STRING | Sum of every pattern's frequency: each learn adds 1, new pattern or not. The `F` of `bayesian_prior`, `good_odds` and `confluence` | `"1542"` |
| `{kb_id}:global:total_unique_patterns` | STRING | Count of unique (non-frequency-weighted) patterns | `"387"` |

---

### Retirement and purge

A retired pattern stays stored but is left out of predictions, and a learn of it
is refused. A purge then erases it and reverses what it added to the node's
counters. No TTL (persistent). `clear-all` deletes both keys with the rest of the
node's `{kb_id}:` keys.

| Key pattern | Redis type | Fields / Value | Description | Example |
|---|---|---|---|---|
| `{kb_id}:retired_patterns` | HASH | `{pattern_name}` -> JSON tombstone | One field per retired pattern (bare hash). The record's `state` goes `retired` -> `prepared` (adds `snapshot`, with `had_pattern_record`, `frequency`, `symbol_counts` and `affinity_contribution`, and `prepared_at`) -> `redis_cleaned` (adds `redis_cleaned_at`) -> `purged` (drops `snapshot`, adds `purged_at`). The field is kept after the purge, so the same sequence is not learned again. Written by `RedisWriter.retire_patterns` (`HSETNX`), `un_retire_patterns` (`HDEL`) and the purge (`prepare_pattern_purge`, `purge_pattern_records`, `mark_pattern_purged`). Read through `get_retired_pattern_ids` and `get_retirement_records` by `SuperKnowledgeBase.learnPattern` (refuses the learn, 409), the prediction paths (`drop_retired_predictions`), `GET /pattern/{pattern_id}` (its `retired` flag) and the purge. Its durable copy is the ClickHouse table [`retired_patterns`](#retired_patterns-durable-retirements), written first; `scripts/rehydrate_redis.py` restores the fields from it | `{"7729f0ed...": "{\"state\":\"retired\"}"}` |
| `{kb_id}:pattern_affinity_ledger:{pattern_name}` | HASH | `{emotive}` -> cumulative sum; `__kato_version__` -> `"1"` | What one pattern has added to `{kb_id}:affinity:{symbol}`, per emotive, summed over its learns. Written after the affinity increments of every learn with emotives, by `RedisWriter.accrue_affinity_ledger` (one script: `HSETNX` of the `__kato_version__` field, then `HINCRBYFLOAT` per emotive). Read by `get_affinity_ledger` when a purge reverses the pattern's affinity; a pattern with no ledger has its contribution estimated from its stored emotives. Deleted by the purge | `{"__kato_version__": "1", "joy": "1.6"}` |

**Source**: [`kato/storage/redis_writer.py`](../../kato/storage/redis_writer.py), [`kato/workers/pattern_processor.py`](../../kato/workers/pattern_processor.py) (`purge_retired_patterns`)

---

### Pre-computed metrics

Populated by the [`POST /sessions/{session_id}/finalize-training`](api/learning.md#finalize-training) endpoint. Call once after training completes to pre-compute Shannon entropy and TF vectors for all patterns. If not populated, these metrics are computed at runtime during predictions (slower).

**Storage location**: These metrics live in [`patterns_metadata`](#patterns_metadata-per-pattern-kv-sidecar) (columns: `entropy`, `normalized_entropy`, `global_normalized_entropy`, `tf_vector`). The Redis → ClickHouse migration is complete; no per-pattern metric keys remain in Redis.

The only metrics-adjacent key that stays in Redis is the prediction cache:

| Redis key | Redis type | Description |
|---|---|---|
| `{kb_id}:prediction:{id}` | STRING (JSON) | Stored prediction results (stays in Redis) |

---

### Vector staging

An observed vector reaches Qdrant only when a pattern that names it is learned.
Until then it waits here, in Redis, so that a learn handled by any worker can
index it. A worker's memory would not do: each uvicorn worker has its own
processor, shared by every session on the node.

| Key pattern | Redis type | TTL | Description |
|---|---|---|---|
| `{kb_id}:vector_staging:{VCTR\|hash}` | STRING | Session TTL, renewed on each observe whose STM names it | The observed vector, as a base64-encoded `.npy` array (dtype and shape kept, so it hashes back to the same name). Deleted once a learn indexes it; a vector that is never learned expires. |
| `{kb_id}:vector_dimension` | STRING | None | The node's vector dimension, written by the first vector observed on the node with `SET NX`, so of two concurrent first vectors exactly one is recorded. Until the first learn creates the node's Qdrant collection it is the only record of the dimension, and observe refuses a vector of another dimension against it; after that, the collection's dimension is checked first. |

Keys are content-addressed, so two sessions observing the same vector share
one. A learn indexes only the staged vectors that its own STM names.
Nearest-neighbour `VCTR|` symbols are already in Qdrant and are never staged.
An observe whose vector Qdrant cannot be asked about (the node's dimension, or
the nearest vectors) answers 503 before anything is staged. A learn whose staged
vector Qdrant does not store answers 503 before anything
else is written; the vector stays staged and the retry stores it. A learn that
finds a vector neither staged nor indexed (its staging expired before the
learn) logs an error and still learns the pattern: no retry could recover it. `clear-all` deletes these keys with the rest of the node's
`{kb_id}:` keys.

**Source**: [`kato/storage/vector_staging.py`](../../kato/storage/vector_staging.py)

---

### Sessions

Managed by `RedisSessionManager`. TTL-based (default 3600s, auto-extended on access).

| Key pattern | Redis type | TTL | Description | Example |
|---|---|---|---|---|
| `kato:session:{session_id}` | STRING (JSON) | Session TTL | Complete session state (see fields below) | *(see below)* |
| `kato:session:node:{node_id}:active` | STRING | Session TTL | Written only by `RedisSessionManager.get_or_create_session`, which no endpoint calls, so a running KATO does not keep it; a session delete removes it if it names that session | `"session-abc123-1711540800"` |

**Session state fields** (JSON in `kato:session:{session_id}`):

| Field | Type | Description |
|---|---|---|
| `session_id` | string | Unique identifier (`session-{uuid}-{timestamp}`) |
| `node_id` | string | Associated node/processor |
| `created_at` | string | ISO timestamp |
| `last_accessed` | string | ISO timestamp |
| `expires_at` | string | ISO timestamp |
| `ttl_seconds` | int | Session timeout |
| `stm` | array | Short-term memory (list of event arrays) |
| `emotives_accumulator` | array | Accumulated emotive observations |
| `metadata_accumulator` | array | Accumulated metadata observations |
| `time` | int | Observation counter |
| `percept_data` | object | Session-isolated percept |
| `predictions` | array | Session-isolated predictions |
| `metadata` | object | Session metadata |
| `access_count` | int | Number of accesses |
| `max_stm_size` | int | STM capacity limit |
| `max_emotives_size` | int | Emotives window size |
| `max_metadata_size` | int | Metadata window size |
| `session_config` | object | Per-session configuration overrides |

**Source**: [`kato/sessions/redis_session_manager.py`](../../kato/sessions/redis_session_manager.py)

---

### Distributed STM (Redis Streams)

A bounded, ordered log of the STM operations applied to each node's sessions.
Session STM itself lives in the session record; this is a record of what
happened to it. An event is written only after the session save it describes
succeeded.

| Key pattern | Redis type | Entry fields | Description |
|---|---|---|---|
| `stm:events:{kb_id}` | STREAM | `event_type`, `processor_id` (the kb_id), `timestamp`, `data` (JSON), `sequence_id` | One node's events; trimmed to about `KATO_DISTRIBUTED_STM_MAXLEN` (1000) entries. Deleted by clear-all. |
| `stm:global` | STREAM | *(same)* | Every node's events in one order; trimmed to about `KATO_DISTRIBUTED_STM_GLOBAL_MAXLEN` (1000) entries |

`event_type` values and their `data`:
- `observe`: `strings`, `vectors`, `emotives`, `session_id`, `unique_id`, `symbols` (the event added to the STM, including `VCTR|` names)
- `learn`: `session_id`, `pattern_name`, `events_learned`
- `autolearn`: `session_id`, `pattern_name`, `stm_mode`, `kept_events`
- `clear`: `session_id`, `scope` (`stm`, or `all` for clear-all, written to `stm:global` only)
- `rollback`: reserved

Consumer group: `stm_group_{processor_id}`

**Source**: [`kato/storage/redis_streams.py`](../../kato/storage/redis_streams.py)

---

### Monitoring

The numbers the monitoring routes report, aggregated across workers. Every key
shares the hash tag `{kato:mon:<namespace>}` (`KATO_MONITOR_NAMESPACE`, else
`SERVICE_NAME`).

| Key pattern | Redis type | TTL | Description |
|---|---|---|---|
| `{kato:mon:NS}:total` | HASH | none | Counters and histograms, every pod |
| `{kato:mon:NS}:pod:{pod}` | HASH | 24 h | The same for one pod (`/metrics-prom`) |
| `{kato:mon:NS}:ts10:{n}` / `:ts300:{n}` | HASH | 65 min / 25 h | Per-10 s / per-5 min counts and resource samples (`/stats`) |
| `{kato:mon:NS}:w:{worker}` | HASH | 3 flush intervals | One worker's gauges |
| `{kato:mon:NS}:workers` | ZSET | pruned after 24 h | Live workers by last flush |
| `{kato:mon:NS}:seq:{worker}` | STRING | 24 h | The worker's last applied flush |
| `{kato:mon:NS}:since` | STRING | none | When counting started |
| `{kato:mon:NS}:cache_gen` | STRING | none | Cache generation raised by `POST /cache/invalidate` |

Field names, memory use and failure modes: [Monitoring](../operations/monitoring.md#how-kato-collects-its-numbers).

**Source**: [`kato/monitoring/aggregator.py`](../../kato/monitoring/aggregator.py)

---

## Qdrant

Vector embedding storage. One collection per node: `vectors_<node_id>_<SERVICE_NAME>`.

### Collection configuration

| Setting | Default | Description |
|---|---|---|
| Vector dimensions | set by the first vector sent to the node | 1 to 65,536 (Qdrant's limit); a node refuses vectors of any other dimension |
| Distance metric | Euclidean | Also supports: `cosine`, `dot`, `manhattan` |
| On-disk payload | `true` | Payloads stored on disk |
| HNSW `m` | 16 | Number of neighbors in HNSW graph |
| HNSW `ef_construct` | 128 | Construction parameter |
| HNSW `full_scan_threshold` | 10000 | When to abandon index for full scan |

**Source**: [`kato/config/vectordb_config.py`](../../kato/config/vectordb_config.py)

### Point structure

Each stored vector is a Qdrant `PointStruct`:

| Component | Type | Description | Example |
|---|---|---|---|
| `id` | UUID (v5) | Deterministic UUID derived from `vctr_name` via `uuid5(NAMESPACE_DNS, vctr_name)` | `"f47ac10b-58cc-4372-a567-0e02b2c3d479"` |
| `vector` | list[float] | Embedding vector (dimension locked at first insertion) | `[0.123, -0.456, 0.789, ...]` |

### Payload fields

| Field | Type | Description | Example |
|---|---|---|---|
| `vctr_name` | string | Original vector identifier (`VCTR\|{SHA1}` format) | `"VCTR\|7729f0ed56a13a9373fc1b1c17e34f61d4512ab4"` |
| `values_f64` | string | The vector's exact values: base64 of little-endian float64, the bytes that `vctr_name` hashes. Qdrant keeps `vector` as float32, and at unit length under `cosine`, so those numbers no longer hash to the name. About 11 bytes per dimension, on disk. Absent on vectors learned before KATO kept it | `"mpmZmZmZuT8="` (`[0.1]`) |
| *(custom)* | any | Optional user-provided metadata merged into payload | `{"source": "embedding_model_v2"}` |

**Source**: [`kato/searches/vector_search_engine.py`](../../kato/searches/vector_search_engine.py), [`kato/storage/qdrant_store.py`](../../kato/storage/qdrant_store.py)

---

## Data flow summary

```
Observation -> KatoProcessor
  |-- Pattern learned      -> ClickHouse (pattern_data, minhash, LSH)
  |                        -> ClickHouse patterns_metadata (emotives window, metadata)
  |                        -> Redis (frequency, symbol maps)
  |                        -> Redis (affinity: averaged emotives -> each symbol)
  |-- Vector input         -> Qdrant (embedding + VCTR|hash payload)
  |-- Session state        -> Redis (STM, accumulators, config)
  '-- Finalize training    -> ClickHouse patterns_metadata (entropy, normalized_entropy, tf_vector per pattern)
```

## See also

- [Hybrid Architecture](../developers/hybrid-architecture.md) - Design rationale, filter pipeline, migration
- [KB ID Isolation](../developers/kb-id-isolation.md) - Node isolation details
- [Configuration Variables](configuration-vars.md) - Environment variables
- [Filter Pipeline Guide](filter-pipeline-guide.md) - MinHash/LSH tuning
- [ClickHouse init.sql](../../config/clickhouse/init.sql) - Raw DDL
