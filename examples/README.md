# KATO Examples

This directory contains practical examples demonstrating various KATO features and use cases.

## Prerequisites

Ensure KATO services are running:
```bash
./start.sh start
```

Verify services are available:
- KATO API: http://localhost:8000
- API Documentation: http://localhost:8000/docs

## Available Examples

### 1. python-client.py

**Purpose**: Complete Python client library for KATO API

**Features**:
- Synchronous, built on `requests` (no async/await)
- Transparent session management: one client == one session, created for you
- Session recovery: if the session expires, auto-recreates it with the same
  configuration and retries the request. The STM is not recovered - the
  server has already discarded it - so the new session starts empty. Only a
  404 that says the session is gone triggers this; any other 404 (an unknown
  pattern or metric) is raised and the session is kept
- Reconnection: a request that cannot connect (KATO restarting) waits up to
  `reconnect_wait` seconds (default 60) for `/health`, then is sent again on
  the same session, which KATO keeps in Redis
- Errors: every error answer is raised as `KATOError`, a `requests.HTTPError`
  carrying KATO's `code`, `message` and `context`
- Observation processing (text, vectors, emotives, metadata)
- Pattern learning and prediction retrieval, including an observation's
  stored predictions (`get_predictions(unique_id=...)`)
- Node-scoped pattern and symbol introspection, and pattern retirement
- Monitoring, metrics and health endpoints
- Retry with exponential backoff on 502/503/504

Not covered: the WebSocket event stream (`ws://<host>/ws/events`). `requests`
cannot speak WebSocket - use `websockets` or `websocket-client` for that.

**Usage**:
```python
# The file name is hyphenated, so load it by path rather than importing it.
import importlib.util

spec = importlib.util.spec_from_file_location("kato_client", "examples/python-client.py")
kato_client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kato_client)

# node_id is required; the session is created automatically
with kato_client.KATOClient(base_url="http://localhost:8000", node_id="demo") as client:
    client.observe(strings=["hello", "world"])
    client.learn()
    predictions = client.get_predictions()
# leaving the `with` block deletes the session
```

**Session configuration**: the constructor accepts `max_pattern_length`,
`persistence`, `recall_threshold`, `stm_mode`, `return_vector_search_results`,
`max_predictions`, `process_predictions` and `rank_sort_algo`. Only values
that differ from the session defaults are sent, with the session create
request, so a configuration KATO refuses creates no session. Anything else,
such as `use_token_matching` or `potential_weights`, goes through
`update_session_config()`. A key that is not a session setting is refused:

```python
try:
    client.update_session_config({"recal_threshold": 0.2})
except kato_client.KATOError as error:
    print(error.code)                          # INVALID_CONFIGURATION
    print(error.context["validation_errors"])  # {'recal_threshold': 'Not a session setting; did you mean recall_threshold?'}
```

**Node configuration**: `sort_symbols`, `vector_event_mode`,
`vector_search_limit` and `max_persistence` shape what a node stores, so every
session of the node shares them. Set them with `update_node_config()`:

```python
client = kato_client.KATOClient(node_id="demo", recall_threshold=0.5)
client.update_node_config({"vector_search_limit": 10, "sort_symbols": False})
client.update_session_config({"use_token_matching": False})
```

Accepted updates are remembered, so if the client recreates an expired session
it re-applies them as well as the constructor settings.

**Method groups**:

| Group | Methods |
|---|---|
| Session | `get_session_info`, `get_session_config`, `update_session_config`, `extend_session`, `check_session_exists`, `get_active_session_count`, `close` |
| Node | `get_node_config`, `update_node_config` |
| Observation & learning | `observe`, `observe_sequence`, `get_stm`, `learn`, `finalize_training`, `get_predictions`, `clear_stm`, `clear_all` |
| Session data | `get_percept_data`, `get_cognition_data` |
| Patterns | `get_pattern`, `get_pattern_count`, `retire_patterns`, `un_retire_patterns`, `purge_patterns` |
| Symbols | `get_symbol_affinities`, `get_symbol_stats`, `get_symbol_affinity` |
| Monitoring | `get_concurrency_stats`, `get_cache_stats`, `invalidate_cache`, `get_distributed_stm_stats`, `get_metrics`, `get_metric_history`, `get_stats`, `get_connection_pools_status`, `get_prometheus_metrics` |
| Health | `health_check`, `get_status`, `get_root_info` |

`clear_all()` is destructive and node-scoped: it wipes learned patterns shared
by every session on the same `node_id`, not just this client's STM.

Percept and cognition data are per session: `get_percept_data()` /
`get_cognition_data()` read `/sessions/{session_id}/percept-data` and
`/cognition-data`.

**Run Example**:
```bash
python examples/python-client.py
```

**Documentation**: See inline docstrings and [docs/users/api-reference.md](../docs/users/api-reference.md)

---

### 2. token-matching-example.py

**Purpose**: Demonstrates token-level vs character-level matching behavior

**Features**:
- Token-level matching (default, faster)
- Character-level matching (for document chunks)
- Performance comparison
- Matching mode configuration

**Usage**:
```bash
python examples/token-matching-example.py
```

**Key Concepts**:
- **Token-level**: Exact difflib compatibility, 9x faster, recommended for tokenized text
- **Character-level**: Fuzzy string matching, 75x faster than v2.x, use for document chunks only

**Configuration**:
```python
# Set matching mode via session config
config = {
    "use_token_matching": True  # or False for character-level
}
```

