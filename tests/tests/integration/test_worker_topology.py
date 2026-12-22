"""
Worker-topology tests for cross-process behaviour.

KATO runs under multi-worker uvicorn (KATO_WORKERS, default 4). Anything that
lives inside one Python process — the WebSocket EventBroadcaster's connection
list, the per-process /sessions/count cache — only behaves correctly if it is
either shared across workers or converges within its documented window. These
tests launch a dedicated kato:latest container per worker count and assert the
same contract against each, so a cross-worker failure is reproduced on every
run instead of being left to the kernel's accept() scheduling.

Determinism:
- The container's worker count is verified from uvicorn's per-worker
  "Started server process [pid]" startup lines, not inferred from traffic.
- Every WebSocket state.snapshot and /health response carries `worker_pid`.
  A test proves it holds connections on at least two distinct workers before
  asserting that an event reaches all of them; given that, an in-process
  broadcaster fails on every run, never by chance.
- /sessions/count is read only after its cache TTL has elapsed, so every
  worker must have recomputed from the shared Redis index.

Isolation: the WebSocket events channel and the active-sessions index are
shared by every KATO process on a Redis. So each test container gets its own
throwaway Redis, and its clients and counts see only this module's traffic,
however many other tests run at the same time (pytest-xdist may also start one
container per worker count on several workers). As a second line, clients skip
events for sessions the test did not create (the first event for its own
session must still be the expected one), and count checks compare against the
index in a window in which it did not move.

Requires the docker CLI, the kato:latest image, the Redis image, and the
compose `kato` container (its environment and network are copied so the test
containers are configured identically apart from the variables under test and
their own Redis).
"""

import asyncio
import contextlib
import json
import logging
import os
import re
import socket
import subprocess
import time
import uuid

import pytest
import redis
import requests
import websockets
from fixtures.session_index import (
    ACTIVE_SESSIONS_INDEX,
    every_worker_matches_index,
    read_count_over_fresh_connections,
)

logger = logging.getLogger(__name__)

WORKER_COUNTS = (1, 2, 4)
IMAGE = os.environ.get("KATO_TOPOLOGY_IMAGE", "kato:latest")
REFERENCE_CONTAINER = os.environ.get("KATO_TOPOLOGY_REFERENCE_CONTAINER", "kato")
# Each test container's own Redis (the version the stacks run).
REDIS_IMAGE = os.environ.get("KATO_TOPOLOGY_REDIS_IMAGE", "redis:7.4.12-alpine")
# Short cache TTL keeps the count tests fast; the contract (converges within
# the TTL on every worker) is the same for any value.
SESSION_COUNT_CACHE_TTL = 2.0
STARTUP_TIMEOUT = 120.0
EVENT_TIMEOUT = 10.0

# Environment copied from the reference container, minus image/runtime vars.
_ENV_BLOCKLIST = {"PATH", "LANG", "HOME", "HOSTNAME", "GPG_KEY", "PYTHON_VERSION",
                  "PYTHON_SHA256", "PYTHONUNBUFFERED"}

_STARTED_WORKER_RE = re.compile(r"Started server process \[(\d+)\]")
_STARTUP_COMPLETE = "Application startup complete."


