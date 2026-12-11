"""A manager shut down and used again starts its cleanup loop again.

Each manager starts its background cleanup loop on first use with
`if not self._cleanup_task`, and shutdown() cancels the task. A cancelled task
is still truthy, so without resetting it to None the loop would never restart
after a shutdown. One process normally shuts a manager down once, so this is
hardening; it runs in process because there is nothing external to observe.
"""

import asyncio

from kato.sessions.session_manager import SessionManager


def test_session_manager_restarts_its_cleanup_loop_after_shutdown():
    async def scenario():
        manager = SessionManager()
        await manager.create_session(node_id="test_cleanup_restart")
        first = manager._cleanup_task
        assert first is not None and not first.done()

        await manager.shutdown()
        assert first.cancelled()
        assert manager._cleanup_task is None

        await manager.create_session(node_id="test_cleanup_restart")
        second = manager._cleanup_task
        assert second is not None and second is not first and not second.done()
        await manager.shutdown()

    asyncio.run(scenario())
