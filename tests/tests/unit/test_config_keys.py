"""CONFIG_KEYS is the one list of a session's configurable fields.

get_config_only, get_effective_config, merge_with_defaults, from_dict, update and
the validators all iterate it, so a SessionConfiguration field missing from it
would be silently dropped by all of them.
"""

from dataclasses import fields

from kato.config.session_config import (
    CONFIG_FIELDS,
    CONFIG_KEYS,
    IDENTITY_FIELDS,
    SessionConfiguration,
)


def test_config_keys_cover_every_configurable_field_once():
    declared = [f.name for f in fields(SessionConfiguration) if f.name not in IDENTITY_FIELDS]
    assert len(CONFIG_KEYS) == len(set(CONFIG_KEYS)), "a key is listed twice"
    assert set(CONFIG_KEYS) == set(declared)
    assert frozenset(CONFIG_KEYS) == CONFIG_FIELDS


def test_identity_fields_are_the_rest():
    names = {f.name for f in fields(SessionConfiguration)}
    assert set(IDENTITY_FIELDS) == names - CONFIG_FIELDS


def test_config_responses_list_keys_in_config_keys_order():
    config = SessionConfiguration(
        recall_threshold=0.5, max_predictions=7, stm_mode='ROLLING', filter_pipeline=['minhash'],
    )
    assert list(config.get_config_only()) == [
        'recall_threshold', 'max_predictions', 'stm_mode', 'filter_pipeline']
    defaults = {key: f"default-{key}" for key in CONFIG_KEYS}
    effective = config.get_effective_config(defaults)
    assert list(effective) == list(CONFIG_KEYS)
    assert effective['max_predictions'] == 7
    assert effective['minhash_bands'] == 'default-minhash_bands'


def test_merge_with_defaults_applies_only_configured_fields():
    config = SessionConfiguration(session_id='s', node_id='n', max_predictions=3)
    merged = config.merge_with_defaults({'max_predictions': 100, 'recall_threshold': 0.1})
    assert merged == {'max_predictions': 3, 'recall_threshold': 0.1}
