"""
A session's `persistence` sets how many emotive entries a learn from that
session keeps in the pattern's stored window (backlog item 96, DECISION-071).

The setting was validated and echoed but never read: every learn trimmed the
window to the server's PERSISTENCE. Every session of a node shares one
processor, so the value travels with each learn as an argument and is never
stored on the processor. A session that does not set it keeps the server's
PERSISTENCE.

These tests cover the plumbing in-process. The behaviour on a running KATO,
red on main and green on the fix, is proven by
tests/tests/live/test_session_persistence_96.py.
"""
import os
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from kato.config.session_config import SessionConfiguration
from kato.informatics.knowledge_base import SuperKnowledgeBase
from kato.workers.kato_processor import KatoProcessor
from kato.workers.observation_processor import ObservationProcessor
from kato.workers.pattern_operations import PatternOperations

SERVER_PERSISTENCE = 5
STORED = [{'k': 0.0}, {'k': 1.0}, {'k': 2.0}]
LEARNED = [{'k': 3.0}, {'k': 4.0}, {'k': 5.0}, {'k': 6.0}]


def _kb():
    """The merge reads only `persistence`; no store is touched."""
    kb = SuperKnowledgeBase.__new__(SuperKnowledgeBase)
    kb.persistence = SERVER_PERSISTENCE
    return kb


def test_merge_without_a_session_value_keeps_the_server_window():
    emotives, _ = _kb()._merge_learned_metadata({'emotives': STORED}, LEARNED, {})
    assert emotives == (STORED + LEARNED)[-SERVER_PERSISTENCE:]


@pytest.mark.parametrize('persistence', [1, 2, 6, 7, 100])
def test_merge_keeps_the_session_window(persistence):
    emotives, _ = _kb()._merge_learned_metadata(
        {'emotives': STORED}, LEARNED, {}, persistence)
    assert emotives == (STORED + LEARNED)[-persistence:]


def test_merge_does_not_change_the_stored_row_or_the_learned_entries():
    stored, learned = list(STORED), list(LEARNED)
    _kb()._merge_learned_metadata({'emotives': stored}, learned, {}, 2)
    assert stored == STORED
    assert learned == LEARNED


def test_merge_leaves_the_server_value_on_the_shared_object():
    kb = _kb()
    kb._merge_learned_metadata({'emotives': STORED}, LEARNED, {}, 2)
    assert kb.persistence == SERVER_PERSISTENCE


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
async def test_learn_passes_the_session_persistence():
    processor = _kato_processor()
    await processor.learn(session_state=_session_state(),
                          config=SessionConfiguration(persistence=2))
    call = processor.pattern_operations.learn_pattern_from.call_args
    assert call.kwargs['persistence'] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('config', [None, SessionConfiguration()])
async def test_learn_without_a_session_value_passes_none(config):
    """None tells the knowledge base to use the server's PERSISTENCE."""
    processor = _kato_processor()
    await processor.learn(session_state=_session_state(), config=config)
    call = processor.pattern_operations.learn_pattern_from.call_args
    assert call.kwargs['persistence'] is None


def test_learn_pattern_from_passes_persistence_to_learn_from():
    pattern_processor = Mock()
    pattern_processor.learn_from.return_value = 'abc'
    operations = PatternOperations.__new__(PatternOperations)
    operations.pattern_processor = pattern_processor
    operations.vector_processor = Mock()
    assert operations.learn_pattern_from([['a'], ['b']], [], [], persistence=3) == 'PTRN|abc'
    assert pattern_processor.learn_from.call_args.kwargs['persistence'] == 3


def test_auto_learning_passes_the_session_persistence():
    pattern_operations = Mock()
    pattern_operations.learn_pattern_from.return_value = 'PTRN|x'
    processor = ObservationProcessor(
        vector_processor=Mock(),
        pattern_processor=Mock(),
        memory_manager=Mock(),
        pattern_operations=pattern_operations,
        sort_symbols=True,
        max_pattern_length=0,
        process_predictions=False,
    )
    processor.check_auto_learning([['a'], ['b']], [], [], 2, 'CLEAR', persistence=4)
    assert pattern_operations.learn_pattern_from.call_args.kwargs['persistence'] == 4


def _auto_learning_observation_processor():
    pattern_operations = Mock()
    pattern_operations.learn_pattern_from.return_value = 'PTRN|x'
    pattern_processor = Mock()
    pattern_processor.stm_mode = 'CLEAR'
    processor = ObservationProcessor(
        vector_processor=Mock(),
        pattern_processor=pattern_processor,
        memory_manager=Mock(),
        pattern_operations=pattern_operations,
        sort_symbols=True,
        max_pattern_length=0,
        process_predictions=False,
    )
    return processor, pattern_operations


@pytest.mark.asyncio
@pytest.mark.parametrize('session_value, passed', [(3, 3), (None, None)])
async def test_observe_auto_learn_uses_the_session_persistence(session_value, passed):
    processor, pattern_operations = _auto_learning_observation_processor()
    result = await processor.process_observation(
        {'unique_id': 'u', 'strings': ['b']},
        config=SessionConfiguration(max_pattern_length=2, process_predictions=False,
                                    persistence=session_value),
        stm=[['a']],
        emotives=[{'joy': 0.5}],
        metadata=[],
    )
    assert result['auto_learned_pattern'] == 'PTRN|x'
    assert pattern_operations.learn_pattern_from.call_args.kwargs['persistence'] == passed
