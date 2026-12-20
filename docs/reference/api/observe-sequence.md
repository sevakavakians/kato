# observe-sequence Endpoint Documentation

## Overview
The `/observe-sequence` endpoint enables efficient batch processing of multiple observations in a single API call. This endpoint is designed for high-throughput scenarios where multiple events need to be processed sequentially or in isolation.

## Important Conceptual Clarification

**The `/observe-sequence` endpoint processes an array of single-event observations, NOT full sequences.**

Each "observation" in the array represents:
- **One temporal event** (a single moment in time)
- A collection of strings that occur together at that moment
- Optional vectors and emotional values for that event

## API Specification

### Endpoint
`POST /sessions/{session_id}/observe-sequence`

### Request Body
```json
{
  "observations": [
    {
      "strings": ["string1", "string2"],
      "vectors": [[0.1, 0.2, ...]],  // any dimension, one per node
      "emotives": {"joy": 0.8},
      "metadata": {"source": "user_input", "category": "action"},  // Contextual tags
      "unique_id": "optional-custom-id"
    }
  ],
  "learn_after_each": false,    // Learn pattern after each single event
  "learn_at_end": false,         // Learn pattern from accumulated sequence
  "clear_stm_between": false    // Clear STM between events for isolation
}
```

### Response
```json
{
  "status": "completed",
  "processor_id": "my_node",
  "observations_processed": 3,
  "initial_stm_length": 0,
  "final_stm_length": 0,
  "results": [
    {
      "status": "okay",
      "sequence_position": 0,
      "stm_length": 1,
      "time": 1,
      "unique_id": "seq-obs-3f0331e07c7d460e994333d672ac3ed4",
      "auto_learned_pattern": null
    }
  ],
  "auto_learned_patterns": ["PTRN|76d7efca2e96cb5eeddf4e06ac96a0f424630135"],
  "final_learned_pattern": "PTRN|76d7efca2e96cb5eeddf4e06ac96a0f424630135",
  "isolated": false
}
```

`auto_learned_patterns` holds, in order, every pattern name the batch learned:
those learned by hitting `max_pattern_length` mid-sequence, those learned by
`learn_after_each`, and the `learn_at_end` pattern. A learn from an STM of fewer
than two symbols stores nothing and adds `""` to the list (`learn_after_each`
and `learn_at_end` only; an auto-learn that stores nothing adds no entry).
`final_learned_pattern` is what `learn_at_end` produced: `null` when
`learn_at_end` is false or the STM was empty, and `""` when the STM held fewer
than two symbols.
`auto_learn_refused_patterns` lists, in order, the retired patterns that
auto-learn fired on and did not learn; each observation's result carries its own
`auto_learn_refused_pattern`.

## Behavioral Modes

### 1. Sequence Building Mode (Default)
**Settings**: `clear_stm_between=false`

This mode accumulates events into a temporal sequence:

```python
# Input
observations = [
  {"strings": ["user", "login"]},     # Event at T=0
  {"strings": ["user", "browse"]},    # Event at T=1
  {"strings": ["user", "purchase"]}   # Event at T=2
]

# STM Evolution (without learning)
After Event 1: [["login", "user"]]
After Event 2: [["login", "user"], ["browse", "user"]]
After Event 3: [["login", "user"], ["browse", "user"], ["purchase", "user"]]

# Result: A 3-event sequence representing user behavior over time
# Note: If learning is triggered, STM will be empty after learning
```

### 2. Isolated Processing Mode
**Settings**: `clear_stm_between=true`

Each event is processed independently without context from previous events:

```python
# Input
observations = [
  {"strings": ["sensor1", "alert"]},
  {"strings": ["sensor2", "normal"]},
  {"strings": ["sensor3", "warning"]}
]

# STM Evolution (without learning)
Process Event 1: [["alert", "sensor1"]] → Clear
Process Event 2: [["normal", "sensor2"]] → Clear
Process Event 3: [["sensor3", "warning"]]

# Result: Each sensor reading processed independently
# Note: Final STM contains only the last event (unless learning is triggered)
```

Clearing the STM also drops the emotives and metadata observed with the cleared
events, so a pattern learned afterwards holds only the fields of the events it
contains.

## Learning Options

### learn_after_each
When `true`, a pattern is learned after processing each individual event:
- 3 events → 3 separate patterns
- Each pattern represents a single event
- STM is cleared after each learning operation
- Useful for: Learning individual behaviors or states

### learn_at_end
When `true`, a single pattern is learned from all accumulated events:
- 3 events → 1 combined pattern
- Pattern represents the entire sequence
- STM is cleared after learning (empty at the end)
- Useful for: Learning temporal sequences or workflows

### Combined Options
You can combine options for complex scenarios:
```json
{
  "clear_stm_between": true,
  "learn_after_each": true
}
```
Result: Each event is isolated AND learned as its own pattern. STM will be empty after processing.

## Use Cases

### 1. User Behavior Tracking
Track a sequence of user actions:
```python
observations = [
  {"strings": ["page_view", "homepage"]},
  {"strings": ["click", "product_A"]},
  {"strings": ["add_to_cart", "product_A"]},
  {"strings": ["checkout", "complete"]}
]
# Process with learn_at_end=true to learn the purchase journey
```

### 2. Sensor Data Processing
Process independent sensor readings:
```python
observations = [
  {"strings": ["temp_sensor", "25C"], "emotives": {"alert": 0.0}},
  {"strings": ["pressure_sensor", "1013hPa"], "emotives": {"alert": 0.0}},
  {"strings": ["humidity_sensor", "45%"], "emotives": {"alert": 0.2}}
]
# Process with clear_stm_between=true for independent analysis
```

