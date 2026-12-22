"""Backlog item 117 (DECISION-099): a vector configuration KATO cannot use stops it.

A KATO_VECTOR_CONFIG_FILE that was missing, could not be parsed or set an
unknown key was logged and skipped, and KATO ran on the environment's values; a
configuration that failed validation was replaced by the defaults, so a bad
port pointed KATO at localhost:6333. Now each stops startup with an error
naming the file and the problem, and nothing is kept.
"""

import json

import pytest

from kato.config import vectordb_config
from kato.config.vectordb_config import (
    RemovedVectorSettingError,
    VectorConfigError,
    VectorDBConfig,
    get_vector_db_config,
)

ENV = ('KATO_VECTOR_DB_BACKEND', 'KATO_VECTOR_CONFIG_FILE', 'KATO_SIMILARITY_METRIC',
       'QDRANT_HOST', 'QDRANT_PORT', 'QDRANT_API_KEY', 'QDRANT_HTTPS')


@pytest.fixture
def fresh_config(monkeypatch):
    """get_vector_db_config() built anew from this test's environment."""
    monkeypatch.setattr(vectordb_config, '_global_config', None)
    for name in ENV:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def _write(tmp_path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text)
    return str(path)


def _refused(fresh_config, path: str, error=VectorConfigError) -> str:
    fresh_config.setenv('KATO_VECTOR_CONFIG_FILE', path)
    with pytest.raises(error) as refused:
        get_vector_db_config()
    assert vectordb_config._global_config is None, "a refused configuration must not be kept"
    return str(refused.value)


def test_a_missing_file_stops_it(fresh_config, tmp_path):
    path = str(tmp_path / 'absent.json')
    message = _refused(fresh_config, path)
    assert path in message and 'not a file' in message


def test_a_file_that_is_not_json_stops_it(fresh_config, tmp_path):
    path = _write(tmp_path, 'vectordb.json', '{"backend": "qdrant",')
    message = _refused(fresh_config, path)
    assert path in message and 'could not be loaded' in message


def test_an_unsupported_extension_stops_it(fresh_config, tmp_path):
    path = _write(tmp_path, 'vectordb.txt', '{}')
    message = _refused(fresh_config, path)
    assert 'Unsupported file format' in message


def test_a_file_that_is_not_a_mapping_stops_it(fresh_config, tmp_path):
    path = _write(tmp_path, 'vectordb.json', '["qdrant"]')
    message = _refused(fresh_config, path)
    assert 'one mapping' in message and 'list' in message


@pytest.mark.parametrize('content, named', [
    ({'backend': 'qdrant', 'simlarity_metric': 'cosine'}, 'simlarity_metric'),
    ({'backend': 'qdrant', 'qdrant': {'hots': 'qdrant'}}, 'qdrant.hots'),
    ({'quantization': {'enabled': True, 'kind': 'scalar'}}, 'quantization.kind'),
])
def test_an_unknown_key_stops_it_and_is_named(fresh_config, tmp_path, content, named):
    path = _write(tmp_path, 'vectordb.json', json.dumps(content))
    message = _refused(fresh_config, path)
    assert named in message and 'does not know' in message and path in message


def test_a_removed_key_is_still_refused_as_one_and_names_the_file(fresh_config, tmp_path):
    path = _write(tmp_path, 'vectordb.json', json.dumps({'vector_dim': 768}))
    message = _refused(fresh_config, path, RemovedVectorSettingError)
    assert path in message and 'vector_dim' in message and 'KATO does not read' in message


def test_a_file_that_fails_validation_stops_it(fresh_config, tmp_path):
    path = _write(tmp_path, 'vectordb.json', json.dumps({'qdrant': {'host': 'qdrant', 'port': 0}}))
    message = _refused(fresh_config, path)
    assert 'Invalid Qdrant port: 0' in message and path in message


def test_an_environment_that_fails_validation_stops_it(fresh_config):
    fresh_config.setenv('QDRANT_PORT', '70000')
    with pytest.raises(VectorConfigError) as refused:
        get_vector_db_config()
    message = str(refused.value)
    assert 'the environment' in message and 'Invalid Qdrant port: 70000' in message
    assert vectordb_config._global_config is None


def test_no_file_uses_the_environment(fresh_config):
    fresh_config.setenv('QDRANT_HOST', 'qdrant-host')
    fresh_config.setenv('QDRANT_PORT', '7333')
    config = get_vector_db_config()
    assert (config.qdrant.host, config.qdrant.port) == ('qdrant-host', 7333)


def test_an_empty_variable_means_no_file(fresh_config):
    fresh_config.setenv('KATO_VECTOR_CONFIG_FILE', '')
    assert get_vector_db_config().backend == 'qdrant'


def test_a_valid_yaml_file_loads(fresh_config, tmp_path):
    path = _write(tmp_path, 'vectordb.yaml',
                  'backend: qdrant\nsimilarity_metric: cosine\nqdrant:\n  host: qdrant-host\n')
    fresh_config.setenv('KATO_VECTOR_CONFIG_FILE', path)
    config = get_vector_db_config()
    assert (config.similarity_metric, config.qdrant.host) == ('cosine', 'qdrant-host')


def test_from_dict_does_not_change_the_mapping_it_is_given():
    content = {'qdrant': {'host': 'qdrant-host'}}
    VectorDBConfig.from_dict(content)
    assert content == {'qdrant': {'host': 'qdrant-host'}}


def test_validate_still_answers_true_or_false():
    assert VectorDBConfig().validate() is True
    config = VectorDBConfig()
    config.qdrant.port = 0
    assert config.validate() is False
    assert config.validation_errors() == ['Invalid Qdrant port: 0']
