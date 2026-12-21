"""Backlog item 101 (DECISION-085): the Redis backup, restore and rehydrate
scripts do what they say.

- backup_redis.sh and restore_redis.sh passed no password. With Redis auth on,
  the backup waited forever for a snapshot it never started, and the restore
  could not stop Redis.
- restore_redis.sh did not restore a backup taken with the AOF off into a
  Redis with the AOF on: Redis started from its old AOF.
- rehydrate_redis.py did not move the stats version, so a worker that cached
  the node's symbol table after the loss kept it; it counted a pattern stored
  twice in ClickHouse twice; and it wrote four key families KATO never reads.

The backup and restore run against throwaway Redis containers started from
the deployment's own compose definition (image, config file and command line,
rendered by `docker compose config`), under their own names and with no ports.
The rehydrate runs against the isolated live-test stack. The scripts are not
part of the image: the red run is this test in a checkout of main.
"""

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest
from fixtures.endpoints import get_endpoints, redis_client
from fixtures.livestack import expect_fixed, kato_variant, new_node, pin_all_workers

pytestmark = [pytest.mark.live, pytest.mark.bug("SCRIPTS-101")]

BUG = "SCRIPTS-101"
REPO = Path(__file__).resolve().parents[3]
PASSWORD = "scripts101-pw"
SEED = {"kato_test:s101:a": "1", "kato_test:s101:b": "2", "kato_test:s101:c": "3"}


# -- throwaway Redis containers, started like the deployment's ---------------------

def _clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items()
            if k in ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT", "TMPDIR")}


def _deployment_redis_service(tmp_path: Path, password: str, persistence: bool) -> dict:
    env_file = tmp_path / f"redis-{uuid.uuid4().hex[:6]}.env"
    env_file.write_text((f"REDIS_PASSWORD={password}\n" if password else "")
                        + ("REDIS_PERSISTENCE=true\n" if persistence else ""))
    result = subprocess.run(
        ["docker", "compose", "-p", "kato-livetest-render101", "-f", str(REPO / "deployment/docker-compose.yml"),
         "--env-file", str(env_file), "config", "--format", "json"],
        capture_output=True, text=True, timeout=60, env=_clean_env(), check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["services"]["redis"]


class ScratchRedis:
    def __init__(self, name: str, password: str):
        self.name, self.password = name, password

    def cli(self, *args: str) -> str:
        cmd = ["docker", "exec"]
        env = _clean_env()
        if self.password:
            cmd += ["-e", "REDISCLI_AUTH"]
            env["REDISCLI_AUTH"] = self.password
        cmd += [self.name, "redis-cli", "--no-auth-warning", *args]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30, env=env).stdout.strip()

    def data(self) -> dict[str, str | None]:
        keys = [k for k in self.cli("--scan", "--pattern", "kato_test:s101:*").splitlines() if k]
        return {k: self.cli("GET", k) for k in sorted(keys)}

    def seed(self) -> None:
        for key, value in SEED.items():
            assert self.cli("SET", key, value) == "OK"

    def change(self) -> None:
        self.cli("DEL", "kato_test:s101:a")
        self.cli("SET", "kato_test:s101:later", "after the backup")

    def ready(self, timeout: float = 30) -> bool:
        deadline = time.monotonic() + timeout
        while self.cli("PING") != "PONG":
            if time.monotonic() > deadline:
                return False
            time.sleep(0.3)
        return True

    def wait_ready(self, timeout: float = 30) -> None:
        assert self.ready(timeout), f"{self.name} never answered PING"


@pytest.fixture
def scratch_redis(tmp_path):
    started: list[str] = []

    def start(password: str = "", persistence: bool = True) -> ScratchRedis:
        service = _deployment_redis_service(tmp_path, password, persistence)
        name = f"kato-livetest-s101-{uuid.uuid4().hex[:8]}"
        subprocess.run(
            ["docker", "run", "-d", "--name", name, "--label", "com.kato.livetest=true",
             "-v", f"{REPO / 'config/redis.conf'}:/etc/redis/redis.conf:ro",
             service["image"], *service["command"]],
            capture_output=True, text=True, timeout=120, check=True)
        started.append(name)
        redis = ScratchRedis(name, password)
        redis.wait_ready()
        return redis

    yield start
    for name in started:
        # -v: each container has its own anonymous /data volume; take it too.
        subprocess.run(["docker", "rm", "-f", "-v", name], capture_output=True, timeout=60)


