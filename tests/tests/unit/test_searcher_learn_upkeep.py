"""
What learning, deleting and clearing do to a PatternSearcher.

The searcher used to keep an IndexManager and a FastSequenceMatcher up to date
on every learn. Nothing read either (candidates come from the ClickHouse filter
pipeline), and neither was emptied between requests, so both grew with every
pattern a node learned. They are gone, with KATO_USE_INDEXING, which only
switched the IndexManager on; these tests pin what the learn-path calls still do.
"""

from types import SimpleNamespace

import pytest

from kato.config.settings import PerformanceConfig
from kato.searches.pattern_search import PatternSearcher


@pytest.fixture
def searcher(monkeypatch):
    monkeypatch.setenv('KATO_USE_BLOOM_FILTER', 'false')
    monkeypatch.setenv('KATO_USE_REDIS_CACHE', 'false')
    return PatternSearcher(
        kb_id='test_learn_upkeep',
        max_predictions=10,
        recall_threshold=0.1,
        session_config=SimpleNamespace(filter_pipeline=[], enable_filter_metrics=False),
        clickhouse_client=object(),
        redis_client=None,
    )


def test_searcher_keeps_no_learn_time_index(searcher):
    assert not hasattr(searcher, 'index_manager')
    assert not hasattr(searcher, 'fast_matcher')
    assert not hasattr(searcher.extractor, 'fast_matcher')


def test_learn_delete_and_clear_maintain_the_pattern_cache(searcher):
    searcher.assignNewlyLearnedToWorkers(0, 'p1', ['a', 'b'])
    searcher.assignNewlyLearnedToWorkers(0, 'p2', ['c', 'd'])
    assert searcher.patterns_cache == {'p1': ['a', 'b'], 'p2': ['c', 'd']}
    assert searcher.patterns_count == 2

    assert searcher.delete_pattern('p1') is True
    assert searcher.delete_pattern('p1') is False
    assert searcher.patterns_cache == {'p2': ['c', 'd']}
    assert searcher.patterns_count == 1

    searcher.clearPatternsFromRAM()
    assert searcher.patterns_cache == {}
    assert searcher.patterns_count == 0


def test_use_indexing_setting_is_gone():
    assert 'use_indexing' not in PerformanceConfig.model_fields
