"""Backlog item 93 (DECISION-089): vector settings KATO never read are refused.

A vector config file that sets `index` or `vector_dim` stops KATO at startup
with an error naming the key, instead of loading and being ignored, and the
refusal is not swallowed by the warn-and-ignore path for a file that fails to
load. KATO_VECTOR_DIM is a refused server variable (test_moved_settings.py
covers every MOVED_SETTINGS entry).
"""

import json

import pytest

from kato.config import vectordb_config
from kato.config.settings import MOVED_SETTINGS
from kato.config.vectordb_config import (
    REMOVED_VECTOR_SETTINGS,
    RemovedVectorSettingError,
    VectorDBConfig,
    get_vector_db_config,
)


@pytest.fixture
def fresh_config(monkeypatch):
    """get_vector_db_config() built anew from this test's environment."""
    monkeypatch.setattr(vectordb_config, '_global_config', None)
    # The vector variables too: they win over a config file (item 125), and
    # the suite's environment sets QDRANT_HOST.
    for name in ('KATO_VECTOR_DB_BACKEND', 'KATO_VECTOR_CONFIG_FILE', 'KATO_VECTOR_DIM',
                 'KATO_SIMILARITY_METRIC', 'QDRANT_HOST', 'QDRANT_PORT', 'QDRANT_API_KEY',
                 'QDRANT_HTTPS', 'KATO_QUANTIZATION_ENABLED', 'KATO_QUANTIZATION_TYPE'):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def _file(tmp_path, content: dict) -> str:
    path = tmp_path / 'vectordb.json'
    path.write_text(json.dumps(content))
    return str(path)


@pytest.mark.parametrize('key, value', [('index', {'type': 'hnsw', 'parameters': {'m': 32}}),
                                        ('vector_dim', 768)])
def test_from_dict_refuses_a_key_kato_never_read(key, value):
    with pytest.raises(RemovedVectorSettingError) as refused:
        VectorDBConfig.from_dict({'backend': 'qdrant', key: value})
    message = str(refused.value)
    assert key in message
    assert REMOVED_VECTOR_SETTINGS[key] in message


def test_the_refusal_names_every_such_key():
    with pytest.raises(RemovedVectorSettingError) as refused:
        VectorDBConfig.from_dict({'index': {}, 'vector_dim': 4})
    message = str(refused.value)
    assert 'index (' in message and 'vector_dim (' in message


def test_a_config_file_setting_index_stops_get_vector_db_config(fresh_config, tmp_path):
    fresh_config.setenv('KATO_VECTOR_CONFIG_FILE', _file(tmp_path, {'index': {'type': 'flat'}}))
    with pytest.raises(RemovedVectorSettingError):
        get_vector_db_config()
    assert vectordb_config._global_config is None, "a refused config must not be kept"


def test_a_valid_config_file_still_loads(fresh_config, tmp_path):
    fresh_config.setenv('KATO_VECTOR_CONFIG_FILE', _file(
        tmp_path, {'backend': 'qdrant', 'similarity_metric': 'cosine', 'qdrant': {'host': 'qdrant-host'}}))
    config = get_vector_db_config()
    assert config.similarity_metric == 'cosine'
    assert config.qdrant.host == 'qdrant-host'


def test_the_removed_names_are_gone():
    assert not hasattr(vectordb_config, 'IndexConfig')
    assert not hasattr(vectordb_config, 'EXAMPLE_CONFIGS')
    assert not hasattr(VectorDBConfig(), 'index')
    assert not hasattr(VectorDBConfig(), 'vector_dim')
    assert 'KATO_VECTOR_DIM' in MOVED_SETTINGS
