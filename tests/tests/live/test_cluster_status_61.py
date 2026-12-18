"""Backlog item 61 (DECISION-083): /concurrency and /status report every worker.

/concurrency read the answering worker's own requests in flight and peak, and
/status counted the answering worker's sessions (its local session-lock table)
and its own processors. With 4 workers, each answered with different numbers.

The requests in flight are real: each is a POST whose headers reached a chosen
worker and whose body has not, so it waits inside the concurrency middleware
until the test closes its connection. Another worker is asked.

One KATO variant for the module (its own monitoring namespace, 1 s flush,
--limit-concurrency 10 per worker, so the warning threshold is 8).
"""

import json
import re
import socket
from urllib.parse import urlsplit

import pytest
from fixtures.endpoints import redis_client
from fixtures.livestack import expect_fixed, new_node, pin_all_workers
from fixtures.monitoring import SETTLE, monitored_variant, settle, wait_for

pytestmark = [pytest.mark.live, pytest.mark.bug("MON-61")]

BUG = "MON-61"
LIMIT = 10
WARNING = 8
ACTIVE_SESSIONS_INDEX = "kato:session:_active_index"


@pytest.fixture(scope="module")
def mon(live_stack):
    with monitored_variant("mon-61", KATO_LIMIT_CONCURRENCY=str(LIMIT)) as kato:
        yield kato


@pytest.fixture
def workers(mon, live_stack):
    pinned = pin_all_workers(mon.url, live_stack.workers())
    yield [pinned[pid] for pid in sorted(pinned)]
    for worker in pinned.values():
        worker.close()


# -- requests held in flight on a chosen worker ---------------------------------------

def _read_response(sock: socket.socket) -> tuple[int, bytes]:
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(65536)
        if not chunk:
            raise ConnectionError("closed before a response")
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    status = int(head.split(b" ", 2)[1])
    match = re.search(rb"(?im)^content-length:\s*(\d+)", head)
    length = int(match.group(1)) if match else 0
    while len(body) < length:
        chunk = sock.recv(65536)
        if not chunk:
            break
        body += chunk
    return status, body[:length]


class HeldRequests:
    """Requests whose headers reached a worker and whose bodies never come."""

    def __init__(self, base_url: str):
        parts = urlsplit(base_url)
        self.address = (parts.hostname, parts.port)
        self.socks: list[socket.socket] = []

    def _connect(self) -> tuple[socket.socket, int | None]:
        sock = socket.create_connection(self.address, timeout=10)
        sock.sendall(b"GET /health HTTP/1.1\r\nHost: kato\r\n\r\n")
        status, body = _read_response(sock)
        # A full worker answers 503 without saying who it is.
        pid = json.loads(body)["worker_pid"] if status == 200 else None
        return sock, pid

    def hold(self, wanted: dict[int, int], keepalive=None, attempts: int = 600) -> None:
        """Hold wanted[pid] requests in flight on each worker pid. keepalive
        runs every few connections, so pinned workers do not idle out."""
        left = dict(wanted)
        for attempt in range(attempts):
            if not any(left.values()):
                return
            if keepalive is not None and attempt % 10 == 0:
                keepalive()
            sock, pid = self._connect()
            if pid is not None and left.get(pid, 0) > 0:
                sock.sendall(b"POST /sessions HTTP/1.1\r\nHost: kato\r\n"
                             b"Content-Type: application/json\r\nContent-Length: 64\r\n\r\n{")
                self.socks.append(sock)
                left[pid] -= 1
            else:
                sock.close()
        raise RuntimeError(f"could not place every held request: still {left}")

    def release(self) -> None:
        for sock in self.socks:
            sock.close()
        self.socks.clear()


@pytest.fixture
def held(mon):
    requests_in_flight = HeldRequests(mon.url)
    yield requests_in_flight
    requests_in_flight.release()


# -- reading the answers ----------------------------------------------------------

def _pid(worker_id: str) -> int | None:
    parts = worker_id.split(":")
    return int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None


def _by_pid(section: dict) -> dict[int, dict]:
    return {_pid(w): numbers for w, numbers in (section or {}).items() if _pid(w) is not None}


def _concurrency(worker) -> dict:
    response = worker.request("GET", "/concurrency")
    assert response.status_code == 200, response.text
    return response.json()


def _in_flight(report: dict, pid: int) -> int | None:
    return _by_pid(report.get("workers")).get(pid, {}).get("concurrent_requests")


def _wait_for_in_flight(askers, expected: dict[int, int]) -> list[dict]:
    """Each asker's /concurrency once every one of them sees `expected`, or
    their last answers at the deadline. Asking in turn keeps them all alive."""
    def ready():
        reports = [_concurrency(asker) for asker in askers]
        done = all(_in_flight(r, pid) == n for r in reports for pid, n in expected.items())
        return reports if done else None
    return wait_for(ready, SETTLE) or [_concurrency(asker) for asker in askers]


def _keep(*askers):
    return lambda: [asker.request("GET", "/health") for asker in askers]


# -- /concurrency ------------------------------------------------------------------