def _run(script: str, *args: str, env: dict[str, str], timeout: float, stdin: str | None = None):
    """The script's CompletedProcess, or None if it was still running at `timeout`."""
    try:
        return subprocess.run(["bash", str(REPO / "scripts" / script), *args], input=stdin,
                              capture_output=True, text=True, timeout=timeout, env={**_clean_env(), **env})
    except subprocess.TimeoutExpired:
        return None


def _script_env(redis: ScratchRedis) -> dict[str, str]:
    return {"REDIS_CONTAINER": redis.name, **({"REDIS_PASSWORD": redis.password} if redis.password else {})}


def _backup_by_hand(redis: ScratchRedis, backup_dir: Path) -> str:
    """A backup in backup_redis.sh's layout, taken without the script, so the
    restore is tested on its own."""
    stamp = time.strftime("%Y%m%d_%H%M%S")
    path = backup_dir / stamp
    path.mkdir(parents=True)
    before = redis.cli("LASTSAVE")
    time.sleep(1.1)  # LASTSAVE counts seconds: make the new one differ
    redis.cli("BGSAVE")
    deadline = time.monotonic() + 60
    while redis.cli("LASTSAVE") == before:
        assert time.monotonic() < deadline, "BGSAVE never completed"
        time.sleep(0.3)
    data_dir = redis.cli("CONFIG", "GET", "dir").splitlines()[-1]
    rdb = redis.cli("CONFIG", "GET", "dbfilename").splitlines()[-1]
    subprocess.run(["docker", "cp", f"{redis.name}:{data_dir}/{rdb}", str(path / rdb)], check=True, timeout=60)
    if redis.cli("CONFIG", "GET", "appendonly").splitlines()[-1] == "yes":
        aof_dir = redis.cli("CONFIG", "GET", "appenddirname").splitlines()[-1]
        subprocess.run(["docker", "cp", f"{redis.name}:{data_dir}/{aof_dir}", str(path)], check=True, timeout=60)
    (path / "dbsize.txt").write_text(redis.cli("DBSIZE") + "\n")
    return stamp


# -- backup -------------------------------------------------------------------------

@pytest.mark.parametrize("persistence", [True, False], ids=["aof", "no-aof"])
def test_backup_of_a_redis_with_a_password_completes(scratch_redis, tmp_path, persistence):
    redis = scratch_redis(password=PASSWORD, persistence=persistence)
    redis.seed()
    result = _run("backup_redis.sh", str(tmp_path / "backups"), env=_script_env(redis), timeout=90)
    expect_fixed(BUG, result is not None,
                 "backup_redis.sh was still waiting after 90 s on a Redis with a password")
    expect_fixed(BUG, result.returncode == 0, f"backup_redis.sh failed: {result.stdout[-600:]}")
    [backup] = list((tmp_path / "backups").iterdir())
    assert any(f.suffix == ".rdb" for f in backup.iterdir()), sorted(f.name for f in backup.iterdir())


def test_backup_then_restore_brings_back_the_data(scratch_redis, tmp_path):
    redis = scratch_redis(password="", persistence=True)
    redis.seed()
    backups = tmp_path / "backups"
    backup = _run("backup_redis.sh", str(backups), env=_script_env(redis), timeout=90)
    assert backup is not None and backup.returncode == 0, backup and backup.stdout[-600:]
    redis.change()
    [stamp] = [p.name for p in backups.iterdir()]
    restore = _run("restore_redis.sh", stamp, str(backups), env=_script_env(redis), timeout=180, stdin="yes\n")
    assert restore is not None and restore.returncode == 0, restore and restore.stdout[-600:]
    redis.wait_ready()
    assert redis.data() == SEED


# -- restore ------------------------------------------------------------------------

