"""Helpers for live tests against the isolated kato-livetest stack.

A live test drives the real KATO server (built from a git ref or the working
tree, several uvicorn workers in Docker) and reads the real stores directly to
check what actually happened. Nothing here is mocked.

Start the stack with `tests/livestack/stack.sh up` (or `./run_tests.sh --stack
up`), which also exports the environment these helpers read.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
import requests
from fixtures.endpoints import Endpoints, clickhouse_http, get_endpoints, redis_client

LIVETEST_PROJECT = "kato-livetest"
KATO_CONTAINER = "kato-livetest-kato"
STORE_CONTAINERS = {
    "clickhouse": "kato-livetest-clickhouse",
    "redis": "kato-livetest-redis",
    "qdrant": "kato-livetest-qdrant",
    "kato": KATO_CONTAINER,
}
DEPLOYMENT_NAMES = {"kato", "kato-redis", "kato-clickhouse", "kato-qdrant", "kato-dashboard"}
FORBIDDEN_PORTS = {8000, 6379, 8123, 9000, 6333, 6334, 3001}


def docker(*args: str, check: bool = True, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, check=check)


def container_labels(name: str) -> dict[str, str]:
    result = docker("inspect", name, "--format", "{{json .Config.Labels}}", check=False)
    if result.returncode != 0:
        return {}
    import json

    return json.loads(result.stdout.strip() or "{}") or {}


def require_livetest_container(name: str) -> None:
    """Refuse to act on anything but a labelled kato-livetest container."""
    if name in DEPLOYMENT_NAMES:
        raise RuntimeError(f"refusing to touch deployment container {name}")
    labels = container_labels(name)
    if labels.get("com.kato.livetest") != "true":
        raise RuntimeError(f"container {name} is not labelled com.kato.livetest=true")
    project = labels.get("com.docker.compose.project")
    if project not in (None, LIVETEST_PROJECT):
        raise RuntimeError(f"container {name} belongs to compose project {project!r}")


def deployment_ports() -> set[int]:
    """Host ports published by containers of the deployment compose project."""
    result = docker("ps", "--filter", "label=com.docker.compose.project=deployment",
                    "--format", "{{.Ports}}", check=False)
    ports: set[int] = set()
    for line in result.stdout.splitlines():
        for m in re.finditer(r":(\d+)->", line):
            ports.add(int(m.group(1)))
    return ports


def verify_identity(ep: Endpoints | None = None) -> list[str]:
    """Problems that make it unsafe or meaningless to run live tests; [] if none."""
    ep = ep or get_endpoints()
    problems: list[str] = []
    if ep.target != "livetest":
        problems.append(f"KATO_TEST_TARGET is {ep.target!r}, not 'livetest'")
    blocked = FORBIDDEN_PORTS | deployment_ports()
    for label, url in (("KATO_BASE_URL", ep.kato_base_url), ("redis", ep.redis_url),
                       ("clickhouse", ep.clickhouse_url), ("qdrant", ep.qdrant_url)):
        parsed = urlparse(url)
        if parsed.hostname not in ("127.0.0.1", "localhost"):
            problems.append(f"{label} is not on loopback: {parsed.hostname}")
        if parsed.port in blocked:
            problems.append(f"{label} uses port {parsed.port}, which belongs to the deployment")
    for name in STORE_CONTAINERS.values():
        try:
            require_livetest_container(name)
        except RuntimeError as e:
            problems.append(str(e))
            continue
        state = docker("inspect", name, "--format", "{{.State.Running}} {{.State.Paused}}", check=False)
        if state.stdout.strip() != "true false":
            problems.append(f"{name} is not running (or is paused): {state.stdout.strip()}")
    try:
        if not redis_client().ping():
            problems.append("Redis admin ping failed")
        if "flags" not in str(redis_client().execute_command("ACL", "GETUSER", "kato_app")):
            problems.append("Redis has no kato_app user: not the live-test Redis")
    except Exception as e:  # noqa: BLE001 - reported, not raised
        problems.append(f"Redis admin connection failed: {e}")
    try:
        if clickhouse_http("SELECT count() FROM system.users WHERE name = 'kato_app'").strip() != "1":
            problems.append("ClickHouse has no kato_app user: not the live-test ClickHouse")
    except Exception as e:  # noqa: BLE001
        problems.append(f"ClickHouse admin connection failed: {e}")
    return problems


def expect_fixed(bug_id: str, condition: bool, message: str) -> None:
    """Assert a bug is fixed. The [BUG-id] tag lets red_green.sh tell a failure
    caused by the bug apart from one caused by the test's own setup."""
    if not condition:
        raise AssertionError(f"[BUG-{bug_id}] {message}")


