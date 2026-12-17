# Error Codes Reference

HTTP status codes and error responses in KATO API.

## HTTP Status Codes

### 2xx Success

| Code | Status | Usage |
|------|--------|-------|
| 200 | OK | Successful GET, POST, or operation |

### 4xx Client Errors

| Code | Status | Common Causes |
|------|--------|---------------|
| 400 | Bad Request | Invalid configuration value, vector dimension mismatch, learn with an empty STM |
| 404 | Not Found | Session expired/not found, pattern not found, unknown path |
| 409 | Conflict | Learning a pattern that is retired on the node (`RETIRED_PATTERN`) |
| 422 | Unprocessable Entity | Request body fails validation: a wrong type, a malformed vector |

### 5xx Server Errors

| Code | Status | Common Causes |
|------|--------|---------------|
| 500 | Internal Server Error | Part of the request was applied (`DATA_CONSISTENCY_ERROR`), or an unexpected server error (`INTERNAL_ERROR`) |
| 503 | Service Unavailable | A store (Redis, ClickHouse, Qdrant) could not answer (`STORAGE_ERROR`); safe to repeat |

## Error Response Format

Errors do not share one body. There are five shapes; a client tells them apart
by the top-level key (`detail` or `error`) and, for `detail`, by its type.

| Shape | Used for |
|-------|----------|
| `{"detail": "<message>"}` | Empty STM (400), pattern not found (404), `GET /sessions/{session_id}` for an unknown session (404), unknown path (404) |
| `{"detail": {...}}` | Vector dimension mismatch (400), configuration validation (400) |
| `{"detail": [...]}` | Request validation (422) |
| `{"error": {"code": "SESSION_NOT_FOUND", ...}}` | Unknown or expired session on every other `/sessions/{session_id}` path (404) |
| `{"error": {"type", "code", "message", "recoverable", "context", ...}}` | KATO errors: `RETIRED_PATTERN` (409), `STORAGE_ERROR` (503), `DATA_CONSISTENCY_ERROR` (500) and the others |

### Message

```json
{
  "detail": "Cannot learn from empty STM"
}
```

### Vector Dimension Error (400)

```json
{
  "detail": {
    "error": "VectorDimensionError",
    "message": "VECTOR_DIMENSION_ERROR: Vector dimension mismatch: this node's vectors have 768 dimensions, got 512 | Context: {'expected_dimension': 768, 'actual_dimension': 512}",
    "expected_dimension": 768,
    "actual_dimension": 512,
    "vector_name": null
  }
}
```

### Session Not Found (404)

```json
{
  "error": {
    "code": "SESSION_NOT_FOUND",
    "message": "Session session-abc123... not found or expired",
    "session_id": "session-abc123..."
  }
}
```

### KATO Error

`type` is the exception class and `code` its machine-readable code.
`recoverable` says whether repeating the request can succeed, `context` names
what failed, and `timestamp` is when, in Unix seconds. Some errors add
`recovery_suggestions`.

```json
{
  "error": {
    "type": "StorageError",
    "code": "STORAGE_ERROR",
    "message": "Could not read pattern afd6d60dae412df84351dde7ecfd8c223ddc3557 of user_alice_kato: ...",
    "recoverable": true,
    "context": {
      "storage_type": "clickhouse",
      "operation": "read patterns_data",
      "resource_id": "user_alice_kato"
    },
    "timestamp": 1797538912.307153,
    "recovery_suggestions": {
      "actions": [
        "Retry the same request; it is safe to repeat",
        "If it keeps failing, check the storage service named in context.storage_type"
      ],
      "retry_recommended": true,
      "retry_delay_seconds": 1.0
    }
  }
}
```

## Common Errors

### Session Expired

**Code**: 404

**Cause**: Session TTL expired or manually deleted

**Response**: on every session path except `GET /sessions/{session_id}`:

```json
{
  "error": {
    "code": "SESSION_NOT_FOUND",
    "message": "Session {session_id} not found or expired",
    "session_id": "{session_id}"
  }
}
```

`GET /sessions/{session_id}` answers `{"detail": "Session {session_id} not found or expired"}`.
`GET /sessions/{session_id}/exists` is not an error: it answers `200` with
`"exists": false`.

**Solution**: Create a new session

### Empty STM

**Code**: 400

**Cause**: Attempting to learn from empty STM

**Response**:

```json
{
  "detail": "Cannot learn from empty STM"
}
```

**Solution**: Process observations first

### Vector Dimension Mismatch

**Code**: 400

