"""A node configuration as SuperKnowledgeBase.node_config() returns it, for unit fakes."""

from kato.config.session_config import NODE_DEFAULTS


def node_config(**own):
    """{'values': ..., 'own': ...} with `own` set by the node and defaults elsewhere."""
    values = {**NODE_DEFAULTS, **own}
    return {'values': values, 'own': {key: key in own for key in NODE_DEFAULTS}}
