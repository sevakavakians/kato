# Database Persistence Guide

## Overview

KATO provides **persistent long-term memory** that survives across sessions and service restarts. Understanding how data persists is critical for production use and training scenarios.

## Key Concepts

### Two Types of State

**1. Session State (Temporary - Redis)**
- Short-term memory (STM)
- Emotives accumulator
- Session metadata
- **Expires**: When session TTL expires (default: 1 hour)

**2. Long-Term Knowledge (Permanent - Pattern Database + Vector Database)**
- Learned patterns
- Symbol frequencies
- Vector embeddings
- **Persists**: Forever (until explicitly deleted)

## Database Naming Convention

### The Persistence Model

Your `node_id` determines which database namespace and Qdrant collection store your trained data:

```python
# Formula (kato.storage.identifiers.build_kb_id)
processor_id = encode(node_id) + "_" + encode(SERVICE_NAME)

# Database namespace
database_namespace = processor_id

# Qdrant collection name
collection_name = "vectors_" + processor_id
```

### Example Transformations

```bash
# Default SERVICE_NAME='kato'
node_id: "alice"
→ processor_id: "alice_kato"
→ Qdrant collection: "vectors_alice_kato"

node_id: "project-x"
→ processor_id: "project__2dx_kato"   # '-' is code point 0x2d
→ Qdrant collection: "vectors_project__2dx_kato"

node_id: "user/123"
→ processor_id: "user__2f123_kato"    # '/' is code point 0x2f
```

### How node ids are encoded

Every distinct `node_id` gets its own `processor_id`, so two nodes never share
memory. The encoding keeps ASCII letters, digits and single underscores, and
writes every other character as an escape:

- `__` + 2 hex digits for code points below 0x100 (`-` → `__2d`, `.` → `__2e`)
- `__u` + 4 hex digits below 0x10000 (`日` → `__u65e5`)
- `__U` + 6 hex digits otherwise
- an underscore followed by another underscore (or by an escaped character)
  is escaped too (`a__b` → `a__5f_b`)

So ids made of letters, digits and single underscores (`alice`, `node0`,
`team_alpha_2`) are used as they are. A `processor_id` longer than 60
characters is shortened to 60: the start of the encoded id, `__h` and 16 hex
digits of a SHA-256 hash of the whole id, then the service name.

Before 9.0, every other character became `_`, so `project-x`, `project.x` and
`project_x` all shared `project_x_kato`. A node whose id contains such
characters, a double underscore, or is long enough to be shortened has a new
`processor_id` in 9.0; move its data with `scripts/migrate_kb_id_encoding.py`
(see the 9.0.0 upgrade notes in CHANGELOG.md).

## Reconnecting to Trained Data

### Basic Pattern

**The same `node_id` always accesses the same trained database:**

```bash
# Day 1: Initial training
curl -X POST http://localhost:8000/sessions \
  -H "Content-Type: application/json" \
  -d '{"node_id": "alice"}'

# Returns: {"session_id": "session-abc123...", "node_id": "alice"}

# Train patterns...
curl -X POST http://localhost:8000/sessions/session-abc123/observe \
  -d '{"strings": ["wake", "up"]}'
curl -X POST http://localhost:8000/sessions/session-abc123/observe \
  -d '{"strings": ["drink", "coffee"]}'
curl -X POST http://localhost:8000/sessions/session-abc123/learn

# Session expires after TTL...
```

```bash
# Day 7: Reconnect to same training
curl -X POST http://localhost:8000/sessions \
  -H "Content-Type: application/json" \
  -d '{"node_id": "alice"}'  # SAME node_id

# Returns: NEW session ID, but SAME node_id
# {"session_id": "session-xyz789...", "node_id": "alice"}

# ALL PREVIOUS PATTERNS ARE AVAILABLE!
curl -X POST http://localhost:8000/sessions/session-xyz789/observe \
  -d '{"strings": ["wake", "up"]}'
curl http://localhost:8000/sessions/session-xyz789/predictions
# KATO predicts: ["drink", "coffee"] from Day 1 training!
```

### What Happens Behind the Scenes

```
User creates session with node_id="alice"
    ↓
ProcessorManager generates: processor_id = "alice_kato"
    ↓
Database namespace "alice_kato" is accessed (or created if new)
    ↓
All learned patterns from this node_id are immediately available
```

