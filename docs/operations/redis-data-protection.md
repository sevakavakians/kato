# Redis Data Protection & Recovery

## ⚠️ What a Redis Loss Costs

Patterns, their emotives and metadata live in ClickHouse and survive a Redis
loss. What lives only in Redis does not. The pattern, frequency, statistics,
retirement and affinity rows were measured by learning and retiring patterns on a
test stack, emptying its Redis, and running `scripts/rehydrate_redis.py`; the
vector and session rows follow from where KATO stores them:

| Data | Stored in | After Redis is lost | After `rehydrate_redis.py` |
|------|-----------|---------------------|----------------------------|
| Pattern events | ClickHouse `patterns_data` | ✅ Kept | (not needed) |
| Emotives, metadata, pre-computed metrics | ClickHouse `patterns_metadata` | ✅ Kept | (not needed) |
| Vectors of learned patterns | Qdrant | ✅ Kept | (not needed) |
| Node maximum persistence (`max_persistence`) | ClickHouse `node_config` | ✅ Kept | (not needed) |
| **Pattern frequency** | Redis `{kb_id}:frequency:{name}` | ❌ Lost: `GET /pattern` and predictions count each pattern as learned once (1), and KATO logs a warning | ⚠️ Every pattern set to 1; real counts lost |
| Symbol statistics, global counters | Redis `{kb_id}:symbols:*`, `{kb_id}:global:*` | ❌ Lost | ✅ Rebuilt from ClickHouse (totals count each pattern once) |
| **Retired patterns** (tombstones, including a purge in progress) | Redis `{kb_id}:retired_patterns`, recorded first in ClickHouse `retired_patterns` | ❌ Lost from Redis: retired patterns return to predictions until the rehydrate | ✅ Restored from ClickHouse: retired stays retired, purged stays purged (a purge in progress comes back as retired; purge it again) |
| Symbol affinity and its purge ledger | Redis `{kb_id}:affinity:*` | ❌ Lost | ❌ Not restored |
| Sessions (STM, accumulators, config), vectors observed but not yet learned | Redis | ❌ Lost | ❌ Not restored |
| Vector dimension of a node that has not learned yet | Redis `{kb_id}:vector_dimension` | ❌ Lost: the next vector sent sets it again | ❌ Not restored (a node that has learned keeps its dimension in its Qdrant collection) |

Only a Redis backup restores frequencies and affinity.

---

## Current Persistence Configuration

### Redis Persistence (Dual Layer)

Persistence is **off** unless `REDIS_PERSISTENCE` is set (`config/redis.conf`
has `save ""` and `appendonly no`). Without it, every Redis restart empties
Redis. Set it in `.env` (`deployment/.env.example` sets `REDIS_PERSISTENCE=true`);
the compose files then start Redis with:

**RDB Snapshots** (Point-in-time backups, `kato_patterns.rdb`):
```
save 900 1         # Every 15m if ≥1 key changed
save 300 10        # Every 5m if ≥10 keys changed
save 60 10000      # Every 60s if ≥10000 keys changed
```

**AOF (Append-Only File)** (Write-ahead log, `kato_patterns.aof`):
```
appendonly yes
appendfsync everysec          # Fsync every second
aof-use-rdb-preamble yes     # Hybrid mode: RDB + AOF
```

**Volume Mount**:
```yaml
volumes:
  - redis-data:/data
```

---

## How Data Loss Can Occur

### 0. Redis Running Without Persistence ❌
Without `REDIS_PERSISTENCE`, a restart of the Redis container empties it.

**Prevention**: Set `REDIS_PERSISTENCE=true` before storing anything you need to keep.

### 1. Container Removal with -v Flag ❌
```bash
docker compose down -v   # DANGER: Deletes volumes!
```
**Prevention**: NEVER use `-v` flag in production.

### 2. Manual Data Flush ❌
```bash
redis-cli FLUSHALL
redis-cli FLUSHDB
```
**Prevention**: Disable dangerous commands in production or require authentication.

### 3. Corrupted AOF File (Rare)
- Redis fails to start due to corrupted AOF
- User manually deletes/truncates AOF to recover
- Data loss from last RDB snapshot to corruption point

**Prevention**: Regular backups, AOF auto-repair on startup.

### 4. Volume Misconfiguration ❌
```bash
# Mounting wrong volume
docker run -v new_empty_volume:/data ...
```

**Prevention**: Use named volumes consistently, verify mounts before starting.

###  5. Hardware Failure (Without Backups)
- Disk failure
- No offsite backups

**Prevention**: Automated offsite backups (see below).

### 6. Eviction at the Memory Limit ⚠️
`config/redis.conf` sets `maxmemory 8gb` with `maxmemory-policy noeviction`:
a full Redis refuses every write that needs memory, and KATO answers those
requests `503 STORAGE_ERROR` (safe to retry) until Redis has room. Nothing is
lost, but KATO cannot learn, observe or create sessions while Redis is full;
predictions and other reads keep working.

