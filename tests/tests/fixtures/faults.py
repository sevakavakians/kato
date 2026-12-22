"""Real store faults for live tests on the isolated kato-livetest stack.

Each fault changes a real store the way an outage or misconfiguration would,
and is undone in `finally`. KATO connects as `kato_app`; the harness acts as the
admin user, so it can take one privilege away from KATO mid-test:

  clickhouse_revoke(priv, on)   KATO's next query needing `priv` on `on` fails
                                (Code 497), everything else keeps working.
  clickhouse_user_setting(k, v) a per-user ClickHouse setting for KATO, e.g.
                                max_query_size to fail only large queries.
  redis_oom(headroom)           Redis rejects writes that allocate memory
                                (OOM); reads, EXPIRE and DEL keep working.
  redis_deny_writes(prefix)     KATO may not write keys starting with `prefix`
                                (NOPERM); every other key and every read works.
  redis_deny_reads(prefix)      KATO may not read the data of keys starting with
                                `prefix` (NOPERM); existence checks (EXISTS), every
                                write and every other key work.
  redis_deny_access(prefix)     KATO may not touch keys starting with `prefix` at
                                all, EXISTS included (NOPERM); every other key works.
  paused(svc) / stopped(svc)    a hung store (docker pause) or a dead one.

Every container touched is checked for the kato-livetest labels first, and the
deployment's container names are refused outright. Faults are stack-wide, so
they refuse to run under pytest-xdist.
"""

from __future__ import annotations

import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

import requests
from fixtures.endpoints import clickhouse_http, get_endpoints, redis_client
from fixtures.livestack import STORE_CONTAINERS, docker, require_livetest_container
from redis import exceptions as redis_exceptions

GRANTS_FILE = Path(__file__).resolve().parents[2] / "livestack" / "clickhouse" / "02-kato-app-user.sql"
KATO_REDIS_PASSWORD = "livetest-kato"
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_.*]*$")
_PRIVILEGE = re.compile(r"^[A-Z][A-Z ]*$")
_SETTING = re.compile(r"^[a-z_]+$")


def canonical_grant_statements() -> list[str]:
    return [line.strip().rstrip(";") for line in GRANTS_FILE.read_text().splitlines()
            if line.startswith("GRANT")]