def _docker(*args, check=True, timeout=60) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True,
                          check=check, timeout=timeout)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class KatoTopology:
    """A throwaway KATO container, with its own Redis, running N uvicorn workers."""

    def __init__(self, workers: int):
        self.workers = workers
        self.name = f"kato-topology-w{workers}-{uuid.uuid4().hex[:8]}"
        self.port = _free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.ws_url = f"ws://127.0.0.1:{self.port}/ws/events"
        self.redis_name = f"{self.name}-redis"
        self.redis_port = _free_port()
        self.redis_url = f"redis://127.0.0.1:{self.redis_port}/0"  # from the test process
        self.session_count_cache_ttl = SESSION_COUNT_CACHE_TTL
        self.worker_pids: set[int] = set()

    # -- lifecycle -----------------------------------------------------------

    def start(self) -> None:
        env, network = self._reference_config()
        env["KATO_WORKERS"] = str(self.workers)
        env["SESSION_COUNT_CACHE_TTL_SECONDS"] = str(self.session_count_cache_ttl)
        env["REDIS_URL"] = f"redis://{self.redis_name}:6379/0"

        try:
            self.start_redis(network)
            cmd = ["run", "-d", "--rm", "--name", self.name, "--network", network,
                   "-p", f"127.0.0.1:{self.port}:8000"]
            for key, value in sorted(env.items()):
                cmd += ["-e", f"{key}={value}"]
            cmd.append(IMAGE)
            _docker(*cmd)
            self._wait_until_all_workers_ready()
        except Exception:
            self.stop()
            raise

    def start_redis(self, network: str) -> None:
        _docker("run", "-d", "--rm", "--name", self.redis_name, "--network", network,
                "-p", f"127.0.0.1:{self.redis_port}:6379", REDIS_IMAGE,
                "redis-server", "--save", "", "--appendonly", "no")
        self._wait_for_redis()

    def stop(self) -> None:
        # -v removes the containers' anonymous volumes too (the Redis image
        # declares one for /data). `docker rm -f` alone leaves them behind,
        # one per Redis on every run, and `--rm` does not reach them because
        # the container is removed here, not when it exits.
        _docker("rm", "-f", "-v", self.name, check=False)
        _docker("rm", "-f", "-v", self.redis_name, check=False)

    def volumes(self) -> list[str]:
        """Names of the volumes mounted into this topology's running containers."""
        names = []
        for container in (self.name, self.redis_name):
            result = _docker("inspect", container, "--format",
                             '{{range .Mounts}}{{if eq .Type "volume"}}{{.Name}} {{end}}{{end}}',
                             check=False)
            if result.returncode == 0:
                names += result.stdout.split()
        return names

    def redis(self) -> redis.Redis:
        return redis.Redis.from_url(self.redis_url, decode_responses=True)

    def logs(self) -> str:
        result = _docker("logs", self.name, check=False)
        return result.stdout + result.stderr

    # -- helpers -------------------------------------------------------------

    def _reference_config(self) -> tuple[dict[str, str], str]:
        result = _docker("inspect", REFERENCE_CONTAINER, "--format",
                         '{{json .Config.Env}}\n{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}',
                         check=False)
        if result.returncode != 0:
            pytest.skip(f"reference container '{REFERENCE_CONTAINER}' not running; "
                        "cannot copy its config for topology containers")
        project = _docker("inspect", REFERENCE_CONTAINER, "--format",
                          '{{index .Config.Labels "com.docker.compose.project"}}',
                          check=False).stdout.strip()
        if project == "deployment" and os.environ.get("KATO_TOPOLOGY_ALLOW_DEPLOYMENT") != "1":
            # Copying the deployment's config would attach throwaway KATO
            # containers to the deployment's network and real stores.
            pytest.skip(f"reference container '{REFERENCE_CONTAINER}' belongs to the deployment "
                        "stack; run with ./run_tests.sh --stack up (or set "
                        "KATO_TOPOLOGY_ALLOW_DEPLOYMENT=1 to use it anyway)")
        env_json, network = result.stdout.strip().split("\n", 1)
        env = {}
        for item in json.loads(env_json):
            key, _, value = item.partition("=")
            if key not in _ENV_BLOCKLIST:
                env[key] = value
        return env, network.strip()

    def _wait_for_redis(self) -> None:
        deadline = time.time() + 30
        while True:
            try:
                if self.redis().ping():
                    return
            except redis.RedisError:
                if time.time() > deadline:
                    raise
            time.sleep(0.2)

    def _wait_until_all_workers_ready(self) -> None:
        """Ready means every worker logged startup complete and /health answers."""
        deadline = time.time() + STARTUP_TIMEOUT
        while time.time() < deadline:
            logs = self.logs()
            started = {int(pid) for pid in _STARTED_WORKER_RE.findall(logs)}
            if (len(started) == self.workers
                    and logs.count(_STARTUP_COMPLETE) >= self.workers):
                try:
                    if requests.get(f"{self.base_url}/health", timeout=2).status_code == 200:
                        self.worker_pids = started
                        return
                except requests.RequestException:
                    pass
            time.sleep(0.5)
        raise RuntimeError(
            f"{self.name} did not bring up {self.workers} workers within "
            f"{STARTUP_TIMEOUT}s. Logs:\n{self.logs()[-3000:]}")

    # -- traffic helpers -----------------------------------------------------

    def create_session(self, node_id: str) -> str:
        resp = requests.post(f"{self.base_url}/sessions", json={
            "node_id": node_id, "config": {}, "metadata": {}, "ttl_seconds": 60})
        assert resp.status_code == 200, resp.text
        return resp.json()["session_id"]

    def delete_session(self, session_id: str) -> None:
        resp = requests.delete(f"{self.base_url}/sessions/{session_id}")
        assert resp.status_code in (200, 404), resp.text

    def read_count_from_each_worker(self) -> list[int]:
        """Read /sessions/count over fresh connections, enough to reach every worker."""
        return read_count_over_fresh_connections(self.base_url, reads=8 * self.workers)

    def health_pids(self, samples: int) -> set[int]:
        pids = set()
        for _ in range(samples):
            resp = requests.get(f"{self.base_url}/health", timeout=5,
                                headers={"Connection": "close"})
            resp.raise_for_status()
            pids.add(resp.json()["worker_pid"])
        return pids


