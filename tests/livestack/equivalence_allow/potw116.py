"""Item 116 (DECISION-103): intended differences from the base.

A session's effective configuration gains `potential_weights`. A session that
sets none shows the fitted weights (POTENTIAL_WEIGHTS), so session create,
GET config and session info list it. With those weights every prediction and
score is what it was: nothing else may differ.
"""
from equivalence import Allow

ALLOW = [
    Allow("api", "*", "/session_config/potential_weights", change="added",
          reason="the effective session config lists potential_weights (the fitted weights)"),
    Allow("api", "*", "/config/potential_weights", change="added",
          reason="GET config lists potential_weights (the fitted weights)"),
]
