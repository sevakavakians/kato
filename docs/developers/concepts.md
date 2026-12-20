# KATO Core Concepts and Behavior

This document provides a comprehensive reference for KATO's core concepts, behaviors, and implementation details.

## Table of Contents
1. [Core Concepts](#core-concepts)
   - [Minimum Pattern Requirements](#minimum-pattern-requirements)
   - [Temporal Prediction Fields](#temporal-prediction-fields)
2. [Event Processing](#event-processing)
3. [Memory Architecture](#memory-architecture)
4. [Prediction System](#prediction-system)
5. [Learning Behavior](#learning-behavior)
6. [Multi-Modal Processing](#multi-modal-processing)
7. [Deterministic Properties](#deterministic-properties)
8. [Implementation Details](#implementation-details)

## Core Concepts

### Minimum Pattern Requirements

**CRITICAL**: KATO requires at least 1 string in short-term memory (STM) to generate predictions. Single-symbol observations use an optimized fast path that skips the filter pipeline and selects every pattern containing the symbol.

#### Valid Patterns for Predictions:
- **Single string**: `[['hello']]` ✅ (uses single-symbol fast path)
- **Single event with 2+ strings**: `[['hello', 'world']]` ✅
- **Multiple events**: `[['hello'], ['world']]` ✅
- **Mixed event sizes**: `[['a', 'b'], ['c']]` ✅
- **Single string with vectors**: `[['hello', 'VCTR|<hash>']]` ✅

#### Invalid Patterns (No Predictions):
- **Empty STM**: `[]` ❌
- **Empty events**: `[[], [], []]` ❌
  - The vector string is automatically added when vectors are processed

This requirement ensures sufficient context for meaningful pattern matching and prediction generation.

### Temporal Prediction Fields

KATO organizes predictions into temporal segments that provide sophisticated pattern understanding:

- **`past`**: Events that occurred before the current matching position in a learned pattern
- **`present`**: The current matching events (can span multiple events if partially matching)
- **`future`**: Events expected to occur after the current position
- **`missing`**: Symbols that were expected in the present events but were not observed
  - Order is preserved from the original pattern
  - No sorting is applied
- **`extras`**: Symbols that were observed but not expected in the present events
  - Order is preserved as observed
  - No sorting is applied

### Event Structure

KATO organizes observations into **events**, where each event can contain multiple symbols, strings, vectors, and emotives.

```python
# Example observation with multiple strings in one event
observation = {
    'strings': ['hello', 'world'],  # Single event with two strings
    'vectors': [[1.0, 2.0]],        # Vector data
    'emotives': {'joy': 0.8}        # Emotional context
}
```

## Event Processing

### Alphanumeric Sorting Within Events

**Important**: KATO sorts strings alphanumerically within each event while preserving the order of events in a pattern.

#### Examples:

```python
# Input observation
observe({'strings': ['zebra', 'apple', 'banana']})

# Stored in short-term memory as
[['apple', 'banana', 'zebra']]  # Sorted alphanumerically
```

#### Pattern Preservation:
```python
# Three separate observations
observe({'strings': ['z']})
observe({'strings': ['a']})  
observe({'strings': ['m']})

# Short-term memory maintains event order
[['z'], ['a'], ['m']]  # Order preserved, no sorting between events
```

### String Symbol Processing
- Strings are sorted alphanumerically within each event
- Example: `['multi', 'modal']` becomes `['modal', 'multi']`
- Sorting happens at observation time before storage
- Case-sensitive sorting (capitals before lowercase)
- Numeric strings sorted as strings: `['10', '2', '1']` → `['1', '10', '2']`

### Vector Symbol Processing
- Vectors are processed through the vector indexer (VI) to produce vector names
- **Purpose**: Generate string symbols like `VCTR|<hash>` for short-term memory
- These vector strings are always added to STM when vectors are processed
- Vector strings count toward the minimum 2-string requirement for predictions
- Vector symbols appear before string symbols in mixed modality events
- A single user string + vectors = valid pattern (2+ strings total)

### Empty Events
KATO ignores empty events - they do not change short-term memory or affect predictions.

```python
# Empty observation
observe({'strings': [], 'vectors': [], 'emotives': {}})
# Result: No change to short-term memory

# Pattern with empty events
observe({'strings': ['first']})
observe({'strings': []})         # Ignored
observe({'strings': ['second']})
# Short-term memory: [['first'], ['second']]
```

## Memory Architecture

### Short-Term Memory
- Accumulates observations as events
- Each observation creates one event (unless empty)
- Maintains temporal order of events
- Has configurable maximum pattern length
- Auto-learns when limit reached
- Cleared when learning is triggered, based on the session's `stm_mode`:
  - Regular learn(): Completely cleared
  - Auto-learn CLEAR mode: STM completely emptied (original behavior)
  - Auto-learn ROLLING mode: STM keeps its last max_pattern_length - 1 events as a sliding window (continuous learning)

### Long-Term Memory

Long-Term Memory (LTM) is KATO's **permanent knowledge storage** that persists across sessions and service restarts.

**Storage Architecture:**
- Stored per node (kb_id): ClickHouse holds the patterns, Redis the frequencies and statistics, Qdrant the vectors
- Patterns identified by `PTRN|<sha1_hash>` format
- Same pattern always produces same hash
- Persists across short-term memory clears
- Used for generating predictions
- Frequency tracking for repeated patterns

**Database Isolation:**
Each `kb_id` gets its own isolated storage partition:
```
kb_id: "alice"
→ ClickHouse partition: WHERE kb_id = 'alice'
→ Redis namespace: pattern:alice:*
→ All of Alice's learned patterns stored here permanently
```

**Key Differences from STM:**
- **STM**: Temporary (expires with session), stored in Redis
- **LTM**: Permanent (until explicitly deleted), stored in ClickHouse

**Reconnecting to Trained Data:**
Using the same `kb_id` in a new session automatically accesses all previously learned patterns:
```bash
# Day 1: Train with kb_id="alice"
# Patterns stored in ClickHouse with kb_id partition

# Day 7: Create new session with kb_id="alice"
# KATO immediately has access to all Day 1 patterns!
```

For complete details, see [Database Persistence Guide](../users/database-persistence.md).

## Prediction System

### Prediction Generation

Predictions are generated when:
1. A pattern has been learned
2. **At least 1 string is present in short-term memory (STM)** (a single symbol uses the single-symbol fast path)
3. The observed pattern matches a learned pattern with similarity >= `recall_threshold`
   - Default recall_threshold: 0.1 (permissive matching)
   - **CRITICAL**: Patterns with NO matching symbols are NEVER returned regardless of threshold
   - **Purpose**: Rough filter for pattern matching, NOT exact decimal precision
   - Uses heuristic calculations for speed - similarity values are approximate
   - Higher threshold = stricter filtering, fewer predictions
   - Lower threshold = looser filtering, more predictions
   - See [Configuration Guide](../operations/configuration.md#recall_threshold-tuning-guide) for detailed tuning
4. Either strings or vectors are present (not just emotives)

**Note**: If no patterns match above the recall_threshold, no predictions are returned even if all other conditions are met.

**Important**: The 1+ string requirement is enforced in `pattern_processor.py::predict_from()`:
```python
if len(state) >= 1 and self.predict and trigger_predictions:
```

### Prediction Structure

Each prediction includes:
- `name`: Pattern identifier (`PTRN|<hash>`)
- `confidence`: Confidence score (0-1)
- `similarity`: How closely the observation matches the pattern
- `frequency`: How many times this pattern has been learned
- `normalized_entropy`: Energy measure
- `global_normalized_entropy`: Combined energy measure
- `entropy`: Uncertainty measure
- `matches`: Symbols that matched
- `emotives`: Dictionary of emotive values (if learned with the pattern)

### Temporal Field Examples

**Remember**: All examples below assume observations meet the 2+ string requirement. With fewer than 2 strings, no predictions would be generated.

#### Example 1: Simple Sequential Match
```python
# Learned pattern
[['alpha'], ['beta'], ['gamma']]

# Observation (must have 2+ strings for predictions)
[['alpha'], ['beta']]

# Prediction result
{
    'past': [],
    'present': [['alpha'], ['beta']],
    'future': [['gamma']],
    'missing': [],
    'extras': []
}
```

#### Example 2: Partial Event Match with Missing Symbols
```python
# Learned pattern  
[['hello', 'world'], ['foo', 'bar']]

# Observation (missing 'world' and 'bar', but has 2+ strings)
[['hello'], ['foo']]  # Valid: 2 strings total

# Prediction result
{
    'past': [],
    'present': [['hello', 'world'], ['foo', 'bar']],
    'missing': ['world', 'bar'],  # Expected but not observed
    'extras': [],
    'future': []
}
```

#### Example 3: Observation with Extra Symbols
```python
# Learned pattern
[['cat'], ['dog']]

# Observation (with unexpected 'bird' and 'fish')
[['cat', 'bird'], ['dog', 'fish']]  # Valid: 4 strings total

# Prediction result
{
    'past': [],
    'present': [['cat'], ['dog']],
    'missing': [],
    'extras': ['bird', 'fish'],  # Observed but not expected
    'future': []
}
```

#### Example 4: Invalid - Single String (No Predictions)
```python
# Learned pattern
[['alpha'], ['beta'], ['gamma']]

# Observation (only 1 string - invalid)
[['beta']]

# Result: NO PREDICTIONS GENERATED
# The 2-string minimum requirement is not met
```

#### Example 5: Complex Partial Match
```python
# Learned pattern
[['a', 'b', 'c'], ['d', 'e'], ['f', 'g', 'h']]

# Observation (partial matches with extras)
[['a', 'x'], ['d'], ['f', 'g', 'y']]

# Prediction result
{
    'past': [],
    'present': [['a', 'b', 'c'], ['d', 'e'], ['f', 'g', 'h']],
    'missing': ['b', 'c', 'e', 'h'],  # Expected but not seen
    'extras': ['x', 'y'],              # Seen but not expected
    'future': []
}
```

### Contiguous Matching
The `present` field includes all contiguous events that contain matching symbols:
- Events are included in their entirety when they contain ANY matching symbols
- The present spans from the first event with a match to the last event with a match
- ALL symbols within those events are included, even if they weren't observed
- The `missing` field identifies symbols in present events that weren't actually observed
- Not all symbols need to match for an event to be part of the present

Example: If observing `['a', 'c']` from pattern `[['a', 'b'], ['c', 'd'], ['e', 'f']]`:
- Present: `[['a', 'b'], ['c', 'd']]` (complete events with matches)
- Missing: `['b', 'd']` (symbols in present but not observed)
- Future: `[['e', 'f']]` (events after last match)

## Learning Behavior

### Learning Process
1. Learning creates a pattern from the current short-term memory (STM)
2. Patterns are named with format: `PTRN|<sha1_hash>` where hash is SHA1 of pattern data
3. Empty short-term memory produces no pattern
4. Frequency behavior:
   - New patterns start with frequency = 1
   - Frequency increments by 1 each time identical pattern is learned again
   - No patterns exist with frequency = 0 (minimum is 1)
5. **Memory clearing behavior**:
   - **Regular learning (explicit learn() call)**: Short-term memory is COMPLETELY cleared
   - **Auto-learning (max_pattern_length reached)**: Behavior depends on the session's `stm_mode`
     - **CLEAR mode**: STM is completely emptied (matches regular learning)
     - **ROLLING mode**: STM keeps its last max_pattern_length - 1 events, a sliding window for continuous learning

### Auto-Learning
- Triggered ONLY when short-term memory length reaches max_pattern_length
- Creates pattern from full STM, then STM behavior depends on the session's `stm_mode`
- **`stm_mode` Behavior**:
  - **CLEAR** (default): STM is completely emptied after auto-learn (original behavior)
  - **ROLLING**: STM maintained as sliding window (size = max_pattern_length - 1) for continuous learning
- Configurable per session (`max_pattern_length` and `stm_mode` in the session config)
- ROLLING mode enables overlapping pattern learning for streaming data scenarios
- If max_pattern_length not set or is very high, auto-learning won't trigger

## Multi-Modal Processing

KATO processes multiple data types simultaneously within each observation:

### Strings
- Symbolic/textual data
- Sorted alphanumerically within events
- Primary matching mechanism for predictions

### Vectors
- Numeric arrays of any dimension
- Processed by vector indexer (VI)
- Can be used for similarity calculations
- Deterministic hashing: `VCTR|<sha1_hash>`

### Emotives

Emotives represent emotional, utility, or contextual values associated with observations and patterns. They provide a mechanism for attaching and tracking non-symbolic information alongside pattern data.

#### Input Format
- Received as dictionary: `Dict[str, float]`
- Keys: emotive names (e.g., "happiness", "confidence", "arousal")
- Values: numeric (positive/negative, integer/float)
- Example: `{"happiness": 0.8, "confidence": -0.3, "arousal": 1.5}`

#### Data Flow Through KATO

1. **Observation Input** → Emotives received as dictionary
2. **Session Accumulation** → Appended to the session's `emotives_accumulator` by `MemoryManager.process_emotives()`, called from `KatoProcessor.observe()`; nothing is kept on the processor
3. **Current State** → `MemoryManager.process_emotives()` also returns the average of the accumulated emotives: `average_emotives(new_accumulator)`
4. **Pattern Learning** → Appended to the pattern's stored emotives (ClickHouse `patterns_metadata`), keeping the newest entries up to the node maximum
5. **Pattern Storage** → A rolling window of entries, one dict per observation that carried emotives, never averaged before storage
6. **Predictions** → Retrieved patterns include emotives averaged over the newest min(session `persistence`, node maximum) entries of their history

#### Rolling Window Mechanism (node maximum persistence)

The node maximum controls how many historical emotive values are retained for each pattern. It is the node's own `max_persistence` (`POST /sessions/{session_id}/node-config`, 1-100) when set, otherwise the default, 5. It is stored in ClickHouse (`kato.node_config`), and `clear-all` keeps it:

```python
# SuperKnowledgeBase._merge_learned_metadata: append, then keep the newest `window` entries,
# where window is the node maximum (node_max_persistence()), whatever the
# learning session's persistence
updated_emotives = existing_emotives + new_emotives
if len(updated_emotives) > window:
    updated_emotives = updated_emotives[-window:]
```

A session's `persistence` does not change what is stored. It limits how many of the newest stored entries that session's predictions average: `min(session persistence, node maximum)`, the node maximum when unset. A session that has not set its own `persistence` adopts the node maximum and reports it as its `persistence`. The node maximum can be raised or lowered without clearing the node: reads follow it at once, each later learn of a pattern trims that pattern's window to it, and stored windows are not rewritten when it changes.

**Why Rolling Windows?**
- **Adaptation**: Allows patterns to adapt to changing emotional contexts
- **Error Recovery**: Erroneous values eventually drop off
- **Trend Tracking**: Maintains recent history while forgetting old data
- **Memory Efficiency**: Prevents unbounded growth of emotive arrays

**Example with a node maximum of 5:**
```python
# Initial pattern emotives
[{"happiness": 0.8}]

# After 3 more observations with emotives
[{"happiness": 0.8}, {"happiness": 0.6}, {"happiness": 0.9}, {"happiness": 0.7}]

# After 6 total observations with emotives (oldest dropped)
[{"happiness": 0.6}, {"happiness": 0.9}, {"happiness": 0.7}, {"happiness": 0.5}, {"happiness": 0.8}]
```

#### Storage Format

- **In Patterns**: Stored as a list with length ≤ the node maximum, in ClickHouse `patterns_metadata.emotives`
- **Format**: `[{"emotive_name": value, ...}, ...]`, oldest first, each entry as observed
- **Averaging**: When retrieved for predictions, each key is averaged over the entries that carry it
- **Validation**: Every learn trims the array to at most the node maximum

#### Critical Insights

1. **Emotives in Predictions**: Come from previously learned patterns, NOT current observations
2. **Zero Values**: Stored as sent, and counted in the average; a client omits a key to leave it out
3. **Averaging Strategy**: Uses arithmetic mean to aggregate multiple values
4. **Test Requirement**: Must learn pattern WITH emotives to see them in predictions

### Example Multi-Modal Observation
```python
observation = {
    'strings': ['visual', 'input'],        # Sorted to ['input', 'visual']
    'vectors': [[0.1, 0.2], [0.3, 0.4]],  # Two vectors
    'emotives': {
        'happiness': 0.8,
        'confidence': 0.6,
        'arousal': 0.4
    }
}
```

## Deterministic Properties

### Pattern Hashing
Every learned pattern receives a deterministic hash-based identifier:
- Format: `PTRN|<sha1_hash>`
- Same pattern always produces same hash
- Hash covers only the pattern's events (`pattern_data`: its string and `VCTR|` symbols); emotives and metadata are not part of it

### Vector Hashing
Vectors are similarly hashed deterministically:
- Format: `VCTR|<sha1_hash>`
- Consistent across sessions

### Sorting Consistency
- Alphanumeric sorting is consistent across all operations
- Python's default string sorting rules apply
- Case-sensitive (capitals before lowercase)
- Special characters follow ASCII ordering

## Implementation Details

### File Locations
- **Core Processor**: `/kato/workers/kato_processor.py`
- **Vector Handling**: `/kato/representations/vector_object.py`
- **Pattern Representation**: `/kato/representations/pattern.py`
- **Prediction Generation**: `/kato/representations/prediction.py`

### API Response Structure
The REST API cognition endpoint returns:
- `short_term_memory`: Current pattern in memory
- `predictions`: List of prediction objects
- `emotives`: Aggregated emotional context
- `symbols`: Current symbols in short-term memory
- `command`: Any command to execute

### Special Behaviors

#### Case Sensitivity
KATO is case-sensitive in string matching:
- 'Hello' ≠ 'hello'
- Capitals sort before lowercase in alphanumeric ordering

#### Unicode Support
KATO supports Unicode characters:
- Sorted according to Python's Unicode handling
- Non-ASCII characters follow Unicode code points

## Common Patterns and Best Practices

### For Pattern Learning
1. Build patterns with consistent event structures
2. Remember that strings will be sorted within events
3. Use empty observations sparingly (they're ignored)
4. Consider max_pattern_length for auto-learning

### For Predictions
1. Check `future` field for upcoming events
2. Use `missing` field to identify incomplete observations
3. Monitor `extras` field for unexpected inputs
4. Leverage `present` field for context understanding

### Testing Emotives
Always follow this pattern:
1. Learn a pattern WITH emotives
2. Clear short-term memory
3. Observe matching events
4. Check predictions for emotives

```python
# Learn with emotives
for strings, emotives in pattern_with_emotives:
    kato.observe({'strings': strings, 'vectors': [], 'emotives': emotives})
kato.learn()

# Clear and observe
kato.clear_short_term_memory()
kato.observe({'strings': ['trigger'], 'vectors': [], 'emotives': {}})

# Check predictions
predictions = kato.get_predictions()
```

### Testing Vector Processing
Vector tests should be flexible:
```python
# Vectors always create STM entries (their name strings)
stm = kato.get_short_term_memory()
assert isinstance(stm, list)  # Check it's a list
assert len(stm[0]) >= 1  # Should contain at least the vector name string
# Don't assert specific content - depends on indexer
```

## Common Pitfalls to Avoid

1. **Don't expect emotives in predictions without learning them first**
2. **Vectors always produce short-term memory entries** - Their purpose is to generate vector names
3. **Don't sort missing/extras fields - order is preserved**
4. **Don't use frequency checks unnecessarily**
5. **Don't assume specific vector symbol formats - depends on indexer**
6. **Assuming String Order Preservation**: Remember strings are sorted within events
7. **Expecting Empty Events to Matter**: They're ignored completely
8. **Confusing `missing` with `future`**: Missing is within present events only
9. **Ignoring Partial Matches**: Present can include partially matching events
10. **Case Insensitive Matching**: KATO is case-sensitive