**Cause**: The vector's dimension differs from the node's (the first vector
sent to a node sets its dimension, before any learn), or the vectors of one
observation differ in dimension. KATO accepts any dimension from 1 to 65,536;
an empty or larger vector is a [malformed vector](#malformed-vector) (422).

**Response**:

```json
{
  "detail": {
    "error": "VectorDimensionError",
    "message": "VECTOR_DIMENSION_ERROR: Vector dimension mismatch: this node's vectors have 768 dimensions, got 512 | Context: {'expected_dimension': 768, 'actual_dimension': 512}",
    "expected_dimension": 768,
    "actual_dimension": 512,
    "vector_name": null
  }
}
```

**Solution**: Send vectors of one dimension to each node (one embedding model per
node). For vectors of another dimension, use another node.

### Malformed Vector

**Code**: 422

**Cause**: A vector is empty, has more than 65,536 dimensions (Qdrant's limit),
or holds something other than numbers. The request is refused before anything
runs: in an observe-sequence, none of its observations is processed.

**Response** (FastAPI's request-validation body; `loc` names the vector):

```json
{
  "detail": [
    {
      "type": "too_short",
      "loc": ["body", "vectors", 0],
      "msg": "List should have at least 1 item after validation, not 0",
      "input": [],
      "ctx": {"field_type": "List", "min_length": 1, "actual_length": 0}
    }
  ]
}
```

In an observe-sequence, `loc` is `["body", "observations", i, "vectors", j]`.

**Solution**: Send vectors of 1 to 65,536 numbers.

### Request Validation

**Code**: 422

**Cause**: A field of the request body has the wrong type or is missing, for
example `"strings": "hello"` instead of a list

**Response** (one entry per problem; `loc` names the field):

```json
{
  "detail": [
    {
      "type": "list_type",
      "loc": ["body", "strings"],
      "msg": "Input should be a valid list",
      "input": "hello"
    }
  ]
}
```

**Solution**: Send the body the endpoint documents

### Pattern Not Found

**Code**: 404

**Cause**: The node has no pattern of that name

**Response** (the name as it was sent):

```json
{
  "detail": "Pattern PTRN|abc123... not found"
}
```

**Solution**: Verify the pattern ID and the node

### Retired Pattern

**Code**: 409

**Cause**: Learning a pattern that is retired on the node

**Response**:

```json
{
  "error": {
    "type": "RetiredPatternError",
    "code": "RETIRED_PATTERN",
    "message": "Pattern 0b546fe2eec70a7c81a07579fb158530cdcb848a is retired on this node and cannot be learned again. Un-retire it first if it should exist.",
    "recoverable": true,
    "context": {
      "pattern_name": "0b546fe2eec70a7c81a07579fb158530cdcb848a",
      "kb_id": "user_alice_kato"
    },
    "timestamp": 1797538991.5219467
  }
}
```

**Solution**: Un-retire the pattern if it should exist again
(`POST /sessions/{session_id}/patterns/un-retire`)

### Configuration Validation Error

**Code**: 400

**Cause**: Invalid configuration parameter, at session creation or in
`POST /sessions/{session_id}/config`

**Response** (one entry per invalid setting):

```json
{
  "detail": {
    "error": "Configuration validation failed",
    "validation_errors": {
      "recall_threshold": "Must be a number greater than 0.0 and at most 1.0. A threshold of 0 accepts every pattern regardless of similarity and is never a useful setting."
    }
  }
}
```

**Solution**: Use valid parameter values

### Storage Unavailable

**Code**: 503

**Cause**: Redis, ClickHouse or Qdrant could not answer. Nothing durable
happened, or the operation is safe to repeat.

**Response**: a [KATO error](#kato-error) with `code` `STORAGE_ERROR`;
`context.storage_type` names the store.

**Solution**: Repeat the same request

## Error Handling Examples

### Python

```python
import requests


def kato_error(response):
    """Return (code, message) for any of KATO's error bodies."""
    body = response.json()
    if "error" in body:                  # KATO error, or SESSION_NOT_FOUND
        return body["error"].get("code"), body["error"].get("message")
    detail = body.get("detail")
    if isinstance(detail, list):         # 422 request validation
        return "VALIDATION_ERROR", "; ".join(
            f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in detail)
    if isinstance(detail, dict):         # vector dimension, configuration
        return detail.get("error"), detail.get("message") or detail.get("validation_errors")
    return None, detail                  # a plain message


response = requests.post(
    f"http://localhost:8000/sessions/{session_id}/observe",
    json={"strings": ["hello"]}
)
if response.ok:
    data = response.json()
elif response.status_code == 404:
    # Session expired - create new one
    session = create_session()
elif response.status_code == 503:
    # A store could not answer: safe to repeat
    response = requests.post(
        f"http://localhost:8000/sessions/{session_id}/observe",
        json={"strings": ["hello"]}
    )
else:
    code, message = kato_error(response)
    raise RuntimeError(f"{response.status_code} {code}: {message}")
```

### JavaScript

```javascript
function errorMessage(body) {
  if (body.error) return body.error.message;          // KATO error, SESSION_NOT_FOUND
  if (Array.isArray(body.detail)) {                   // 422 request validation
    return body.detail.map(d => `${d.loc.join('.')}: ${d.msg}`).join('; ');
  }
  if (body.detail && typeof body.detail === 'object') {
    return body.detail.message ?? JSON.stringify(body.detail.validation_errors);
  }
  return body.detail;                                 // a plain message
}

try {
  const response = await fetch(
    `http://localhost:8000/sessions/${sessionId}/observe`,
    {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({strings: ['hello']})
    }
  );

  if (!response.ok) {
    const body = await response.json();

    if (response.status === 404) {
      // Session expired
      const newSession = await createSession();
      return retryObserve(newSession.session_id);
    }
    throw new Error(`${response.status}: ${errorMessage(body)}`);
  }

  return await response.json();
} catch (error) {
  console.error('Request failed:', error);
  throw error;
}
```

## See Also

- [API Reference](api/README.md) - Complete API documentation
- [Troubleshooting](../users/troubleshooting.md) - Common issues and solutions
