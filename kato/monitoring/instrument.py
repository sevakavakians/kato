"""Store-call instrumentation: count, time and fail-count every call to a store.

Each wrapper records three things per call:
- ``store_calls``: (store, client, op), with ``store_errors`` when the call raised;
- ``store_seconds``: (store, client) histogram;
- ``store_inflight``: (store,) level.

Recording is an append to the recorder's queue, so a wrapper adds no lock and
no I/O. The wrappers replace methods on the client *instance*, which leaves the
library classes untouched and makes instrumenting idempotent.
"""

from __future__ import annotations

import functools
import inspect
import threading
import time
from collections.abc import Callable
from typing import Any

from kato.monitoring import recorder

_MARK = '_kato_monitor_instrumented'
CLICKHOUSE_OPS = ('query', 'command', 'insert')


def _record(store: str, client: str, op: str, started: float, failed: bool) -> None:
    recorder.level('store_inflight', (store,), -1)
    recorder.inc('store_calls', (store, client, op))
    if failed:
        recorder.inc('store_errors', (store, client, op))
    recorder.observe('store_seconds', (store, client), time.perf_counter() - started)


def timed_call(store: str, client: str, op: str, fn: Callable, *args: Any,
               _answered: Callable[[BaseException], bool] | None = None, **kwargs: Any) -> Any:
    """Call fn, recording it as one call to `store`.

    `_answered(exc)` marks an exception that is the store's answer rather than
    a failure (e.g. Qdrant's 404 for a collection not created yet): the call is
    counted, not as an error.
    """
    recorder.level('store_inflight', (store,), 1)
    started = time.perf_counter()
    failed = True
    try:
        result = fn(*args, **kwargs)
        failed = False
        return result
    except BaseException as e:
        failed = not (_answered is not None and _answered(e))
        raise
    finally:
        _record(store, client, op, started, failed)


def qdrant_answered(exc: BaseException) -> bool:
    """A 404 (collection or point not found) is an answer KATO handles, not a failure.

    A node's first observations search a collection its first learn creates.
    """
    return getattr(exc, 'status_code', None) == 404


async def timed_await(store: str, client: str, op: str, awaitable: Any) -> Any:
    """Await `awaitable`, recording it as one call to `store`."""
    recorder.level('store_inflight', (store,), 1)
    started = time.perf_counter()
    failed = True
    try:
        result = await awaitable
        failed = False
        return result
    finally:
        _record(store, client, op, started, failed)


def instrument_clickhouse(client: Any, name: str = 'data') -> Any:
    """Record query, command and insert on a clickhouse-connect client.

    insert() can run its own query (DESCRIBE TABLE) on the same client; a
    per-thread depth guard records only the outermost call.
    """
    if client is None or getattr(client, _MARK, False):
        return client
    depth = threading.local()

    def wrap(op: str, original: Callable) -> Callable:
        @functools.wraps(original)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if getattr(depth, 'n', 0):
                return original(*args, **kwargs)
            depth.n = 1
            try:
                return timed_call('clickhouse', name, op, original, *args, **kwargs)
            finally:
                depth.n = 0
        return wrapper

    for op in CLICKHOUSE_OPS:
        setattr(client, op, wrap(op, getattr(client, op)))
    setattr(client, _MARK, True)
    return client


def _command_name(args: tuple) -> str:
    if not args:
        return '?'
    name = args[0]
    if isinstance(name, bytes):
        name = name.decode(errors='replace')
    return str(name).split(' ', 1)[0].upper()


def instrument_redis(client: Any, name: str) -> Any:
    """Record every command and pipeline execution of a redis-py client.

    Works for redis.Redis and redis.asyncio.Redis: each command is one call
    (op = the command name), and each pipeline execute is one call (op
    PIPELINE). Pub/sub listening is not a command and is not recorded.
    """
    if client is None or getattr(client, _MARK, False):
        return client
    execute_command = client.execute_command
    make_pipeline = client.pipeline

    if inspect.iscoroutinefunction(execute_command):
        @functools.wraps(execute_command)
        async def execute(*args: Any, **options: Any) -> Any:
            return await timed_await('redis', name, _command_name(args),
                                     execute_command(*args, **options))

        @functools.wraps(make_pipeline)
        def pipeline(*args: Any, **kwargs: Any) -> Any:
            pipe = make_pipeline(*args, **kwargs)
            run = pipe.execute

            @functools.wraps(run)
            async def execute_pipeline(*eargs: Any, **ekwargs: Any) -> Any:
                return await timed_await('redis', name, 'PIPELINE', run(*eargs, **ekwargs))

            pipe.execute = execute_pipeline
            return pipe
    else:
        @functools.wraps(execute_command)
        def execute(*args: Any, **options: Any) -> Any:
            return timed_call('redis', name, _command_name(args), execute_command, *args, **options)

        @functools.wraps(make_pipeline)
        def pipeline(*args: Any, **kwargs: Any) -> Any:
            pipe = make_pipeline(*args, **kwargs)
            run = pipe.execute

            @functools.wraps(run)
            def execute_pipeline(*eargs: Any, **ekwargs: Any) -> Any:
                return timed_call('redis', name, 'PIPELINE', run, *eargs, **ekwargs)

            pipe.execute = execute_pipeline
            return pipe

    client.execute_command = execute
    client.pipeline = pipeline
    setattr(client, _MARK, True)
    return client


# Short names for the request operations the monitoring views break down by.
# Any other route is named from its method and template, e.g.
# 'get_pattern_pattern_id'; a request no route matched is 'unmatched'.
REQUEST_OPS: dict[tuple[str, str], str] = {
    ('POST', '/sessions'): 'create_session',
    ('GET', '/sessions/count'): 'sessions_count',
    ('GET', '/sessions/{session_id}'): 'get_session',
    ('DELETE', '/sessions/{session_id}'): 'delete_session',
    ('GET', '/sessions/{session_id}/exists'): 'session_exists',
    ('POST', '/sessions/{session_id}/observe'): 'observe',
    ('POST', '/sessions/{session_id}/observe-sequence'): 'observe_sequence',
    ('POST', '/sessions/{session_id}/learn'): 'learn',
    ('GET', '/sessions/{session_id}/predictions'): 'predictions',
    ('GET', '/sessions/{session_id}/stm'): 'stm',
    ('POST', '/sessions/{session_id}/clear-stm'): 'clear_stm',
    ('POST', '/sessions/{session_id}/clear-all'): 'clear_all',
    ('GET', '/sessions/{session_id}/config'): 'get_config',
    ('POST', '/sessions/{session_id}/config'): 'update_config',
    ('POST', '/sessions/{session_id}/extend'): 'extend_session',
    ('POST', '/sessions/{session_id}/finalize-training'): 'finalize_training',
    ('GET', '/sessions/{session_id}/percept-data'): 'percept_data',
    ('GET', '/sessions/{session_id}/cognition-data'): 'cognition_data',
    ('GET', '/health'): 'health',
}


def request_op(method: str, template: str | None) -> str:
    """The operation name of a request, from its route template."""
    if not template:
        return 'unmatched'
    known = REQUEST_OPS.get((method, template))
    if known:
        return known
    parts = [p.strip('{}') for p in template.strip('/').split('/') if p]
    name = '_'.join(parts).replace('-', '_') or 'root'
    return f'{method.lower()}_{name}'
