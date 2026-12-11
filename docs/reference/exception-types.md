# Exception Types Reference

The Python exceptions KATO raises, all defined in `kato/exceptions/__init__.py`,
and the HTTP status each one becomes.

## Exception Hierarchy

```
KatoBaseException
├── KatoV2Exception              (handled by kato_v2_exception_handler)
│   ├── StorageError             503  a store could not answer; nothing durable happened, retry is safe
│   ├── DataConsistencyError     500  something durable happened; context says what and how to recover
│   ├── ValidationError          422
│   ├── ConcurrencyError         409
│   ├── RetiredPatternError      409  the pattern is retired on this node; un-retire it to learn it again
│   ├── SessionNotFoundError     404
│   ├── SessionExpiredError      410
│   ├── SessionLimitExceededError 429
│   ├── RateLimitExceededError   429  (with Retry-After)
│   ├── DatabaseConnectionError  503
│   ├── CircuitBreakerOpenError  503  (with Retry-After)
│   ├── ResourceExhaustedError   507
│   └── KatoTimeoutError         504
├── VectorDimensionError         400  mapped by the observe endpoints
├── ObservationError             500
├── LearningError                500
├── PatternProcessingError       500
├── PredictionError              500
├── ResourceNotFoundError        500
├── MemoryOperationError         500
└── ConfigurationError           500
```

Some `KatoV2Exception` subclasses (session expiry, limits, rate limiting,
circuit breaking, timeouts, resource exhaustion) are part of the error contract
but no code path raises them today; their status mappings are kept so that a
future raise site returns the documented status.

`StorageError` and `DataConsistencyError` are the error contract for data
safety: see [API Reference](api/README.md) for the response bodies and their
`context` fields (`persisted`, `not_persisted`, `safe_recovery`).

## Base Exception

### KatoBaseException

**Attributes**:
- `message`: error message
- `error_code`: stable code (e.g. `STORAGE_ERROR`, `VALIDATION_ERROR`)
- `context`: dictionary of details for the client
- `trace_id`: request trace id, when known

`KatoV2Exception` subclasses go through `kato_v2_exception_handler`
(`kato/exceptions/handlers.py`), which maps the class to its status, adds
recovery suggestions, and returns `{"error": {"code", "message", "context",
"trace_id", ...}}`. Other `KatoBaseException` subclasses reach the generic
handler and return 500.

### VectorDimensionError

**Description**: an observed vector's length differs from the node's vector
collection (or the vectors of one observation differ in length). The observe
and observe-sequence endpoints return 400 with the expected and actual
dimensions; nothing is staged.

**Example**:

```python
raise VectorDimensionError(
    "Vector dimension mismatch",
    expected_dim=768,
    actual_dim=512,
)
```

## Exception Handling

### Catching Specific Exceptions

```python
from kato.exceptions import StorageError, VectorDimensionError

try:
    result = await processor.observe(observation, session_state=state, config=config)
except VectorDimensionError as e:
    print(f"Vector dimension error: {e.message} {e.context}")
except StorageError:
    # Nothing durable happened: retrying the same request is safe.
    raise
```

### Logging with Context

```python
import logging

logger = logging.getLogger(__name__)

try:
    pattern_name = pattern_operations.learn_pattern_from(stm, emotives, metadata)
except LearningError as e:
    logger.error(f"Learning failed: {e.message}", extra={"context": e.context})
    raise
```

## See Also

- [Error Codes](error-codes.md) - HTTP error codes
- [API Reference](api/README.md) - API error responses
- [Troubleshooting](../users/troubleshooting.md) - Common issues
