"""Backlog item 92 (DECISION-091): the read-path drain is bounded, and only a
refused privilege switches it off.

In-process checks of ClickHouseWriter's drain; the live test
(tests/tests/live/test_drain_off_loop_92.py) stalls a real ClickHouse.
"""

import pytest

from kato.exceptions import StorageError
from kato.storage.clickhouse_writer import ClickHouseWriter

DENIED = ("Code: 497. DB::Exception: kato_app: Not enough privileges. To execute this query, "
          "it's necessary to have the grant SYSTEM FLUSH ASYNC INSERT QUEUE ON *.*. (ACCESS_DENIED)")
TIMED_OUT = ("Error HTTPConnectionPool(host='clickhouse', port=8123): Read timed out. "
             "(read timeout=2.0) executing HTTP request attempt 1")


class Answers:
    """A ClickHouse client that answers `command` with a fixed outcome."""

    def __init__(self, error: str | None = None):
        self.error = error
        self.commands: list[str] = []

    def command(self, sql):
        self.commands.append(sql)
        if self.error:
            raise RuntimeError(self.error)


@pytest.fixture
def writer(monkeypatch):
    monkeypatch.setattr(ClickHouseWriter, '_async_flush_unavailable', False)
    w = ClickHouseWriter.__new__(ClickHouseWriter)
    w.kb_id = 'test_drain92_kb'
    w.client = Answers()
    w._write_buffer = []
    w._last_drained_stats_version = ClickHouseWriter._UNDRAINED
    return w


def _drain_client(monkeypatch, client: Answers) -> Answers:
    monkeypatch.setattr(ClickHouseWriter, '_drain_client', client)
    return client


def test_ensure_visible_drains_on_the_bounded_client(writer, monkeypatch):
    bounded = _drain_client(monkeypatch, Answers())
    assert writer.ensure_visible(7, flush_client_buffer=False) is True
    assert bounded.commands == ['SYSTEM FLUSH ASYNC INSERT QUEUE']
    assert writer.client.commands == []
    assert writer.ensure_visible(7, flush_client_buffer=False) is False  # nothing learned since


def test_a_timed_out_drain_is_a_503_and_is_retried(writer, monkeypatch):
    _drain_client(monkeypatch, Answers(TIMED_OUT))
    with pytest.raises(StorageError) as refused:
        writer.ensure_visible(7, flush_client_buffer=False)
    assert refused.value.context['storage_type'] == 'clickhouse'
    assert ClickHouseWriter._async_flush_unavailable is False, "a timeout must not switch the drain off"
    assert writer._last_drained_stats_version is ClickHouseWriter._UNDRAINED

    _drain_client(monkeypatch, Answers())
    assert writer.ensure_visible(7, flush_client_buffer=False) is True


def test_a_refused_privilege_switches_the_drain_off_without_failing(writer, monkeypatch):
    bounded = _drain_client(monkeypatch, Answers(DENIED))
    assert writer.ensure_visible(7, flush_client_buffer=False) is True
    assert ClickHouseWriter._async_flush_unavailable is True
    writer.ensure_visible(8, flush_client_buffer=False)
    assert len(bounded.commands) == 1, "a latched refusal costs one attempt per process"


def test_a_non_strict_flush_logs_a_failure_and_goes_on(writer):
    writer.client = Answers(TIMED_OUT)
    writer.flush_async_insert_queue()  # finalize, clear-all, count: as before, no raise
    assert ClickHouseWriter._async_flush_unavailable is False
