"""Session and node values are not server settings.

How a session learns and predicts is set per session (POST /sessions,
POST /sessions/{id}/config), and how a node stores what it learns is set per
node (POST /sessions/{id}/node-config), because those values decide a
pattern's name or emotives window and every session of the node has to agree
on them. KATO refuses to start while one of them is set on the server, naming
each and where it is set, and a session that sends a node value (or a field
that is not a session setting) gets a 400 naming it.
"""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from kato.config.session_config import (
    CONFIG_FIELDS,
    NODE_DEFAULTS,
    REFUSED_SESSION_KEYS,
    config_value_errors,
)
from kato.config.settings import MOVED_SETTINGS, LearningConfig, ProcessingConfig
from kato.storage.clickhouse_writer import ClickHouseWriter


@pytest.fixture
def clean_env(monkeypatch):
    for name in MOVED_SETTINGS:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    monkeypatch.delenv('ENABLE_FILTER_METRICS', raising=False)
    return monkeypatch


@pytest.mark.parametrize('name', sorted(MOVED_SETTINGS))
@pytest.mark.parametrize('section', [LearningConfig, ProcessingConfig])
def test_each_moved_setting_in_the_environment_stops_settings(clean_env, name, section):
    clean_env.setenv(name, '1')
    with pytest.raises(ValidationError) as refused:
        section()
    message = str(refused.value)
    assert name in message
    assert MOVED_SETTINGS[name] in message


def test_the_refusal_names_every_moved_setting_that_is_set(clean_env):
    clean_env.setenv('RECALL_THRESHOLD', '0.5')
    clean_env.setenv('sort_symbols', 'false')
    with pytest.raises(ValidationError) as refused:
        LearningConfig()
    message = str(refused.value)
    assert 'RECALL_THRESHOLD (set per session' in message
    assert 'SORT_SYMBOLS (set per node' in message
    assert 'node-config' in message


@pytest.mark.parametrize('section, key', [
    (LearningConfig, 'recall_threshold'), (LearningConfig, 'max_pattern_length'),
    (ProcessingConfig, 'sort_symbols'), (ProcessingConfig, 'indexer_type'),
])
def test_a_moved_setting_in_a_config_file_stops_settings(clean_env, section, key):
    with pytest.raises(ValidationError) as refused:
        section(**{key: 1})
    assert key.upper() in str(refused.value)


def test_settings_start_with_none_set(clean_env):
    LearningConfig()
    assert ProcessingConfig().enable_filter_metrics is True


def test_enable_filter_metrics_is_a_server_setting(clean_env):
    clean_env.setenv('ENABLE_FILTER_METRICS', 'false')
    assert ProcessingConfig().enable_filter_metrics is False


@pytest.mark.parametrize('key', sorted(REFUSED_SESSION_KEYS))
def test_a_session_refuses_each_node_and_server_value(key):
    assert key not in CONFIG_FIELDS
    errors = config_value_errors({key: None})
    assert errors.get(key) == REFUSED_SESSION_KEYS[key]


@pytest.mark.parametrize('key', ['sort_symbols', 'sort', 'vector_event_mode', 'vector_search_limit'])
def test_a_node_value_refused_by_a_session_points_to_node_config(key):
    assert 'node-config' in config_value_errors({key: 1})[key]


def test_node_defaults():
    assert NODE_DEFAULTS == {'max_persistence': 5, 'sort_symbols': True,
                             'vector_event_mode': 'neighbors_plus_self', 'vector_search_limit': 3}


# -- The node's own values in ClickHouse ------------------------------------------

def _writer(rows):
    writer = ClickHouseWriter.__new__(ClickHouseWriter)
    writer.kb_id = 'kb'
    writer.client = Mock()
    writer.client.query.return_value = SimpleNamespace(result_rows=rows)
    return writer


def test_a_node_without_a_row_uses_every_default():
    assert _writer([(0, (None, None, None, None))]).get_node_config() == dict.fromkeys(NODE_DEFAULTS)


def test_a_reset_field_reads_as_none_and_the_others_keep_their_values():
    config = _writer([(3, (8, None, 'self_only', None))]).get_node_config()
    assert config == {'max_persistence': 8, 'sort_symbols': None,
                      'vector_event_mode': 'self_only', 'vector_search_limit': None}


def test_values_come_back_typed():
    config = _writer([(1, (8, 0, 'neighbors_plus_self', 10))]).get_node_config()
    assert config['sort_symbols'] is False
    assert config['vector_search_limit'] == 10
    assert _writer([(1, (None, None, None, None))]).get_node_max_persistence() is None


def test_the_read_keeps_nulls_through_a_tuple():
    writer = _writer([(0, (None, None, None, None))])
    writer.get_node_config()
    sql = writer.client.query.call_args.args[0]
    assert 'argMax(tuple(' in sql, sql
    # The tuple lists the columns in NODE_CONFIG_FIELDS order: get_node_config
    # zips the result with that tuple.
    from kato.storage.clickhouse_writer import ClickHouseWriter
    assert f"argMax(tuple({', '.join(ClickHouseWriter.NODE_CONFIG_FIELDS)}), version)" in sql, sql


def test_an_unreadable_node_config_is_a_storage_error():
    from kato.exceptions import StorageError

    writer = _writer([])
    writer.client.query.side_effect = RuntimeError('down')
    with pytest.raises(StorageError):
        writer.get_node_config()


def test_a_write_holds_every_field():
    writer = _writer([])
    writer.set_node_config({'max_persistence': 8, 'sort_symbols': False})
    args, kwargs = writer.client.insert.call_args
    assert args[0] == 'kato.node_config'
    row = args[1][0]
    assert row[:5] == ['kb', 8, False, None, None]
    assert kwargs['column_names'][:5] == ['kb_id', 'max_persistence', 'sort_symbols',
                                          'vector_event_mode', 'vector_search_limit']
