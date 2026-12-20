# KATO System Overview

## Introduction

KATO (Knowledge Abstraction for Traceable Outcomes) is a deterministic memory and prediction system designed for transparent, explainable AI. This document provides a comprehensive overview of KATO's end-to-end behavior, from input processing through prediction generation.

## Core Purpose

KATO serves as an intelligent memory module that:
- Learns patterns of multi-modal events
- Makes temporal predictions based on learned patterns
- Maintains complete transparency and traceability
- Operates deterministically without randomness

## System Architecture

### High-Level Flow

```
Input (Observation) → Processing → Short-Term Memory → Learning → Long-Term Memory
                           ↓
                      Predictions ← Pattern Matching ← Query
```

### FastAPI Architecture

KATO uses a modern FastAPI architecture with direct embedding:

```
Client Request → FastAPI Service (Ports 8001-8003) → Embedded KATO Processor
                           ↓                                    ↓
                    Async Processing              Pattern Storage & Vector DB
                           ↓                            (Isolated by node_id)
                    JSON Response
```

**Key Components:**
- **FastAPI Service**: Modern async web framework with automatic API documentation
- **Embedded Processor**: Each container runs one KATO processor instance
- **Database Isolation**: Each node has isolated data via `node_id`
- **Async Processing**: Non-blocking I/O for high performance

## End-to-End Behavior

### 1. Input Processing

#### Observation Structure
KATO accepts multi-modal observations containing:
- **Strings**: Symbolic/textual data
- **Vectors**: Numeric arrays for continuous data
- **Emotives**: Key-value pairs for emotional context

```python
observation = {
    'strings': ['hello', 'world'],
    'vectors': [[1.0, 2.0]],
    'emotives': {'joy': 0.8, 'confidence': 0.6}
}
```

#### Processing Rules
1. **Alphanumeric Sorting**: Strings within each event are automatically sorted
2. **Event Preservation**: The order of events in a pattern is maintained
3. **Empty Filtering**: Empty observations are completely ignored
4. **Vector Processing**: Vectors are processed through the vector indexer (VI)

#### Example Processing
```python
# Input
observe({'strings': ['zebra', 'apple', 'banana']})

# Stored in Short-Term Memory as
[['apple', 'banana', 'zebra']]  # Sorted alphanumerically

# Sequential observations
observe({'strings': ['z']})
observe({'strings': ['a']})
observe({'strings': ['m']})

# Short-Term Memory maintains event order
[['z'], ['a'], ['m']]  # Order preserved between events
```

### 2. Memory Architecture

#### Short-Term Memory
- **Purpose**: Temporary storage for current observation pattern
- **Behavior**: 
  - Accumulates observations as events
  - Has configurable maximum length (max_pattern_length)
  - Triggers auto-learning when limit reached
  - After learning:
    - Regular learn(): completely cleared
    - Auto-learn with `stm_mode` CLEAR (the default): completely cleared
    - Auto-learn with `stm_mode` ROLLING: keeps the last `max_pattern_length - 1` events, so the next observation learns the next window

#### Long-Term Memory
- **Purpose**: Persistent storage of learned patterns
- **Structure**:
  - Patterns identified by `PTRN|<sha1_hash>` format
  - Deterministic hashing ensures consistency
  - Frequency tracking for repeated patterns
- **Storage**: Persistent database per `node_id` (e.g., "alice_kato")
- **Persistence**: Survives short-term memory clears and service restarts

**Node Isolation:**
Each `node_id` maps to its own isolated storage:
```
node_id = "alice"
→ Database namespace = "alice_kato" (default SERVICE_NAME)
→ All patterns for this node stored permanently
```

**Important**: Using the same `node_id` in future sessions accesses the same trained patterns. See [Database Persistence Guide](database-persistence.md) for details.

### 3. Learning Process

Learning occurs when explicitly triggered or when short-term memory reaches capacity:

1. **Pattern Creation**: Current short-term memory pattern becomes a pattern
2. **Hash Generation**: Deterministic SHA1 hash created from pattern data
3. **Storage**: Pattern stored with identifier `PTRN|<sha1_hash>`
4. **Frequency Update**: Frequency starts at 1 for new patterns, increments if identical pattern learned again
5. **Memory Clear**: 
   - **Regular learning (explicit learn() call)**: Short-term memory COMPLETELY cleared
   - **Auto-learning (max_pattern_length reached)**: with `stm_mode` CLEAR (the default) short-term memory is COMPLETELY cleared; with ROLLING it keeps the last `max_pattern_length - 1` events