### 3. Time Series Analysis
Build temporal patterns from time series data:
```python
observations = [
  {"strings": ["stock_AAPL", "up"], "vectors": [market_embedding]},
  {"strings": ["stock_AAPL", "up"], "vectors": [market_embedding]},
  {"strings": ["stock_AAPL", "down"], "vectors": [market_embedding]}
]
# Process without isolation to capture temporal dependencies
```

### 4. Batch Document Processing
Process multiple documents efficiently:
```python
observations = [
  {"strings": doc1_keywords, "vectors": [doc1_embedding]},
  {"strings": doc2_keywords, "vectors": [doc2_embedding]},
  {"strings": doc3_keywords, "vectors": [doc3_embedding]}
]
# Process with clear_stm_between=true and learn_after_each=true
# to learn each document independently
```

### 5. Document Tracking with Metadata
Track patterns across document sources using metadata:
```python
observations = [
  {
    "strings": ["alice", "rabbit", "hole"],
    "metadata": {"book": "Alice in Wonderland", "chapter": "1", "page": "5"}
  },
  {
    "strings": ["pool", "tears"],
    "metadata": {"book": "Alice in Wonderland", "chapter": "2", "page": "15"}
  },
  {
    "strings": ["mock", "turtle"],
    "metadata": {"book": "Alice in Wonderland", "chapter": "9", "page": "85"}
  }
]
# Process with learn_at_end=true to learn the pattern
# Result: Pattern metadata will contain:
# {"book": ["Alice in Wonderland"], "chapter": ["1", "2", "9"], "page": ["15", "5", "85"]}
```

## Performance Considerations

1. **Batch Size**: Optimal batch size is 10-100 observations
2. **Memory**: Large batches without STM clearing may exceed persistence limits
3. **Latency**: Single batch call is more efficient than multiple individual calls
4. **Isolation**: Using `clear_stm_between` prevents memory accumulation

## Important Notes

1. **Alphanumeric Sorting**: Strings within each event are automatically sorted alphanumerically
2. **Vector Processing**: Vectors are converted to symbolic names (VCTR|hash) in STM
3. **Emotive Persistence**: Default emotive rolling window is 5 entries per pattern (set per node with `POST /sessions/{session_id}/node-config`)
4. **Metadata Accumulation**: Metadata from all events is accumulated with set-union (unique string lists)
5. **Pattern Naming**: Learned patterns follow the format PTRN|<sha1_hash>
6. **Deterministic**: Same inputs always produce same outputs
7. **Learning Clears STM**: Any learning operation (learn_after_each or learn_at_end) that succeeds clears STM. A refused learn does not; see Error Handling

## Error Handling

**A retired pattern: `409` with code `RETIRED_PATTERN`.** When `learn_at_end` or
`learn_after_each` would learn a pattern retired on the node, nothing is learned
and the session is saved as far as the batch got before the error is returned:

- `learn_at_end`: every observation was applied, and the STM holds them
  (`context.learn_at_end` is `true`).
- `learn_after_each`: the batch stops at the refused observation, whose index is
  `context.observation_index`. Patterns learned before it stay learned, the STM
  holds its event, and later observations are not processed.

Either way the caller is where a refused `POST /learn` leaves it: un-retire the
pattern and `POST /learn`, or `clear-stm` to drop the events. A sequence sent
without doing either is appended to them. Auto-learn on a retired pattern is not an
error; see `auto_learn_refused_patterns` above, and
[pattern retirement](../../users/pattern-retirement.md#re-learning-a-retired-pattern).

Invalid vector dimensions are a `400` carrying `observation_index`. A request body
that fails validation is a `422`. A store that cannot answer (for example
ClickHouse, while an observation's predictions are read) is a `503
STORAGE_ERROR` when nothing in the batch was learned yet: the stored session is
unchanged and the whole request can be sent again. Once a pattern of the batch
is learned, a failure is a `500 DATA_CONSISTENCY_ERROR` whose
`context.persisted` lists the learned patterns and `context.resume_from_index`
where to resume. Any other failure, including one of the final learn, is an
error response; it is never reported as `completed`.

## Example Implementation

```python
import requests

BASE = "http://localhost:8000"

# observe-sequence is session-scoped, so create a session first. node_id selects
# the long-term memory the sequence is learned into.
session_id = requests.post(
    f"{BASE}/sessions",
    json={"node_id": "clickstream"},
).json()["session_id"]

# Build a user session sequence
user_session = {
    "observations": [
        {"strings": ["login", "user123"]},
        {"strings": ["search", "laptops"]},
        {"strings": ["filter", "price_low"]},
        {"strings": ["click", "product_xyz"]},
        {"strings": ["purchase", "product_xyz"]}
    ],
    "learn_at_end": True  # Learn the complete purchase pattern
}

response = requests.post(
    f"{BASE}/sessions/{session_id}/observe-sequence",
    json=user_session
)

if response.status_code == 200:
    result = response.json()
    print(f"Processed {result['observations_processed']} events")
    if result['final_learned_pattern']:
        print(f"Learned pattern: {result['final_learned_pattern']}")
    if result['final_predictions']:
        print(f"Generated {len(result['final_predictions'])} predictions")
```

## See Also
- `/observe` - Single event observation
- `/learn` - Manual pattern learning
- `/predictions` - Get predictions from current STM
- `/stm` - View current short-term memory state