Any other policy evicts keys when Redis is full: `allkeys-lru` drops the least
recently used keys of any kind, pattern frequencies, retirements and
sessions included, without an error. `volatile-*` policies drop keys with a
TTL, which are the sessions. A Redis you run yourself (for example under the
Helm chart) should use `noeviction`.

**Prevention**: `/health` lists an issue (status `degraded`) when Redis is at
90% or more of `maxmemory`, and when its policy evicts; KATO logs a warning
when either starts. Raise `maxmemory` before it is reached. See
[Health API](../reference/api/health.md#health-check).

---

## Backup Strategy

### Automated Daily Backups

**Script**: `scripts/backup_redis.sh`

**Usage**:
```bash
# Manual backup
./scripts/backup_redis.sh

# Redis with a password (set by ./kato-manager.sh setup-auth in deployment/.env)
REDIS_PASSWORD=... ./scripts/backup_redis.sh

# Automated via cron (daily at 2 AM)
0 2 * * * cd /path/to/kato && ./scripts/backup_redis.sh >> /var/log/kato_backup.log 2>&1
```

The password goes to `redis-cli` through `REDISCLI_AUTH`, so it is on no
command line. A missing or wrong password stops the backup at once with the
error Redis gave. The backup waits up to `BGSAVE_TIMEOUT_SECONDS` (default 600)
for the snapshot.

**What Gets Backed Up**:
- The RDB snapshot, under the name the running Redis uses (`kato_patterns.rdb`
  with persistence on, `dump.rdb` without)
- The AOF directory (`appendonlydir`), when the AOF is on
- Redis INFO (metadata)
- DBSIZE (key count)
- Manifest file

**Retention**: 30 days by default (configurable via `BACKUP_RETENTION_DAYS`)

**Backup Location**: `./backups/redis/<timestamp>/`

---

## Recovery Procedures

### Scenario 1: Complete Data Loss (Redis Empty)

**Symptoms**:
- `redis-cli DBSIZE` is near 0
- `GET /pattern/{name}` reports `frequency: 1` for patterns learned many times
- KATO logs `no frequency in Redis -- possible Redis data loss` warnings:
  `Pattern <name> of <kb_id> has no frequency in Redis ...` for
  `GET /pattern/{name}`, and `<n> of <m> candidate patterns of <kb_id> have no
  frequency in Redis ...` for predictions
- Retired patterns appear in predictions again, until the rehydrate below
- Emotives, metadata and retirements are still there (they are in ClickHouse)
- KATO keeps learning. A pattern learned again before the recovery starts
  again at frequency 1; ClickHouse already holds it, so the learn writes no
  second row and logs `Pattern <name> of <kb_id> is stored in ClickHouse but
  Redis had no frequency for it`

**Recovery Steps**:

1. **Restore from backup** (if available). This is the only way to get back
   frequencies and affinity:
   ```bash
   ./scripts/restore_redis.sh 20260115_120000
   # with a password: REDIS_PASSWORD=... ./scripts/restore_redis.sh 20260115_120000
   ```
   It stops the Redis container, empties its data directory, copies the backup
   in under the names this Redis loads, starts it and compares the key count
   with the backup's. Keys with a TTL that ran out since the backup (sessions)
   are dropped on load, so the count can be lower; that is reported, not an
   error. A backup taken with the AOF off restores into a Redis with the AOF
   on: the script loads the snapshot in a throwaway Redis of the same image
   and lets it write the AOF before the real one starts.

2. **Verify restoration**:
   ```bash
   docker exec kato-redis redis-cli DBSIZE
   docker exec kato-redis redis-cli --scan --pattern "*:frequency:*" | wc -l
   docker exec kato-redis redis-cli --scan --pattern "*:retired_patterns" | wc -l
   ```

3. **No backup**: rebuild what ClickHouse can give back:
   ```bash
   python scripts/rehydrate_redis.py --kb-ids <kb_id>[,<kb_id>...]
   ```
   Pass `--clickhouse-host/--clickhouse-port/--clickhouse-user/--clickhouse-password`
   and `--redis-url` for your deployment. It sets every frequency to 1 and
   rebuilds the symbol statistics (frequency, pattern-member frequency, the
   symbol-to-pattern index) and the global counters. A pattern stored twice in
   ClickHouse counts once (an older KATO wrote a second row when a pattern was
   learned again after a loss). It puts back the node's retirement tombstones
   from ClickHouse (`kato.retired_patterns`), so retired patterns leave the
   predictions again and retired or purged ones cannot be learned again; a
   tombstone Redis still holds is kept.
   It then moves the node's stats version, so every running worker reloads its
   symbol table: KATO can keep running meanwhile. It writes nothing else;
   emotives, metadata and the precomputed metrics are in ClickHouse and need
   no rebuilding.

**Data Loss without a backup**:
- ✅ Patterns, emotives, metadata: never lost (ClickHouse)
- ✅ Symbol statistics and global counters: rebuilt by `rehydrate_redis.py`
- ✅ Retirement: restored from ClickHouse by `rehydrate_redis.py`
- ❌ Pattern frequencies: reset to 1
- ❌ Symbol affinity: lost

---

### Scenario 2: Retired Patterns Reappear

**Symptoms**:
- Patterns you retired appear in predictions again
- `GET /pattern/{name}?node_id={node_id}` reports `retired: false` for them

**Cause**: The read paths take retirement from Redis
(`{kb_id}:retired_patterns`), and Redis lost it. ClickHouse keeps a copy of
every retirement (`kato.retired_patterns`, written before Redis).

**Recovery**: restore the tombstones from ClickHouse (it also rebuilds the
statistics, as in Scenario 1), or restore a Redis backup:
```bash
python scripts/rehydrate_redis.py --kb-ids <kb_id>[,<kb_id>...]
# or
./scripts/restore_redis.sh <timestamp>
```

---

### Scenario 3: Corrupted AOF File

**Symptoms**:
- Redis fails to start
- Logs show: "Bad file format reading the append only file"

**Recovery**:
```bash
# 1. Try auto-repair
docker exec kato-redis redis-check-aof --fix /data/appendonly.aof

# 2. If repair fails, restore from backup
./scripts/restore_redis.sh <timestamp>

# 3. If no backup, delete AOF and load from RDB (data loss)
docker exec kato-redis rm /data/appendonly.aof
docker restart kato-redis
```

---

## Best Practices

### 1. Automated Backups ✅
```bash
# Add to crontab
0 2 * * * cd /path/to/kato && ./scripts/backup_redis.sh
```

### 2. Offsite Backup Storage ✅
```bash
# Copy backups to S3/NAS after creation
aws s3 sync ./backups/redis/ s3://my-bucket/kato-redis-backups/
```

### 3. Test Restores Monthly ✅
```bash
# Verify backups are restorable
./scripts/restore_redis.sh <recent_backup>
```

### 4. Monitor Backup Health ✅
```bash
# Check last backup age
find ./backups/redis -maxdepth 1 -type d -mtime +1 | wc -l
```

### 5. Pre-Training Backups ✅
```bash
# Before major training sessions
./scripts/backup_redis.sh
```

---

## Future Improvements (Proposed)

### Option 1: Redis Cluster with Replication

**Pros**:
- High availability
- Automatic failover
- No single point of failure

**Cons**:
- More complex setup
- Higher resource usage
- Requires 3+ Redis instances

### Option 2: Redis Persistence to Cloud Storage

**Pros**:
- Offsite durability
- Automated cloud backups
- Point-in-time recovery

**Cons**:
- Vendor lock-in
- Network dependency
- Additional cost

---

## Monitoring

### Key Metrics to Track

```bash
# Last save time (should be recent)
docker exec kato-redis redis-cli INFO persistence | grep rdb_last_save_time

# AOF status
docker exec kato-redis redis-cli INFO persistence | grep aof_enabled

# Key count (should not drop unexpectedly)
docker exec kato-redis redis-cli DBSIZE

# Memory usage
docker exec kato-redis redis-cli INFO memory | grep used_memory_human
```

### Alerts to Configure

1. **No backup in 24 hours** → Critical
2. **Redis key count drops >10%** → Warning
3. **AOF rewrite failures** → Warning
4. **Memory usage >90%** → Critical

---

## Emergency Contacts & Resources

**Documentation**:
- This file: `docs/operations/redis-data-protection.md`
- Backup script: `scripts/backup_redis.sh`
- Restore script: `scripts/restore_redis.sh`

**When to Panic** 🚨:
- Redis has 0 keys AND no recent backup exists
- Pattern frequencies matter for critical kb_ids
- Cannot restore from any backup

**What Survives or Can Be Recovered Without a Backup**:
- ✅ Pattern sequences, emotives, metadata (never in Redis; kept in ClickHouse)
- ✅ Symbol statistics and global counters (rebuilt by `rehydrate_redis.py`)
- ✅ Retirement (restored from ClickHouse by `rehydrate_redis.py`)
- ❌ Pattern frequency counts (reset to 1)
- ❌ Symbol affinity

---

## Conclusion

**Redis data loss is preventable** with persistence and backups. Patterns,
emotives and metadata survive it in ClickHouse, but **pattern frequencies,
retirement and symbol affinity** come back only from a backup.

**Required Actions**:
1. Set `REDIS_PERSISTENCE=true`
2. Set up automated daily backups
3. Test restore procedures quarterly
4. Monitor backup health continuously
