"""Items 84 and 85 (DECISION-072): intended differences from main."""
from equivalence import Allow

ALLOW = [
    Allow("redis", "*/<KB:*>:vector_dimension", change="added",
          reason="the first vector observed on a node records its dimension (no TTL)"),
]
