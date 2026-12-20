"""indexer_type is not a setting (backlog item 83, then the scope decision).

KATO has one way to store and match vectors: the node's Qdrant collection,
searched by nearest neighbour. The session field indexer_type and the server
variable INDEXER_TYPE named a choice with nothing to choose, so a session that
sends indexer_type is refused (400 naming it) and KATO refuses to start with
INDEXER_TYPE set.
"""

import pytest
from pydantic import ValidationError

from kato.config.session_config import CONFIG_FIELDS, SessionConfiguration, config_value_errors
from kato.config.settings import ProcessingConfig


def test_indexer_type_is_not_a_session_field():
    assert 'indexer_type' not in CONFIG_FIELDS
    assert not hasattr(SessionConfiguration(), 'indexer_type')


@pytest.mark.parametrize("value", ["VI", "LSH", None])
def test_session_refuses_indexer_type_with_any_value(value):
    errors = config_value_errors({'indexer_type': value})
    assert 'Not a setting' in errors.get('indexer_type', ''), errors


def test_a_stored_session_with_indexer_type_still_loads():
    config = SessionConfiguration.from_dict({'session_id': 's', 'node_id': 'n', 'indexer_type': 'VI'})
    assert not hasattr(config, 'indexer_type')


@pytest.mark.parametrize("value", ["VI", "LSH", "vi"])
def test_indexer_type_in_the_environment_stops_settings(monkeypatch, value):
    monkeypatch.setenv('INDEXER_TYPE', value)
    with pytest.raises(ValidationError) as refused:
        ProcessingConfig()
    assert 'INDEXER_TYPE' in str(refused.value)
    assert 'not a setting' in str(refused.value)