def test_concurrency_sums_the_requests_in_flight_on_every_worker(workers, held):
    a, b, c, d = workers
    held.hold({a.pid: 3, b.pid: 2}, keepalive=_keep(c, d))

    for asker, report in zip((c, d), _wait_for_in_flight((c, d), {a.pid: 3, b.pid: 2}), strict=True):
        seen = {pid: _in_flight(report, pid) for pid in (a.pid, b.pid)}
        expect_fixed(BUG, seen == {a.pid: 3, b.pid: 2},
                     f"worker {asker.pid} sees {seen} in flight on workers {a.pid} and {b.pid}, "
                     f"not 3 and 2: {report.get('current')}")
        total = (report.get("current") or {}).get("concurrent_requests")
        per_worker = sum(n.get("concurrent_requests", 0) for n in (report.get("workers") or {}).values())
        expect_fixed(BUG, total == per_worker and total >= 5,
                     f"worker {asker.pid} reports {total} in flight, its workers add up to {per_worker}")
        expect_fixed(BUG, report.get("scope") == "cluster" and report.get("live_workers") == 4,
                     f"scope {report.get('scope')}, live workers {report.get('live_workers')}")

    held.release()
    [report] = _wait_for_in_flight((c,), {a.pid: 0, b.pid: 0})
    assert _in_flight(report, a.pid) == 0 and _in_flight(report, b.pid) == 0, report.get("workers")


def test_concurrency_reports_the_highest_peak_any_worker_reached(workers, held):
    a, _, c, _ = workers
    held.hold({a.pid: 6}, keepalive=_keep(c))
    _wait_for_in_flight((c,), {a.pid: 6})
    held.release()

    [report] = _wait_for_in_flight((c,), {a.pid: 0})
    peak = (report.get("peak") or {}).get("concurrent_requests", 0)
    worker_peak = _by_pid(report.get("workers")).get(a.pid, {}).get("peak_concurrent_requests", 0)
    expect_fixed(BUG, peak >= 6 and worker_peak >= 6,
                 f"worker {c.pid} reports peak {peak} (worker {a.pid}: {worker_peak}) after worker "
                 f"{a.pid} held 6 requests")


def test_concurrency_status_follows_the_busiest_worker(workers, held):
    a, _, c, _ = workers
    held.hold({a.pid: WARNING}, keepalive=_keep(c))

    [report] = _wait_for_in_flight((c,), {a.pid: WARNING})
    busiest = ((report.get("current") or {}).get("busiest_worker") or {}).get("concurrent_requests")
    expect_fixed(BUG, report.get("status") == "warning" and busiest == WARNING,
                 f"worker {a.pid} holds {WARNING} of its {LIMIT}; worker {c.pid} reports status "
                 f"{report.get('status')!r}, busiest worker {busiest}")
    levels = {r.get("level") for r in report.get("recommendations", [])}
    expect_fixed(BUG, "warning" in levels, f"no warning recommendation: {report.get('recommendations')}")


# -- /status -----------------------------------------------------------------------

def _status(worker) -> dict:
    response = worker.request("GET", "/status")
    assert response.status_code == 200, response.text
    return response.json()


def test_status_counts_the_sessions_of_every_worker(mon, workers):
    a, b, *_ = workers
    before = settle(lambda: (_status(b).get("sessions") or {}).get("total_created"),
                    keepalive=lambda: [w.request("GET", "/health") for w in workers])
    for _ in range(3):
        response = a.request("POST", "/sessions", json={"node_id": new_node("test_mon61")})
        assert response.status_code == 200, response.text

    def created_seen():
        return (_status(b).get("sessions") or {}).get("total_created")
    wait_for(lambda: (created_seen() or 0) >= (before or 0) + 3, SETTLE)

    sessions = _status(b).get("sessions") or {}
    in_redis = redis_client().scard(ACTIVE_SESSIONS_INDEX)
    expect_fixed(BUG, sessions.get("active_sessions") == in_redis,
                 f"worker {b.pid} reports {sessions.get('active_sessions')} active sessions; "
                 f"Redis holds {in_redis}")
    expect_fixed(BUG, (sessions.get("total_created") or 0) >= (before or 0) + 3,
                 f"worker {b.pid} does not count the 3 sessions worker {a.pid} created: {sessions}")
    assert sessions.get("backend") == "redis"


def test_status_sums_the_processors_of_every_worker(mon, workers):
    a, b, *_ = workers
    for _ in range(3):
        response = a.request("POST", "/sessions", json={"node_id": new_node("test_mon61p")})
        assert response.status_code == 200, response.text
        sid = response.json()["session_id"]
        observe = a.request("POST", f"/sessions/{sid}/observe",
                            json={"strings": ["m61"], "vectors": [], "emotives": {}})
        assert observe.status_code == 200, observe.text

    def numbers():
        processors = _status(b).get("processors") or {}
        return processors.get("total_processors"), _by_pid(processors.get("workers")).get(a.pid)
    settle(numbers, keepalive=lambda: [w.request("GET", "/health") for w in workers])

    processors = _status(b).get("processors") or {}
    per_worker = _by_pid(processors.get("workers"))
    on_a = (per_worker.get(a.pid) or {}).get("total_processors", 0)
    expect_fixed(BUG, on_a >= 3,
                 f"worker {b.pid} does not see the 3 processors worker {a.pid} created: {processors}")
    summed = sum(n.get("total_processors", 0) for n in per_worker.values())
    expect_fixed(BUG, processors.get("total_processors") == summed,
                 f"total_processors {processors.get('total_processors')}, workers add up to {summed}")
    metrics = b.request("GET", "/metrics").json().get("processor_manager") or {}
    expect_fixed(BUG, processors.get("total_processors") == metrics.get("total_processors"),
                 f"/status says {processors.get('total_processors')} processors, /metrics says "
                 f"{metrics.get('total_processors')}")
    expect_fixed(BUG, _pid(processors.get("processors_worker") or "") == b.pid,
                 f"the processor list is not labelled as worker {b.pid}'s: "
                 f"{processors.get('processors_worker')}")