## Critical: SERVICE_NAME Stability

### ⚠️ WARNING: Changing SERVICE_NAME Breaks Access to Data

The `SERVICE_NAME` environment variable is part of the database naming formula. **Changing it will prevent access to previously trained data.**

### Example of What Goes Wrong

```bash
# Initial training with default SERVICE_NAME='kato'
docker compose up -d
# Creates namespace: "alice_kato"
# User trains patterns...
```

```bash
# Later, someone changes docker compose.yml
environment:
  - SERVICE_NAME=production  # ❌ CHANGED!
docker compose restart
```

```bash
# User tries to reconnect
curl -X POST http://localhost:8000/sessions -d '{"node_id": "alice"}'
# Now looks for namespace: "alice_production" ← DIFFERENT NAMESPACE!
# Previous training in "alice_kato" is no longer accessible!
```

### How to Prevent Data Loss

**1. Set SERVICE_NAME Once (Recommended: Use Default)**

```yaml
# docker compose.yml
environment:
  - SERVICE_NAME=kato  # ✅ Use default, never change
```

**2. If You Must Change SERVICE_NAME**

Avoid changing SERVICE_NAME as it requires complex data migration. Contact support or see migration documentation if absolutely necessary.

## Database Lifecycle

### What Persists

**Stored in Pattern Database (`{node_id}_{SERVICE_NAME}`):**
- All learned patterns with frequencies
- Symbol frequencies and metadata
- Pattern statistics

