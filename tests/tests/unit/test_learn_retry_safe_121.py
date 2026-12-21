"""Backlog item 121 (DECISION-094): a learn that fails after its claim is undone.

Every Redis write of a learn after its claim is one transaction
(RedisWriter.apply_learn), so when Redis refuses it none applies. What the
learn wrote to ClickHouse is then put back, a new pattern gives back its claim,
and the answer is a StorageError (503), safe to retry. The live test
(tests/tests/live/test_learn_retry_safe_121.py) proves it on real stores.
"""

from unittest.mock import Mock, call

import pytest
from redis.exceptions import NoPermissionError

from kato.exceptions import DataConsistencyError, StorageError
from kato.informatics.knowledge_base import SuperKnowledgeBase
from kato.representations.pattern import Pattern

STORED = {'name': 'p', 'emotives': [{'joy': 0.2}], 'metadata': {'source': ['first']}}
REFUSED = NoPermissionError("No permissions to access a key")


def knowledge_base(*, new: bool, meta: dict):
    kb = SuperKnowledgeBase.__new__(SuperKnowledgeBase)
    kb.id = 'kb'
    kb.redis_writer = Mock()
    kb.redis_writer.get_retired_pattern_ids.return_value = set()
    kb.redis_writer.client.set.return_value = True if new else None
    kb.metadata_router = Mock()
    kb.metadata_router.get_metadata_for_merge.return_value = meta
    kb.clickhouse_writer = Mock()
    kb.clickhouse_writer.pattern_exists.return_value = False
    kb.node_max_persistence = Mock(return_value=5)
    return kb


def _learn(kb, pattern):
    return kb.learnPattern(pattern, emotives=[{'joy': 0.5}], metadata={'source': 'second'})


def test_a_new_pattern_redis_refuses_is_undone():
    kb = knowledge_base(new=True, meta={})
    kb.redis_writer.apply_learn.side_effect = REFUSED
    pattern = Pattern([['alpha'], ['beta']])

    with pytest.raises(StorageError) as refused:
        _learn(kb, pattern)

    assert refused.value.context['storage_type'] == 'redis' and refused.value.recoverable
    written, restored = kb.metadata_router.upsert_pattern_metadata.call_args_list
    assert written.kwargs['emotives'] == [{'joy': 0.5}]
    assert restored == call(pattern_name=pattern.name, emotives=[], metadata={}, prev={})
    kb.redis_writer.release_new_pattern_claim.assert_called_once_with(pattern.name)
    assert kb.redis_writer.apply_learn.call_args.kwargs['increment_frequency'] is False


def test_a_new_pattern_whose_metadata_write_fails_gives_back_its_claim():
    kb = knowledge_base(new=True, meta={})
    kb.metadata_router.upsert_pattern_metadata.side_effect = RuntimeError("INSERT refused")

    with pytest.raises(StorageError) as refused:
        _learn(kb, Pattern([['alpha'], ['beta']]))

    assert refused.value.context['storage_type'] == 'clickhouse'
    assert kb.metadata_router.upsert_pattern_metadata.call_count == 1, "nothing to put back"
    kb.redis_writer.apply_learn.assert_not_called()
    kb.redis_writer.release_new_pattern_claim.assert_called_once()


def test_a_relearn_redis_refuses_puts_the_stored_metadata_back():
    kb = knowledge_base(new=False, meta=STORED)
    kb.redis_writer.apply_learn.side_effect = REFUSED
    pattern = Pattern([['alpha'], ['beta']])

    with pytest.raises(StorageError):
        _learn(kb, pattern)

    written, restored = kb.metadata_router.upsert_pattern_metadata.call_args_list
    assert len(written.kwargs['emotives']) == 2, "the learn appended its emotives"
    assert restored == call(pattern_name=pattern.name, emotives=STORED['emotives'],
                            metadata=STORED['metadata'], prev=STORED)
    kb.redis_writer.release_new_pattern_claim.assert_not_called()
    assert kb.redis_writer.apply_learn.call_args.kwargs['increment_frequency'] is True


def test_a_relearn_without_emotives_or_metadata_has_nothing_to_put_back():
    kb = knowledge_base(new=False, meta=STORED)
    kb.redis_writer.apply_learn.side_effect = REFUSED

    with pytest.raises(StorageError):
        kb.learnPattern(Pattern([['alpha'], ['beta']]))

    kb.metadata_router.upsert_pattern_metadata.assert_not_called()


def test_metadata_that_cannot_be_put_back_is_not_a_retryable_error():
    kb = knowledge_base(new=False, meta=STORED)
    kb.redis_writer.apply_learn.side_effect = REFUSED
    kb.metadata_router.upsert_pattern_metadata.side_effect = [None, RuntimeError("ClickHouse gone")]

    with pytest.raises(DataConsistencyError) as partial:
        _learn(kb, Pattern([['alpha'], ['beta']]))

    assert partial.value.recoverable is False
    assert 'patterns_metadata' in partial.value.context['persisted']


def test_a_learn_writes_redis_once():
    kb = knowledge_base(new=True, meta={})
    assert _learn(kb, Pattern([['alpha'], ['beta']])) is True
    kb.redis_writer.apply_learn.assert_called_once()
    assert kb.redis_writer.apply_learn.call_args.kwargs['averaged_emotives'] == {'joy': 0.5}
    kb.redis_writer.release_new_pattern_claim.assert_not_called()