@pytest.mark.parametrize("password", [PASSWORD, ""], ids=["password", "no-password"])
@pytest.mark.parametrize("persistence", [True, False], ids=["aof", "no-aof"])
def test_restore_brings_back_the_backup(scratch_redis, tmp_path, password, persistence):
    redis = scratch_redis(password=password, persistence=persistence)
    redis.seed()
    stamp = _backup_by_hand(redis, tmp_path / "backups")
    redis.change()

    result = _run("restore_redis.sh", stamp, str(tmp_path / "backups"), env=_script_env(redis),
                  timeout=180, stdin="yes\n")
    expect_fixed(BUG, result is not None, "restore_redis.sh was still running after 180 s")
    expect_fixed(BUG, redis.ready(), f"Redis did not answer after the restore: {result.stdout[-400:]}")
    restored = redis.data()
    expect_fixed(BUG, restored == SEED,
                 f"after the restore Redis holds {restored}, not the backup's {SEED}; "
                 f"restore said: {result.stdout[-400:]}")
    expect_fixed(BUG, result.returncode == 0, f"restore_redis.sh failed: {result.stdout[-600:]}")


def test_restore_a_backup_without_aof_into_a_redis_with_aof(scratch_redis, tmp_path):
    # A backup taken before persistence was turned on, restored after.
    source = scratch_redis(password="", persistence=False)
    source.seed()
    stamp = _backup_by_hand(source, tmp_path / "backups")

    target = scratch_redis(password="", persistence=True)
    target.cli("SET", "kato_test:s101:target-only", "x")
    result = _run("restore_redis.sh", stamp, str(tmp_path / "backups"), env=_script_env(target),
                  timeout=180, stdin="yes\n")
    expect_fixed(BUG, result is not None, "restore_redis.sh was still running after 180 s")
    expect_fixed(BUG, target.ready(), f"Redis did not answer after the restore: {result.stdout[-400:]}")
    restored = target.data()
    expect_fixed(BUG, restored == SEED,
                 f"after restoring an AOF-less backup into a Redis with the AOF on, it holds {restored}, "
                 f"not the backup's {SEED}; restore said: {result.stdout[-400:]}")

    subprocess.run(["docker", "restart", target.name], capture_output=True, timeout=120, check=True)
    expect_fixed(BUG, target.ready(), "Redis did not answer after a restart")
    expect_fixed(BUG, target.data() == SEED, "the restored data did not survive a restart (no AOF of it)")


# -- rehydrate ----------------------------------------------------------------------

DEAD_FAMILIES = ("entropy", "normalized_entropy", "global_normalized_entropy", "tf_vector")


def _teach(live_stack, node: str, sequences) -> None:
    session = live_stack.session(node)
    for events in sequences:
        for event in events:
            assert session.observe(event).status_code == 200
        assert session.learn().status_code == 200
    live_stack.flush_async_inserts()


def _node_keys(kb_id: str) -> list[str]:
    return list(redis_client().scan_iter(match=f"{kb_id}:*", count=1000))


def _lose_redis(kb_id: str) -> None:
    keys = _node_keys(kb_id)
    assert keys, f"{kb_id} had no Redis keys to lose"
    redis_client().delete(*keys)


