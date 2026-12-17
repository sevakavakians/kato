# Your First KATO Session

Complete tutorial for creating your first KATO session and understanding core workflows.

## Prerequisites

- KATO installed and running (see [Installation Guide](installation.md))
- `curl` and `jq` installed (or use Python examples)
- Basic understanding of REST APIs

## Overview

In this tutorial, you'll:
1. Create a session with a `node_id`
2. Send observations to build short-term memory
3. Learn a pattern
4. Get predictions from partial input
5. Understand data persistence

**Time Required**: ~10 minutes

## Step 1: Verify KATO is Running

```bash
# Check KATO health
curl http://localhost:8000/health | jq .
```

**Response** (the numbers vary):
```json
{
  "status": "healthy",
  "processor_status": "healthy",
  "service_name": "kato",
  "uptime_seconds": 9.8,
  "issues": [],
  "metrics_collected": 37,
  "last_collection": 1797538871.35,
  "active_sessions": 0,
  "timestamp": "2026-12-17T20:21:16.139050+00:00",
  "worker_pid": 10
}
```

`"status": "healthy"` is the answer to look for.

If this fails, ensure services are running:
```bash
./start.sh start
docker compose ps  # All services should show "Up"
```

## Step 2: Create a Session

Every interaction with KATO requires a session. Sessions have:
- **session_id**: Temporary identifier (expires after TTL)
- **node_id**: Permanent identifier linking to trained patterns

```bash
# Create session with node_id
curl -X POST http://localhost:8000/sessions \
  -H "Content-Type: application/json" \
  -d '{
    "node_id": "tutorial_morning_routine",
    "config": {
      "recall_threshold": 0.1,
      "max_predictions": 50
    }
  }' | jq .
```

**Response** (`session_config` lists every setting of the session; some are left out here):
```json
{
  "session_id": "session-f96f87107159477491358f1d20330653-1797538876143",
  "node_id": "tutorial_morning_routine",
  "created_at": "2026-12-17T20:21:16.143662Z",
  "expires_at": "2026-12-17T21:21:16.143662Z",
  "ttl_seconds": 3600,
  "metadata": {},
  "session_config": {
    "max_pattern_length": 0,
    "persistence": 5,
    "recall_threshold": 0.1,
    "max_predictions": 50,
    "sort_symbols": true,
    "use_token_matching": true,
    "stm_mode": "CLEAR",
    "rank_sort_algo": "potential"
  },
  "ignored_config_keys": []
}
```

**Save the session_id**:
```bash
export SESSION_ID="session-f96f87107159477491358f1d20330653-1797538876143"  # Use your actual session_id
```