**Documentation**: [docs/research/pattern-matching.md](../docs/research/pattern-matching.md)

---

### 3. hierarchical-training.py

**Purpose**: Long-running session with hierarchical training patterns

**Features**:
- Session TTL and auto-extension behavior
- Multi-level abstraction (learning from predictions)
- Session longevity testing
- Progress tracking for extended training sessions

**Use Case**:
Training sessions that learn patterns over extended periods (hours/days), such as:
- Hierarchical learning systems (kato-notebooks project)
- Long-form conversation modeling
- Temporal pattern discovery across large datasets

**Usage**:
```bash
python examples/hierarchical-training.py
```

**Configuration**:
- `SESSION_TTL`: Session timeout (default: 3600 seconds)
- `SESSION_AUTO_EXTEND`: Auto-extend TTL on access (default: true)

**Documentation**:
- Session management: [docs/users/api-reference.md](../docs/users/api-reference.md)
- Hierarchical training: See kato-notebooks project

---

### 4. Several nodes on one KATO service

One KATO service hosts any number of nodes: each `node_id` gets its own
isolated memory (its kb_id), and each session carries its own configuration.
So "multiple instances" with different settings are sessions on different
node_ids, not separate processes:

```python
import requests

KATO = "http://localhost:8000"
for node_id, config in {
    "sentiment-analyzer": {"recall_threshold": 0.2, "max_predictions": 50, "persistence": 5},
    "pattern-matcher": {"recall_threshold": 0.1, "max_predictions": 100, "persistence": 10},
}.items():
    session = requests.post(f"{KATO}/sessions", json={"node_id": node_id, "config": config}).json()
    print(node_id, session["session_id"])
```

**Documentation**:
- [docs/integration/multi-instance.md](../docs/integration/multi-instance.md)
- [docs/developers/kb-id-isolation.md](../docs/developers/kb-id-isolation.md)

---

## Integration Patterns

### Basic Workflow
```python
# `kato_client` is loaded as shown under python-client.py above.
# 1. Create a client. It creates its session.
client = kato_client.KATOClient(node_id="demo", recall_threshold=0.5)

# 2. Configure the session (optional)
client.update_session_config({"max_predictions": 50})

# 3. Observe a sequence, one event at a time
client.observe(strings=["event1_symbol1", "event1_symbol2"])
client.observe(strings=["event2_symbol1"])

# 4. Learn (needed when max_pattern_length is 0, i.e. manual learning)
client.learn()

# 5. Observe something and get predictions
client.observe(strings=["event1_symbol1"])
answer = client.get_predictions()
print(answer["predictions"], answer["future_potentials"])

# 6. Delete the session. Learned patterns stay.
client.close()
```

### Multi-Modal Observations
```python
# One event with strings, a vector, emotives and metadata
client.observe(
    strings=["hello", "world"],
    vectors=[embedding],                    # list of vectors; the first one a node gets sets its dimension
    emotives={"utility": 0.8},              # any names, any numbers
    metadata={"source": "user"}
)
```

### Your Own Ranking Weights
```python
# Double what a pattern's frequency counts for, in this session only
weights = client.get_session_config()["potential_weights"]
weights[-1] *= 2                            # log_frequency is the last of the eleven terms
client.update_session_config({"potential_weights": weights})

client.update_session_config({"potential_weights": None})     # back to the defaults
```

What each weight does and how to choose them: [Setting Your Own Weights](../docs/research/potential-function.md#setting-your-own-weights).

## Common Patterns

### Pattern Learning Modes

**Manual Learning** (recommended for control):
```python
client = kato_client.KATOClient(node_id="demo", max_pattern_length=0)     # the default
client.learn()                              # call it when the sequence is complete
```

**Auto Learning** (for streaming use cases):
```python
# KATO learns by itself each time the STM holds five events
client = kato_client.KATOClient(node_id="demo", max_pattern_length=5, stm_mode="ROLLING")
```

### Session Management

**Session TTL**:
- Default: 3600 seconds (1 hour)
- Auto-extends on API access if `SESSION_AUTO_EXTEND=true`
- Manually extend: `client.extend_session(ttl_seconds)`

**Session Isolation**:
- Each session has isolated STM (short-term memory)
- Sessions share LTM (long-term memory) within the same `node_id`

## Troubleshooting

### Common Issues

1. **Connection Refused**
   - Ensure services are running: `./start.sh start`
   - Check logs: `docker compose logs kato`

2. **Session Not Found**
   - Check session TTL hasn't expired
   - Enable auto-extension: `SESSION_AUTO_EXTEND=true`

3. **No Predictions Returned**
   - Ensure patterns are learned: call `learn()` in manual mode
   - Check that the STM holds at least one string
   - Lower `recall_threshold` if too restrictive

4. **Slow Performance**
   - Use token-level matching for tokenized text
   - Reduce `max_predictions` if returning too many results
   - Check filter pipeline configuration (MinHash/LSH)

## Additional Resources

- **User Guide**: [docs/users/quick-start.md](../docs/users/quick-start.md)
- **API Reference**: [docs/users/api-reference.md](../docs/users/api-reference.md)
- **Architecture**: [docs/developers/architecture.md](../docs/developers/architecture.md)
- **Integration Patterns**: [docs/integration/README.md](../docs/integration/README.md)

## Contributing Examples

Have a useful KATO integration pattern? Contribute an example:

1. Create well-documented script with clear docstrings
2. Include usage instructions and prerequisites
3. Add entry to this README
4. Submit pull request