def _rehydrate(kb_id: str) -> None:
    ep = get_endpoints()
    result = subprocess.run(
        [sys.executable, str(REPO / "scripts/rehydrate_redis.py"), "--kb-ids", kb_id,
         "--clickhouse-host", ep.clickhouse_host, "--clickhouse-port", str(ep.clickhouse_port),
         "--clickhouse-user", ep.clickhouse_user, "--clickhouse-password", ep.clickhouse_password,
         "--redis-url", ep.redis_url],
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout[-800:] + result.stderr[-800:]


def _counters(kb_id: str) -> dict:
    """Every statistic KATO keeps for the node, by key: not the stats version (a
    timestamp) and not the stored per-observation predictions (request results,
    which a Redis loss drops and nothing rebuilds)."""
    r = redis_client()
    out = {}
    for key in sorted(_node_keys(kb_id)):
        kind = r.type(key)
        if key.endswith(":stats:version") or key.split(":")[1] == "prediction":
            continue
        if kind == "hash":
            out[key] = r.hgetall(key)
        elif kind == "set":
            out[key] = sorted(r.smembers(key))
        elif kind == "string":
            out[key] = r.get(key)
    return out


def _predictions(base_url_or_worker, node: str) -> list:
    """The node's predictions for an STM of [b], [c], without per-request fields."""
    def call(method, path, **kw):
        if isinstance(base_url_or_worker, str):
            import requests
            return requests.request(method, base_url_or_worker + path, timeout=60, **kw)
        return base_url_or_worker.request(method, path, **kw)

    sid = call("POST", "/sessions", json={"node_id": node}).json()["session_id"]
    for event in (["b"], ["c"]):
        assert call("POST", f"/sessions/{sid}/observe",
                    json={"strings": event, "vectors": [], "emotives": {}}).status_code == 200
    response = call("GET", f"/sessions/{sid}/predictions")
    assert response.status_code == 200, response.text
    keep = ("name", "frequency", "confluence", "itfdf_similarity", "normalized_entropy",
            "global_normalized_entropy", "bayesian_prior", "potential")
    return sorted(({k: p.get(k) for k in keep} for p in response.json()["predictions"]),
                  key=lambda p: p["name"])


PATTERNS = ([["a"], ["b"], ["c"]], [["b"], ["c"], ["d"]], [["c"], ["d"], ["e"]])


def _predict_on_every_worker(live_stack, node: str) -> dict[int, list]:
    """Each worker's predictions, on fresh connections pinned to each worker."""
    workers = pin_all_workers(live_stack.base_url, live_stack.workers())
    try:
        return {pid: _predictions(worker, node) for pid, worker in workers.items()}
    finally:
        for worker in workers.values():
            worker.close()


def test_rehydrate_restores_the_counters_of_patterns_learned_once(live_stack):
    node = new_node("test_s101")
    _teach(live_stack, node, PATTERNS)
    kb_id = live_stack.session(node).kb_id
    before = _counters(kb_id)

    _lose_redis(kb_id)
    _rehydrate(kb_id)

    after = {k: v for k, v in _counters(kb_id).items() if k.split(":")[1] not in DEAD_FAMILIES}
    assert after == before


def test_rehydrate_writes_no_key_kato_does_not_read(live_stack):
    node = new_node("test_s101")
    _teach(live_stack, node, PATTERNS)
    kb_id = live_stack.session(node).kb_id
    _lose_redis(kb_id)
    _rehydrate(kb_id)

    dead = sorted(k for k in _node_keys(kb_id) if k.split(":")[1] in DEAD_FAMILIES)
    expect_fixed(BUG, not dead, f"rehydrate wrote {len(dead)} keys KATO never reads, e.g. {dead[:4]}")


def test_rehydrate_counts_a_pattern_stored_twice_once(live_stack):
    node = new_node("test_s101")
    _teach(live_stack, node, [PATTERNS[0]])
    kb_id = live_stack.session(node).kb_id
    # A second row of the pattern, as an older KATO wrote one when the pattern was
    # learned again after a Redis loss (KATO no longer does: item 115).
    live_stack.ch(
        "INSERT INTO kato.patterns_data SELECT * FROM kato.patterns_data "
        "WHERE kb_id = {kb:String} LIMIT 1", {"kb": kb_id})
    live_stack.flush_async_inserts()
    assert live_stack.count("patterns_data", kb_id) == 2

    _lose_redis(kb_id)
    _rehydrate(kb_id)

    r = redis_client()
    unique = r.get(f"{kb_id}:global:total_unique_patterns")
    pmf = r.hgetall(f"{kb_id}:symbols:pmf")
    expect_fixed(BUG, unique == "1" and pmf == {"a": "1", "b": "1", "c": "1"},
                 f"one pattern stored twice: total_unique_patterns {unique}, pattern-member "
                 f"frequencies {pmf}")


def test_rehydrate_lets_every_worker_load_the_rebuilt_statistics(live_stack):
    node = new_node("test_s101")
    _teach(live_stack, node, PATTERNS)
    kb_id = live_stack.session(node).kb_id
    _lose_redis(kb_id)
    # KATO keeps serving and learning: every worker caches the node's symbol
    # table as it stands after the loss.
    _teach(live_stack, node, [[["x"], ["y"]]])
    _predict_on_every_worker(live_stack, node)

    _rehydrate(kb_id)
    seen = _predict_on_every_worker(live_stack, node)

    # A KATO started now has no cached statistics: its answer is the truth.
    with kato_variant("s101-fresh") as url:
        truth = _predictions(url, node)
    stale = sorted(pid for pid, predictions in seen.items() if predictions != truth)
    expect_fixed(BUG, not stale,
                 f"after the rehydrate, workers {stale} still use the symbol statistics they cached "
                 f"before it; e.g. {seen[stale[0]] if stale else ''} vs {truth}")
