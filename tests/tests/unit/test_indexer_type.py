"""indexer_type names only vector indexers KATO has (backlog item 83).

KATO has one vector indexer, 'VI' (the node's Qdrant collection, searched by
nearest neighbour). The session field accepted LSH/ANNOY/FAISS and ignored them;
INDEXER_TYPE accepted any name and then switched vector handling off. Both now
accept only VALID_INDEXERS, which grows when another indexer exists.
"""

import pytest
from pydantic import ValidationError

from kato.config.session_config import VALID_INDEXERS, config_value_errors
from kato.config.settings import ProcessingConfig
from kato.workers.vector_processor import VectorProcessor


def test_vi_is_the_only_indexer():
    assert VALID_INDEXERS == ('VI',)


@pytest.mark.parametrize("value", ["VI", None])
def test_session_accepts_vi_and_the_default(value):
    assert 'indexer_type' not in config_value_errors({'indexer_type': value})


@pytest.mark.parametrize("value", ["LSH", "ANNOY", "FAISS", "vi", "", 1])
def test_session_refuses_any_other_indexer(value):
    errors = config_value_errors({'indexer_type': value})
    assert 'VI' in errors.get('indexer_type', ''), errors


def test_indexer_type_defaults_to_vi(monkeypatch):
    monkeypatch.delenv('INDEXER_TYPE', raising=False)
    assert ProcessingConfig().indexer_type == 'VI'


@pytest.mark.parametrize("value", ["LSH", "FAISS", "vi"])
def test_an_unsupported_indexer_type_is_refused(monkeypatch, value):
    monkeypatch.setenv('INDEXER_TYPE', value)
    with pytest.raises(ValidationError) as refused:
        ProcessingConfig()
    assert 'INDEXER_TYPE' in str(refused.value)
    assert repr(value) in str(refused.value)


def test_vector_processor_refuses_an_unsupported_indexer():
    # Refused before any vector searcher (or Qdrant connection) is made.
    with pytest.raises(ValueError, match="'LSH'"):
        VectorProcessor(1, kb_id='test_indexer_type_unit', indexer_type='LSH')
