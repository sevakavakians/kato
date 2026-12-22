"""Backlog item 125 (DECISION-105): a vector config file and the environment merge.

A KATO_VECTOR_CONFIG_FILE replaced the environment's vector settings, so a
file that only tuned, say, the distance metric connected to Qdrant on
localhost:6333 whatever QDRANT_HOST said. The configuration is now the
defaults, then the file, then every vector variable that is set: the
environment wins where both set something, the rule of KATO_CONFIG_FILE.
"""

import json

import pytest

from kato.config import vectordb_config
from kato.config.vectordb_config import VectorDBConfig, get_vector_db_config

ENV = ('KATO_VECTOR_DB_BACKEND', 'KATO_VECTOR_CONFIG_FILE', 'KATO_SIMILARITY_METRIC',
       'QDRANT_HOST', 'QDRANT_PORT', 'QDRANT_API_KEY', 'QDRANT_HTTPS',
       'KATO_QUANTIZATION_ENABLED', 'KATO_QUANTIZATION_TYPE')


@pytest.fixture
def fresh(monkeypatch, tmp_path):
    monkeypatch.setattr(vectordb_config, '_global_config', None)
    for name in ENV:
        monkeypatch.delenv(name, raising=False)

    def with_file(content: dict, **env):
        path = tmp_path / 'vectordb.json'
        path.write_text(json.dumps(content))
        monkeypatch.setenv('KATO_VECTOR_CONFIG_FILE', str(path))
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        monkeypatch.setattr(vectordb_config, '_global_config', None)
        return get_vector_db_config()

    return with_file


def test_a_file_that_leaves_out_the_host_gets_it_from_the_environment(fresh):
    config = fresh({'similarity_metric': 'cosine'}, QDRANT_HOST='qdrant', QDRANT_PORT='6333')
    assert (config.qdrant.host, config.qdrant.port, config.similarity_metric) == ('qdrant', 6333, 'cosine')


def test_the_environment_wins_where_both_set_something(fresh):
    config = fresh({'similarity_metric': 'cosine', 'qdrant': {'host': 'from-file', 'port': 7000}},
                   QDRANT_HOST='from-env', KATO_SIMILARITY_METRIC='dot')
    assert (config.qdrant.host, config.similarity_metric) == ('from-env', 'dot')
    assert config.qdrant.port == 7000, "a setting only the file sets is the file's"


def test_with_nothing_in_the_environment_the_file_applies(fresh):
    config = fresh({'qdrant': {'host': 'from-file', 'https': True},
                    'quantization': {'enabled': True, 'type': 'binary'}})
    assert (config.qdrant.host, config.qdrant.https) == ('from-file', True)
    assert (config.quantization.enabled, config.quantization.type) == (True, 'binary')


def test_quantization_variables_win_over_the_file(fresh):
    config = fresh({'quantization': {'enabled': False, 'type': 'binary'}},
                   KATO_QUANTIZATION_ENABLED='true', KATO_QUANTIZATION_TYPE='scalar')
    assert (config.quantization.enabled, config.quantization.type) == (True, 'scalar')


def test_from_env_is_the_defaults_with_the_environment_applied(monkeypatch):
    for name in ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('QDRANT_HOST', 'qdrant-host')
    assert VectorDBConfig.from_env().qdrant.host == 'qdrant-host'
    assert VectorDBConfig.from_env().qdrant.port == VectorDBConfig().qdrant.port
