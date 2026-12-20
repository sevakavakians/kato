# KATO Emotives Processing System

## Table of Contents
1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Processing Pipeline](#processing-pipeline)
4. [Storage Mechanism](#storage-mechanism)
5. [Averaging Algorithm](#averaging-algorithm)
6. [Persistence](#persistence)
7. [Configuration](#configuration)
8. [Examples](#examples)
9. [Best Practices](#best-practices)
10. [Troubleshooting](#troubleshooting)

## Overview

Emotives in KATO are **emotional or utility values** that provide contextual metadata for patterns. They represent subjective dimensions like emotions, preferences, utilities, or any continuous valued attributes that accompany observations.

### Key Concepts
- **Format**: Dictionary mapping string keys to float values
- **Purpose**: Capture contextual state during observations
- **Association**: Stored with learned patterns, one entry per observation that carried emotives
- **Temporal**: Each pattern keeps a rolling window of its latest entries, limited by the node's maximum persistence (5 unless the node sets its own)
- **Averaging**: Values are averaged rather than summed, when predictions are read; storage keeps the entries unaveraged

### Design Philosophy
Emotives are designed to capture **persistent states** rather than cumulative values. This is why KATO uses averaging instead of summation - an emotional state like "happiness" shouldn't double just because two observations occur.

## Architecture

The emotives processing system flows through multiple components:

```
┌─────────────────────────────────────────────┐
│          Input Observation                  │
│     {"joy": 0.8, "arousal": -0.3}          │
└─────────────────┬───────────────────────────┘
                  │
┌─────────────────▼───────────────────────────┐
│       ObservationProcessor                  │
│   • Validates emotive format                │
│   • Ensures float values                    │
└─────────────────┬───────────────────────────┘
                  │
┌─────────────────▼───────────────────────────┐
│          MemoryManager                      │
│   • Appends the dict to the session's       │
│     emotives accumulator (one per           │
│     observation; {} adds nothing)           │
└─────────────────┬───────────────────────────┘
                  │  learn
┌─────────────────▼───────────────────────────┐
│        PatternProcessor.learn_from          │
│   • Passes the accumulator on as a list     │
│   • Never averages before storage           │
└─────────────────┬───────────────────────────┘
                  │
┌─────────────────▼───────────────────────────┐
│      SuperKnowledgeBase.learnPattern        │
│   • Appends the entries to the pattern's    │
│     window; keeps the node maximum's        │
│     number of entries                       │
│   • Stores values as sent, zeros included   │
└─────────────────┬───────────────────────────┘
                  │
┌─────────────────▼───────────────────────────┐
│        Persistent Storage                   │
│   • ClickHouse patterns_metadata.emotives   │
│   • Array of dicts, oldest first            │
│   • Limited by the node maximum             │
└─────────────────┬───────────────────────────┘
                  │
┌─────────────────▼───────────────────────────┐
│         Prediction Output                   │
│   • Emotives from learned patterns          │
│   • Averaged across the newest entries:     │
│     min(session persistence, node maximum)  │
└─────────────────────────────────────────────┘
```

## Processing Pipeline

### 1. Input Validation

```python
# Input format
observation = {
    'strings': ['hello', 'world'],
    'emotives': {
        'happiness': 0.8,
        'confidence': 0.6,
        'arousal': -0.2
    }
}

# Validation checks:
# - Keys must be strings
# - Values must be int or float
# - Empty emotives {} is valid
```

### 2. Accumulation During Observation

```python
# Each observation's emotives dict is appended to the session's
# emotives accumulator. An observation without emotives adds nothing.
[
    {'happiness': 0.8, 'confidence': 0.6},  # From observation 1
    {'happiness': 0.7, 'arousal': 0.3},     # From observation 2
    {'confidence': 0.9}                      # From observation 3
]
```

### 3. Storage When Learning (No Averaging)

```python
# The learn stores the accumulator's entries as they are, one per
# observation, appended to the pattern's window (oldest first):
pattern.emotives = [
    {'happiness': 0.8, 'confidence': 0.6},
    {'happiness': 0.7, 'arousal': 0.3},
    {'confidence': 0.9}
]
# A learn of a new pattern keeps its last entries, up to the node maximum.
# A re-learn appends its entries to the stored window, then keeps the
# node maximum's number of entries, whatever the learning session's
# `persistence`.
```

### 4. Pattern Storage Evolution

Each learn below had one observation with emotives, so it added one entry.

```python
# Initial state
pattern.emotives = []

# After first learning
pattern.emotives = [{'happiness': 0.8}]

# After multiple learnings (node maximum 5)
pattern.emotives = [
    {'happiness': 0.8},
    {'happiness': 0.7, 'calm': 0.5},
    {'happiness': 0.9},
    {'happiness': 0.6, 'calm': 0.8},
    {'happiness': 0.85}
]

# Next learning pushes out oldest
pattern.emotives = [
    {'happiness': 0.7, 'calm': 0.5},  # 0.8 dropped
    {'happiness': 0.9},
    {'happiness': 0.6, 'calm': 0.8},
    {'happiness': 0.85},
    {'happiness': 0.75, 'calm': 0.6}  # New entry
]
```

### 5. Retrieval in Predictions

When patterns are recalled for predictions, emotives are:
1. Retrieved from the pattern's rolling window
2. Cut to the newest min(session `persistence`, node maximum) entries (all of
   the window's entries, up to the node maximum, when the session sets no
   `persistence`)
3. Averaged per key, over the entries that carry that key
4. Included in the prediction output

```python
# Prediction includes averaged emotives from pattern
prediction = {
    'name': 'PTRN|abc123...',
    'emotives': {
        'happiness': 0.76,  # Average of window values
        'calm': 0.63        # Average where present
    },
    'confidence': 0.85,
    # ... other prediction fields
}
```

## Storage Mechanism

### Pattern Data Schema

```python
# A pattern's emotives: the `emotives` column of ClickHouse
# `patterns_metadata` (frequency is kept in Redis)
"emotives": [
    {"joy": 0.8, "confidence": 0.6},
    {"joy": 0.7},
    {"confidence": 0.9, "arousal": 0.3}
]
# One entry per observation that carried emotives, oldest first,
# at most the node maximum's number of entries
```

### Update Operation

On every learn, `SuperKnowledgeBase.learnPattern` reads the pattern's stored
row, appends the learn's entries to its `emotives` window, keeps the newest
entries up to the node maximum, and writes the row back through
`MetadataRouter.upsert_pattern_metadata`.

### Zero Values Are Kept

Entries are stored exactly as observed, zeros included: `{"calm": 0.0}` is
stored, and it counts toward the average of `calm`. Whether a zero is sent is
the client's choice: to leave a value out, omit its key from the observation's
emotives.


## Averaging Algorithm

The `average_emotives` function implements arithmetic mean calculation. It runs when
predictions are read, over the pattern's window; it is not applied before storage:

```python
def average_emotives(record: List[Dict[str, float]]) -> Dict[str, float]:
    """
    Average emotives across multiple observations.
    
    Args:
        record: List of emotive dictionaries
        
    Returns:
        Dictionary with averaged values per key
    """
    # Collect all values per key
    new_dict = {}
    for bunch in record:
        for key, value in bunch.items():
            if key not in new_dict:
                new_dict[key] = [value]
            else:
                new_dict[key].append(value)
    
    # Calculate arithmetic mean
    avg_dict = {}
    for key, values in new_dict.items():
        if len(values) > 0:
            avg_dict[key] = sum(values) / len(values)
        else:
            avg_dict[key] = 0.0
    
    return avg_dict
```

### Example Calculation

```python
# Input
emotives_list = [
    {'happy': 0.8, 'sad': 0.2},
    {'happy': 0.6},
    {'sad': 0.4, 'angry': 0.3}
]

# Processing
# happy: [0.8, 0.6] → 1.4 / 2 = 0.7
# sad: [0.2, 0.4] → 0.6 / 2 = 0.3
# angry: [0.3] → 0.3 / 1 = 0.3

# Output
result = {
    'happy': 0.7,
    'sad': 0.3,
    'angry': 0.3
}
```

## Persistence

Persistence has two levels: the node's maximum, which sets how many emotive
entries each pattern stores, and a session's `persistence`, which sets how many
of them that session's predictions average.

### Configuration

| Parameter | Default | Range | Description |
|-----------|---------|-------|-------------|
| `max_persistence` (node config) | `5` | 1-100 | The node maximum: number of emotive entries each pattern of the node keeps |
| `persistence` (session config) | the node maximum | 1-100 | Number of the newest stored entries this session's predictions average, capped at the node maximum |

**Storage follows the node maximum.** Every learn (learn endpoint, auto-learn,
observe-sequence) appends its entries to the pattern's window and trims it to
the node maximum, whatever the learning session's `persistence`.

**Reads follow the session.** A session's predictions average the newest
min(session `persistence`, node maximum) entries of each pattern's window. With
a node maximum of 5, a session with `persistence: 3` averages the newest 3; a
session with `persistence: 5`, `8` or unset averages the newest 5. A session's
`persistence` never changes what is stored, so sessions with different values
read the same pattern differently.

**The node maximum is node-scoped.** It applies to every session of the
node_id and outlives the session that set it. It is stored in ClickHouse
(`kato.node_config`), not in Redis, so Redis loss does not affect it, and
`clear-all` keeps it: it is the node's configuration, not its memory.

**A session without its own `persistence` adopts the node maximum.** Its
create-session response, `GET /sessions/{session_id}` and
`GET /sessions/{session_id}/config` report the node maximum as its
`persistence`.

**There is no server setting.** KATO refuses to start when the `PERSISTENCE`
environment variable, or `learning.persistence` in a `KATO_CONFIG_FILE`, is
set.

**It can be raised or lowered at any time, without clearing the node.**
- Reads follow it at once.
- Each later learn of a pattern trims that pattern's window to it.
- Stored windows are not rewritten when it changes. After a lower and then a
  raise, a pattern not learned in between still holds entries beyond the
  lowered value, and its averages can use them again; a pattern learned while
  the maximum was lower lost those entries.

### Effects of Different Values

These apply to the read window: min(session `persistence`, node maximum).

#### Read window of 1
- **Behavior**: Only uses the latest emotive values
- **Adaptation**: Instant - patterns immediately reflect new emotives
- **Memory**: No historical context
- **Use Case**: Rapidly changing environments

#### Read window of 5 (Default)
- **Behavior**: Uses the last 5 emotive entries
- **Adaptation**: Balanced - smooths over recent history
- **Memory**: Recent context maintained
- **Use Case**: Most applications

#### Read window of 10+
- **Behavior**: Long rolling window
- **Adaptation**: Slow - changes are gradual
- **Memory**: Extended historical context
- **Use Case**: Stable environments, long-term patterns

### Setting Persistence

The node maximum, through any session of the node:

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/node-config \
  -H "Content-Type: application/json" \
  -d '{"max_persistence": 10}'
# {"status": "okay", "session_id": "...", "node_id": "...",
#  "max_persistence": 10, "sort_symbols": true,
#  "vector_event_mode": "neighbors_plus_self", "vector_search_limit": 3,
#  "sources": {"max_persistence": "node", "sort_symbols": "default",
#              "vector_event_mode": "default", "vector_search_limit": "default"}}

# Read it; sources.max_persistence is "default" when the node uses the default, 5
curl http://localhost:8000/sessions/$SESSION_ID/node-config

# Remove the node's own value (back to the default, 5)
curl -X POST http://localhost:8000/sessions/$SESSION_ID/node-config \
  -H "Content-Type: application/json" \
  -d '{"max_persistence": null}'
```

A session's read window, at creation or later:

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/config \
  -H "Content-Type: application/json" \
  -d '{"config": {"persistence": 2}}'
```

## Configuration

### Environment Variables

No environment variable configures emotives. The stored window is each node's
`max_persistence` (default 5, set with `POST /sessions/{session_id}/node-config`),
and setting `PERSISTENCE` stops KATO from starting.

### Emotive Dimensions

There are no predefined emotive dimensions - you can use any string keys:

```python
# Valid emotive dictionaries
{'happiness': 0.8, 'sadness': 0.2}
{'arousal': 0.5, 'valence': 0.7}
{'utility': 0.9, 'cost': -0.3}
{'custom_dimension_1': 0.4}
```

### Value Ranges

- **Typical Range**: -1.0 to 1.0 or 0.0 to 1.0
- **No Hard Limits**: Any float value is accepted
- **Zero Values**: Stored as sent, and counted in the average; omit a key to leave it out

## Examples

### Example 1: Emotional Context in Conversation

```python
# Observation 1: Greeting
observe({
    'strings': ['hello', 'how', 'are', 'you'],
    'emotives': {'friendliness': 0.9, 'formality': 0.3}
})

# Observation 2: Question
observe({
    'strings': ['what', 'is', 'weather', 'today'],
    'emotives': {'curiosity': 0.7, 'friendliness': 0.8}
})

# Learn pattern
learn()

# Pattern stored with one entry per observation:
# [{'friendliness': 0.9, 'formality': 0.3},
#  {'curiosity': 0.7, 'friendliness': 0.8}]
# Predictions average them per key:
# friendliness: (0.9 + 0.8) / 2 = 0.85
# formality: 0.3 / 1 = 0.3
# curiosity: 0.7 / 1 = 0.7
```

### Example 2: Sensor Data with Utility Values

```python
# Temperature readings with comfort utility
observations = [
    {
        'strings': ['temp_sensor_1', 'reading_normal'],
        'emotives': {'comfort': 0.8, 'energy_cost': -0.2}
    },
    {
        'strings': ['temp_sensor_2', 'reading_high'],
        'emotives': {'comfort': 0.3, 'energy_cost': -0.7}
    }
]

# Both entries are stored; predictions average them:
# comfort: (0.8 + 0.3) / 2 = 0.55
# energy_cost: (-0.2 + -0.7) / 2 = -0.45
```

### Example 3: Rolling Window Evolution

```python
# Node maximum 3; each learn had one observation with emotives

# Initial learning
pattern.emotives = [{'joy': 0.8}]

# Second learning
pattern.emotives = [{'joy': 0.8}, {'joy': 0.6, 'calm': 0.7}]

# Third learning
pattern.emotives = [
    {'joy': 0.8},
    {'joy': 0.6, 'calm': 0.7},
    {'joy': 0.9}
]

# Fourth learning (window full, oldest dropped)
pattern.emotives = [
    {'joy': 0.6, 'calm': 0.7},  # First entry dropped
    {'joy': 0.9},
    {'joy': 0.7, 'calm': 0.8}   # New entry
]

# Prediction will average current window:
# joy: (0.6 + 0.9 + 0.7) / 3 = 0.73
# calm: (0.7 + 0.8) / 2 = 0.75
```

### Example 4: Multi-Modal Pattern with Emotives

```python
# Combining text, vectors, and emotives
observation = {
    'strings': ['user_input', 'question'],
    'vectors': [[0.1, 0.2, 0.3]],  # Embedding
    'emotives': {
        'confidence': 0.7,
        'urgency': 0.3,
        'sentiment': 0.5
    }
}

# Process observation
processor.observe(observation)

# Emotives flow through:
# 1. Validated by ObservationProcessor
# 2. Accumulated by MemoryManager
# 3. Stored by SuperKnowledgeBase, one entry per observation
# 4. Averaged per key when predictions are read
```

## Emotives in Batch Operations (observe_sequence)

### Overview

The `observe_sequence` endpoint supports emotives on individual observations within the batch. **Importantly, the placement of emotives within the sequence does not affect the final learned pattern** - each observation's emotives are stored as one entry, and predictions average all entries together, per key.

### Placement Independence

Whether emotives are provided in the first observation, last observation, or distributed across multiple observations, the averaged emotives in predictions will be identical, as long as no more observations carry emotives than the read window, min(session `persistence`, node maximum) (the stored window keeps only the node maximum's number of entries, and predictions average only the newest read-window entries):

```python
# Example 1: All emotives in first observation
observations_first = [
    {'strings': ['A'], 'emotives': {'joy': 0.8, 'confidence': 0.6}},
    {'strings': ['B'], 'emotives': {}}
]

# Example 2: All emotives in last observation
observations_last = [
    {'strings': ['A'], 'emotives': {}},
    {'strings': ['B'], 'emotives': {'joy': 0.8, 'confidence': 0.6'}}
]

# Example 3: Emotives distributed
observations_distributed = [
    {'strings': ['A'], 'emotives': {'joy': 0.8}},
    {'strings': ['B'], 'emotives': {'confidence': 0.6}}
]

# All three produce the SAME averaged emotives in predictions:
# {'joy': 0.8, 'confidence': 0.6}
```

### Accumulation Process

1. **During Sequence Processing**: Each observation's emotives are added to the accumulator
2. **When Learning**: The entries are appended to the pattern's window, unaveraged; the window keeps the node maximum's number of entries
3. **When Predicting**: `average_emotives()` averages the newest min(session `persistence`, node maximum) entries of the window, per key

### Use Cases

This placement independence is useful for:

**1. Flexible Data Formats**
```python
# Some observations may have emotives, others may not
observations = [
    {'strings': ['event1'], 'emotives': {'mood': 0.7}},
    {'strings': ['event2'], 'emotives': {}},  # No emotives
    {'strings': ['event3'], 'emotives': {'mood': 0.9}}
]
# Predictions will show mood: (0.7 + 0.9) / 2 = 0.8
```

**2. Different Emotive Dimensions Per Observation**
```python
# Each observation can contribute different emotive dimensions
observations = [
    {'strings': ['greeting'], 'emotives': {'friendliness': 0.9}},
    {'strings': ['question'], 'emotives': {'curiosity': 0.7}},
    {'strings': ['farewell'], 'emotives': {'friendliness': 0.8, 'sadness': 0.3}}
]
# Predictions will show:
# - friendliness: (0.9 + 0.8) / 2 = 0.85
# - curiosity: 0.7
# - sadness: 0.3
```

**3. Consolidated Emotives**
```python
# Provide all emotives in one observation for convenience
observations = [
    {'strings': ['A'], 'emotives': {'joy': 0.8, 'confidence': 0.6, 'energy': 0.7}},
    {'strings': ['B'], 'emotives': {}},
    {'strings': ['C'], 'emotives': {}}
]
# Pattern will have all three emotive dimensions
```

### Best Practice for observe_sequence

While emotives can be placed anywhere in the sequence, for clarity and maintainability:

**Option 1: Consolidate in First Observation**
```python
observations = [
    {'strings': ['event1'], 'emotives': {'joy': 0.8, 'confidence': 0.6}},  # All emotives here
    {'strings': ['event2'], 'emotives': {}},
    {'strings': ['event3'], 'emotives': {}}
]
```

**Option 2: Distribute Based on Semantic Meaning**
```python
observations = [
    {'strings': ['greeting'], 'emotives': {'friendliness': 0.9}},     # Emotive for greeting
    {'strings': ['question'], 'emotives': {'curiosity': 0.7}},        # Emotive for question
    {'strings': ['answer'], 'emotives': {'helpfulness': 0.8}}         # Emotive for answer
]
```

Both approaches produce equivalent results - choose based on your application's semantics and clarity needs.

## Best Practices

### 1. Choose Meaningful Dimensions

Use emotive keys that represent meaningful states in your domain:
- **Conversational AI**: sentiment, engagement, formality
- **IoT/Sensors**: comfort, efficiency, reliability
- **Games**: excitement, difficulty, satisfaction
- **Healthcare**: pain_level, stress, alertness

### 2. Normalize Value Ranges

Keep values in consistent ranges for easier interpretation:
```python
# Good: Normalized to [0, 1]
{'happiness': 0.8, 'energy': 0.6}

# Good: Normalized to [-1, 1]
{'valence': 0.5, 'arousal': -0.3}

# Avoid: Mixed scales
{'happiness': 0.8, 'energy': 75}  # Different scales
```

### 3. Set Appropriate Persistence

Match the read window (the session's `persistence`, capped at the node
maximum) to your use case, and set the node maximum to the largest window any
session of the node needs:
- **Real-time systems**: 1-3 for quick adaptation
- **Stable patterns**: 5-10 for smoothing
- **Long-term learning**: 10+ for historical context

### 4. Handle Missing Dimensions

Not all observations need all dimensions:
```python
# Valid - different dimensions per observation
obs1 = {'emotives': {'happy': 0.8}}
obs2 = {'emotives': {'sad': 0.3}}
obs3 = {'emotives': {'happy': 0.7, 'sad': 0.2}}
```

### 5. Use Emotives for Context, Not Control

Emotives provide context but don't directly control behavior:
- They're stored with patterns
- They appear in predictions
- Your application decides how to use them

## Troubleshooting

### Issue: Emotives Not Appearing in Predictions

**Symptom**: Predictions have empty or missing emotives field

**Causes & Solutions**:

1. **No emotives during learning**:
   ```python
   # Check that emotives were provided during observations
   observe({'strings': [...], 'emotives': {'key': value}})
   ```

2. **Pattern learned without emotives**:
   - Patterns must be re-learned with emotives
   - Existing patterns won't retroactively gain emotives


### Issue: Emotives Not Averaging Correctly

**Symptom**: Unexpected emotive values in predictions

**Solutions**:

1. Check accumulation:
   ```python
   # Emotives accumulate across ALL observations before learning
   observe(obs1)  # One entry added
   observe(obs2)  # One entry added
   learn()        # Both entries stored; predictions average the window
   ```

2. Verify the node maximum and the reading session's window:
   ```bash
   curl http://localhost:8000/sessions/$SESSION_ID/node-config | jq .max_persistence
   curl http://localhost:8000/sessions/$SESSION_ID/config | jq .config.persistence
   ```
   Each learn trims the stored window to the node maximum; predictions average
   the newest min(session `persistence`, node maximum) entries.

3. Inspect stored pattern:
   ```python
   # Check storage via API or direct query
   pattern = api.get_pattern('PTRN|...')
   print(pattern['emotives'])  # See rolling window
   ```

4. Check for zeros: a zero is a value, so `{'joy': 0.0}` lowers the average
   of `joy`. Omit the key when there is no value to record.

### Issue: Emotives Growing Unbounded

**Symptom**: Memory usage increasing due to emotives

**Solution**: Check the node maximum (`GET /sessions/{session_id}/node-config`)
and lower it if it is larger than any session of the node reads
```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/node-config \
  -H "Content-Type: application/json" \
  -d '{"max_persistence": 5}'  # Reasonable limit
```

### Issue: Rapid Emotive Changes Not Reflected

**Symptom**: Patterns seem "stuck" on old emotive values

**Solution**: Reduce the session's `persistence` (or the node maximum) for
faster adaptation
```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/config \
  -H "Content-Type: application/json" \
  -d '{"config": {"persistence": 1}}'  # Immediate adaptation (2: very responsive)
```

### Issue: Emotive Values Too Volatile

**Symptom**: Predictions show rapidly fluctuating emotives

**Solution**: Increase the session's `persistence`, raising the node maximum
if it caps it, for smoothing
```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/node-config \
  -H "Content-Type: application/json" \
  -d '{"max_persistence": 10}'
curl -X POST http://localhost:8000/sessions/$SESSION_ID/config \
  -H "Content-Type: application/json" \
  -d '{"config": {"persistence": 10}}'  # More stable averaging
```

## Implementation Details

### Data Flow

1. **Input**: `Dict[str, float]` with observation
2. **Validation**: `ObservationProcessor.validate_observation()`
3. **Accumulation**: `MemoryManager.process_emotives()` appends to the session's accumulator
4. **Learning**: `PatternProcessor.learn_from()` passes the accumulator on, unaveraged
5. **Storage**: `SuperKnowledgeBase.learnPattern()` appends to the pattern's window and trims it to the node maximum (`node_max_persistence()`: the node's own value from ClickHouse `kato.node_config`, or 5), whatever the learning session's `persistence`
6. **Averaging**: `average_emotives()` from `metrics.py`, when predictions are built, over the newest min(session `persistence`, node maximum) entries
7. **Retrieval**: Included in `Prediction` objects

### Key Files

- `kato/workers/observation_processor.py`: Validation
- `kato/workers/memory_manager.py`: Accumulation
- `kato/workers/pattern_processor.py`: Learning, and averaging for predictions
- `kato/informatics/knowledge_base.py`: Rolling window (`learnPattern`, `_merge_learned_metadata`)
- `kato/informatics/metrics.py`: Averaging function
- `kato/storage/metadata_router.py`: ClickHouse `patterns_metadata` reads and writes
- `kato/representations/prediction.py`: Output format

### Storage Operations

```sql
-- A pattern's stored window. kb_id is the node_id followed by _<SERVICE_NAME>
-- (e.g. my_node_kato); name is the plain hash, without the PTRN| prefix.
SELECT argMax(emotives, version)
FROM kato.patterns_metadata
WHERE kb_id = '<kb_id>' AND name = '<pattern hash>'
GROUP BY name
```

## See Also

- [Pattern Matching](pattern-matching.md) - How patterns are matched
- [Vector Processing](vector-processing.md) - How vectors are processed
- [System Overview](../developers/architecture.md) - Overall KATO architecture
- [Configuration Management](../developers/configuration-management.md) - All configuration options
- [API Reference](../users/api-reference.md) - API endpoints for observations with emotives