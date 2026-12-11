"""Wave H2 (DECISION-068): intended differences from main."""
from equivalence import Allow

ALLOW = [
    Allow("api", "*-root-percept", reason="root GET /percept-data removed; the session route stays"),
    Allow("api", "*-root-cognition", reason="root GET /cognition-data removed; the session route stays"),
]
