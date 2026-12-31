# Database Management Guide

Comprehensive guide to managing KATO databases: ClickHouse, Redis, and Qdrant.

## Overview

KATO uses three databases for different purposes:
- **ClickHouse** - Pattern storage with multi-stage filter pipeline (source of truth), and each pattern's emotives, metadata and precomputed metrics (`patterns_metadata`)
- **Redis** - Session state, pattern frequencies, symbol statistics, retirement records and caches
- **Qdrant** - Vector embeddings (similarity search)

Every field of every table and key: [Database Schema Reference](../reference/database-schema.md).

## ClickHouse Management

### Database Structure

```
ClickHouse Server (localhost:8123 HTTP / localhost:9000 Native)
├── kato (database)
│   ├── patterns_data                # Normally one row per pattern (see below), partitioned by kb_id
│   ├── patterns_metadata            # Emotives, metadata, precomputed metrics (ReplacingMergeTree)
│   ├── lsh_buckets                  # Defined by init.sql; KATO's code does not use it
│   ├── pattern_stats                # Defined by init.sql; KATO's code does not use it
│   └── node_config                  # Each node's own configuration
└── system (database)                # ClickHouse internal tables
```

`patterns_data` holds one row per pattern. A learn that takes a pattern for new
while it already has a `patterns_metadata` row (a re-learn after a Redis loss)
looks for its `patterns_data` row first and writes none if it is there. A node
can still hold a second, identical row written by an older KATO, so every
reader counts names, not rows: the prediction paths collect candidate names
(`PatternProcessor._single_symbol_candidates()`; the filter pipeline returns a
set of names), `ClickHouseWriter.count_patterns()` counts `uniqExact(name)`
for `GET /patterns/count`, and `finalize-training` skips a name it has seen.
The table itself: [Database Schema](../reference/database-schema.md#patterns_data-main-pattern-storage).

For a plain id, a node's `kb_id` is its `node_id`, an underscore and the
service name (`SERVICE_NAME`, default `kato`): node `my_node_id` is `kb_id`
`my_node_id_kato`. `build_kb_id()` (`kato/storage/identifiers.py`) escapes
every character outside `[A-Za-z0-9_]`, and an underscore followed by another
underscore or by an escaped character (`a__b` becomes `a__5f_b`). An id longer
than 60 characters is cut and gets a hash of the full id (`__h` and 16 hex
digits) before the service name.

When `CLICKHOUSE_PASSWORD` is set, `users.xml` gives the `default` user that
password: add `--password "$CLICKHOUSE_PASSWORD"` to every `clickhouse-client`
command below, as the compose healthcheck does, and `-u default:$CLICKHOUSE_PASSWORD`
to `curl`.

### Connecting to ClickHouse

**Docker Environment**:
```bash
# Connect via docker exec (native protocol)
docker exec -it kato-clickhouse clickhouse-client

# Connect via HTTP
curl 'http://localhost:8123/?query=SELECT+1'

# Query patterns for specific kb_id
docker exec -it kato-clickhouse clickhouse-client --query="
  SELECT name, length, kb_id FROM kato.patterns_data
  WHERE kb_id = 'my_node_id_kato' LIMIT 10"
```

**Local Development**:
```bash
# Install ClickHouse client
# macOS: brew install clickhouse
# Ubuntu: apt-get install clickhouse-client

# Connect via native protocol
clickhouse-client --host localhost --port 9000
```

**Python Connection**: KATO uses `clickhouse-connect` over HTTP
(`OptimizedConnectionManager.build_clickhouse_client()` in
`kato/storage/connection_manager.py`). The same library, from the test venv:
```python
import clickhouse_connect

client = clickhouse_connect.get_client(
    host='localhost',
    port=8123,
    database='kato'
)

# Query patterns for kb_id
result = client.query(
    '''
    SELECT name, length, pattern_data
    FROM patterns_data
    WHERE kb_id = %(kb_id)s
    ORDER BY created_at DESC
    LIMIT 100
    ''',
    parameters={'kb_id': 'my_node_id_kato'}
)
patterns = result.result_rows
```

### Common ClickHouse Operations

**View Database**:
```sql
-- Show all databases
SHOW DATABASES;

-- Use kato database
USE kato;

-- Show tables
SHOW TABLES;

-- Describe patterns table structure
DESCRIBE patterns_data;
```

**Query Patterns**:
```sql
-- Find all patterns for kb_id
SELECT * FROM patterns_data
WHERE kb_id = 'my_node_id_kato'
FORMAT PrettyCompact;

-- Find specific pattern (the bare SHA1, no PTRN| prefix)
SELECT * FROM patterns_data
WHERE name = '7729f0ed56a13a9373fc1b1c17e34f61d4512ab4'
  AND kb_id = 'my_node_id_kato';

-- Its emotives and metadata: the newest row wins
SELECT name, argMax(emotives, version) AS emotives, argMax(metadata, version) AS metadata
FROM patterns_metadata
WHERE kb_id = 'my_node_id_kato' AND name = '7729f0ed56a13a9373fc1b1c17e34f61d4512ab4'
GROUP BY name;

-- Find patterns by length
SELECT name, length, kb_id
FROM patterns_data
WHERE kb_id = 'my_node_id_kato' AND length BETWEEN 3 AND 10;

-- Count patterns per kb_id
SELECT kb_id, COUNT(*) as pattern_count
FROM patterns_data
GROUP BY kb_id;

-- Find recently created patterns
SELECT name, created_at, kb_id
FROM patterns_data
WHERE kb_id = 'my_node_id_kato'
ORDER BY created_at DESC
LIMIT 10;
```

A pattern's frequency is not in ClickHouse; it is the Redis key
`{kb_id}:frequency:{name}`.

**Delete Operations**: delete through the API, which keeps ClickHouse, Redis
and Qdrant in step:
- One node, everything: `POST /sessions/{session_id}/clear-all` on a session
  for the node
- Some patterns: `POST /sessions/{session_id}/patterns/retire`, then
  `POST /sessions/{session_id}/patterns/purge`
  ([Pattern Retirement](../users/pattern-retirement.md))

A row deleted in ClickHouse alone leaves its frequency, symbol statistics and
affinity behind in Redis. For the record, the SQL:
```sql
-- Delete specific pattern (its patterns_metadata row and Redis keys stay)
ALTER TABLE patterns_data DELETE
WHERE name = '7729f0ed56a13a9373fc1b1c17e34f61d4512ab4'
  AND kb_id = 'my_node_id_kato';

-- Delete all patterns for kb_id (clear-all drops the partitions instead)
ALTER TABLE patterns_data DROP PARTITION 'my_node_id_kato';
```

**Note**: ClickHouse deletes rows in two ways: `ALTER TABLE ... DELETE`, a
mutation that rewrites the affected parts in the background, and the
lightweight `DELETE FROM`. KATO's purge uses `ALTER TABLE ... DELETE` on
`patterns_data` and `patterns_metadata` (`ClickHouseWriter.purge_patterns()`);
clear-all drops the node's partitions.

### Indexing and Performance

**Sorting Key**: `patterns_data` is ordered by `(kb_id, length, name)`, which
is also its primary key; `patterns_metadata` by `(kb_id, name)`.

**Partitioning**: Every pattern table is partitioned by `kb_id` for query isolation and performance.

**Skip Indexes** on `patterns_data`: `idx_length` (minmax on `length`),
`idx_token_bloom` (bloom filter on `token_set`), `idx_token_count` (minmax on
`token_count`).

**View Table Definition**:
```sql
SHOW CREATE TABLE patterns_data;
```

**Optimize Table** (merge parts):
```sql
OPTIMIZE TABLE patterns_data FINAL;
```

**Query Performance**:
```sql
-- Analyze query plan
EXPLAIN SELECT * FROM patterns_data
WHERE kb_id = 'my_node_id_kato' AND length = 5;

-- View query statistics
SELECT * FROM system.query_log
WHERE query LIKE '%patterns_data%'
ORDER BY event_time DESC
LIMIT 10;
```

`config/clickhouse/users.xml` sets `log_queries_min_query_duration_ms` to 1000
for the `default` profile, so `system.query_log` leaves out every query shorter
than one second, most of KATO's own included.

### Backup and Restore

A node's patterns are in two ClickHouse tables, `patterns_data` and
`patterns_metadata`, its retirements in `retired_patterns` (and in Redis, which
the read paths use), and its frequencies and symbol statistics in Redis. Back
up both stores (Redis: see [Redis Persistence](#redis-persistence)).

**Backup Patterns**:
```bash
# Export to CSV
docker exec kato-clickhouse clickhouse-client --query="
  SELECT * FROM kato.patterns_data WHERE kb_id = 'my_node_id_kato'
  FORMAT CSV" > patterns_backup.csv

# Export to JSON
docker exec kato-clickhouse clickhouse-client --query="
  SELECT * FROM kato.patterns_data WHERE kb_id = 'my_node_id_kato'
  FORMAT JSONEachRow" > patterns_backup.jsonl

# Compressed export
docker exec kato-clickhouse clickhouse-client --query="
  SELECT * FROM kato.patterns_data WHERE kb_id = 'my_node_id_kato'
  FORMAT Native" | gzip > patterns_backup.native.gz

# The metadata sidecar, the same way
docker exec kato-clickhouse clickhouse-client --query="
  SELECT * FROM kato.patterns_metadata WHERE kb_id = 'my_node_id_kato'
  FORMAT Native" | gzip > patterns_metadata_backup.native.gz
```

**Restore Patterns**: restore `patterns_metadata` with `patterns_data`.
Without it, the patterns lose their emotives, metadata and precomputed metrics.
```bash
# From CSV
cat patterns_backup.csv | docker exec -i kato-clickhouse \
  clickhouse-client --query="INSERT INTO kato.patterns_data FORMAT CSV"

# From JSON
cat patterns_backup.jsonl | docker exec -i kato-clickhouse \
  clickhouse-client --query="INSERT INTO kato.patterns_data FORMAT JSONEachRow"

# From compressed native
gunzip -c patterns_backup.native.gz | docker exec -i kato-clickhouse \
  clickhouse-client --query="INSERT INTO kato.patterns_data FORMAT Native"

# The metadata sidecar
gunzip -c patterns_metadata_backup.native.gz | docker exec -i kato-clickhouse \
  clickhouse-client --query="INSERT INTO kato.patterns_metadata FORMAT Native"
```

`patterns_data` keeps duplicate rows: restore into a node that does not hold the
patterns already. Without the Redis backup, `scripts/rehydrate_redis.py`
rebuilds the symbol statistics and global counters from ClickHouse and restores
the retirement tombstones from `retired_patterns`; every frequency comes back
as 1, and affinity is lost
([Redis Data Protection](../operations/redis-data-protection.md)).

**Automated Backup Script**:
```bash
#!/bin/bash
# backup_clickhouse.sh

BACKUP_DIR="/backups/clickhouse"
DATE=$(date +%Y%m%d_%H%M%S)
KB_ID="${1:-all}"  # Optionally filter by kb_id

mkdir -p ${BACKUP_DIR}

for TABLE in patterns_data patterns_metadata; do
  if [ "$KB_ID" = "all" ]; then
    docker exec kato-clickhouse clickhouse-client --query="
      SELECT * FROM kato.${TABLE} FORMAT Native
    " | gzip > ${BACKUP_DIR}/${TABLE}_all_${DATE}.native.gz
  else
    docker exec kato-clickhouse clickhouse-client --query="
      SELECT * FROM kato.${TABLE} WHERE kb_id = '${KB_ID}' FORMAT Native
    " | gzip > ${BACKUP_DIR}/${TABLE}_${KB_ID}_${DATE}.native.gz
  fi
done

# Keep last 7 days of backups
find ${BACKUP_DIR} -name "patterns_*.native.gz" -mtime +7 -delete

echo "Backup completed: ${BACKUP_DIR}/*_${DATE}.native.gz"
```

## Redis Management

### Data Structure

The keys KATO writes. `{kb_id}` is the node's `kb_id`, as in ClickHouse.

```
Redis (localhost:6379)
├── kato:session:{session_id}                    # Session state, one JSON string (STM, accumulators, config)
├── kato:session:_active_index                   # SET of session ids, created and not deleted
├── kato:learn_receipt:{session_id}              # The session's last learn, for a safe retry
├── {kb_id}:frequency:{name}                     # Pattern frequency (STRING, INCR)
├── {kb_id}:symbols:freq                         # HASH symbol -> occurrences
├── {kb_id}:symbols:pmf                          # HASH symbol -> patterns holding it
├── {kb_id}:symbol_to_patterns:{symbol}          # SET of pattern names
├── {kb_id}:affinity:{symbol}                    # HASH emotive -> running sum
├── {kb_id}:global:total_symbols_in_patterns_frequencies
├── {kb_id}:global:total_pattern_frequencies
├── {kb_id}:global:total_unique_patterns         # The node's counters (STRING)
├── {kb_id}:stats:version                        # Rewritten when the statistics change
├── {kb_id}:retired_patterns                     # HASH name -> tombstone (JSON)
├── {kb_id}:pattern_affinity_ledger:{name}       # HASH: what one pattern added to affinity
├── {kb_id}:prediction:{unique_id}               # One observation's predictions (TTL)
├── {kb_id}:vector_staging:{VCTR|hash}           # An observed vector awaiting its learn (TTL)
├── {kb_id}:vector_dimension                     # The node's vector dimension
├── stm:events:{kb_id}, stm:global               # Distributed STM logs (STREAM)
└── {kato:mon:<namespace>}:...                   # Monitoring counters
```

A pattern's emotives and metadata are not in Redis: they are in ClickHouse
`patterns_metadata`. The writers:
- session keys: `RedisSessionManager` (`kato/sessions/redis_session_manager.py`)
- node keys: `RedisWriter` (`kato/storage/redis_writer.py`), and
  `SuperKnowledgeBase.learnPattern()`, which claims a new pattern with its own
  `SET NX` of `{kb_id}:frequency:{name}` (`kato/informatics/knowledge_base.py:252-253`)
- vector keys: `VectorStaging` (`kato/storage/vector_staging.py`)
- `stm:events:{kb_id}` and `stm:global`: `DistributedSTMManager`
  (`kato/storage/redis_streams.py`)
- `{kato:mon:...}`: the monitoring aggregator (`kato/monitoring/aggregator.py`)

`RedisSessionManager.get_or_create_session()` also writes
`kato:session:node:{node_id}:active`, but no endpoint calls it.

### Connecting to Redis

**Docker Environment**:
```bash
# Connect via docker exec
docker exec -it kato-redis redis-cli

# Or with password (if configured)
docker exec -it kato-redis redis-cli -a your_password
```

### Common Redis Operations

**Session Management**:
```bash
# List all session keys (from the shell: SCAN, not KEYS)
docker exec kato-redis redis-cli --scan --pattern 'kato:session:session-*'

# Get session data (a JSON string)
GET kato:session:session-<uuid hex>-<ms timestamp>

# Check TTL
TTL kato:session:session-<uuid hex>-<ms timestamp>

# Extend TTL: use the API, POST /sessions/{session_id}/extend?ttl_seconds=3600.
# It also rewrites ttl_seconds and expires_at in the record. A raw EXPIRE does
# not, so with SESSION_AUTO_EXTEND on (the default) the session's next access
# sets the TTL back to the record's ttl_seconds.

# Delete session (the API also updates the active index: DELETE /sessions/{session_id})
DEL kato:session:session-<uuid hex>-<ms timestamp>

# Count sessions (approximate: a session that expires by its TTL stays in the index)
SCARD kato:session:_active_index
```

**Pattern Metadata Management**:
```bash
# Get pattern frequency
GET my_node_id_kato:frequency:7729f0ed56a13a9373fc1b1c17e34f61d4512ab4

# The node's counters
MGET my_node_id_kato:global:total_pattern_frequencies my_node_id_kato:global:total_unique_patterns

# One symbol's statistics
HGET my_node_id_kato:symbols:freq hello
HGET my_node_id_kato:symbols:pmf hello
SMEMBERS my_node_id_kato:symbol_to_patterns:hello

# Retired patterns of the node
HGETALL my_node_id_kato:retired_patterns

# List all keys of a node (SCAN, not KEYS, on a large instance)
SCAN 0 MATCH my_node_id_kato:* COUNT 1000
```

A frequency key set or deleted by hand leaves
`{kb_id}:global:total_pattern_frequencies` wrong; `scripts/recount_pattern_frequencies.py`
recounts it. In code, `RedisWriter.set_frequency()` (what
`PatternProcessor.update_pattern()` calls) moves the total with the frequency.

**Stored Predictions**:
```bash
# View stored prediction keys of a node (from the shell)
docker exec kato-redis redis-cli --scan --pattern 'my_node_id_kato:prediction:*'

# Get one observation's predictions
GET my_node_id_kato:prediction:obs-<hex>
```

Do not use `FLUSHDB` or `FLUSHALL` to clear predictions: they delete every key,
pattern frequencies and symbol statistics included. `clear-all` deletes a
node's keys.

**Monitoring**:
```bash
# Monitor all commands in real-time
MONITOR

# Get server info
INFO
INFO memory
INFO stats

# Get connected clients
CLIENT LIST

# Memory usage of key
MEMORY USAGE kato:session:session-<uuid hex>-<ms timestamp>
```

### Redis Persistence

**Configure Persistence**: off unless `REDIS_PERSISTENCE` is set. Set
`REDIS_PERSISTENCE=true` in `.env`; `docker-compose.yml` then starts Redis with
RDB snapshots (`kato_patterns.rdb`) and the AOF (`--appendfilename
kato_patterns.aof`) in the `redis-data` volume. Redis 7 writes the AOF as
several files in a directory (`appenddirname`, by default `appendonlydir`),
named after `kato_patterns.aof`. Without persistence, a Redis restart empties
Redis.

**Backup Redis**: `scripts/backup_redis.sh` takes a snapshot and copies the RDB
file to `./backups/redis/<timestamp>/`, and the AOF directory too when
`appendonly` is `yes`. It then deletes the backups older than
`BACKUP_RETENTION_DAYS` (30 by default):
```bash
./scripts/backup_redis.sh

# Redis with a password
REDIS_PASSWORD=... ./scripts/backup_redis.sh
```

Restore and recovery: [Redis Data Protection](../operations/redis-data-protection.md).

## Qdrant Management

### Collection Structure

```
Qdrant Server (localhost:6333)
├── vectors_{kb_id}              # One collection per node, created by its first learned vector
│   ├── Point 1 (UUID)
│   │   ├── vector: [the node's dimension]
│   │   └── payload: {vctr_name, values_f64}
│   ├── Point 2
│   └── ...
└── vectors_{other kb_id}
```

A point's id is `uuid5(NAMESPACE_DNS, vctr_name)`, and its payload's
`vctr_name` is the `VCTR|<sha1>` symbol (`kato/searches/vector_search_engine.py`).
`values_f64` holds the vector's exact values; see the
[database schema](../reference/database-schema.md#payload-fields).
KATO creates and writes the collections itself.

### REST API Access

**View Collections**:
```bash
# List all collections
curl http://localhost:6333/collections

# Get collection info
curl http://localhost:6333/collections/vectors_my_node_id_kato

# Count vectors
curl -X POST http://localhost:6333/collections/vectors_my_node_id_kato/points/count \
  -H 'Content-Type: application/json' \
  -d '{"exact": true}'
```

**Search Vectors**:
```bash
# Search similar vectors (the query has the node's dimension)
curl -X POST http://localhost:6333/collections/vectors_my_node_id_kato/points/search \
  -H 'Content-Type: application/json' \
  -d '{
    "vector": [0.1, 0.2, ..., 0.768],
    "limit": 10,
    "with_payload": true
  }'
```

**Manage Points**:
```bash
# Get specific point
curl http://localhost:6333/collections/vectors_my_node_id_kato/points/{point_id}

# DESTRUCTIVE: delete the collection. Prefer clear-all (below).
curl -X DELETE http://localhost:6333/collections/vectors_my_node_id_kato
```

Deleting the collection by hand breaks the node's vector learning. A worker that
has already set up the collection does not create it again
(`VectorSearchEngine._ensure_collection_with_dimension()` returns at once once
`_collection_initialized` is set, `kato/searches/vector_search_engine.py:247-248`),
so its later vector adds fail, and the vectors stay staged
(`VectorProcessor.learn_from()`, `kato/workers/vector_processor.py:93-96`) until
their staging TTL runs out or the worker builds a new indexer, as on a KATO
restart. `POST /sessions/{session_id}/clear-all` deletes the node's points and
keeps the collection (`VectorSearchEngine.delete_all_vectors()`).

A vector deleted in Qdrant alone stays a `VCTR|` symbol of the patterns that
hold it; purge deletes the vectors no remaining pattern uses.

### Python Client

`qdrant-client` is in the test venv. Read-only use against KATO's collections:
```python
from qdrant_client import QdrantClient

# Connect
client = QdrantClient(host='localhost', port=6333)

collection = "vectors_my_node_id_kato"
print(client.get_collection(collection))
print(client.count(collection, exact=True))

# Search (the query vector has the node's dimension)
results = client.search(
    collection_name=collection,
    query_vector=[0.1, 0.2, ...],
    limit=100
)

for result in results:
    print(f"Score: {result.score}, Payload: {result.payload}")  # payload: {'vctr_name': ...}
```

### Backup and Restore

Qdrant's snapshot API. **Create Snapshot**:
```bash
# Create snapshot via API; the response's result.name is the snapshot's name
curl -X POST http://localhost:6333/collections/vectors_my_node_id_kato/snapshots

# Download snapshot
curl http://localhost:6333/collections/vectors_my_node_id_kato/snapshots/<snapshot name> \
  --output vectors_my_node_id_kato_backup.snapshot
```

**Restore Snapshot**:
```bash
# Upload a snapshot file and recover the collection from it
curl -X POST 'http://localhost:6333/collections/vectors_my_node_id_kato/snapshots/upload?priority=snapshot' \
  -H 'Content-Type: multipart/form-data' \
  -F 'snapshot=@vectors_my_node_id_kato_backup.snapshot'
```

## Database Monitoring

### ClickHouse Monitoring

```sql
-- Current queries
SELECT * FROM system.processes;

-- Database size
SELECT database,
       formatReadableSize(sum(bytes)) AS size
FROM system.parts
WHERE active
GROUP BY database;

-- Table statistics
SELECT table,
       formatReadableSize(sum(bytes)) AS size,
       sum(rows) AS rows
FROM system.parts
WHERE active AND database = 'kato'
GROUP BY table;

-- Slow queries
SELECT type, query_duration_ms, query
FROM system.query_log
WHERE query_duration_ms > 1000
ORDER BY query_duration_ms DESC
LIMIT 10;
```

### Redis Monitoring

```bash
# Real-time stats
redis-cli --stat

# Slow log
redis-cli SLOWLOG GET 10

# Monitor memory
redis-cli INFO memory
```

### Qdrant Monitoring

```bash
# Cluster info
curl http://localhost:6333/cluster

# Telemetry
curl http://localhost:6333/telemetry
```

KATO's own view of each store: `GET /connection-pools` (connection health) and
`GET /metrics-prom` (`kato_store_calls_total`, `kato_store_duration_seconds`).

## Troubleshooting

### ClickHouse Connection Issues

```bash
# Check if ClickHouse is running
docker ps | grep clickhouse

# View ClickHouse logs
docker logs kato-clickhouse --tail 100

# Test connection
docker exec kato-clickhouse clickhouse-client --query "SELECT 1"

# Restart ClickHouse
docker compose restart clickhouse
```

### Redis Issues

```bash
# Check Redis status
docker exec kato-redis redis-cli PING

# View logs
docker logs kato-redis --tail 100

# Check memory usage
docker exec kato-redis redis-cli INFO memory

# Restart Redis
docker compose restart redis
```

### Qdrant Issues

```bash
# Check Qdrant status
curl http://localhost:6333/

# View logs
docker logs kato-qdrant --tail 100

# Restart Qdrant
docker compose restart qdrant
```

### Database Cleanup

**Clean All KATO Data**:
```bash
# WARNING: This deletes ALL data

# Stop services and remove the compose file's volumes
# (clickhouse-data, clickhouse-logs, qdrant-data, redis-data)
docker compose down -v

# Restart services (fresh databases)
./start.sh start
```

## Database Scaling

### ClickHouse Scaling

KATO's tables are `MergeTree` and `ReplacingMergeTree`
(`config/clickhouse/init.sql`), on one server. Replication needs `Replicated*`
tables and ClickHouse Keeper, which `init.sql` does not create; running more
ClickHouse containers does not replicate them.

**Sharding**: KATO has no `Distributed` tables, and every query goes to the one
ClickHouse server it connects to (`CLICKHOUSE_HOST`). Sharding by `kb_id` would
need `Distributed` tables over sharded local tables, which `init.sql` does not
create.

### Qdrant Scaling

**Clustering**:
```yaml
qdrant:
  image: qdrant/qdrant
  environment:
    QDRANT__CLUSTER__ENABLED: "true"
    QDRANT__CLUSTER__P2P__PORT: "6335"
```

### Redis Scaling

KATO connects to one Redis with a single-node client (`redis.from_url` in
`OptimizedConnectionManager._create_redis_connection()`), not a cluster client.
Its multi-key commands, such as the `MGET` of a node's global counters
(`RedisWriter.get_global_metadata()`), name keys that share no hash tag, so
they need every key on one server. Scale Redis up (memory, persistence),
not out to a Redis Cluster.

## Related Documentation

- [Architecture Overview](architecture.md)
- [Performance Profiling](performance-profiling.md)
- [Debugging Guide](debugging.md)
- [Deployment Guide](../operations/docker-deployment.md)