**Stored in Vector Database (`vectors_{node_id}_{SERVICE_NAME}`):**
- Vector embeddings (at the node's dimension, set by the first vector sent to the node)
- Vector similarity indices

### What Expires

**Stored in Redis (expires with session TTL):**
- Session ID mappings
- Short-term memory (STM)
- Emotives accumulator
- Session configuration overrides

### Clearing Trained Data

**To clear only session state:**

```bash
# Clear STM only (keeps LTM)
curl -X POST http://localhost:8000/sessions/{session_id}/clear-stm
```

**Note**: Clearing all trained data for a node requires direct database access. Contact your system administrator or see deployment documentation.

## Multi-Node Isolation

### Complete Isolation Between Nodes

Each `node_id` gets completely isolated databases:

```bash
# Node alice
node_id: "alice"
→ Pattern Database: "alice_kato" (isolated patterns)
→ Vector Database: "vectors_alice_kato" (isolated vectors)

# Node bob
node_id: "bob"
→ Pattern Database: "bob_kato" (completely separate patterns)
→ Vector Database: "vectors_bob_kato" (completely separate vectors)
```

**Alice and Bob can train simultaneously without any data collision.**

## Production Best Practices

### 1. Use Consistent node_id Values

```python
# Good: Deterministic identifiers
node_id = f"user_{user_id}"  # e.g., "user_12345"
node_id = f"project_{project_name}"  # e.g., "project_chatbot"

# Bad: Random or timestamp-based
node_id = f"user_{uuid.uuid4()}"  # Different every time!
node_id = f"session_{timestamp}"  # Can't reconnect!
```

### 2. Never Change SERVICE_NAME in Production

```yaml
# Set once at deployment
environment:
  - SERVICE_NAME=kato  # ✅ Lock this value
```

### 3. Document Your node_id Scheme

```python
# Document the mapping
# node_id format: "tenant_{tenant_id}"
# Examples:
#   - "tenant_acme" → Database: "tenant_acme_kato"
#   - "tenant_globex" → Database: "tenant_globex_kato"
```

### 4. Plan for Long-Term Storage

Pattern databases grow with training. Monitor disk usage and implement backup strategies according to your deployment configuration. See deployment documentation for backup procedures.

### 5. Test Persistence Before Production

```python
# Test script
def test_persistence():
    # Day 1: Train
    session1 = create_session(node_id="test_user")
    observe(session1, ["hello", "world"])
    learn(session1)

    # Delete session
    delete_session(session1)

    # Day 2: Reconnect
    session2 = create_session(node_id="test_user")  # Same node_id
    observe(session2, ["hello"])
    predictions = get_predictions(session2)

    # Verify: Should predict "world" from Day 1
    assert "world" in predictions[0]['future']
```

## Troubleshooting

### "My trained data disappeared!"

**Check:**
1. Are you using the same `node_id`?
2. Did `SERVICE_NAME` change?
3. Did database containers restart with data loss? (Ensure named volumes are configured!)

```bash
# Check current SERVICE_NAME
docker exec kato env | grep SERVICE_NAME
```

### "I want to share training between environments"

**Option 1: Use same node_id and SERVICE_NAME**
```bash
# Production
SERVICE_NAME=kato node_id=shared_bot

# Staging (points to same database)
SERVICE_NAME=kato node_id=shared_bot
```

**Option 2: Export/import patterns**

Pattern export/import requires direct database access. See deployment documentation for migration procedures.

### "How do I migrate to a new node_id?"

```python
# Unfortunately, you must re-train or migrate databases
# No built-in migration - databases are named by node_id

# Workaround: Keep using old node_id for compatibility
old_node_id = "legacy_user_123"
create_session(node_id=old_node_id)  # Accesses old database
```

## Summary

**Remember:**
- ✅ Same `node_id` → Same database → Same training (always)
- ✅ `SERVICE_NAME` should never change in production
- ✅ Sessions are temporary, patterns are permanent
- ✅ Use deterministic `node_id` values for reconnection
- ⚠️ Changing `SERVICE_NAME` breaks access to all trained data
- ⚠️ Random `node_id` values prevent reconnection

**For more information:**
- [Getting Started Guide](quick-start.md)
- [Configuration Guide](../operations/configuration.md)
- [API Reference](api-reference.md)

## Checking Store Consistency

Every learned pattern is recorded in both stores: a `{kb_id}:frequency:{name}`
key in Redis and a row in ClickHouse `kato.patterns_data`. They should agree
per `kb_id`. `scripts/check_store_parity.py` compares them:

```bash
python scripts/check_store_parity.py            # list kb_ids where the counts differ (exit 1 if any)
python scripts/check_store_parity.py --all      # list every kb_id
```

Disagreement is almost always leftover data from a `kb_id` that was only
partially cleaned up (for example from an interrupted test run), not lost
training. The tool can remove such residue for mismatched kb_ids with a given
prefix — a dry run by default:

```bash
python scripts/check_store_parity.py --purge-prefix test_            # show what would be removed
python scripts/check_store_parity.py --purge-prefix test_ --execute  # remove it from both stores
```

Only mismatched kb_ids are ever touched; kb_ids whose counts already agree are
left alone whatever their prefix. Point it at other instances with the
`CLICKHOUSE_URL` and `REDIS_URL` environment variables.

## Recounting the Pattern-Frequency Total

Each node keeps one counter, `{kb_id}:global:total_pattern_frequencies`, that
holds the sum of every pattern's frequency. A learn adds 1 to it, whether the
pattern is new or already known; a purge subtracts the purged pattern's
frequency. It is the `F` in `bayesian_prior` (`frequency / F`), `good_odds` and
`confluence`.

A node whose counter does not hold that sum needs one recount. That is the case
for a node trained while the counter went up only for a new pattern, so that it
held the number of patterns. On such a node:

- `bayesian_prior` comes out too high, and `good_odds` and `confluence` with it.
  KATO never lets a prior exceed 1: when the candidates of a request hold more
  frequency than the counter says the whole node does, it divides by the
  candidates' total for that request and logs a warning that names this script.
- Purging a pattern learned more often than the counter holds is refused, and
  the error names this script.

`scripts/recount_pattern_frequencies.py` sets the counter to the sum:

```bash
python scripts/recount_pattern_frequencies.py --all --dry-run   # report what would change, write nothing
python scripts/recount_pattern_frequencies.py --all             # recount every node found in Redis
python scripts/recount_pattern_frequencies.py --kb-ids node0_kato,node1_kato
python scripts/recount_pattern_frequencies.py --all --redis-url redis://redis:6379
```

Run it while the node is not learning or purging. The count is a scan over the
node's frequency keys, and the result is written only if the node's statistics
did not change while the scan ran. No lock is held: a node that changes during
the count is counted again, up to `--attempts` times (3 by default), and is then
reported as busy with nothing written. A second count after the write confirms
the stored value.

Each node is reported as `already correct`, `recounted`, `BUSY` or `FAILED`. The
exit status is 0 when every requested node was verified (or, with `--dry-run`,
counted) and 1 when at least one was busy or failed. A node whose counter
already holds the sum is left untouched, so the script is safe to run again.