**Key Concepts**:
- **session_id**: Temporary - expires after 1 hour (default)
- **node_id**: Permanent - links to database namespace `{node_id}_kato` (the node's `kb_id`)
- Same **node_id** = Same trained patterns (always)

## Step 3: Send Observations

Build up short-term memory by sending observations representing a morning routine.

### Observation 1: Wake Up

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{
    "strings": ["alarm", "wake_up"],
    "vectors": [],
    "emotives": {"energy": -0.3}
  }' | jq .
```

**Response**:
```json
{
  "status": "okay",
  "session_id": "session-f96f87107159477491358f1d20330653-1797538876143",
  "processor_id": "tutorial_morning_routine",
  "stm_length": 1,
  "time": 1,
  "unique_id": "obs-7eb84811d93d404aaa8165c6ad765289",
  "auto_learned_pattern": null,
  "auto_learn_refused_pattern": null,
  "vector_search": null
}
```

`stm_length` is the number of events now in short-term memory. `unique_id`
names this observation.

**Note**: Strings are sorted alphabetically within each event (the session's
`sort_symbols`, on by default). Step 4 shows it: `["shower", "get_dressed"]` is
stored as `["get_dressed", "shower"]`.

### Observation 2: Shower

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{
    "strings": ["shower", "get_dressed"],
    "vectors": [],
    "emotives": {"energy": 0.2}
  }' | jq .
```

### Observation 3: Breakfast

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{
    "strings": ["breakfast", "coffee"],
    "vectors": [],
    "emotives": {"energy": 0.5, "joy": 0.8}
  }' | jq .
```

### Observation 4: Leave

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{
    "strings": ["leave_home", "drive_to_work"],
    "vectors": [],
    "emotives": {"energy": 0.6}
  }' | jq .
```

## Step 4: View Short-Term Memory

```bash
curl http://localhost:8000/sessions/$SESSION_ID/stm | jq .
```

**Response**:
```json
{
  "stm": [
    ["alarm", "wake_up"],
    ["get_dressed", "shower"],
    ["breakfast", "coffee"],
    ["drive_to_work", "leave_home"]
  ],
  "session_id": "session-f96f87107159477491358f1d20330653-1797538876143",
  "length": 4
}
```

**Key Observations**:
- Each event contains sorted strings
- STM preserves temporal order of events
- 4 events of 2 symbols each; a learned pattern's `length` counts symbols, so it will be 8

## Step 5: Learn the Pattern

Convert short-term memory into a long-term pattern.

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/learn | jq .
```

**Response**:
```json
{
  "status": "learned",
  "pattern_name": "PTRN|a9f415d561e16b34a33ad4b1bb5ab55d1a96aa3d",
  "session_id": "session-<id>",
  "processor_id": null,
  "message": "Learned pattern PTRN|a9f415d561e16b34a33ad4b1bb5ab55d1a96aa3d from 4 events",
  "replayed": false
}
```

**What Just Happened**:
1. KATO created a pattern from STM
2. Pattern assigned unique name: `PTRN|` plus the SHA1 hash of its events
3. Pattern stored under the node's namespace `tutorial_morning_routine_kato`
4. Emotives stored as a rolling window, one entry per observation:
   `[{"energy": -0.3}, {"energy": 0.2}, {"energy": 0.5, "joy": 0.8}, {"energy": 0.6}]`
5. STM cleared (the default `stm_mode` is `CLEAR`)

To see the stored pattern:
```bash
curl "http://localhost:8000/pattern/a9f415d561e16b34a33ad4b1bb5ab55d1a96aa3d?node_id=tutorial_morning_routine" | jq .
```

## Step 6: Clear Short-Term Memory

Prepare for testing recall by clearing STM. The learn already cleared it; this
is the call to use whenever you want an empty STM.

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/clear-stm | jq .
```

**Response**:
```json
{
  "status": "cleared",
  "session_id": "session-<id>"
}
```

## Step 7: Test Pattern Recall

Send partial input and get predictions.

### Partial Input: First Event Only

```bash
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{
    "strings": ["alarm", "wake_up"],
    "vectors": [],
    "emotives": {}
  }' | jq .
```

### Get Predictions

```bash
curl http://localhost:8000/sessions/$SESSION_ID/predictions | jq .
```

**Response**:
```json
{
  "predictions": [
    {
      "past": [],
      "present": [["alarm", "wake_up"]],
      "future": [
        ["get_dressed", "shower"],
        ["breakfast", "coffee"],
        ["drive_to_work", "leave_home"]
      ],
      "missing": [[]],
      "extras": [[]],
      "name": "a9f415d561e16b34a33ad4b1bb5ab55d1a96aa3d",
      "type": "prototypical",
      "similarity": 0.4,
      "potential": 16.646,
      "good_odds": 5.852,
      "bayesian_posterior": 0.983,
      "evidence": 0.25,
      "confidence": 1.0,
      "snr": 1.0,
      "emotives": {
        "energy": 0.25,
        "joy": 0.8
      }
    }
  ],
  "future_potentials": [
    {"next_event": ["get_dressed", "shower"], "probability": 1.0, "supporting_patterns": 1}
  ],
  "ends_here": 0.0,
  "chance_posterior": 0.017,
  "count": 1
}
```

Only some of the prediction's fields are shown. The full list is in the [Prediction Object Reference](../reference/prediction-object.md).

**Understanding Predictions**:
- **past**: Events before first match (empty - we matched from beginning)
- **present**: Events containing matches (our input)
- **future**: Events expected after last match (next 3 steps)
- **missing**: Expected symbols not observed (empty - both symbols of the event were observed)
- **extras**: Observed symbols not expected (empty)
- **similarity**: 0.4 = 2 of the pattern's 8 symbols observed, and nothing else: `2 × 2 / (8 + 2)`
- **evidence**: 0.25 = a quarter of the pattern observed; **confidence**: 1.0 = the matched event observed in full
- **potential**: 16.646 = the ranking score. It matters when several patterns compete; here there is one
- **good_odds**: 5.852 bits = the observation is about 58 times more probable under this pattern than by chance
- **future_potentials**: the next event, with its probability
- **ends_here**: 0.0 = the probability that nothing follows. The pattern goes on, so an event does
- **chance_posterior**: 0.017 = the probability that nothing learned explains this observation
- **emotives**: the pattern's emotives, averaged per emotive: `energy` 0.25 is the mean of the four learned values (-0.3, 0.2, 0.5, 0.6), and `joy` 0.8 its one value

## Step 8: Test Partial Recall

Send different starting point.

### Clear and Observe Middle of Pattern

```bash
# Clear STM
curl -X POST http://localhost:8000/sessions/$SESSION_ID/clear-stm

# Observe breakfast (event 3 of 4)
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{
    "strings": ["breakfast", "coffee"],
    "vectors": [],
    "emotives": {}
  }'

# Get predictions
curl http://localhost:8000/sessions/$SESSION_ID/predictions | jq .
```

**Response**:
```json
{
  "predictions": [
    {
      "past": [
        ["alarm", "wake_up"],
        ["get_dressed", "shower"]
      ],
      "present": [["breakfast", "coffee"]],
      "future": [["drive_to_work", "leave_home"]],
      "missing": [[]],
      "extras": [[]],
      "name": "a9f415d561e16b34a33ad4b1bb5ab55d1a96aa3d",
      "type": "prototypical",
      "similarity": 0.4,
      "potential": 15.176,
      "good_odds": 5.852,
      "bayesian_posterior": 0.983,
      "evidence": 0.25,
      "confidence": 1.0,
      "snr": 1.0
    }
  ],
  "future_potentials": [
    {"next_event": ["drive_to_work", "leave_home"], "probability": 1.0, "supporting_patterns": 1}
  ],
  "ends_here": 0.0,
  "chance_posterior": 0.017
}
```

**Key Observations**:
- **past**: Shows 2 events that came before in the pattern
- **future**: Shows 1 event remaining
- **good_odds**: The same 5.852 bits as before. Two symbols matched, nothing missing, nothing extra: where in the pattern the match sits does not change the evidence
- **potential**: Lower (15.176). It scores a pattern higher the less of it lies before the match, and here four unobserved symbols do
- KATO reconstructs full pattern context from any matching event

## Step 9: Test Fuzzy Matching

KATO can match patterns even with partial/noisy input.

### Observe Similar but Not Exact

```bash
# Clear STM
curl -X POST http://localhost:8000/sessions/$SESSION_ID/clear-stm

# Observe "coffee" only (subset of breakfast event)
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{"strings": ["coffee"], "vectors": [], "emotives": {}}'

# Get predictions
curl http://localhost:8000/sessions/$SESSION_ID/predictions | jq .
```

**Response**:
```json
{
  "predictions": [
    {
      "past": [
        ["alarm", "wake_up"],
        ["get_dressed", "shower"]
      ],
      "present": [["breakfast", "coffee"]],
      "future": [["drive_to_work", "leave_home"]],
      "missing": [["breakfast"]],
      "extras": [[]],
      "name": "a9f415d561e16b34a33ad4b1bb5ab55d1a96aa3d",
      "type": "prototypical",
      "similarity": 0.2222,
      "potential": 10.555,
      "good_odds": -1.396,
      "bayesian_posterior": 0.275,
      "evidence": 0.125,
      "confidence": 0.5,
      "snr": 1.0
    }
  ],
  "future_potentials": [
    {"next_event": ["drive_to_work", "leave_home"], "probability": 1.0, "supporting_patterns": 1}
  ],
  "ends_here": 0.0,
  "chance_posterior": 0.725
}
```

**Key Observations**:
- **missing**: Shows "breakfast" was expected but not observed
- **similarity**: 0.2222 (1 symbol matched, of 8 in the pattern and 1 in the observation: `2 × 1 / (8 + 1)`)
- **confidence**: Lower (0.5): half of the matched event was observed
- **good_odds**: Negative (-1.396 bits). One matched symbol earns 2.93 bits, and the missing one costs 4.32
- **chance_posterior**: 0.725. KATO returns the pattern, and says that chance explains a lone `coffee` better than the pattern does. That number is how an application tells a firm recall from a weak one
- **future_potentials**: The only candidate proposes the only next event, so it gets 1.0. Read it together with `chance_posterior`
- Pattern still recalled despite imperfect match (threshold = 0.1)

## Step 10: Understanding Persistence

Close your terminal, open a new one tomorrow, and your patterns persist!

### Next Day: Create New Session

```bash
# New session, SAME node_id
curl -X POST http://localhost:8000/sessions \
  -H "Content-Type: application/json" \
  -d '{"node_id": "tutorial_morning_routine"}' | jq -r '.session_id'

# Save new session ID
export SESSION_ID="session-xyz789"  # Your new session_id
```

### Test Recall with New Session

```bash
# Observe first event
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{"strings": ["alarm", "wake_up"], "vectors": [], "emotives": {}}'

# Get predictions - still works!
curl http://localhost:8000/sessions/$SESSION_ID/predictions | jq .
```

**Result**: Same predictions! Pattern persists across sessions.

**Why This Works**:
- `node_id` links to persistent database
- Patterns stored permanently in persistent storage
- New session reconnects to same database namespace
- Training is never lost (until you delete the data)

## Key Takeaways

### Session vs Node

| Aspect | session_id | node_id |
|--------|------------|---------|
| **Lifetime** | Temporary (1 hour default) | Permanent |
| **Stores** | STM, emotives, config | LTM patterns, vectors |
| **Isolation** | Per-session unique | Shared across sessions |
| **Persistence** | Redis (volatile) | Persistent database (patterns & vectors) |

### Learning Workflow

```
Observations → STM → Learn → LTM Pattern
                ↓              ↓
            (Temporary)    (Permanent)
                ↓              ↓
         Expires after TTL  Persists forever
```

### Prediction Structure

- **past**: Context before match
- **present**: Matching events (complete events, not partial)
- **future**: Expected next events
- **missing**: Expected but not observed (aligned with present)
- **extras**: Observed but not expected (aligned with STM)

### Pattern Matching Behavior

1. **Exact Match**: `similarity = 1.0` - all symbols match
2. **Partial Match**: `0.0 < similarity < 1.0` - some symbols match
3. **No Match**: `similarity < recall_threshold` - pattern not returned
4. **Default Threshold**: `0.1` (very permissive)

## Common Patterns

### Morning Routine (This Tutorial)
- **Use Case**: Sequential workflow
- **Pattern Type**: Temporal sequence
- **Prediction**: Next steps in routine

### User Preferences
```bash
# Learn user preferences (non-temporal): one event holding the profile
curl -X POST http://localhost:8000/sessions/$SESSION_ID/clear-stm
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{"strings": ["user:alice", "theme:dark", "lang:python"]}'
curl -X POST http://localhost:8000/sessions/$SESSION_ID/learn

# Later: observe the user alone
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{"strings": ["user:alice"]}'
curl http://localhost:8000/sessions/$SESSION_ID/predictions | jq -c '.predictions[0].missing'
# [["lang:python","theme:dark"]]
```

The pattern is a single event, so the preferences that go with `user:alice`
come back in `missing`, the symbols of the matched event that were not observed,
rather than in `future`.

### Error Patterns
```bash
# Learn error → solution patterns
curl -X POST http://localhost:8000/sessions/$SESSION_ID/clear-stm

# Event 1: Error context
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{"strings": ["error:timeout", "service:api", "region:us-east"]}'

# Event 2: Solution
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{"strings": ["action:retry", "backoff:exponential"]}'

curl -X POST http://localhost:8000/sessions/$SESSION_ID/learn

# Later: the error context alone predicts the solution
curl -X POST http://localhost:8000/sessions/$SESSION_ID/observe \
  -H "Content-Type: application/json" \
  -d '{"strings": ["error:timeout", "service:api", "region:us-east"]}'
curl http://localhost:8000/sessions/$SESSION_ID/predictions | jq -c '.predictions[0].future'
# [["action:retry","backoff:exponential"]]
```

## Next Steps

1. **Explore Configuration**: [Configuration Guide](configuration.md)
2. **Build Python Client**: [Python Client Guide](python-client.md)
3. **Learn Pattern Types**: [Pattern Learning Guide](pattern-learning.md)
4. **Understand Predictions**: [Predictions Guide](predictions.md)
5. **Session Management**: [Session Management Guide](session-management.md)

## Cleanup

To remove tutorial data:

```bash
# Remove the tutorial node's patterns and STM (while KATO is running)
curl -X POST http://localhost:8000/sessions/$SESSION_ID/clear-all

# Stop KATO
docker compose down

# Or remove all data of every node
docker compose down -v  # WARNING: Deletes ALL patterns
```
