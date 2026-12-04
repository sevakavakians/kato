"""A session deleted between the read and the lock is a 404, not a 500.

/learn and /predictions read the session, fetch the node's processor, and only
then take the session lock. get_session_lock returns None once the session is
gone, and `async with None` raised AttributeError: __aenter__, which reached the
client as a 500. Seen under parallel test runs, where one suite's start-up
cleanup deletes another's test sessions; a TTL expiry at the wrong moment does
the same. Every other session endpoint already answered 404 here.
"""

import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from kato.sessions.session_manager import SessionState


def _session():
    now = datetime.now(timezone.utc)
    return SessionState(
        session_id='s1', node_id='n1', created_at=now, last_accessed=now,
        expires_at=now + timedelta(hours=1), stm=[['a'], ['b']],
    )


@pytest.fixture
def session_gone_at_lock(monkeypatch):
    """The session reads fine, then has no lock: deleted in between."""
    from kato.services import kato_fastapi

    class SessionManager:
        async def get_session(self, session_id):
            return _session()

        async def get_session_lock(self, session_id):
            return None

    class ProcessorManager:
        async def get_processor(self, node_id, config):
            return SimpleNamespace()

    monkeypatch.setattr(
        kato_fastapi, 'app_state',
        SimpleNamespace(session_manager=SessionManager(),
                        processor_manager=ProcessorManager()),
        raising=False,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize('endpoint', ['learn_in_session', 'get_session_predictions'])
async def test_a_vanished_session_is_a_404(session_gone_at_lock, endpoint):
    from kato.api.endpoints import sessions

    with pytest.raises(HTTPException) as raised:
        await getattr(sessions, endpoint)('s1')

    assert raised.value.status_code == 404
