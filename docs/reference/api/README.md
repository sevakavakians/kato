# KATO API Reference

Complete reference documentation for all KATO REST API endpoints.

## Base URL

```
http://localhost:8000
```

## Interactive Documentation

KATO provides auto-generated interactive API documentation:

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

## API Categories

### Session Management
Session-based API for multi-user support and state isolation.

**See**: [sessions.md](sessions.md)

**Endpoints**:
- `POST /sessions` - Create a new session
- `GET /sessions/{session_id}` - Get session information
- `DELETE /sessions/{session_id}` - Delete a session
- `POST /sessions/{session_id}/extend` - Extend session TTL
- `GET /sessions/{session_id}/exists` - Check session existence
- `GET /sessions/count` - Get active session count

### Observations
Process observations and manage short-term memory.

**See**: [observations.md](observations.md)

**Endpoints**:
- `POST /sessions/{session_id}/observe` - Process a single observation
- `POST /sessions/{session_id}/observe-sequence` - Process multiple observations
- `GET /sessions/{session_id}/stm` - Get short-term memory state

### Predictions
Retrieve predictions based on learned patterns.

**See**: [predictions.md](predictions.md)

**Endpoints**:
- `GET /sessions/{session_id}/predictions` - Get predictions from current STM

### Learning
Learn patterns from observations.

**See**: [learning.md](learning.md)

**Endpoints**:
- `POST /sessions/{session_id}/learn` - Learn pattern from STM
- `POST /sessions/{session_id}/clear-stm` - Clear short-term memory
- `POST /sessions/{session_id}/clear-all` - Clear all memory (STM + patterns)
- `POST /sessions/{session_id}/finalize-training` - Pre-compute pattern metrics after training

### Configuration
Update session-specific configuration.

**See**: [configuration.md](configuration.md)

**Endpoints**:
- `POST /sessions/{session_id}/config` - Update session configuration

### Health & Status
System health and status monitoring.

**See**: [health.md](health.md)

**Endpoints**:
- `GET /health` - Enhanced health check with metrics
- `GET /status` - System status with session statistics

### Monitoring & Metrics
Performance monitoring and operational metrics.

**See**: [monitoring.md](monitoring.md)

**Endpoints**:
- `GET /concurrency` - Real-time concurrency metrics
- `GET /cache/stats` - Redis cache performance statistics
- `POST /cache/invalidate` - Invalidate pattern cache
- `GET /distributed-stm/stats` - Distributed STM statistics
- `GET /metrics` - Comprehensive system metrics
- `GET /stats` - Time-series statistics
- `GET /metrics/{metric_name}` - Specific metric history
- `GET /connection-pools` - Connection pool health

### Utility Operations
Pattern retrieval, symbol statistics and processor data access.

**See**: [utility.md](utility.md)

**Endpoints**:
- `GET /pattern/{pattern_id}` - Get specific pattern by ID
- `GET /patterns/count` - Count patterns learned for a node
- `GET /symbols/stats` - Learn frequency and pattern count of every symbol in a node
- `GET /symbols/affinity` - Emotive affinity of every symbol in a node
- `GET /symbols/{symbol}/affinity` - Emotive affinity of one symbol
- `GET /sessions/{session_id}/percept-data` - Get session percept data
- `GET /sessions/{session_id}/cognition-data` - Get session cognition data

### Vectors
Read the vectors a node has learned, without a session.

**See**: [vectors.md](vectors.md)

**Endpoints**:
- `GET /vectors/{name}` - A vector's values by its `VCTR|` name
- `GET /vectors` - List a node's vectors, in pages
- `GET /vectors/count` - Count a node's vectors
- `POST /vectors/search` - Find the nearest vectors, by number, by distance or both

## Authentication

KATO currently does not require authentication. All endpoints are publicly accessible.

**Production Note**: Implement authentication (API keys, OAuth, etc.) before deploying to production.

## Request/Response Format

### Content-Type

All requests and responses use JSON:

```
Content-Type: application/json
```

### Request Body Format

```json
{
  "field_name": "value",
  "nested_object": {
    "key": "value"
  },
  "array_field": ["item1", "item2"]
}
```

### Response Format

Successful responses (2xx) are JSON whose fields depend on the endpoint; each
endpoint's page shows its body. (`GET /metrics-prom` answers Prometheus text.)

