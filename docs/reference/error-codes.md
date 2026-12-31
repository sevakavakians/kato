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
| 405 | Method Not Allowed | The path exists, the method does not (`METHOD_NOT_ALLOWED`) |
| 409 | Conflict | Learning a pattern that is retired on the node (`RETIRED_PATTERN`) |
| 422 | Unprocessable Entity | Request body fails validation: a wrong type, a malformed vector |

### 5xx Server Errors

| Code | Status | Common Causes |
|------|--------|---------------|
| 500 | Internal Server Error | Part of the request was applied (`DATA_CONSISTENCY_ERROR`), or an unexpected server error (`INTERNAL_ERROR`) |
| 503 | Service Unavailable | A store (Redis, ClickHouse, Qdrant) could not answer (`STORAGE_ERROR`); safe to repeat |

## Error Response Format

Every error has one body:

```json
{
  "error": {
    "code": "SESSION_NOT_FOUND",
    "message": "Session session-abc123... not found or expired",
    "context": {"session_id": "session-abc123..."}
  }
}
```

- `code` is a stable, machine-readable string. Branch on it, not on `message`.
- `message` says what went wrong, for a person.
- `context` is an object naming what the error is about. It is `{}` when there
  is nothing more to say.

KATO's own errors (`STORAGE_ERROR`, `RETIRED_PATTERN`, `DATA_CONSISTENCY_ERROR`
and the others) add members alongside:
- `type`: the exception class;
- `recoverable`: whether repeating the request can succeed;
- `timestamp`: when, in Unix seconds;
- `recovery_suggestions`, for some of them: what to do next.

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

An error KATO did not expect (`INTERNAL_ERROR`, with an `exception_type` that is
not one of KATO's own) also closes the connection, and its response carries
`Connection: close`. HTTP clients honor that header by opening a new connection
for the next request. Every other error leaves the connection open.

### Codes

| Code | Status | Meaning | `context` |
|------|--------|---------|-----------|
| `SESSION_NOT_FOUND` | 404 | The session does not exist or expired, on every `/sessions/{session_id}` path | `session_id`; `persisted` when the session expired during a request that stored something |
| `BAD_REQUEST` | 400 | The request cannot be served as sent, for example a learn with an empty STM | `{}` |
| `INVALID_CONFIGURATION` | 400 | A session configuration value is invalid or not a session setting | `validation_errors`: setting -> reason |
| `VECTOR_DIMENSION_ERROR` | 400 | A vector's dimension differs from the node's | `expected_dimension`, `actual_dimension`, `vector_name`; `observation_index` in an observe-sequence |
| `VALIDATION_ERROR` | 422 | The request fails validation: a wrong type, a missing field, a malformed vector | `validation_errors`: a list of `loc`, `field`, `message`, `type`, `input` |
| `NOT_FOUND` | 404 | No such pattern, metric or path | `{}` |
| `METHOD_NOT_ALLOWED` | 405 | The path exists, the method does not | `{}` |
| `RETIRED_PATTERN` | 409 | Learning a pattern that is retired on the node | `pattern_name`, `kb_id` |
| `STORAGE_ERROR` | 503 | Redis, ClickHouse or Qdrant could not answer, or Redis is full; safe to repeat | `storage_type`, `operation`, `resource_id` |
| `DATA_CONSISTENCY_ERROR` | 500 | Part of the request took effect; do not repeat it unchanged | `persisted`, `safe_recovery` |
| `INTERNAL_ERROR` | 500 | An unexpected server error | `exception_type` |

## Common Errors

### Session Expired

**Code**: 404

**Cause**: Session TTL expired or manually deleted

**Response** (on every session path, `GET /sessions/{session_id}` included):

```json
{
  "error": {
    "code": "SESSION_NOT_FOUND",
    "message": "Session {session_id} not found or expired",
    "context": {"session_id": "{session_id}"}
  }
}
```

`GET /sessions/{session_id}/exists` is not an error: it answers `200` with
`"exists": false`.

**Solution**: Create a new session

### Empty STM

**Code**: 400

**Cause**: Attempting to learn from empty STM

**Response**:

```json
{
  "error": {
    "code": "BAD_REQUEST",
    "message": "Cannot learn from empty STM",
    "context": {}
  }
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
  "error": {
    "code": "VECTOR_DIMENSION_ERROR",
    "message": "Vector dimension mismatch: this node's vectors have 768 dimensions, got 512",
    "context": {
      "expected_dimension": 768,
      "actual_dimension": 512,
      "vector_name": null
    }
  }
}
```

In an observe-sequence, `context.observation_index` is the observation that
held the vector.

**Solution**: Send vectors of one dimension to each node (one embedding model per
node). For vectors of another dimension, use another node.

### Malformed Vector

**Code**: 422

**Cause**: A vector is empty, has more than 65,536 dimensions (Qdrant's limit),
or holds something other than numbers. The request is refused before anything
runs: in an observe-sequence, none of its observations is processed.

**Response** (a request validation error; `loc` names the vector):

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request validation failed",
    "context": {
      "validation_errors": [
        {
          "loc": ["body", "vectors", 0],
          "field": "body.vectors.0",
          "message": "List should have at least 1 item after validation, not 0",
          "type": "too_short",
          "input": []
        }
      ]
    }
  }
}
```

In an observe-sequence, `loc` is `["body", "observations", i, "vectors", j]`.

**Solution**: Send vectors of 1 to 65,536 numbers.

### Request Validation

**Code**: 422

**Cause**: A field of the request has the wrong type or is missing, for
example `"strings": "hello"` instead of a list

**Response** (one entry per problem; `loc` names the field, `field` is the
same, dotted):

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request validation failed",
    "context": {
      "validation_errors": [
        {
          "loc": ["body", "strings"],
          "field": "body.strings",
          "message": "Input should be a valid list",
          "type": "list_type",
          "input": "hello"
        }
      ]
    }
  }
}
```

