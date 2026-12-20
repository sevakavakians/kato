"""
Persistence is a node maximum; a session's `persistence` is a read window.

The node's maximum is how many emotive entries each of its patterns keeps:
every learn trims the stored window to it, whatever the learning session's
`persistence`. It is the node's own value when it set one (ClickHouse
kato.node_config, POST /sessions/{id}/node-config) and 5 otherwise; the
server has no persistence setting. A session's `persistence` only limits how many
of the newest entries its predictions average: min(session, node maximum).

This replaces backlog item 96 (DECISION-071), under which a session's
`persistence` trimmed the shared stored window.

These tests cover the plumbing in-process. The behaviour on a running KATO is
proven by tests/tests/live/test_node_persistence_max.py.
"""
import os
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from fixtures.node_config import node_config

from kato.config.session_config import NODE_DEFAULT_PERSISTENCE, SessionConfiguration
from kato.informatics.knowledge_base import SuperKnowledgeBase
from kato.workers.kato_processor import KatoProcessor
from kato.workers.observation_processor import ObservationProcessor

DEFAULT = NODE_DEFAULT_PERSISTENCE
STORED = [{'k': 0.0}, {'k': 1.0}, {'k': 2.0}]
LEARNED = [{'k': 3.0}, {'k': 4.0}, {'k': 5.0}, {'k': 6.0}]


def _kb(node_value=None):
    """A knowledge base whose node has `node_value` set (None: not set)."""
    kb = SuperKnowledgeBase.__new__(SuperKnowledgeBase)
    kb.clickhouse_writer = Mock()
    kb.clickhouse_writer.get_node_max_persistence.return_value = node_value
    return kb


def test_the_default_is_five():
    assert NODE_DEFAULT_PERSISTENCE == 5


def test_node_max_is_the_default_until_the_node_sets_one():
    assert _kb().node_max_persistence() == DEFAULT


@pytest.mark.parametrize('node_value', [1, 2, 7, 100])
def test_node_max_is_the_nodes_own_value(node_value):
    assert _kb(node_value).node_max_persistence() == node_value


@pytest.mark.parametrize('node_value', [None, 2, 6])
def test_a_learn_keeps_the_node_maximum(node_value):
    kb = _kb(node_value)
    emotives, _ = kb._merge_learned_metadata({'emotives': STORED}, LEARNED, {})
    window = DEFAULT if node_value is None else node_value
    assert emotives == (STORED + LEARNED)[-window:]


def test_merge_does_not_change_the_stored_row_or_the_learned_entries():
    stored, learned = list(STORED), list(LEARNED)
    _kb(2)._merge_learned_metadata({'emotives': stored}, learned, {})
    assert stored == STORED
    assert learned == LEARNED


def _session_state():
    state = Mock()
    state.stm = [['a'], ['b']]
    state.emotives_accumulator = [{'joy': 0.5}]
    state.metadata_accumulator = []
    return state


def _kato_processor():
    processor = KatoProcessor.__new__(KatoProcessor)
    processor.pattern_operations = Mock()
    processor.pattern_operations.learn_pattern_from.return_value = 'PTRN|x'
    return processor


@pytest.mark.asyncio
@pytest.mark.parametrize('config', [None, SessionConfiguration(), SessionConfiguration(persistence=2)])
async def test_a_learn_never_passes_the_session_persistence(config):
    """The stored window is the node's; the session's value is for reads only."""
    processor = _kato_processor()
    await processor.learn(session_state=_session_state(), config=config)
    call = processor.pattern_operations.learn_pattern_from.call_args
    assert call.kwargs.get('persistence') is None


@pytest.mark.asyncio
@pytest.mark.parametrize('session_value', [3, None])
async def test_auto_learn_never_passes_the_session_persistence(session_value):
    pattern_operations = Mock()
    pattern_operations.learn_pattern_from.return_value = 'PTRN|x'
    pattern_processor = Mock()
    pattern_processor.stm_mode = 'CLEAR'
    pattern_processor.superkb.node_config.return_value = node_config()
    processor = ObservationProcessor(
        vector_processor=Mock(),
        pattern_processor=pattern_processor,
        memory_manager=Mock(),
        pattern_operations=pattern_operations,
        sort_symbols=True,
        max_pattern_length=0,
        process_predictions=False,
    )
    result = await processor.process_observation(
        {'unique_id': 'u', 'strings': ['b']},
        config=SessionConfiguration(max_pattern_length=2, process_predictions=False,
                                    persistence=session_value),
        stm=[['a']],
        emotives=[{'joy': 0.5}],
        metadata=[],
    )
    assert result['auto_learned_pattern'] == 'PTRN|x'
    assert pattern_operations.learn_pattern_from.call_args.kwargs.get('persistence') is None


def test_prediction_settings_carry_the_session_persistence():
    from kato.workers.pattern_processor import PatternProcessor

    processor = PatternProcessor.__new__(PatternProcessor)
    processor.max_predictions = 100
    processor.use_token_matching = True
    processor.rank_sort_algo = 'potential'
    processor.patterns_searcher = Mock()
    assert processor._prediction_settings(None).persistence is None


# -- The server has no persistence setting -------------------------------------

@pytest.mark.parametrize('name', ['PERSISTENCE', 'persistence'])
def test_persistence_in_the_environment_stops_settings(monkeypatch, name):
    from pydantic import ValidationError

    from kato.config.settings import LearningConfig

    monkeypatch.setenv(name, '7')
    with pytest.raises(ValidationError) as refused:
        LearningConfig()
    assert 'PERSISTENCE' in str(refused.value)
    assert 'node-config' in str(refused.value)


def test_persistence_in_a_config_file_stops_settings(monkeypatch):
    from pydantic import ValidationError

    from kato.config.settings import LearningConfig

    monkeypatch.delenv('PERSISTENCE', raising=False)
    with pytest.raises(ValidationError) as refused:
        LearningConfig(persistence=7)
    assert 'node-config' in str(refused.value)


def test_settings_start_without_persistence(monkeypatch):
    from kato.config.settings import LearningConfig

    monkeypatch.delenv('PERSISTENCE', raising=False)
    assert not hasattr(LearningConfig(), 'persistence')