Error responses (4xx/5xx) have one shape, `{"error": {"code", "message",
"context"}}`: see [Error Response Format](../error-codes.md#error-response-format).

## Common HTTP Status Codes

| Code | Meaning | Usage |
|------|---------|-------|
| 200 | OK | Successful request |
| 400 | Bad Request | Invalid request data (e.g., vector dimension mismatch, invalid configuration) |
| 404 | Not Found | Session, pattern or path not found |
| 409 | Conflict | Learning a pattern retired on the node (`RETIRED_PATTERN`) |
| 422 | Unprocessable Entity | The request body fails validation |
| 500 | Internal Server Error | Part of the request was applied (`DATA_CONSISTENCY_ERROR`), or an unexpected error |
| 503 | Service Unavailable | A store could not answer (`STORAGE_ERROR`); safe to repeat |

## Session-Based API (Required)

**⚠️ IMPORTANT**: All core operations require session-based endpoints.

Direct endpoints (`/observe`, `/learn`, `/predictions`) have been **permanently removed**.

### Why Session-Based?

- ✅ **Multi-user support**: Isolated state per session
- ✅ **Concurrent access**: Multiple users simultaneously
- ✅ **Per-session configuration**: Customize behavior per user
- ✅ **Redis-backed persistence**: Sessions survive restarts
- ✅ **TTL management**: Automatic cleanup of inactive sessions

### Basic Workflow

1. **Create a session**:
   ```http
   POST /sessions
   {
     "node_id": "user_alice"
   }
   ```

2. **Process observations**:
   ```http
   POST /sessions/{session_id}/observe
   {
     "strings": ["hello", "world"]
   }
   ```

3. **Get predictions**:
   ```http
   GET /sessions/{session_id}/predictions
   ```

4. **Learn patterns**:
   ```http
   POST /sessions/{session_id}/learn
   ```

5. **Finalize training** (optional, improves prediction speed):
   ```http
   POST /sessions/{session_id}/finalize-training
   ```

6. **Clean up** (optional):
   ```http
   DELETE /sessions/{session_id}
   ```

## Rate Limiting

KATO uses concurrency limiting rather than traditional rate limiting.

**Default Configuration**:
- Per-worker concurrency limit: 1000 concurrent requests
- Warning threshold: 80% (800 concurrent)
- Critical threshold: 95% (950 concurrent)

Monitor concurrency with: `GET /concurrency`

## Versioning

Endpoints are not version-prefixed — there is no `/v1/` or `/v2/` path segment, and
the paths documented here are the paths the service serves. The server reports its
release in the `info.version` field of `/openapi.json`, and breaking changes are
called out in [CHANGELOG.md](../../../CHANGELOG.md) under a major version bump.

## Data Models

Per-object specifications:

- [Observation Object](../observation-object.md)
- [Prediction Object](../prediction-object.md)
- [Pattern Object](../pattern-object.md)
- [Session Configuration](../session-configuration.md)

## Error Handling

See [../error-codes.md](../error-codes.md) for complete error reference.

### Common Errors

**Session Not Found (404)**, on every session path:
```json
{
  "error": {
    "code": "SESSION_NOT_FOUND",
    "message": "Session {session_id} not found or expired",
    "context": {"session_id": "{session_id}"}
  }
}
```

**Vector Dimension Mismatch (400)**:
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

**Empty STM (400)**:
```json
{
  "error": {
    "code": "BAD_REQUEST",
    "message": "Cannot learn from empty STM",
    "context": {}
  }
}
```

**Storage unavailable (503), safe to retry**: a store (Redis, ClickHouse,
Qdrant) could not complete the request, and nothing durable happened, or the
operation is safe to repeat (`learn` keeps a receipt so its retry does not
learn the pattern twice). Retry the same request.
```json
{
  "error": {
    "type": "StorageError",
    "code": "STORAGE_ERROR",
    "message": "Could not save session session-abc... to Redis: ...",
    "recoverable": true,
    "context": {"storage_type": "redis", "operation": "save_session", "resource_id": "session-abc..."},
    "recovery_suggestions": {"actions": ["Retry the same request; it is safe to repeat", "..."],
                             "retry_recommended": true, "retry_delay_seconds": 1.0}
  }
}
```

**Partly applied (500), do not re-send unchanged**: part of the request took
effect and the rest did not, so a blind re-send would apply the durable part
twice. `context.persisted` lists what took effect (for example
`auto_learned_pattern` or `learned_patterns`) and `context.safe_recovery` says
how to continue.
```json
{
  "error": {
    "type": "DataConsistencyError",
    "code": "DATA_CONSISTENCY_ERROR",
    "recoverable": false,
    "context": {
      "persisted": {"auto_learned_pattern": "PTRN|..."},
      "safe_recovery": ["The session still holds the STM from before this observation", "..."]
    },
    "recovery_suggestions": {"actions": ["..."], "retry_recommended": false}
  }
}
```

## Best Practices

### 1. Session Lifecycle Management

- Always delete sessions when done to free resources
- Use `ttl_seconds` appropriate for your use case
- Monitor active sessions with `GET /sessions/count`

### 2. Batch Processing

- Use `observe-sequence` for bulk observations (more efficient)
- Enable session heartbeat for large batches (automatic for >50 observations)

### 3. Error Handling

- Check for 404 (session expired) and recreate if needed
- Handle vector dimension errors gracefully
- Retry 503 responses; they are safe to repeat
- Do not blindly re-send a request that got `DATA_CONSISTENCY_ERROR`; follow
  `error.context.safe_recovery`

### 4. Performance

- Reuse sessions across multiple requests
- Monitor `/concurrency` endpoint under load
- Use `/cache/stats` to verify cache effectiveness

## See Also

- [Quick Start Guide](../../users/quick-start.md)
- [Core Concepts](../../users/concepts.md)
- [Configuration Reference](../configuration-vars.md)
- [Troubleshooting](../../users/troubleshooting.md)
