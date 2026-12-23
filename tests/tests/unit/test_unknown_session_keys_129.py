"""Backlog item 129 (DECISION-108): a key that is not a session setting is refused.

A session config key KATO did not know was dropped with 200, so a typo such as
recal_threshold left the session on the default with nothing to say so.
config_value_errors, which session create and config update both use, now
names every such key, with the closest setting when one is near.
"""

from kato.config.session_config import (
    CONFIG_KEYS,
    REFUSED_SESSION_KEYS,
    SessionConfiguration,
    config_value_errors,
)


def test_a_typo_is_refused_with_the_setting_it_resembles():
    errors = config_value_errors({'recal_threshold': 0.5})
    assert errors == {'recal_threshold': 'Not a session setting; did you mean recall_threshold?'}


def test_a_key_like_no_setting_is_refused_without_a_guess():
    assert config_value_errors({'zzz': 1}) == {'zzz': 'Not a session setting'}


def test_every_unknown_key_is_named_beside_valid_ones():
    errors = config_value_errors({'recall_threshold': 0.5, 'to_dict': 1, 'node_id': 'x'})
    assert set(errors) == {'to_dict', 'node_id'}


def test_every_setting_is_known():
    assert config_value_errors(dict.fromkeys(CONFIG_KEYS)) == {}


def test_the_refused_keys_keep_their_own_message():
    errors = config_value_errors(dict.fromkeys(REFUSED_SESSION_KEYS, 1))
    assert errors == dict(REFUSED_SESSION_KEYS)


def test_a_stored_configuration_still_validates():
    """validation_errors() checks the dataclass's own fields only."""
    assert SessionConfiguration(recall_threshold=0.5).validation_errors() == {}


def test_update_still_skips_a_non_setting_as_a_second_line():
    config = SessionConfiguration()
    config.update({'to_dict': 1, 'recall_threshold': 0.3})
    assert callable(config.to_dict) and config.recall_threshold == 0.3
