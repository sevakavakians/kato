# Equivalence allow-lists

One file per wave, `<wave>.py`, defining `ALLOW`: the differences that wave
intends, each with its reason. `tests/livestack/equivalence.py --wave <wave>`
loads it. Any other difference fails the comparison, and so does an entry that
matches nothing, so a stale entry can't hide a later change.

```python
from equivalence import Allow

ALLOW = [
    Allow("api", "*-root-percept", "/", "status",
          reason="root /percept-data removed (DECISION-068); the session route stays"),
]
```

Fields:
- `where`: `api`, `clickhouse`, `redis`, `qdrant`, or `*`.
- `locator`: a glob over the step id (for `api`) or `<node>/<table or key>`.
- `pointer`: a glob over the JSON pointer inside the value (`/` is the whole value).
- `change`: `any`, `value`, `added`, `removed`, or `status`.