**Solution**: Send the body the endpoint documents

### Pattern Not Found

**Code**: 404

**Cause**: The node has no pattern of that name

**Response** (the name as it was sent):

```json
{
  "error": {
    "code": "NOT_FOUND",
    "message": "Pattern PTRN|abc123... not found",
    "context": {}
  }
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
  "error": {
    "code": "INVALID_CONFIGURATION",
    "message": "Configuration validation failed",
    "context": {
      "validation_errors": {
        "recall_threshold": "Must be a number greater than 0.0 and at most 1.0. A threshold of 0 accepts every pattern regardless of similarity and is never a useful setting."
      }
    }
  }
}
```

**Solution**: Use valid parameter values

### Storage Unavailable

**Code**: 503

**Cause**: Redis, ClickHouse or Qdrant could not answer, or Redis is full and
refuses writes. Nothing durable happened, or the operation is safe to repeat.

**Response**: a KATO error with `code` `STORAGE_ERROR`; `context.storage_type`
names the store.

**Solution**: Repeat the same request

## Error Handling Examples

### Python

```python
import requests


def kato_error(response):
    """(code, message, context) of a KATO error response."""
    error = response.json()["error"]
    return error["code"], error["message"], error["context"]


response = requests.post(
    f"http://localhost:8000/sessions/{session_id}/observe",
    json={"strings": ["hello"]}
)
if response.ok:
    data = response.json()
else:
    code, message, context = kato_error(response)
    if code == "SESSION_NOT_FOUND":
        session = create_session()          # expired: start a new one
    elif code == "STORAGE_ERROR":
        response = requests.post(           # a store could not answer: safe to repeat
            f"http://localhost:8000/sessions/{session_id}/observe",
            json={"strings": ["hello"]}
        )
    else:
        raise RuntimeError(f"{response.status_code} {code}: {message} {context}")
```

### JavaScript

```javascript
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
    const {error} = await response.json();

    if (error.code === 'SESSION_NOT_FOUND') {
      const newSession = await createSession();
      return retryObserve(newSession.session_id);
    }
    throw new Error(`${response.status} ${error.code}: ${error.message}`);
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
