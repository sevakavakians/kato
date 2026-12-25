# Pattern Learning Guide

Complete guide to learning patterns in KATO, including temporal sequences, non-temporal profiles, and advanced learning strategies.

## What is a Pattern?

A **pattern** in KATO is a learned sequence of observations that represents knowledge. Patterns can be:

1. **Temporal Sequences**: Time-ordered events (e.g., morning routine, error-fix sequences)
2. **Non-Temporal Profiles**: Unordered associations (e.g., user preferences, feature bundles)
3. **Hybrid**: Both temporal and associative elements

### Pattern Structure

A stored pattern, as `GET /pattern/{name}?node_id={node_id}` returns it (the
inner `pattern` object of the response):

```json
{
  "name": "PTRN|995add588a1bba8084176e9dd90b66f2a713cd74",
  "pattern_data": [
    ["coffee", "morning"],
    ["commute", "train"],
    ["arrive", "work"]
  ],
  "length": 6,
  "frequency": 1,
  "emotives": [
    {"energy": -0.2},
    {"energy": 0.0, "focus": 0.3},
    {"energy": 0.5, "focus": 0.8}
  ],
  "metadata": {
    "location": ["home", "office", "transit"]
  },
  "retired": false
}
```

**Components**:
- **name**: `PTRN|` followed by the SHA1 hash of the events (stored without the prefix)
- **pattern_data**: Time-ordered list of events (symbols sorted within each event when the node's `sort_symbols` is true, the default)
- **length**: Number of symbols in the pattern (6 here), not of events
- **frequency**: How many times the pattern has been learned
- **emotives**: Rolling window, one entry per observation that carried emotives, at most the node maximum's number of entries (the node's `max_persistence`, default 5; see [Emotives Processing](../research/emotives-processing.md))
- **metadata**: Each key's values, accumulated as a sorted list of unique values
- **retired**: Whether the pattern has been retired

## Learning Workflow

### Manual Learning (Default)

```
Observations → STM → Learn Command → LTM Pattern
```

**Step 1: Send Observations**
```bash
curl -X POST http://localhost:8000/sessions/{session_id}/observe \
  -d '{"strings": ["morning", "coffee"], "vectors": [], "emotives": {"energy": -0.2}}'

curl -X POST http://localhost:8000/sessions/{session_id}/observe \
  -d '{"strings": ["train", "commute"], "vectors": [], "emotives": {"energy": 0.0}}'

curl -X POST http://localhost:8000/sessions/{session_id}/observe \
  -d '{"strings": ["work", "arrive"], "vectors": [], "emotives": {"energy": 0.5}}'
```

**Step 2: Trigger Learning**
```bash
curl -X POST http://localhost:8000/sessions/{session_id}/learn
```

**Response**:
```json
{
  "status": "learned",
  "pattern_name": "PTRN|995add588a1bba8084176e9dd90b66f2a713cd74",
  "session_id": "session-<id>",
  "processor_id": null,
  "message": "Learned pattern PTRN|995add588a1bba8084176e9dd90b66f2a713cd74 from 3 events",
  "replayed": false
}
```

**Step 3 (optional): Read the Stored Pattern**
```bash
curl "http://localhost:8000/pattern/995add588a1bba8084176e9dd90b66f2a713cd74?node_id={node_id}"
```

Its `emotives` holds one entry per observation, as sent:
`[{"energy": -0.2}, {"energy": 0.0}, {"energy": 0.5}]`.

### Auto-Learning (Optional)

Enable automatic learning when STM reaches threshold.

**Configuration** (per session, at creation or with `POST /sessions/{session_id}/config`):
```json
{"config": {"max_pattern_length": 10, "stm_mode": "CLEAR"}}
```

`max_pattern_length` 10 auto-learns at 10 events, and `stm_mode` CLEAR clears
STM after the learn. These are session settings: KATO refuses to start when
`MAX_PATTERN_LENGTH` or `STM_MODE` is set as an environment variable.