def new_node(prefix: str = "test_live") -> str:
    if not prefix.startswith("test"):
        raise ValueError("live-test node ids must start with 'test' so suite cleanup removes them")
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def kb_id_for(node_id: str) -> str:
    """The kb_id KATO stores a node under (the production derivation)."""
    from types import SimpleNamespace

    from kato.processors.processor_manager import ProcessorManager

    base = os.environ.get("SERVICE_NAME", "kato")
    return ProcessorManager._get_processor_id(SimpleNamespace(base_processor_id=base), node_id)


class LiveSession:
    """A KATO session driven over HTTP, returning raw responses."""

    def __init__(self, stack: LiveStack, node_id: str, **create_kwargs: Any):
        self.stack = stack
        self.node_id = node_id
        self.kb_id = kb_id_for(node_id)
        body = {"node_id": node_id, **create_kwargs}
        resp = stack.http.post(f"{stack.base_url}/sessions", json=body, timeout=30)
        resp.raise_for_status()
        self.session_id = resp.json()["session_id"]
        self.create_response = resp.json()

    def url(self, path: str = "") -> str:
        return f"{self.stack.base_url}/sessions/{self.session_id}{path}"

    def observe(self, strings: list[str], vectors: list | None = None, emotives: dict | None = None,
                metadata: dict | None = None) -> requests.Response:
        body = {"strings": strings, "vectors": vectors or [], "emotives": emotives or {}}
        if metadata is not None:
            body["metadata"] = metadata
        return self.stack.http.post(self.url("/observe"), json=body, timeout=60)

    def learn(self) -> requests.Response:
        return self.stack.http.post(self.url("/learn"), timeout=60)

    def predictions(self) -> requests.Response:
        return self.stack.http.get(self.url("/predictions"), timeout=60)

    def stm(self) -> requests.Response:
        return self.stack.http.get(self.url("/stm"), timeout=30)

    def set_config(self, config: dict) -> requests.Response:
        return self.stack.http.post(self.url("/config"), json={"config": config}, timeout=30)

    def set_node_config(self, config: dict) -> requests.Response:
        """Set fields of this session's node configuration (shared by every session of the node)."""
        return self.stack.http.post(self.url("/node-config"), json=config, timeout=30)

    def node_config(self) -> requests.Response:
        return self.stack.http.get(self.url("/node-config"), timeout=30)

    def delete(self) -> requests.Response:
        return self.stack.http.delete(self.url(), timeout=30)


class LiveStack:
    """The running live-test stack: KATO over HTTP, the stores read directly."""

    def __init__(self, ep: Endpoints | None = None):
        self.ep = ep or get_endpoints()
        self.base_url = self.ep.kato_base_url
        # No retries: a live test must see exactly what the server answered.
        self.http = requests.Session()

    # -- KATO ----------------------------------------------------------------

    def session(self, node_id: str | None = None, **create_kwargs: Any) -> LiveSession:
        return LiveSession(self, node_id or new_node(), **create_kwargs)

    def workers(self) -> int:
        return int(os.environ.get("KATO_WORKERS", "4"))

    # -- ClickHouse (admin identity) ------------------------------------------

    def ch(self, sql: str, params: dict | None = None) -> str:
        return clickhouse_http(sql, params)

    def flush_async_inserts(self) -> None:
        self.ch("SYSTEM FLUSH ASYNC INSERT QUEUE")

    def count(self, table: str, kb_id: str, name: str | None = None) -> int:
        if table not in ("patterns_data", "patterns_metadata", "pattern_stats", "lsh_buckets"):
            raise ValueError(table)
        sql = f"SELECT count() FROM kato.{table} WHERE kb_id = {{kb:String}}"
        params = {"kb": kb_id}
        if name is not None:
            sql += " AND name = {name:String}"
            params["name"] = name
        return int(self.ch(sql, params).strip() or 0)

    def metadata_row(self, kb_id: str, name: str) -> dict[str, Any] | None:
        """The current patterns_metadata row, read the way KATO reads it (argMax)."""
        import json

        out = self.ch(
            "SELECT argMax(emotives, version) AS emotives, argMax(metadata, version) AS metadata, "
            "argMax(entropy, version) AS entropy, argMax(normalized_entropy, version) AS normalized_entropy, "
            "argMax(global_normalized_entropy, version) AS global_normalized_entropy, "
            "argMax(tf_vector, version) AS tf_vector, max(version) AS latest_version, count() AS row_count "
            "FROM kato.patterns_metadata WHERE kb_id = {kb:String} AND name = {name:String} "
            "GROUP BY name FORMAT JSONEachRow",
            {"kb": kb_id, "name": name.removeprefix("PTRN|")},
        ).strip()
        if not out:
            return None
        row = json.loads(out)
        for key in ("emotives", "metadata", "tf_vector"):
            if isinstance(row.get(key), str) and row[key]:
                row[key] = json.loads(row[key])
        return row

    # -- Redis (admin identity) -----------------------------------------------

    def redis(self):
        return redis_client()

    def frequency(self, kb_id: str, name: str) -> int:
        value = self.redis().get(f"{kb_id}:frequency:{name.removeprefix('PTRN|')}")
        return int(value) if value is not None else 0

    def session_record(self, session_id: str) -> dict[str, Any] | None:
        import json

        raw = self.redis().get(f"kato:session:{session_id}")
        return json.loads(raw) if raw else None

    # -- Qdrant ----------------------------------------------------------------

    def qdrant(self, method: str, path: str, **kwargs: Any) -> requests.Response:
        return requests.request(method, f"{self.ep.qdrant_url}{path}", timeout=15, **kwargs)