```python
# Regular Learning Example
# Short-Term Memory: [['hello'], ['world']]
kato.learn()
# Creates: PTRN|a5b9c3d7... with pattern [['hello'], ['world']] (frequency=1)
# Short-Term Memory after: []  # Completely cleared

# Auto-Learning Example (max_pattern_length=3)
# Short-Term Memory: [['a'], ['b'], ['c']]  # Reaches max
# Auto-learn triggers
# Creates: PTRN|xyz123... with pattern [['a'], ['b'], ['c']]
# Short-Term Memory after: []  # Completely cleared (stm_mode CLEAR)

# Same with stm_mode ROLLING
# Short-Term Memory after: [['b'], ['c']]  # Last max_pattern_length - 1 events kept
# Observing ['d'] auto-learns [['b'], ['c'], ['d']], and so on
```

### 4. Prediction Generation

KATO generates predictions when observations match learned patterns.

**CRITICAL REQUIREMENT**: KATO requires at least 1 string in short-term memory (STM) to generate predictions. Single-symbol observations use an optimized fast path that skips the filter pipeline and selects every pattern containing the symbol.

Valid for predictions:
- Single string: `[['hello']]` ✅ (uses single-symbol fast path)
- Single event with 2+ strings: `[['hello', 'world']]` ✅
- Multiple events: `[['hello'], ['world']]` ✅
- Single string with vectors: `[['hello', 'VCTR|<hash>']]` ✅ (vectors generate string representations)

Invalid (no predictions):
- Empty STM: `[]` ❌
- Empty events: `[[], []]` ❌

When predictions are generated:

#### Temporal Segmentation

Predictions are organized into temporal fields:

- **Past**: Events that occurred before the current match
- **Present**: All contiguous events with matching symbols
- **Future**: Events expected after the current position
- **Missing**: Expected symbols not observed in present — one sub-list per `present` event (so `[[], []]`, not `[]`, when nothing is missing)
- **Extras**: Observed symbols not expected in present — one sub-list per STM event

How you group symbols into events is part of what gets learned. `[['hello', 'world']]`
and `[['hello'], ['world']]` are different patterns: after observing `['hello']`, the
first reports `world` as **missing** (it belongs to the event you are already inside)
while the second reports it as **future**.

#### Example Predictions

##### Simple Sequential Match
```python
# Learned pattern: [['A'], ['B'], ['C']]
# Observation: [['A']]

# Prediction:
{
    'past': [],
    'present': [['A']],
    'future': [['B'], ['C']],
    'missing': [[]],     # one sub-list per PRESENT event
    'extras': [[]]       # one sub-list per STM event
}
```

A lone `[['B']]` also predicts this pattern, with `past: [['A']]` and
`present: [['B']]`. A single symbol matches every pattern that contains it, in
any event. `potential` scores a pattern higher the less of it lies before the
match, so patterns that *start* with the observed symbols rank above patterns
that hold them later, other things equal. `onset_alignment` reports the
position.

##### Partial Match with Missing Symbols
```python
# Learned: [['hello', 'world'], ['foo', 'bar']]
# Observed: [['hello'], ['foo']]  # Missing 'world' and 'bar'

# Prediction (symbols are sorted within an event, so 'foo','bar' -> 'bar','foo'):
{
    'past': [],
    'present': [['hello', 'world'], ['bar', 'foo']],
    'missing': [['world'], ['bar']],
    'extras': [[], []],
    'future': []
}
```

##### Match with Extra Symbols
```python
# Learned: [['cat'], ['dog']]
# Observed: [['cat', 'bird'], ['dog', 'fish']]

# Prediction:
{
    'past': [],
    'present': [['cat'], ['dog']],
    'missing': [[], []],
    'extras': [['bird'], ['fish']],
    'future': []
}
```

#### Prediction Metadata

Each prediction includes:
- **name**: Pattern identifier (PTRN|hash)
- **confidence**: Confidence score (0-1)
- **similarity**: Match quality measure
- **frequency**: Times this pattern was learned
- **emotives**: Emotional context if learned with pattern
- **normalized_entropy/entropy**: Energy and uncertainty measures

### 5. Special Behaviors

#### Emotives Processing
- Must be learned as part of a pattern
- Only appear in predictions from previously learned patterns
- Values are averaged across multiple pathways
- Don't immediately appear from current observations