class StackFaults:
    def __init__(self) -> None:
        if os.environ.get("PYTEST_XDIST_WORKER"):
            raise RuntimeError("store faults are stack-wide; run fault tests without -n")
        self.baseline_grants = self.show_grants()

    # -- ClickHouse -----------------------------------------------------------

    def show_grants(self) -> list[str]:
        return sorted(clickhouse_http("SHOW GRANTS FOR kato_app FORMAT TSV").strip().splitlines())

    def reset_clickhouse(self) -> None:
        statements = ["REVOKE ALL ON *.* FROM kato_app", "ALTER USER kato_app SETTINGS NONE",
                      *canonical_grant_statements()]
        for sql in statements:
            clickhouse_http(sql)

    @contextmanager
    def clickhouse_revoke(self, privilege: str = "SELECT", on: str = "kato.patterns_metadata"):
        if not _PRIVILEGE.match(privilege) or not _IDENT.match(on):
            raise ValueError(f"refusing unexpected privilege/object: {privilege!r} {on!r}")
        clickhouse_http(f"REVOKE {privilege} ON {on} FROM kato_app")
        try:
            yield
        finally:
            self.reset_clickhouse()

    @contextmanager
    def clickhouse_user_setting(self, name: str, value: int | str):
        if not _SETTING.match(name):
            raise ValueError(f"refusing unexpected setting name {name!r}")
        literal = str(int(value)) if isinstance(value, int) else "'" + str(value).replace("'", "") + "'"
        clickhouse_http(f"ALTER USER kato_app SETTINGS {name} = {literal}")
        try:
            yield
        finally:
            clickhouse_http("ALTER USER kato_app SETTINGS NONE")

    # -- Redis ----------------------------------------------------------------

    def _redis(self):
        return redis_client()

    def reset_redis(self) -> None:
        r = self._redis()
        # The shipped policy (config/redis.conf): a full Redis refuses writes.
        r.config_set("maxmemory-policy", "noeviction")
        r.config_set("maxmemory", 536870912)
        r.execute_command("ACL", "SETUSER", "kato_app", "reset", "on", f">{KATO_REDIS_PASSWORD}",
                          "~*", "&*", "+@all")

    @contextmanager
    def redis_oom(self, headroom_bytes: int = 0):
        """Writes that allocate fail with OOM once used memory passes the limit.

        headroom_bytes=0 fails every allocating write. A positive headroom fails
        only writes larger than about that many bytes (Redis counts a command's
        argument buffer in used_memory at the OOM check).
        """
        r = self._redis()
        # noeviction FIRST: lowering maxmemory under an evicting policy would evict keys.
        r.config_set("maxmemory-policy", "noeviction")
        used = int(r.info("memory")["used_memory"])
        r.config_set("maxmemory", max(1, used + headroom_bytes) if headroom_bytes else 1)
        try:
            yield
        finally:
            self.reset_redis()

    FILLER_PREFIX = "livetest:filler:"

    @contextmanager
    def redis_full(self, headroom_bytes: int = 4 * 1024 * 1024, at_the_edge: bool = False):
        """Redis filled past its limit, as a deployment's Redis fills: with data.

        Under the shipped policy (noeviction) the limit is lowered to used
        memory plus `headroom_bytes`, then filler keys are written in shrinking
        sizes until even a 64-byte write is refused. At that edge Redis still
        accepts a write small enough for the bytes left, so the limit is then
        set just under used memory: every write that needs memory fails with
        OOM, whatever its size, while reads and deletes still work.
        `at_the_edge` stops before that: Redis then still accepts writes small
        enough for the bytes left, and refuses larger ones (backlog item 121).
        Yields the number of filler keys written; deletes them and resets
        Redis after.
        """
        r = self._redis()
        r.config_set("maxmemory-policy", "noeviction")
        r.config_set("maxmemory", int(r.info("memory")["used_memory"]) + headroom_bytes)
        written = 0
        try:
            for size in (256 * 1024, 4096, 64):
                while True:
                    try:
                        r.set(f"{self.FILLER_PREFIX}{written}", b"x" * size)
                    except redis_exceptions.OutOfMemoryError:
                        break
                    written += 1
            if not at_the_edge:
                r.config_set("maxmemory", int(r.info("memory")["used_memory"]) - 64 * 1024)
            yield written
        finally:
            for i in range(written):
                r.delete(f"{self.FILLER_PREFIX}{i}")
            self.reset_redis()

    @contextmanager
    def redis_near_full(self, percent: float = 95.0):
        """Redis at `percent` of its limit (noeviction, nothing written)."""
        r = self._redis()
        r.config_set("maxmemory-policy", "noeviction")
        r.config_set("maxmemory", int(int(r.info("memory")["used_memory"]) * 100 / percent))
        try:
            yield
        finally:
            self.reset_redis()

    @contextmanager
    def redis_policy(self, policy: str):
        """Redis running another maxmemory-policy (the limit unchanged)."""
        self._redis().config_set("maxmemory-policy", policy)
        try:
            yield
        finally:
            self.reset_redis()

    @staticmethod
    def complement_patterns(prefix: str) -> list[str]:
        """ACL key selectors granting read+write on every key not starting with `prefix`.

        Redis ACLs only grant, so "everything except prefix*" is spelled as the
        union of "differs from prefix at position i" for every i. Each grants
        RW, not just W: a command that reads and writes one key (INCR, HINCRBY,
        EXPIRE) needs a single pattern granting both.
        """
        patterns = []
        for i, ch in enumerate(prefix):
            head = re.sub(r"([*?\[\]\\])", r"\\\1", prefix[:i])
            ch_escaped = "\\" + ch if ch in "^]\\-" else ch
            patterns.append(f"%RW~{head}[^{ch_escaped}]*")
        return patterns

    @contextmanager
    def redis_deny_writes(self, prefix: str):
        rules = ["reset", "on", f">{KATO_REDIS_PASSWORD}", "%R~*", *self.complement_patterns(prefix),
                 "&*", "+@all"]
        self._redis().execute_command("ACL", "SETUSER", "kato_app", *rules)
        try:
            yield
        finally:
            self.reset_redis()

    @contextmanager
    def redis_deny_reads(self, prefix: str):
        """The mirror of redis_deny_writes: writes everywhere, reads everywhere but `prefix`.

        A read of a key's data under `prefix` (GET, MGET, HMGET, ...) fails with
        NOPERM, as a store that cannot answer that read would. EXISTS still
        works: Redis allows a command that does not read the value with either
        permission, and writes are granted. Use redis_deny_access to fail it too.
        """
        rules = ["reset", "on", f">{KATO_REDIS_PASSWORD}", "%W~*", *self.complement_patterns(prefix),
                 "&*", "+@all"]
        self._redis().execute_command("ACL", "SETUSER", "kato_app", *rules)
        try:
            yield
        finally:
            self.reset_redis()

    @contextmanager
    def redis_deny_access(self, prefix: str):
        """No command may touch a key under `prefix`, EXISTS included; every other key works."""
        rules = ["reset", "on", f">{KATO_REDIS_PASSWORD}", *self.complement_patterns(prefix),
                 "&*", "+@all"]
        self._redis().execute_command("ACL", "SETUSER", "kato_app", *rules)
        try:
            yield
        finally:
            self.reset_redis()

    # -- containers -----------------------------------------------------------

    @staticmethod
    def _container(service: str) -> str:
        name = STORE_CONTAINERS[service]
        require_livetest_container(name)
        return name

    @contextmanager
    def paused(self, service: str):
        name = self._container(service)
        docker("pause", name)
        try:
            yield
        finally:
            docker("unpause", name, check=False)
            self.wait_store(service)

    @contextmanager
    def stopped(self, service: str):
        name = self._container(service)
        docker("stop", "-t", "5", name)
        try:
            yield
        finally:
            docker("start", name, check=False)
            self.wait_store(service)

    def wait_store(self, service: str, timeout: float = 90.0) -> None:
        """Wait for a real answer from the store, not docker's (possibly stale) health."""
        ep = get_endpoints()
        deadline = time.monotonic() + timeout
        last: Exception | None = None
        while time.monotonic() < deadline:
            try:
                if service == "redis":
                    if self._redis().ping():
                        return
                elif service == "clickhouse":
                    if clickhouse_http("SELECT 1", timeout=5).strip() == "1":
                        return
                elif service == "qdrant":
                    if requests.get(f"{ep.qdrant_url}/readyz", timeout=5).status_code == 200:
                        return
                elif service == "kato":
                    if requests.get(f"{ep.kato_base_url}/health", timeout=5).status_code == 200:
                        return
            except Exception as e:  # noqa: BLE001 - retried until the deadline
                last = e
            time.sleep(0.5)
        raise RuntimeError(f"{service} did not come back within {timeout}s: {last}")

    # -- bookkeeping ----------------------------------------------------------

    def heal_all(self) -> None:
        for service, name in STORE_CONTAINERS.items():
            require_livetest_container(name)
            state = docker("inspect", name, "--format", "{{.State.Running}} {{.State.Paused}}",
                           check=False).stdout.strip()
            if state == "true true":
                docker("unpause", name, check=False)
            elif state.startswith("false"):
                docker("start", name, check=False)
            if state != "true false":
                self.wait_store(service)
        self.reset_clickhouse()
        self.reset_redis()

    def detect_leaks(self) -> list[str]:
        leaks = []
        for name in STORE_CONTAINERS.values():
            state = docker("inspect", name, "--format", "{{.State.Running}} {{.State.Paused}}",
                           check=False).stdout.strip()
            if state != "true false":
                leaks.append(f"{name} is not running unpaused ({state})")
        if self.show_grants() != self.baseline_grants:
            leaks.append("kato_app's ClickHouse grants differ from the canonical set")
        settings = clickhouse_http(
            "SELECT count() FROM system.settings_profile_elements WHERE user_name = 'kato_app'").strip()
        if settings not in ("", "0"):
            leaks.append("kato_app has per-user ClickHouse settings")
        r = self._redis()
        if r.config_get("maxmemory-policy").get("maxmemory-policy") != "noeviction":
            leaks.append("Redis maxmemory-policy is not noeviction")
        if int(r.config_get("maxmemory").get("maxmemory", 0)) != 536870912:
            leaks.append("Redis maxmemory is not 512mb")
        if next(r.scan_iter(f"{self.FILLER_PREFIX}*", count=1000), None) is not None:
            leaks.append("Redis still holds redis_full() filler keys")
        acl = r.execute_command("ACL", "GETUSER", "kato_app")
        if "selectors" in acl:
            idx = acl.index("selectors")
            if idx + 1 < len(acl) and acl[idx + 1]:
                leaks.append("kato_app has Redis ACL selectors (a write-deny fault leaked)")
        return leaks
