"""The /concurrency and /status sections built from the workers' monitor reports.

In-process: each view is shaped like Monitor.view() returns it, one gauge hash
per live worker (aggregator hash fields).
"""

from kato.monitoring.reports import concurrency_report, processors_report, sessions_report

LIMIT, WARNING, CRITICAL = 10, 8, 9


def view(workers: dict[str, dict[str, float]], scope: str = 'cluster', totals=None, since=None) -> dict:
    return {'workers': workers, 'scope': scope, 'totals': totals or {}, 'since': since}


def concurrency(current: int, peak: int) -> dict[str, float]:
    return {'g|concurrency|current': current, 'g|concurrency|peak': peak}


def test_concurrency_sums_the_workers_and_keeps_each_one():
    report = concurrency_report(view({'a': concurrency(3, 5), 'b': concurrency(2, 7),
                                      'c': concurrency(0, 1)}),
                                LIMIT, WARNING, CRITICAL, 1.0)
    assert report['current'] == {'concurrent_requests': 5, 'utilization_percent': 16,
                                 'busiest_worker': {'concurrent_requests': 3, 'utilization_percent': 30}}
    assert report['peak'] == {'concurrent_requests': 7, 'utilization_percent': 70}
    assert report['workers']['b'] == {'concurrent_requests': 2, 'peak_concurrent_requests': 7,
                                      'utilization_percent': 20}
    assert report['live_workers'] == 3
    assert report['scope'] == 'cluster'
    assert report['flush_interval_seconds'] == 1.0
    assert report['status'] == 'healthy'


def test_concurrency_status_follows_the_busiest_worker_not_the_total():
    spread = {w: concurrency(5, 5) for w in 'abcd'}  # 20 in flight, none near its limit
    assert concurrency_report(view(spread), LIMIT, WARNING, CRITICAL, 1.0)['status'] == 'healthy'

    one_busy = {'a': concurrency(WARNING, WARNING), 'b': concurrency(0, 0)}
    assert concurrency_report(view(one_busy), LIMIT, WARNING, CRITICAL, 1.0)['status'] == 'warning'

    one_full = {'a': concurrency(CRITICAL, CRITICAL), 'b': concurrency(0, 0)}
    assert concurrency_report(view(one_full), LIMIT, WARNING, CRITICAL, 1.0)['status'] == 'critical'


def test_concurrency_ignores_workers_that_report_no_concurrency():
    report = concurrency_report(view({'a': concurrency(1, 2), 'old': {'g|processors|count': 3}}),
                                LIMIT, WARNING, CRITICAL, 1.0)
    assert set(report['workers']) == {'a'}
    assert report['live_workers'] == 1


def test_concurrency_with_no_worker_reporting_is_zero():
    report = concurrency_report(view({}, scope='worker'), LIMIT, WARNING, CRITICAL, 5.0)
    assert report['current']['concurrent_requests'] == 0
    assert report['current']['utilization_percent'] == 0
    assert report['peak']['concurrent_requests'] == 0
    assert report['status'] == 'healthy'
    assert report['scope'] == 'worker'


def test_processors_are_summed_and_the_list_is_the_answering_workers():
    local = {'total_processors': 1, 'max_processors': 100, 'eviction_ttl_seconds': 3600,
             'processors': [{'processor_id': 'p1'}]}
    workers = {'a': {'g|processors|count': 1, 'g|processors|max': 100},
               'b': {'g|processors|count': 4, 'g|processors|max': 100}}
    report = processors_report(view(workers), local, worker='a')
    assert report['total_processors'] == 5
    assert report['max_processors'] == 200
    assert report['workers'] == {'a': {'total_processors': 1, 'max_processors': 100},
                                 'b': {'total_processors': 4, 'max_processors': 100}}
    assert report['processors'] == [{'processor_id': 'p1'}]
    assert report['processors_worker'] == 'a'
    assert report['eviction_ttl_seconds'] == 3600
    assert report['scope'] == 'cluster'
    assert report['live_workers'] == 2


def test_processors_without_worker_reports_keep_the_local_counts():
    local = {'total_processors': 2, 'max_processors': 100, 'processors': []}
    report = processors_report(view({}, scope='worker'), local, worker='local:1')
    assert report['total_processors'] == 2
    assert report['max_processors'] == 100
    assert report['live_workers'] == 0


def test_sessions_report_the_redis_count_and_every_workers_counters():
    totals = {'c|sessions|created': 12.0, 'c|sessions|deleted': 4.0}
    report = sessions_report(view({}, totals=totals, since=100.0), 8, 'redis', 'redis://redis:6379')
    assert report == {'total_sessions': 8, 'active_sessions': 8, 'expired_sessions': 0,
                      'total_created': 12.0, 'total_deleted': 4.0, 'counters_since': 100.0,
                      'scope': 'cluster', 'backend': 'redis', 'redis_url': 'redis://redis:6379'}
