# Utility Operations API

Endpoints for pattern retrieval, symbol statistics and processor data access.

## Choosing the node

The pattern and symbol endpoints read one node's long-term memory, which every
session on that node shares. Name the node with the `node_id` query parameter.
Without it, the `X-Node-ID` request header names the node, and without either the
node is `default_node`.

## Endpoints

### Get Pattern by ID

Retrieve a specific learned pattern by its identifier.

```http
GET /pattern/{pattern_id}?node_id={node_id}
```

**Parameters**:
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `pattern_id` | string (path) | Yes | Pattern name: the bare hash, or `PTRN\|` and the hash (send the `\|` as `%7C`) |
| `node_id` | string (query) | No | Node identifier (see [Choosing the node](#choosing-the-node)) |

**Response** (`200 OK`): the pattern sits inside `pattern.pattern`, next to a
`status`. A pattern learned three times, with emotives on its first event and
`source` metadata:

```json
{
  "pattern": {
    "status": "okay",
    "pattern": {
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
  },
  "node_id": "user_alice_kato"
}
```

| Field | Description |
|-------|-------------|
| `pattern.status` | `"okay"` |
| `pattern.pattern.name` | `PTRN\|` and the hash, in whichever form the pattern was asked for |
| `pattern.pattern.pattern_data` | The events, oldest first, each a list of symbols |
| `pattern.pattern.length` | The number of symbols (not events) |
| `pattern.pattern.frequency` | How many times the pattern was learned |
| `pattern.pattern.emotives` | The emotives window: one object per observation that carried emotives, oldest first, keeping the newest entries up to the node maximum (`max_persistence`, default 5). Predictions report the per-emotive average of its newest min(session `persistence`, node maximum) entries |
| `pattern.pattern.metadata` | Each key's values: the set union of every learn, sorted |
| `pattern.pattern.retired` | `true` for a retired pattern, which is still returned |
| `node_id` | The node's `kb_id` (`{node_id}_kato`) |

**Errors**:
- `404 Not Found`: the node has no pattern of that name.
  `NOT_FOUND`, with the message `"Pattern afd6d60dae412df84351dde7ecfd8c223ddc3557 not found"`
  (the name as it was sent)
- `503 Service Unavailable` (`STORAGE_ERROR`): ClickHouse or Redis could not
  read the pattern, its emotives and metadata, its frequency or its retirement
  state. Nothing was written, so the request can be repeated; a store that cannot
  answer is never reported as "not found" or as a pattern without its data.

**Example**:

```bash
curl "http://localhost:8000/pattern/afd6d60dae412df84351dde7ecfd8c223ddc3557?node_id=user_alice"
```

---

### Get Pattern Count

Count the patterns learned in a node's long-term memory.

Long-term memory is shared by every session using the same `node_id`, so this
count is node-wide, not session-specific.

```http
GET /patterns/count?node_id={node_id}&flush={flush}
```

**Parameters**:
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `node_id` | string (query) | No | Node identifier |
| `flush` | boolean (query) | No | Drain pending writes before counting (default `true`). Pass `false` for frequent polling: it avoids the flush but the count may lag new patterns by ~200ms |

**Response** (`200 OK`):

```json
{
  "pattern_count": 42,
  "node_id": "user_alice_kato"
}
```

The count is of *unique* patterns. Re-learning an identical sequence increments
that pattern's frequency rather than adding to this count. It counts pattern
names, so a pattern with a second stored row (see
[database schema](../database-schema.md#patterns_data-main-pattern-storage))
still counts once.

Pass the bare node identifier: the service name is appended to form the storage
`kb_id`, which is what the response echoes back (`user_alice` → `user_alice_kato`
for a service named `kato`).

**Errors**:
- `503 Service Unavailable` (`STORAGE_ERROR`): ClickHouse could not count the
  patterns (or drain the pending writes first). Nothing was written, so the
  request can be repeated; a failed count is never answered as `0`.

**Example**:

```bash
curl "http://localhost:8000/patterns/count?node_id=user_alice"
```

---

### Get Symbol Statistics

List every symbol in a node's learned patterns, with how often it was learned
and how many patterns contain it.

```http
GET /symbols/stats?node_id={node_id}
```

**Parameters**:
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `node_id` | string (query) | No | Node identifier (see [Choosing the node](#choosing-the-node)) |

**Response** (`200 OK`), after learning `[["hello", "world"], ["world"]]` twice
and then `[["world"], ["again"]]` once:

```json
{
  "symbols": {
    "again": {"name": "again", "frequency": 1, "pattern_member_frequency": 1},
    "hello": {"name": "hello", "frequency": 2, "pattern_member_frequency": 1},
    "world": {"name": "world", "frequency": 5, "pattern_member_frequency": 2}
  },
  "node_id": "user_alice_kato"
}
```

| Field | Description |
|-------|-------------|
| `frequency` | The symbol's occurrences in every learn. Each learn, of a new pattern or a repeat, adds the number of times the symbol occurs in that pattern. `world` occurs twice in the first pattern, learned twice (4), and once in the second (5) |
| `pattern_member_frequency` | How many distinct patterns contain the symbol. Learning a pattern again does not change it |

`symbols` is keyed by symbol and lists them in no particular order. A node with
nothing learned answers `{"symbols": {}}`. `node_id` in the response is the
node's storage `kb_id`, as for [Get Pattern Count](#get-pattern-count).

**What changes the values**:
- **Learn** adds to them, as above.
- **Retire** leaves them unchanged: a retired pattern still counts.
- **Purge** subtracts the pattern's share. A symbol left with no learned
  occurrences disappears from the list.
- **Clear all** (`POST /sessions/{session_id}/clear-all`) empties the list.

**Errors**:
- `503 Service Unavailable` (`STORAGE_ERROR`): Redis could not read the symbol
  statistics. Nothing was written, so the request can be repeated; a failed read
  is never answered as an empty list.

**Example**:

```bash
curl "http://localhost:8000/symbols/stats?node_id=user_alice"
```

---

### Get All Symbol Affinities

List the emotive affinity of every symbol in a node: the running sum of the
emotives the symbol was learned with.

```http
GET /symbols/affinity?node_id={node_id}
```

**Parameters**:
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `node_id` | string (query) | No | Node identifier (see [Choosing the node](#choosing-the-node)) |

**Response** (`200 OK`), for the example below:

```json
{
  "affinities": {
    "hello": {"joy": 1.6},
    "world": {"joy": 1.6}
  },
  "node_id": "user_alice_kato"
}
```

**How affinity accumulates**. Each learn that carries emotives averages each
emotive over the observations that carried it, and adds the average to every
distinct symbol in the pattern, once per symbol however often it occurs.
Observing `["hello", "world"]` with `{"joy": 0.8}`, then `["world"]` with
`{"joy": 0.4}`, and learning adds `0.6` to both `hello` and `world`. Learning the
same events again with `joy` `1.0` and `1.0` adds `1.0`, so both stand at `1.6`.
It is a sum, not an average: it grows with every learn.

- A symbol only ever learned without emotives has no entry.
- Values are floating-point sums, so expect rounding in the last digits
  (`0.6000000000000001`).
- **Retire** leaves affinity unchanged.
- **Purge** subtracts the pattern's contribution. An emotive whose sum returns
  to zero is removed, and a symbol with no emotives left has no entry. See
  [pattern retirement and purging](../../users/pattern-retirement.md) for when
  the subtracted amount is an estimate.
- **Clear all** empties the list.

Setting a session's `affinity_emotive` weights pattern matching by these values;
see [affinity-weighted pattern matching](../../users/concepts.md#affinity-weighted-pattern-matching).

**Errors**:
- `503 Service Unavailable` (`STORAGE_ERROR`): Redis could not read the
  affinity. Nothing was written, so the request can be repeated; a failed read is
  never answered as an empty list.

**Example**:

```bash
curl "http://localhost:8000/symbols/affinity?node_id=user_alice"
```

---

### Get Symbol Affinity

Get the emotive affinity of one symbol.

```http
GET /symbols/{symbol}/affinity?node_id={node_id}
```

**Parameters**:
| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `symbol` | string (path) | Yes | The symbol, URL-encoded (`VCTR\|abc` → `VCTR%7Cabc`). A `/` in it may be encoded (`%2F`) or not |
| `node_id` | string (query) | No | Node identifier (see [Choosing the node](#choosing-the-node)) |

**Response** (`200 OK`):

```json
{
  "symbol": "world",
  "affinity": {"joy": 1.6},
  "node_id": "user_alice_kato"
}
```

`affinity` is the symbol's entry from
[Get All Symbol Affinities](#get-all-symbol-affinities). A symbol the node has
never learned, or only learned without emotives, answers `200` with
`"affinity": {}`.

Every symbol can be read, including one that contains `/`: everything between
`/symbols/` and the final `/affinity` is the symbol. `a/b` can be sent as
`/symbols/a%2Fb/affinity` or `/symbols/a/b/affinity`, and
`http://example.com/p` as `/symbols/http%3A%2F%2Fexample.com%2Fp/affinity`.

**Errors**:
- `503 Service Unavailable` (`STORAGE_ERROR`): Redis could not read the
  affinity. Nothing was written, so the request can be repeated; a failed read is
  never answered as an empty affinity.

**Example**:

```bash
curl "http://localhost:8000/symbols/world/affinity?node_id=user_alice"
```

---

### Get Session Percept Data

Get percept data for a specific session.

```http
GET /sessions/{session_id}/percept-data
```

**Response** (`200 OK`):

```json
{
  "percept_data": {
    "strings": ["login"],
    "vectors": [],
    "emotives": {},
    "metadata": {"page": "auth"}
  },
  "session_id": "session-abc123...",
  "node_id": "user_alice"
}
```

Every field describes the session's most recent observation as it was sent.
`emotives` is that observation's own emotives (`{}` when it carried none), not an
average over the STM; `strings` are sorted when the session sorts symbols.

**Use Cases**:
- Debugging observations
- Verifying input processing
- Auditing data flow

---

### Get Session Cognition Data

Get cognition data for a specific session.

```http
GET /sessions/{session_id}/cognition-data
```

**Response** (`200 OK`):

```json
{
  "cognition_data": {
    "predictions": [
      {
        "name": "PTRN|abc123...",
        "matches": ["login"],
        "future": [["dashboard"]],
        ...
      }
    ],
    "emotives": {},
    "symbols": ["login"],
    "time": 1
  },
  "session_id": "session-abc123...",
  "node_id": "user_alice"
}
```

**Use Cases**:
- Analyzing predictions
- Understanding cognitive state
- Debugging pattern matching

---

## Data Concepts

### Percept Data

**Definition**: Raw input perception before processing

**Contains**:
- Last observation received
- Unprocessed strings, vectors, emotives
- Metadata as provided

**Example**:

```json
{
  "strings": ["user_input"],
  "vectors": [[0.1, 0.2, ..., 0.768]],
  "emotives": {"urgency": 0.5},
  "metadata": {"timestamp": "2025-11-13T12:00:00Z"}
}
```

### Cognition Data

**Definition**: Cognitive state after processing

**Contains**:
- Current predictions
- Active symbols (after vector conversion)
- Averaged emotives
- Time counter
- Processing metadata

**Example**:

```json
{
  "predictions": [...],
  "symbols": ["user_input", "VCTR|abc123..."],
  "emotives": {"urgency": 0.5},
  "time": 42
}
```

---

## Pattern Structure

### Pattern Object

What `GET /pattern/{pattern_id}` returns in `pattern.pattern`:

```json
{
  "name": "PTRN|<sha1_hash>",
  "pattern_data": [
    ["event1_symbol1", "event1_symbol2"],
    ["event2_symbol1"],
    ["event3_symbol1", "event3_symbol2", "event3_symbol3"]
  ],
  "length": 6,
  "frequency": 5,
  "emotives": [
    {"emotive_name": 0.8},
    {"emotive_name": 0.9, "another_emotive": -0.3}
  ],
  "metadata": {
    "key": ["unique", "values", "list"]
  },
  "retired": false
}
```

### Pattern Name

Format: `PTRN|<sha1_hash>`. The API reports names this way; the stores keep the
bare hash, and `GET /pattern/{pattern_id}` takes either form.

**Example**: `PTRN|afd6d60dae412df84351dde7ecfd8c223ddc3557`

**Hash Computation**:
```python
import hashlib

pattern_string = str(pattern_data)
hash_value = hashlib.sha1(pattern_string.encode()).hexdigest()
pattern_name = f"PTRN|{hash_value}"
```

### Pattern Data

List of events, where each event is a list of strings:

```python
[
  ["symbol1", "symbol2"],  # Event 1
  ["symbol3"],             # Event 2
  ["symbol4", "symbol5"]   # Event 3
]
```

### Pattern Frequency

Number of times the pattern was learned:

```python
frequency=1  # Learned once
frequency=5  # Learned 5 times (common pattern)
frequency=100 # Learned 100 times (very common)
```

### Pattern Emotives

A rolling window: one object per observation that carried emotives, oldest
first. Each learn appends its observations' emotives, and the window keeps the
newest entries up to the node maximum (the node's `max_persistence`, set with
`POST /sessions/{session_id}/node-config`; default 5), whatever the learning session's `persistence`. Learning the same two-event
pattern four times, each event with one value of `e`, with a node maximum of 5:

```json
[{"e": 1.2}, {"e": 2.1}, {"e": 2.2}, {"e": 3.1}, {"e": 3.2}]
```

Predictions report the average per emotive of the window's newest
min(session `persistence`, node maximum) entries.

### Pattern Metadata

Unique string lists (set-union accumulation):

```json
{
  "source": ["web", "mobile", "api"],
  "version": ["1.0", "1.1"],
  "category": ["user_action"]
}
```

---

## Use Cases

### 1. Pattern Analysis

```python
import requests

# Get all patterns for a node
# (Requires iterating through known pattern IDs)

pattern_id = "afd6d60dae412df84351dde7ecfd8c223ddc3557"
response = requests.get(
    f"http://localhost:8000/pattern/{pattern_id}",
    params={"node_id": "user_alice"}
)

pattern = response.json()["pattern"]["pattern"]
print(f"Frequency: {pattern['frequency']}")
print(f"Events: {len(pattern['pattern_data'])}")
```

### 2. Debugging Observations

```python
# Check what was observed
response = requests.get(
    f"http://localhost:8000/sessions/{session_id}/percept-data"
)

percept = response.json()["percept_data"]
print(f"Observed strings: {percept['strings']}")
print(f"Emotives: {percept['emotives']}")
```

### 3. Analyzing Predictions

```python
# Check cognitive state
response = requests.get(
    f"http://localhost:8000/sessions/{session_id}/cognition-data"
)

cognition = response.json()["cognition_data"]
print(f"Predictions: {len(cognition['predictions'])}")
print(f"Active symbols: {cognition['symbols']}")
```

---

## Best Practices

### 1. Use Session-Specific Endpoints

Percept and cognition data belong to a session (each session has its own STM
and latest observation), so they are read per session:

```bash
GET /sessions/{session_id}/percept-data
GET /sessions/{session_id}/cognition-data
```

### 2. Pattern Retrieval Optimization

Cache frequently accessed patterns:

```python
pattern_cache = {}

def get_pattern(pattern_id, node_id):
    key = (pattern_id, node_id)
    if key not in pattern_cache:
        response = requests.get(
            f"http://localhost:8000/pattern/{pattern_id}",
            params={"node_id": node_id}
        )
        pattern_cache[key] = response.json()["pattern"]["pattern"]
    return pattern_cache[key]
```

### 3. Percept vs Cognition

- **Percept**: "What did I just observe?"
- **Cognition**: "What do I think about it?"

Use percept for input validation, cognition for output analysis.

---

## See Also

- [Observations API](observations.md) - Create percept data
- [Predictions API](predictions.md) - Generate cognition data
- [Pattern Object Reference](../pattern-object.md)
- [Core Concepts](../../users/concepts.md)