**Behavior**:
1. STM grows: 1 → 2 → ... → 9 events
2. 10th observation arrives
3. **Automatic learning triggered**
4. Pattern stored in LTM
5. STM cleared (or rolled, depending on the session's `stm_mode`)

**Use Cases**:
- **Streaming data**: Continuous event processing
- **Real-time analytics**: Pattern discovery
- **Background workers**: Autonomous learning

## Pattern Types

### 1. Temporal Sequences

Time-ordered patterns where order matters.

**Example: User Journey**
```python
# Event 1: Landing
kato.observe(["page:home", "source:google"], emotives={"interest": 0.3})

# Event 2: Browse
kato.observe(["page:products", "action:scroll"], emotives={"interest": 0.6})

# Event 3: Convert
kato.observe(["page:checkout", "action:purchase"], emotives={"interest": 0.9})

# Learn journey pattern
pattern = kato.learn()
# Pattern captures: home → products → checkout sequence
```

**Properties**:
- Order is significant
- Temporal relationships preserved
- Future events predictable from past
- Emotive progression tracked

### 2. Non-Temporal Profiles

Unordered associations where co-occurrence matters, not order.

**Example: User Preferences**
```python
# Single event with all preferences
kato.observe([
    "user:alice",
    "theme:dark",
    "language:python",
    "editor:vim",
    "notifications:off"
])

# Learn preference profile
pattern = kato.learn()
# Pattern represents user:alice's complete profile
```

**Properties**:
- Order irrelevant (symbols sorted)
- Associations captured
- No temporal prediction
- Used for lookups/retrieval

**Later: Retrieve by Partial Input**
```python
kato.clear_stm()
kato.observe(["user:alice"])
predictions = kato.get_predictions()
# Returns: theme:dark, language:python, editor:vim, notifications:off
```

### 3. Hybrid Patterns

Combine temporal sequences with rich per-event attributes.

**Example: Error Diagnosis**
```python
# Event 1: Error context
kato.observe([
    "error:timeout",
    "service:api",
    "region:us-east",
    "load:high"
], emotives={"urgency": 0.8})

# Event 2: Diagnostic steps
kato.observe([
    "action:check_logs",
    "result:connection_pool_exhausted"
], emotives={"urgency": 0.9})

# Event 3: Resolution
kato.observe([
    "action:scale_instances",
    "result:resolved",
    "duration:5min"
], emotives={"urgency": 0.2})

pattern = kato.learn()
# Pattern captures: error context → diagnosis → resolution
```

## Pattern Naming

### Hash-Based Naming

KATO generates unique names from pattern content:

```
Pattern Content → SHA1 hash → PTRN|995add588a1bba8084176e9dd90b66f2a713cd74
```

**Properties**:
- **Deterministic**: Same pattern always gets same name
- **Collision-resistant**: Different patterns get different names
- **Content-addressable**: Name derived from content

### Pattern Name Format

```
PTRN|{sha1 hash}
```

Databases store the bare hash; the `PTRN|` prefix is added for display. Vector
symbols use `VCTR|{hash}`: they are symbols inside patterns, not patterns.

**Examples**:
- `PTRN|995add588a1bba8084176e9dd90b66f2a713cd74` (a pattern)
- `VCTR|86eaca9a763848a9df5c27e289aa1432f9f88863` (a vector symbol)

### Pattern Deduplication

KATO automatically deduplicates patterns:

```python
# Learn same pattern twice
kato.observe(["hello", "world"])
kato.learn()  # Creates PTRN|<hash>, frequency 1

kato.clear_stm()
kato.observe(["hello", "world"])
kato.learn()  # Same PTRN|<hash>, frequency 2 (not a duplicate)
```

**Benefit**: Natural deduplication - identical patterns share storage.

## Emotive Profiles

### Rolling Window Storage

Emotives stored as rolling windows (default: 5 values per pattern). The
window size is the node maximum; a session's `persistence` only limits how many
of the newest values its predictions average.

**Configuration**: each node keeps its own maximum, 5 unless the node sets
another. There is no server setting for it; KATO refuses to start when the
`PERSISTENCE` environment variable is set.

```bash
# Per node, through any of its sessions (1-100; null back to the default, 5)
curl -X POST http://localhost:8000/sessions/$SESSION_ID/node-config \
  -H "Content-Type: application/json" \
  -d '{"max_persistence": 10}'
```

**Example** (a pattern needs at least two symbols, so each learn here observes two events):
```python
# First time learning the pattern
kato.observe(["morning"], emotives={"energy": 0.3})
kato.observe(["coffee"])
kato.learn()
# Stored: emotives: [{"energy": 0.3}]

# Learn the same pattern again later
kato.observe(["morning"], emotives={"energy": 0.5})
kato.observe(["coffee"])
kato.learn()
# Stored: emotives: [{"energy": 0.3}, {"energy": 0.5}]

# Third time
kato.observe(["morning"], emotives={"energy": 0.4})
kato.observe(["coffee"])
kato.learn()
# Stored: emotives: [{"energy": 0.3}, {"energy": 0.5}, {"energy": 0.4}]

# ... after 6 learns, with the node maximum of 5
# Stored: emotives: [{"energy": 0.5}, {"energy": 0.4}, {"energy": 0.6}, {"energy": 0.3}, {"energy": 0.5}]
# The oldest entry (0.3) was dropped
```

Each entry is the emotives dictionary of one observation that carried emotives,
in the order observed.

### Observations Without Emotives

An observation with no emotives adds no entry to the window.

```python
kato.observe(["event1"], emotives={"joy": 0.8})
kato.observe(["event2"], emotives={})  # No emotives
kato.observe(["event3"], emotives={"joy": 0.6})
kato.learn()

# Stored: emotives: [{"joy": 0.8}, {"joy": 0.6}]
```

### Emotives in Predictions

Predictions include averaged emotive values from the pattern's rolling window:

```json
"emotives": {
  "energy": 0.43
}
```

The value is the mean across the rolling window entries for that emotive.

## Metadata Handling

### Set-Union Accumulation

Metadata values accumulated as sets across observations.

```python
# First learning
kato.observe(["action:login"], metadata={"device": "mobile", "location": "NYC"})
kato.observe(["page:home"])
kato.learn()
# Stored: metadata: {"device": ["mobile"], "location": ["NYC"]}

# Second learning
kato.observe(["action:login"], metadata={"device": "desktop", "location": "SF"})
kato.observe(["page:home"])
kato.learn()
# Stored: metadata: {"device": ["desktop", "mobile"], "location": ["NYC", "SF"]}
# Each key's values are kept as a sorted list of unique strings
```

Read a pattern's metadata by name with `GET /pattern/{pattern_id}`.

**Use Cases**:
- Track all devices user logged in from
- Accumulate error contexts
- Collect feature usage patterns

## Learning Strategies

### Strategy 1: Fixed-Length Windows

Learn patterns of fixed size.

```python
# Auto-learn every 10 events
# Session config: {"max_pattern_length": 10}

# Events 1-10 → Pattern A
# Events 11-20 → Pattern B
# Events 21-30 → Pattern C
```

**Use Cases**:
- Streaming analytics
- Time-series segmentation
- Batched processing

### Strategy 2: Sliding Windows

Use the session setting `stm_mode` ROLLING to create overlapping patterns.

```python
# Session config: {"max_pattern_length": 5, "stm_mode": "ROLLING"}

# Events: A B C D E F G H
# Pattern 1: A B C D E  (auto-learn at 5 events, keep B C D E)
# Pattern 2: B C D E F  (the next event fills the window again)
# Pattern 3: C D E F G
# Pattern 4: D E F G H
# After each auto-learn the STM keeps the last max_pattern_length - 1 events,
# so every new event learns one more window, one event further on.
```

**Use Cases**:
- Continuous streams
- Pattern transitions
- Anomaly detection

### Strategy 3: Semantic Boundaries

Learn when logical boundaries occur.

```python
# Learn when conversation topic changes
def should_learn(new_observation, current_stm):
    # Detect topic shift
    if topic_changed(new_observation, current_stm):
        kato.learn()
        kato.clear_stm()
    kato.observe(new_observation)
```

**Use Cases**:
- Conversation turns
- Session boundaries
- Task completion

### Strategy 4: Hierarchical Learning

Learn at multiple granularities.

```python
# Low-level: individual steps
kato_micro.observe(["click", "button_submit"])
kato_micro.learn()

# High-level: macro actions
kato_macro.observe(["task_login"])
kato_macro.observe(["task_checkout"])
kato_macro.learn()

# Different nodes, different granularity
```

**Use Cases**:
- Multi-scale analysis
- Abstraction hierarchies
- Drill-down exploration

## Advanced Patterns

### Multi-Modal Patterns

Combine strings, vectors, and emotives.

```python
# Text + embeddings + emotions
kato.observe(
    strings=["product:shoes", "brand:nike"],
    vectors=[[0.1, 0.2, ..., 0.768]],  # Image embedding
    emotives={"desire": 0.7, "confidence": 0.8},
    metadata={"price_range": "high", "category": "athletic"}
)
kato.learn()
```

### Conditional Patterns

Learn different patterns based on context.

```python
# Morning routine - weekday
if is_weekday():
    kato_weekday.observe(["alarm", "rush", "commute"])
else:
    kato_weekend.observe(["sleep_in", "relax", "brunch"])
```

**Alternative: Single node with context strings**
```python
context = "weekday" if is_weekday() else "weekend"
kato.observe([context, "morning", "routine"])
# Different patterns learned for weekday vs weekend
```

## Pattern Storage

### Vector Storage (Qdrant)

Vectors are stored in Qdrant, one point per vector symbol, with the symbol's
name as the payload. Patterns refer to the vector through that `VCTR|` symbol.

```python
# Qdrant collection: vectors_{node_id}_{SERVICE_NAME}
{
  "id": "fbff3e7f-4c49-5059-87ce-a3f350041520",
  "vector": [0.1, 0.2, 0.3, 0.4],
  "payload": {
    "vctr_name": "VCTR|86eaca9a763848a9df5c27e289aa1432f9f88863"
  }
}
```

## Pattern Inspection

### List Patterns

```bash
# One pattern, by name (bare hash or PTRN|hash)
curl "http://localhost:8000/pattern/{pattern_hash}?node_id={node_id}"

# Number of patterns on a node
curl "http://localhost:8000/patterns/count?node_id={node_id}"
```

## Best Practices

### When to Learn

1. **Learn frequently** for fast adaptation (auto-learn)
2. **Learn at boundaries** for discrete tasks (manual)
3. **Learn on demand** for controlled training
4. **Learn continuously** for streaming data

### Pattern Granularity

1. **Fine-grained**: More patterns, precise matching
2. **Coarse-grained**: Fewer patterns, generalization
3. **Multi-level**: Learn at multiple scales

### Memory Management

1. **Clear STM** after learning for clean boundaries
2. **Rolling STM** for overlapping patterns
3. **Monitor pattern count** - pattern storage grows with patterns
4. **Periodic cleanup** for obsolete patterns

### Performance

1. **Batch observations** before learning when possible
2. **Avoid learning after every observation** (use auto-learn)
3. **Index pattern storage** for faster retrieval
4. **Monitor learning latency** - increases with pattern count

## Troubleshooting

### Pattern Not Created

**Symptom**: `/learn` returns an error, or returns `"pattern_name": ""`

**Causes**:
- STM is empty: `400` "Cannot learn from empty STM"
- STM holds only one symbol: `200`, `"status": "learned"`, `"pattern_name": ""`.
  A pattern needs at least two symbols (one event with two symbols is enough).
  Nothing is stored, and the STM is still cleared.
- A store is unavailable: `503` `STORAGE_ERROR`

**Solution**:
```python
# Count symbols, not events, before learning
stm = kato.get_stm()['stm']
if sum(len(event) for event in stm) < 2:
    print("Need at least 2 symbols to learn")
else:
    kato.learn()
```

### Pattern Not Recalled

**Symptom**: No predictions returned

**Causes**:
- `recall_threshold` too high
- No matching patterns in LTM
- Wrong `node_id` (different database)

**Solution**:
```python
# Lower threshold
kato.create_session("my_app", config={"recall_threshold": 0.1})

# Verify patterns exist
# Contact system administrator for pattern verification

# Verify correct node_id
info = kato.get_session_info()
print(f"Connected to: {info['node_id']}")
```

### Duplicate Patterns

**Symptom**: Same pattern appearing multiple times

**Expected**: KATO automatically deduplicates by hash

**If happening**:
- Check if patterns are truly identical
- Verify emotive values (patterns with different emotives have same name but accumulated values)
- Check observation count in pattern metadata

## Related Documentation

- [First Session Tutorial](first-session.md)
- [Predictions Guide](predictions.md)
- [Core Concepts](concepts.md)
- [API Reference](../reference/api/)
