"""The vector read API: intended differences from main."""
from equivalence import Allow

ALLOW = [
    Allow("qdrant", "*", pointer="*/payload/values_f64", change="added",
          reason="a learned vector's exact values are kept beside it in its point"),
]