@pytest.fixture(scope="module", params=WORKER_COUNTS, ids=[f"workers={n}" for n in WORKER_COUNTS])
def topology(request) -> KatoTopology:
    topo = KatoTopology(request.param)
    topo.start()
    logger.info("Started %s on %s with worker pids %s", topo.name, topo.base_url, sorted(topo.worker_pids))
    yield topo
    topo.stop()


class WsClient:
    """One WebSocket client plus the worker pid that owns it."""

    def __init__(self, ws, pid: int):
        self.ws = ws
        self.pid = pid
        self.other_sessions_skipped = 0

    async def next_event_for(self, session_id: str) -> dict | None:
        """The next event about `session_id`, or None if none arrives in EVENT_TIMEOUT.

        Events about other sessions (other tests share the events channel) are
        skipped and counted; the deadline covers the whole wait, so a flood of
        them cannot stretch it.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + EVENT_TIMEOUT
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                return None
            try:
                event = json.loads(await asyncio.wait_for(self.ws.recv(), timeout=remaining))
            except asyncio.TimeoutError:
                return None
            data = event.get("data")
            if isinstance(data, dict) and data.get("session_id") == session_id:
                return event
            self.other_sessions_skipped += 1


async def _connect_clients_spanning_workers(topology: KatoTopology) -> list[WsClient]:
    """Open WebSocket clients until they provably sit on >=2 distinct workers.

    For a single-worker topology this opens three clients and checks they all
    report the one known pid. For multi-worker topologies it keeps connecting
    (bounded) until at least two distinct worker pids hold a client, so any
    later "every client receives the event" assertion can only pass if
    delivery crosses process boundaries.
    """
    clients: list[WsClient] = []
    minimum_clients = 3
    max_attempts = 16 * topology.workers
    try:
        while len(clients) < max_attempts:
            ws = await websockets.connect(topology.ws_url)
            snapshot = json.loads(await asyncio.wait_for(ws.recv(), timeout=EVENT_TIMEOUT))
            assert snapshot["event_type"] == "state.snapshot"
            pid = snapshot["data"]["worker_pid"]
            assert pid in topology.worker_pids, \
                f"snapshot came from pid {pid}, not one of the started workers {sorted(topology.worker_pids)}"
            clients.append(WsClient(ws, pid))

            distinct = {c.pid for c in clients}
            if len(clients) >= minimum_clients and (topology.workers == 1 or len(distinct) >= 2):
                return clients
        pytest.fail(
            f"Could not place WebSocket clients on two distinct workers after {max_attempts} "
            f"connections; all landed on {sorted({c.pid for c in clients})} "
            f"of {sorted(topology.worker_pids)}")
    except BaseException:
        await _close_all(clients)
        raise


async def _close_all(clients: list[WsClient]) -> None:
    for client in clients:
        with contextlib.suppress(Exception):
            await client.ws.close()


async def _collect(clients: list[WsClient], event_type: str, session_id: str) -> tuple[list[dict], list[int]]:
    """Return (events received, pids of clients that saw nothing).

    Only events about `session_id` count. The first one each client receives
    must be `event_type`, so an out-of-order or wrong event still fails.
    """
    received, missed = [], []
    for client in clients:
        event = await client.next_event_for(session_id)
        if event is None:
            missed.append(client.pid)
            continue
        assert event["event_type"] == event_type, (
            f"first event for {session_id} on worker pid {client.pid} was not {event_type}: {event}")
        received.append(event)
    return received, missed


# ---------------------------------------------------------------------------
# Topology sanity
# ---------------------------------------------------------------------------

def test_container_runs_requested_worker_count(topology: KatoTopology):
    """The container really has N uvicorn workers, and /health is served by them."""
    assert len(topology.worker_pids) == topology.workers

    observed = topology.health_pids(samples=32 * topology.workers)
    assert observed <= topology.worker_pids, \
        f"/health answered from unknown pids {sorted(observed - topology.worker_pids)}"
    if topology.workers == 1:
        assert observed == topology.worker_pids
    else:
        assert len(observed) >= 2, \
            f"connections never spread beyond one worker: {sorted(observed)} of {sorted(topology.worker_pids)}"


# ---------------------------------------------------------------------------
# WebSocket event delivery
# ---------------------------------------------------------------------------

async def test_session_created_event_reaches_every_client(topology: KatoTopology):
    """session.created must reach every connected client, whichever worker created it."""
    clients = await _connect_clients_spanning_workers(topology)
    session_id = None
    try:
        session_id = topology.create_session("topology_created")
        received, missed = await _collect(clients, "session.created", session_id)

        assert not missed, (
            f"session.created for {session_id} never reached clients on worker pids "
            f"{sorted(set(missed))}; it reached {len(received)} client(s) on "
            f"{sorted({c.pid for c in clients if c.pid not in missed})}. "
            f"Events are only delivered inside the worker that served the HTTP request.")
        for event in received:
            assert event["data"]["node_id"] == "topology_created"
            assert "created_at" in event["data"]
            assert "timestamp" in event
    finally:
        if session_id:
            topology.delete_session(session_id)
        await _close_all(clients)


async def test_session_destroyed_event_reaches_every_client(topology: KatoTopology):
    """session.destroyed must reach every connected client, whichever worker deleted it."""
    session_id = topology.create_session("topology_destroyed")
    clients = await _connect_clients_spanning_workers(topology)
    try:
        topology.delete_session(session_id)
        received, missed = await _collect(clients, "session.destroyed", session_id)

        assert not missed, (
            f"session.destroyed for {session_id} never reached clients on worker pids "
            f"{sorted(set(missed))}; it reached {len(received)} client(s) on "
            f"{sorted({c.pid for c in clients if c.pid not in missed})}. "
            f"Events are only delivered inside the worker that served the HTTP request.")
        for event in received:
            assert event["data"]["reason"] == "explicit_delete"
            assert "destroyed_at" in event["data"]
    finally:
        await _close_all(clients)


async def test_client_sees_full_session_lifecycle_in_order(topology: KatoTopology):
    """Each client sees session.created then session.destroyed, in that order.

    This is the Quick Start Guide flow (connect → create → delete), asserted for
    a client on every worker rather than a single client whose worker happens
    to match the one serving the HTTP requests.
    """
    clients = await _connect_clients_spanning_workers(topology)
    try:
        session_id = topology.create_session("topology_lifecycle")
        _, missed_created = await _collect(clients, "session.created", session_id)
        topology.delete_session(session_id)
        # Only clients that saw the creation can be expected to see the deletion
        # in order; clients that missed it are reported by the assertion below.
        survivors = [c for c in clients if c.pid not in missed_created]
        _, missed_destroyed = await _collect(survivors, "session.destroyed", session_id)

        assert not missed_created and not missed_destroyed, (
            f"lifecycle events for {session_id} did not reach every client: "
            f"missed created on pids {sorted(set(missed_created))}, "
            f"missed destroyed on pids {sorted(set(missed_destroyed))}")
    finally:
        await _close_all(clients)


# ---------------------------------------------------------------------------
# /sessions/count across workers
# ---------------------------------------------------------------------------

def test_session_count_converges_on_every_worker(topology: KatoTopology):
    """After the count cache TTL, every worker reports the true active-session count.

    The container's own Redis holds only this module's sessions, and this
    module's tests run one at a time in one process, so the count is exact:

    1. Membership: the sessions this test creates are in the index right after
       creation and gone right after deletion.
    2. Agreement: once the TTL has elapsed, every worker's /sessions/count
       equals the index size (fixtures/session_index.py).
    3. Arithmetic: the agreed count rises by exactly 5 and falls back.
    """
    settle = topology.session_count_cache_ttl + 0.5
    r = topology.redis()

    def workers_agree_with_truth() -> int:
        """Return the agreed count; fail if no quiet window is found."""
        return every_worker_matches_index(topology.read_count_from_each_worker, r, settle)

    baseline = workers_agree_with_truth()

    created = [topology.create_session(f"topology_count_{i}") for i in range(5)]
    assert all(r.sismember(ACTIVE_SESSIONS_INDEX, sid) for sid in created), "created sessions missing from the index"
    assert workers_agree_with_truth() == baseline + 5

    for session_id in created:
        topology.delete_session(session_id)
    assert not any(r.sismember(ACTIVE_SESSIONS_INDEX, sid) for sid in created), "deleted sessions still in the index"
    assert workers_agree_with_truth() == baseline


# ---------------------------------------------------------------------------
# Per-request state: sessions on one node never see each other's STM
# ---------------------------------------------------------------------------

def test_interleaved_sessions_keep_their_own_stm(topology: KatoTopology):
    """Two sessions on one node, observing concurrently, each end with exactly their own STM.

    On workers=1 every request hits the same worker and the same processor
    instance, so this is the deterministic same-processor interleaving case
    that per-request working state must survive (the processor's own STM is
    never used as request state). On more workers it also covers the
    cross-worker mix.
    """
    import concurrent.futures

    node_id = f"topology_interleave_{uuid.uuid4().hex[:8]}"
    rounds = 15

    def run(label: str) -> tuple[str, list[list[str]]]:
        http = requests.Session()
        resp = http.post(f"{topology.base_url}/sessions", json={"node_id": node_id, "ttl_seconds": 120}, timeout=30)
        resp.raise_for_status()
        sid = resp.json()["session_id"]
        expected = []
        for i in range(rounds):
            symbol = f"{label}_{i}"
            http.post(f"{topology.base_url}/sessions/{sid}/observe",
                      json={"strings": [symbol], "vectors": [], "emotives": {}}, timeout=30).raise_for_status()
            expected.append([symbol])
        stm = http.get(f"{topology.base_url}/sessions/{sid}/stm", timeout=30).json()["stm"]
        http.delete(f"{topology.base_url}/sessions/{sid}", timeout=30)
        return stm, expected

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run, label) for label in ("alpha", "beta")]
        results = [f.result() for f in futures]

    for stm, expected in results:
        assert stm == expected, f"session STM was contaminated or lost events:\n got      {stm}\n expected {expected}"


@pytest.mark.bug("TOPO-120")
def test_stop_removes_the_containers_volumes():
    """stop() leaves none of its containers' volumes behind.

    The Redis image declares a volume for /data, so every topology Redis gets
    an anonymous one. Removing the container without -v left it on the host:
    three per full run, one for each worker count.
    """
    topo = KatoTopology(1)
    _, network = topo._reference_config()
    volumes = []
    try:
        topo.start_redis(network)
        volumes = topo.volumes()
        assert volumes, f"{topo.redis_name} mounts no volume; nothing to check"
    finally:
        topo.stop()
    left = [v for v in volumes if _docker("volume", "inspect", v, check=False).returncode == 0]
    for name in left:
        # This test's own volume: remove it so a failing run leaks nothing.
        _docker("volume", "rm", name, check=False)
    assert not left, f"stop() left the volumes {left} behind"