```python
# Learn with emotives
observe({'strings': ['happy'], 'emotives': {'joy': 0.9}})
observe({'strings': ['day'], 'emotives': {'joy': 0.8}})
kato.learn()

# Later observation triggers emotive prediction
observe({'strings': ['happy']})
# Prediction includes averaged emotives from learned pattern
```

#### Affinity-Weighted Pattern Matching

**Known limitation (being fixed).** Affinity-weighted matching (`affinity_emotive` and the metrics `weighted_similarity`, `weighted_evidence`, `weighted_confidence` and `weighted_snr`) is supported, but its metrics are not yet correct. For an STM of two or more symbols only the observed symbols are weighted and the rest of the pattern counts as zero, so the values overstate the match: a pattern one third observed can score a `weighted_evidence` of 1.0. The metrics have not been measured on any data set. Until they are corrected, read the weighted metrics as indicative rather than ranking on them.

- Symbol affinities (cumulative emotive values per symbol) can be used to weight pattern matching
- Enable by setting `affinity_emotive` in session config to an emotive name (e.g., `"cost"`)
- Tokens with high absolute affinity for the chosen emotive are treated as signal
- Tokens with near-zero affinity are treated as noise and discounted in similarity
- Predictions include both standard and weighted metrics (`weighted_similarity`, etc.)
- To rank signal-rich matches first, set `rank_sort_algo` to a weighted metric such as `weighted_similarity`; the default key, `potential`, does not read them

```python
# Configure session to weight by "cost" emotive
POST /sessions/{session_id}/config
{"config": {"affinity_emotive": "cost"}}

# Predictions now include weighted metrics
# weighted_similarity: 0.782 vs similarity: 0.308
# Noise tokens are discounted, signal tokens dominate
```

#### Vector Processing
- Processed through configurable classifiers
- May generate VCTR|<hash> symbols
- Appear before string symbols in mixed events
- Classifier-dependent short-term memory behavior

#### Deterministic Properties
- Same inputs always produce same outputs
- No randomness in any processing step
- Consistent hashing across sessions
- Reproducible predictions

### 6. API Interface

#### Primary Endpoints

**`/cognition`** - Main processing endpoint
- Accepts observations
- Returns short-term memory, predictions, emotives, symbols
- Supports observe, learn, and query operations

#### Response Structure
```json
{
    "short_term_memory": [["current"], ["events"]],
    "predictions": [{
        "name": "abc123def456789012345678901234567890abcd",
        "past": [],
        "present": [["matching", "events"]],
        "future": [["expected", "next"]],
        "missing": [[]],
        "extras": [[]],
        "confidence": 0.85
    }],
    "emotives": {"joy": 0.7},
    "symbols": ["current", "events"]
}
```

### 7. Deployment Configuration

#### Container Architecture
- Each KATO processor runs as independent FastAPI container
- Direct HTTP access to each container (ports 8001-8003)
- Processor IDs maintain complete database isolation
- Async processing ensures high throughput

#### Scaling Considerations
- Horizontal scaling via multiple FastAPI containers
- Each processor maintains independent memory
- Optional load balancer for traffic distribution
- State persistence through processor lifecycle

## Key Properties

### Deterministic Operation
- Identical inputs produce identical outputs
- No random elements in processing
- Consistent pattern and vector hashing
- Reproducible across sessions

### Full Transparency
- All internal states inspectable
- Every prediction traceable to source
- Complete decision explainability
- No "black box" operations

### Stateful Processing
- Maintains pattern context
- Preserves temporal relationships
- Accumulates learning over time
- Persistent pattern recognition

## Use Cases

KATO excels in scenarios requiring:
- **Pattern Learning**: Learning and recognizing temporal patterns
- **Predictive Analytics**: Anticipating future events from partial observations
- **Explainable AI**: Full traceability of decisions
- **Multi-Modal Processing**: Combining text, numeric, and emotional data
- **Deterministic Processing**: Reproducible results for testing/validation

## Integration Guidelines

When integrating KATO:
1. **Sort Expected Strings**: Account for alphanumeric sorting in tests
2. **Handle Empty Responses**: Empty observations produce no changes
3. **Parse Temporal Fields**: Correctly interpret past/present/future
4. **Track Pattern Hashes**: Use PTRN| prefixes for identification
5. **Preserve State**: Maintain processor affinity for patterns

## Summary

KATO provides a transparent, deterministic memory and prediction system that learns from patterns of multi-modal observations. Its temporal segmentation pattern, combined with full explainability, makes it ideal for applications requiring traceable AI decision-making. The system's stateful nature, distributed architecture, and consistent processing ensure reliable pattern recognition and prediction across diverse use cases.