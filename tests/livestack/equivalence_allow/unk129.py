"""Item 129 (DECISION-108): intended differences from the base.

A config key that is not a session setting is a 400 naming it, so the step
that sends one alone answers 400 INVALID_CONFIGURATION instead of 200. The
ignored_keys and ignored_config_keys response fields are removed: nothing is
ignored any more. Nothing else may differ.
"""
from equivalence import Allow

ALLOW = [
    Allow("api", "*-config-unknown-key", "/", change="status",
          reason="a key that is not a session setting is a 400 (was 200)"),
    Allow("api", "*-config-unknown-key", "*", change="any",
          reason="the 400 names the key; the 200 listed it in ignored_keys"),
    Allow("api", "*-config-update", "/ignored_keys", change="removed",
          reason="the ignored_keys field is removed from the config update answer"),
    Allow("api", "*-create-*", "/ignored_config_keys", change="removed",
          reason="the ignored_config_keys field is removed from the session create answer"),
    Allow("api", "*-session-info", "/ignored_config_keys", change="removed",
          reason="the ignored_config_keys field is removed from the session info answer"),
]