class KatoLogs:
    """Read a container's logs since a mark, to prove a fault reached KATO."""

    def __init__(self, container: str = KATO_CONTAINER):
        require_livetest_container(container)
        self.container = container

    @staticmethod
    def mark() -> str:
        return (datetime.now(timezone.utc) - timedelta(seconds=2)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def since(self, mark: str) -> str:
        result = docker("logs", "--since", mark, self.container, check=False)
        return result.stdout + result.stderr

    def assert_seen(self, mark: str, pattern: str, timeout: float = 10.0) -> str:
        deadline = time.monotonic() + timeout
        while True:
            logs = self.since(mark)
            if re.search(pattern, logs):
                return logs
            if time.monotonic() > deadline:
                raise AssertionError(f"log pattern {pattern!r} never appeared in {self.container} "
                                     f"since {mark}; the fault may not have reached KATO")
            time.sleep(0.5)


class WorkerPinLost(RuntimeError):
    pass


@dataclass
class PinnedWorker:
    """One keep-alive connection, which uvicorn serves from one worker for its life."""

    base_url: str
    client: httpx.Client
    pid: int
    client_addr: Any

    def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        resp = self.client.request(method, path, **kwargs)
        if _client_addr(resp) != self.client_addr:
            raise WorkerPinLost(f"connection to worker {self.pid} was replaced "
                                "(idle longer than uvicorn's keep-alive?)")
        return resp

    def close(self) -> None:
        self.client.close()


def _client_addr(resp: httpx.Response) -> Any:
    stream = resp.extensions.get("network_stream")
    return stream.get_extra_info("client_addr") if stream is not None else None


def _open_pinned(base_url: str) -> PinnedWorker:
    client = httpx.Client(base_url=base_url, timeout=60,
                          limits=httpx.Limits(max_connections=1, max_keepalive_connections=1))
    resp = client.get("/health")
    resp.raise_for_status()
    return PinnedWorker(base_url, client, int(resp.json()["worker_pid"]), _client_addr(resp))


def pin_all_workers(base_url: str, n: int, attempts: int = 400) -> dict[int, PinnedWorker]:
    """Open connections until each of `n` workers holds one; close the extras."""
    pinned: dict[int, PinnedWorker] = {}
    for _ in range(attempts):
        if len(pinned) >= n:
            break
        worker = _open_pinned(base_url)
        if worker.pid in pinned:
            worker.close()
        else:
            pinned[worker.pid] = worker
    if len(pinned) < n:
        for w in pinned.values():
            w.close()
        raise RuntimeError(f"reached {len(pinned)} of {n} workers: {sorted(pinned)}")
    return pinned


def pin_two_to_one_worker(base_url: str, attempts: int = 400) -> tuple[PinnedWorker, PinnedWorker]:
    """Two connections served by the same worker: one can wait on a request
    while the other asks that worker something else."""
    opened: dict[int, PinnedWorker] = {}
    try:
        for _ in range(attempts):
            worker = _open_pinned(base_url)
            if worker.pid in opened:
                return opened.pop(worker.pid), worker
            opened[worker.pid] = worker
        raise RuntimeError(f"no two connections reached one worker in {attempts} attempts")
    finally:
        for w in opened.values():
            w.close()


def canary(stack: LiveStack) -> None:
    """Observe, learn and predict on a fresh node; raise if KATO is not healthy."""
    s = stack.session(new_node("test_canary"))
    for event in (["c1", "c2"], ["c3"]):
        r = s.observe(event)
        assert r.status_code == 200, f"canary observe: {r.status_code} {r.text[:300]}"
    r = s.learn()
    assert r.status_code == 200, f"canary learn: {r.status_code} {r.text[:300]}"
    r = s.observe(["c1", "c2"])
    assert r.status_code == 200, f"canary observe: {r.status_code} {r.text[:300]}"
    r = s.predictions()
    assert r.status_code == 200 and r.json().get("predictions"), f"canary predict: {r.status_code} {r.text[:300]}"
    s.delete()


@contextmanager
def block_deployment_ports():
    """Make any TCP connect to a deployment port fail, for the duration."""
    blocked = FORBIDDEN_PORTS | deployment_ports()
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def _check(address: Any) -> None:
        if isinstance(address, tuple) and len(address) >= 2 and address[1] in blocked:
            host = str(address[0])
            if host in ("127.0.0.1", "localhost", "::1", "0.0.0.0") or host.startswith("127."):
                raise ConnectionRefusedError(
                    f"live-test guard: port {address[1]} belongs to the deployment stack")

    def connect(self, address):  # type: ignore[no-untyped-def]
        _check(address)
        return original_connect(self, address)

    def connect_ex(self, address):  # type: ignore[no-untyped-def]
        _check(address)
        return original_connect_ex(self, address)

    socket.socket.connect = connect  # type: ignore[method-assign]
    socket.socket.connect_ex = connect_ex  # type: ignore[method-assign]
    try:
        yield blocked
    finally:
        socket.socket.connect = original_connect  # type: ignore[method-assign]
        socket.socket.connect_ex = original_connect_ex  # type: ignore[method-assign]


STACK_SH = str(__import__("pathlib").Path(__file__).resolve().parents[2] / "livestack" / "stack.sh")


@contextmanager
def kato_variant(name: str, startup_timeout: float = 120.0, volumes: tuple[str, ...] = (),
                 unset: tuple[str, ...] = (), **env: str):
    """An extra KATO container on the live-test stack with environment overrides.

    Runs the same image as kato-livetest-kato (so it follows red/green image
    swaps) against the same stores, published on 127.0.0.1:18001+. Each entry
    of `volumes` ("HOST_PATH:CONTAINER_PATH[:ro]") is bind-mounted into it;
    each name in `unset` is left out of the environment it copies.
    Yields its base URL and removes the container afterwards.
    """
    args = ([f"{k}={v}" for k, v in env.items()] + [f"--volume={v}" for v in volumes]
            + [f"--unset={n}" for n in unset])
    result = subprocess.run([STACK_SH, "variant", name, *args], capture_output=True, text=True,
                            timeout=120, check=True)
    port = int(result.stdout.strip().splitlines()[-1])
    base_url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + startup_timeout
        while True:
            try:
                if requests.get(f"{base_url}/health", timeout=3).status_code == 200:
                    break
            except requests.exceptions.RequestException:
                pass
            if time.monotonic() > deadline:
                logs = docker("logs", "--tail", "50", f"kato-livetest-var-{name}", check=False)
                raise RuntimeError(f"variant {name} never became healthy:\n{logs.stdout}{logs.stderr}")
            time.sleep(1)
        yield base_url
    finally:
        subprocess.run([STACK_SH, "variant-rm", name], capture_output=True, text=True, timeout=60)


def kato_exec(script: str, timeout: float = 120.0) -> subprocess.CompletedProcess:
    """Run a Python script inside the live-test KATO container.

    For KATO code with no HTTP route: the script runs the container's own build
    (so it follows red/green image swaps) with its configuration, against the
    live stores. Print a JSON line to hand results back.
    """
    require_livetest_container(KATO_CONTAINER)
    return docker("exec", "-w", "/app", KATO_CONTAINER, "python", "-c", script,
                  check=False, timeout=timeout)
