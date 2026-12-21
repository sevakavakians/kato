# Pattern Object Specification

Complete specification for KATO pattern data structures.

## Overview

Patterns are learned sequences stored in ClickHouse as long-term memory (LTM). Each pattern represents knowledge extracted from observations.

## Pattern Structure

A pattern as `GET /pattern/{pattern_id}` returns it, in `pattern.pattern` (see
[Retrieval](#3-retrieval)):

```json
{
  "name": "PTRN|afd6d60dae412df84351dde7ecfd8c223ddc3557",
  "pattern_data": [
    ["login"],
    ["view_dashboard"],
    ["logout"]
  ],
  "length": 3,
  "frequency": 3,
  "emotives": [
    {"confidence": 0.8},
    {"confidence": 0.85},
    {"confidence": 0.9}
  ],
  "metadata": {
    "source": ["mobile", "web"]
  },
  "retired": false
}
```

## Fields

### name (string)

**Format**: `PTRN|<sha1_hash>`

**Description**: Unique pattern identifier computed via SHA1 hash of pattern
data. The API reports it with the `PTRN|` prefix; the stores keep the bare hash,
and `GET /pattern/{pattern_id}` takes either form.

**Example**: `PTRN|afd6d60dae412df84351dde7ecfd8c223ddc3557`

**Hash Computation**:

```python
import hashlib

pattern_string = str(pattern_data)
hash_value = hashlib.sha1(pattern_string.encode()).hexdigest()
pattern_name = f"PTRN|{hash_value}"
```

### pattern_data (array[array[string]])

**Description**: Sequence of events, where each event is a list of strings.

**Structure**:

```python
[
  ["symbol1", "symbol2"],  # Event 1
  ["symbol3"],             # Event 2
  ["symbol4", "symbol5"]   # Event 3
]
```

**Rules**:
- Outer array: Temporal sequence of events
- Inner arrays: Symbols within each event
- Symbols are sorted within each event when the node's `sort_symbols` is true (the default)
- Minimum pattern length: 1 event with 2+ total symbols

### length (integer)

**Description**: The number of symbols in the pattern, across all its events
(not the number of events).

### frequency (integer)

**Description**: Number of times this pattern was learned.

**Range**: 1 to n

**Behavior**:
- Starts at 1 when first learned
- Increments each time same pattern re-learned
- Reported with each prediction of the pattern
- Kept in Redis. If a stored pattern's counter is missing there (after a Redis
  loss), `GET /pattern` and predictions both count it as learned once and KATO
  logs a warning. See [Redis Data Protection](../operations/redis-data-protection.md)

**Example**:

```python
frequency=1   # Learned once (rare)
frequency=10  # Learned 10 times (common)
frequency=100 # Learned 100 times (very common)
```

### emotives (array[object])

**Description**: The emotives window: one object per observation that carried
emotives, oldest first.

**Structure**:

```json
[
  {"emotive_name": 0.8},
  {"emotive_name": 0.9, "another_emotive": -0.3}
]
```

**Rules**:
- Each learn appends the emotives of its observations; observations without
  emotives add nothing
- The window keeps the newest entries up to the node maximum (the node's
  `max_persistence`, default 5) and drops the
  oldest, whatever the learning session's `persistence`
- Predictions report the average per emotive of the window's newest
  min(session `persistence`, node maximum) entries

**Example**: the same two-event pattern learned three times, each event with one
value of `e`, with a node maximum of 5: six entries, so the oldest (`1.1`) is dropped:

```json
[{"e": 1.2}, {"e": 2.1}, {"e": 2.2}, {"e": 3.1}, {"e": 3.2}]
```

### metadata (object)

**Description**: Unique string lists (set-union accumulation).

**Structure**:

```json
{
  "key": ["unique", "values", "list"],
  "another_key": ["more", "values"]
}
```

**Rules**:
- Values stored as sorted arrays of unique strings
- Set-union accumulation on re-learning
- No duplicates within each key

**Example**:

```json
{
  "source": ["api", "mobile", "web"],
  "version": ["1.0", "1.1", "2.0"],
  "category": ["user_action"]
}
```

### retired (boolean)

**Description**: `true` when the pattern is retired on the node. A retired
pattern is hidden from predictions but still returned by `GET /pattern`. See
[Pattern retirement](../users/pattern-retirement.md).

## Pattern Lifecycle

### 1. Learning

```python
# STM state
STM: [["login"], ["view_dashboard"], ["logout"]]

# Learn pattern
pattern_name = learn()
→ "PTRN|afd6d60dae412df84351dde7ecfd8c223ddc3557"
→ Pattern stored with frequency=1
```

### 2. Re-Learning

```python
# Same STM sequence observed again
STM: [["login"], ["view_dashboard"], ["logout"]]

# Learn again
pattern_name = learn()
→ "PTRN|afd6d60dae412df84351dde7ecfd8c223ddc3557"  # Same hash
→ Pattern frequency incremented to 2
→ Emotives appended to rolling window
→ Metadata merged via set-union
```

### 3. Retrieval

```bash
GET /pattern/afd6d60dae412df84351dde7ecfd8c223ddc3557?node_id=user_alice
```

**Response**: the pattern is in `pattern.pattern`, and `node_id` is the node's
`kb_id`:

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

A name the node has no pattern for is a `404`:
`{"error": {"code": "NOT_FOUND", "message": "Pattern <pattern_id> not found", "context": {}}}`.

## Storage

Each node's patterns are kept under its `kb_id` (`{node_id}_kato`), by bare hash:

- **ClickHouse `kato.patterns_data`**: one row per pattern, with `pattern_data`,
  `length` and the precomputed filter columns (token set, MinHash and LSH
  signatures)
- **ClickHouse `kato.patterns_metadata`**: the emotives window and the metadata
- **Redis `{kb_id}:frequency:{name}`**: the frequency, counted with atomic
  increments
- **Redis `{kb_id}:retired_patterns`**: the names of retired patterns

Field-level detail: [Database Schema Reference](database-schema.md).

### Qdrant (Vectors)

If pattern contains vector-derived symbols (`VCTR|hash`):

**Collection**: `vectors_<kb_id>`

**Vector Storage**: embeddings at the node's dimension, set by the first vector sent to the node

**Payload**: Links back to pattern via `VCTR|hash` name

## See Also

- [Prediction Object](prediction-object.md) - How patterns generate predictions
- [Observation Object](observation-object.md) - How observations become patterns
- [Learning API](api/learning.md) - Pattern learning endpoints
