"""One ClickHouse client serves queries from several threads at once.

Predictions run on threads and query through the node's shared client while the
event loop queries it too. clickhouse-connect binds a client to a session by
default, and a session refuses a second query while one is in flight ("Attempt
to execute concurrent queries within the same session"), which failed whichever
request came second with a 500.
"""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from kato.storage.connection_manager import get_connection_manager

THREADS = 4
QUERY_SECONDS = 0.5


@pytest.fixture
def client():
    try:
        client = get_connection_manager().build_clickhouse_client()
        client.command('SELECT 1')
    except Exception as e:
        pytest.skip(f"ClickHouse not reachable: {e}")
    yield client
    client.close()


def test_one_client_answers_overlapping_queries_from_several_threads(client):
    def query(i):
        sql = f'SELECT sleep({QUERY_SECONDS}), %(i)s'
        return client.query(sql, parameters={'i': i}).result_rows[0][1]

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        answers = list(pool.map(query, range(THREADS)))
    elapsed = time.monotonic() - started

    assert answers == list(range(THREADS))
    # They overlapped: one after another would take THREADS * QUERY_SECONDS.
    assert elapsed < QUERY_SECONDS * THREADS * 0.75, elapsed
