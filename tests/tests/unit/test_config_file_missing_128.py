"""Backlog item 128 (DECISION-104): a KATO_CONFIG_FILE that names no file stops KATO.

Settings.load_from_file read the file only if the path existed, so a mistyped
path started KATO on the environment and defaults with no word of it. It now
refuses to start, naming the path, as a vector config file does (item 117). A
file that is not one mapping of settings is refused too, by name, instead of
failing on `.items()`.
"""

import pytest
from pydantic import ValidationError

from kato.config.settings import Settings


@pytest.fixture
def clean(monkeypatch):
    for name in ('KATO_CONFIG_FILE', 'ENVIRONMENT', 'DEBUG'):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def _refused(clean, path: str) -> str:
    clean.setenv('KATO_CONFIG_FILE', path)
    with pytest.raises(ValidationError) as refused:
        Settings()
    return str(refused.value)


def test_a_path_that_names_no_file_stops_settings(clean, tmp_path):
    path = str(tmp_path / 'absent.yaml')
    message = _refused(clean, path)
    assert path in message and 'not a file' in message


def test_a_directory_is_not_a_file(clean, tmp_path):
    message = _refused(clean, str(tmp_path))
    assert 'not a file' in message


def test_a_file_that_is_not_a_mapping_stops_settings(clean, tmp_path):
    path = tmp_path / 'config.yaml'
    path.write_text('- production\n')
    message = _refused(clean, str(path))
    assert 'one mapping' in message and 'list' in message


def test_an_empty_yaml_file_is_not_a_mapping(clean, tmp_path):
    path = tmp_path / 'config.yaml'
    path.write_text('')
    assert 'one mapping' in _refused(clean, str(path))


def test_a_file_that_exists_still_loads_and_the_environment_wins(clean, tmp_path):
    path = tmp_path / 'config.yaml'
    path.write_text('environment: production\ndebug: false\n')
    clean.setenv('KATO_CONFIG_FILE', str(path))
    assert Settings().environment == 'production'
    clean.setenv('ENVIRONMENT', 'testing')
    assert Settings().environment == 'testing'


def test_no_file_named_is_fine(clean):
    assert Settings().config_file is None
