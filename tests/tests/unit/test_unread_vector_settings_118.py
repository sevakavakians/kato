"""Backlog item 118 (DECISION-100): vector settings nothing read are refused.

The vector configuration parsed GPU settings (and KATO_GPU_ENABLED,
KATO_GPU_DEVICES), connection_pool_size, four feature flags and the Qdrant
section's grpc_port, collection_name and vector_size, and nothing read any of
them. A deployment that set one ran believing it was in force. They are gone:
a vector config file that sets one, or the environment variables, stop KATO at
startup with an error naming each and why.
"""

import json
from dataclasses import fields

import pytest
from pydantic import ValidationError

from kato.config import vectordb_config
from kato.config.settings import MOVED_SETTINGS, ProcessingConfig
from kato.config.vectordb_config import (
    REMOVED_VECTOR_SETTINGS,
    QdrantConfig,
    RemovedVectorSettingError,
    VectorDBConfig,
    get_vector_db_config,
)
from kato.storage.qdrant_store import QdrantStore

TOP_LEVEL = {
    'gpu': {'enabled': True, 'device_ids': [0]},
    'connection_pool_size': 32,
    'enable_filtering': False,
    'enable_payload': False,
    'enable_async': False,
    'auto_create_collection': False,
}
IN_QDRANT = {'grpc_port': 6334, 'collection_name': 'my_vectors', 'vector_size': 768}


@pytest.mark.parametrize('key, value', sorted(TOP_LEVEL.items()))
def test_a_removed_top_level_key_is_refused_with_why(key, value):
    with pytest.raises(RemovedVectorSettingError) as refused:
        VectorDBConfig.from_dict({'backend': 'qdrant', key: value})
    assert f"{key} ({REMOVED_VECTOR_SETTINGS[key]})" in str(refused.value)


@pytest.mark.parametrize('key, value', sorted(IN_QDRANT.items()))
def test_a_removed_qdrant_key_is_refused_with_why(key, value):
    with pytest.raises(RemovedVectorSettingError) as refused:
        VectorDBConfig.from_dict({'qdrant': {'host': 'qdrant', key: value}})
    name = f"qdrant.{key}"
    assert f"{name} ({REMOVED_VECTOR_SETTINGS[name]})" in str(refused.value)


def test_one_refusal_names_every_removed_key():
    with pytest.raises(RemovedVectorSettingError) as refused:
        VectorDBConfig.from_dict({'gpu': {}, 'enable_async': True, 'qdrant': {'vector_size': 4}})
    message = str(refused.value)
    assert all(f"{name} (" in message for name in ('gpu', 'enable_async', 'qdrant.vector_size'))


def test_a_file_setting_one_stops_get_vector_db_config(monkeypatch, tmp_path):
    monkeypatch.setattr(vectordb_config, '_global_config', None)
    path = tmp_path / 'vectordb.json'
    path.write_text(json.dumps({'backend': 'qdrant', 'qdrant': {'host': 'qdrant', 'collection_name': 'x'}}))
    monkeypatch.setenv('KATO_VECTOR_CONFIG_FILE', str(path))
    with pytest.raises(RemovedVectorSettingError) as refused:
        get_vector_db_config()
    assert 'qdrant.collection_name' in str(refused.value) and str(path) in str(refused.value)
    assert vectordb_config._global_config is None


@pytest.mark.parametrize('name', ['KATO_GPU_ENABLED', 'KATO_GPU_DEVICES'])
def test_the_gpu_variables_stop_settings(monkeypatch, name):
    for moved in MOVED_SETTINGS:
        monkeypatch.delenv(moved, raising=False)
    monkeypatch.setenv(name, '1')
    with pytest.raises(ValidationError) as refused:
        ProcessingConfig()
    assert name in str(refused.value) and MOVED_SETTINGS[name] in str(refused.value)


def test_the_removed_fields_are_gone():
    assert not hasattr(vectordb_config, 'GPUConfig')
    assert not hasattr(QdrantConfig, 'get_grpc_url')
    top = {f.name for f in fields(VectorDBConfig)}
    qdrant = {f.name for f in fields(QdrantConfig)}
    assert not top & set(TOP_LEVEL), top & set(TOP_LEVEL)
    assert not qdrant & set(IN_QDRANT), qdrant & set(IN_QDRANT)


def test_the_settings_kato_reads_still_load():
    config = VectorDBConfig.from_dict({
        'backend': 'qdrant', 'similarity_metric': 'cosine', 'search_timeout': 5.0,
        'qdrant': {'host': 'qdrant-host', 'port': 7333, 'https': True, 'api_key': 'k',
                   'distance': 'dot', 'on_disk_payload': False, 'optimizers': {}},
        'quantization': {'enabled': True, 'type': 'scalar'},
        'cache': {'enabled': False},
    })
    assert (config.qdrant.host, config.qdrant.port, config.search_timeout) == ('qdrant-host', 7333, 5.0)


def test_the_qdrant_store_still_builds_from_the_config():
    config = VectorDBConfig.from_dict({'qdrant': {'host': 'qdrant-host', 'port': 7333}})
    store = QdrantStore(config.to_dict())
    assert store.qdrant_config.get_url() == 'http://qdrant-host:7333'
