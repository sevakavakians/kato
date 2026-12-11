#!/usr/bin/env python3
"""Live equivalence check: does a KATO build answer and store exactly what another does?

    tests/livestack/equivalence.py --base base=<ref> --fix wt|base=<ref>|IMAGE --wave NAME
    tests/livestack/equivalence.py --base base=<ref> --null-run

On the running kato-livetest stack this runs the deterministic API scenario in
equivalence_scenario.py once against each image (swapping only the KATO
container), pinning step i to worker i % N. It then compares, after
normalising volatile fields:

- every API response (status and body);
- the store side effects of the scenario's nodes: ClickHouse rows
  (patterns_data, lsh_buckets, pattern_stats as multisets; patterns_metadata
  via argMax, the way KATO reads it), every Redis key that names a scenario
  node or session (type, TTL class, canonical value), and the Qdrant points.

Differences a wave intends are listed in equivalence_allow/<wave>.py. Anything
else fails, and so does an allow entry that matches nothing. The evidence goes
to logs/test-runs/equivalence/<timestamp>-<wave>/. Exit status: 0 equivalent,
1 unexpected differences or unused allows, 2 setup error.

Run it alone: it swaps the stack's KATO image, which breaks concurrent tests.
"""

from __future__ import annotations

import argparse
import fnmatch
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
LIVESTACK = ROOT / "tests" / "livestack"
STACK = LIVESTACK / "stack.sh"
for p in (ROOT, ROOT / "tests" / "tests", LIVESTACK):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import equivalence_scenario as scenario  # noqa: E402

KATO_CONTAINER = "kato-livetest-kato"

# Keys whose values change from run to run without meaning anything.
VOLATILE_KEYS = {
    "created_at", "expires_at", "updated_at", "last_accessed", "last_activity", "timestamp",
    "uptime_seconds", "worker_pid", "trace_id", "destroyed_at", "retired_at", "purged_at",
    "started_at", "completed_at", "time_ms", "elapsed", "elapsed_ms", "duration", "duration_ms",
}
VOLATILE_SUFFIXES = ("_ms", "_at")
# Lists that are sets: their order carries no meaning (every query on them is
# order-insensitive), and patterns_data.token_set was stored in Python set
# order, which follows the process's hash seed. Compared sorted.
SET_FIELDS = {"token_set"}
OBS_ID = re.compile(r"(?:seq-)?obs-[0-9a-f]{32}")
# Redis keys whose value is a clock reading (a nanosecond version stamp).
VOLATILE_REDIS_SUFFIXES = (":stats:version",)
PATTERNS = [
    (re.compile(r"\b\d+(?:\.\d+)?ms\b"), "<N>ms"),
    (re.compile(r"session-[0-9a-f]{32}-\d+"), "<SESSION>"),
    (re.compile(r"(?:seq-)?obs-[0-9a-f]{32}"), "<OBS>"),
    (re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"), "<UUID>"),
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"), "<TS>"),
]
PLACEHOLDER = re.compile(r"\{(S|NODE|P|U):([^}]+)\}")


# --------------------------------------------------------------------------
# Stack control
# --------------------------------------------------------------------------

def stack(*args: str, capture: bool = True) -> str:
    result = subprocess.run([str(STACK), *args], capture_output=capture, text=True)
    if result.returncode != 0:
        raise SystemExit(f"stack.sh {' '.join(args)} failed: {(result.stderr or '')[-2000:]}")
    return (result.stdout or "").strip()


def load_stack_env() -> None:
    for line in stack("env").splitlines():
        line = line.strip()
        if line.startswith("export "):
            key, _, value = line[len("export "):].partition("=")
            os.environ[key] = shlex.split(value)[0] if value else ""


def kato_image() -> str:
    out = subprocess.run(["docker", "inspect", "-f", "{{.Config.Image}}", KATO_CONTAINER],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("the kato-livetest stack is not running (tests/livestack/stack.sh up)")
    return out.stdout.strip()


def refuse_concurrency() -> None:
    if os.environ.get("PYTEST_XDIST_WORKER"):
        raise SystemExit("equivalence.py swaps the KATO image; do not run it under xdist")
    variants = subprocess.run(["docker", "ps", "-q", "--filter", "label=com.kato.livetest.variant"],
                              capture_output=True, text=True).stdout.split()
    if variants:
        raise SystemExit(f"{len(variants)} kato-livetest variant(s) running; remove them first")


# --------------------------------------------------------------------------
# Running the scenario
# --------------------------------------------------------------------------

@dataclass
class Context:
    run: str            # "a" or "b"
    token: str          # shared by both runs of one comparison
    nodes: dict[str, str]
    sessions: dict[str, str]
    captured: dict[str, str]

    @classmethod
    def new(cls, run: str, token: str) -> Context:
        nodes = {logical: f"test_eq{token}{run}_{logical}" for logical in scenario.PROFILES}
        return cls(run, token, nodes, {}, {})

    def resolve(self, value: Any) -> Any:
        if isinstance(value, str):
            return PLACEHOLDER.sub(self._lookup, value)
        if isinstance(value, list):
            return [self.resolve(v) for v in value]
        if isinstance(value, dict):
            return {k: self.resolve(v) for k, v in value.items()}
        return value

    def _lookup(self, m: re.Match) -> str:
        kind, name = m.group(1), m.group(2)
        if kind == "NODE":
            return self.nodes[name]
        if kind == "S":
            return self.sessions[name]
        return self.captured.get(f"{kind}:{name}", f"<missing {kind}:{name}>")


def _pointer(body: Any, pointer: str) -> Any:
    for part in pointer.strip("/").split("/"):
        if isinstance(body, list):
            body = body[int(part)]
        elif isinstance(body, dict):
            body = body.get(part)
        else:
            return None
    return body


def _body(resp) -> Any:
    try:
        return resp.json()
    except ValueError:
        return resp.text


def run_scenario(ctx: Context, base_url: str, workers: int) -> list[dict[str, Any]]:
    from fixtures.livestack import pin_all_workers

    pinned = pin_all_workers(base_url, workers)
    order = [pinned[pid] for pid in sorted(pinned)]
    out = []
    try:
        for i, step in enumerate(scenario.steps()):
            client = order[i % len(order)].client
            path = ctx.resolve(step.path)
            body = ctx.resolve(step.body)
            resp = client.request(step.method, path, json=body) if body is not None \
                else client.request(step.method, path)
            status, parsed = resp.status_code, _body(resp)
            if step.purge:
                status, parsed = _purge_until_applied(client, path, body, status, parsed)
            for name, pointer in step.capture.items():
                value = _pointer(parsed, pointer) if status < 400 else None
                if value is None:
                    continue
                if name.startswith("S:"):
                    ctx.sessions[name[2:]] = value
                else:
                    ctx.captured[name] = value
            out.append({"step": step.id, "method": step.method, "path": step.path,
                        "status": status, "body": parsed})
    finally:
        for w in order:
            w.close()
    return out


def _purge_until_applied(client, path: str, body: Any, status: int, data: Any) -> tuple[int, Any]:
    """Re-issue a purge while ClickHouse is still applying its deletes (the API's
    documented 'partial' answer). Returns the final answer, with 'purged'
    covering every attempt, so the comparison sees the purge as a whole."""
    purged: list[str] = []
    for _ in range(30):
        if status != 200 or not isinstance(data, dict):
            return status, data
        purged.extend(data.get("purged", []))
        still = [n for n, r in data.get("failed", {}).items()
                 if str(r).startswith("deletion is still being applied")]
        if not still:
            return status, {**data, "purged": purged}
        time.sleep(2)
        resp = client.request("POST", path, json=body)
        status, data = resp.status_code, _body(resp)
    return status, data


# --------------------------------------------------------------------------
# Store snapshots
# --------------------------------------------------------------------------

def quiesce(timeout: float = 180.0) -> None:
    from fixtures.endpoints import clickhouse_http

    clickhouse_http("SYSTEM FLUSH ASYNC INSERT QUEUE")
    deadline = time.time() + timeout
    while time.time() < deadline:
        pending = int(clickhouse_http(
            "SELECT count() FROM system.mutations WHERE database = 'kato' AND is_done = 0").strip() or 0)
        if pending == 0:
            return
        time.sleep(1)
    raise SystemExit(f"ClickHouse mutations still pending after {timeout}s")


def _rows(sql: str, params: dict) -> list[dict[str, Any]]:
    from fixtures.endpoints import clickhouse_http

    out = clickhouse_http(sql + " FORMAT JSONEachRow", params)
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def snapshot_stores(ctx: Context) -> dict[str, Any]:
    import requests
    from fixtures.endpoints import get_endpoints, redis_client
    from fixtures.livestack import kb_id_for

    quiesce()
    r = redis_client()
    qdrant = get_endpoints().qdrant_url
    stores: dict[str, Any] = {"clickhouse": {}, "redis": {}, "qdrant": {}}
    for logical, node in ctx.nodes.items():
        kb = kb_id_for(node)
        p = {"kb": kb}
        stores["clickhouse"][logical] = {
            "patterns_data": sorted(_rows(
                "SELECT name, pattern_data, length, token_set, token_count, minhash_sig, lsh_bands, "
                "first_token, last_token FROM kato.patterns_data WHERE kb_id = {kb:String}", p), key=_canon),
            "lsh_buckets": sorted(_rows(
                "SELECT band_index, band_hash, pattern_name FROM kato.lsh_buckets WHERE kb_id = {kb:String}", p),
                key=_canon),
            "pattern_stats": sorted(_rows(
                "SELECT * EXCEPT (kb_id) FROM kato.pattern_stats WHERE kb_id = {kb:String}", p), key=_canon),
            "patterns_metadata": sorted(_rows(
                "SELECT name, argMax(emotives, version) AS emotives, argMax(metadata, version) AS metadata, "
                "argMax(entropy, version) AS entropy, argMax(normalized_entropy, version) AS normalized_entropy, "
                "argMax(global_normalized_entropy, version) AS global_normalized_entropy, "
                "argMax(tf_vector, version) AS tf_vector FROM kato.patterns_metadata "
                "WHERE kb_id = {kb:String} GROUP BY name", p), key=_canon),
        }
        keys = {}
        for key in r.scan_iter(match=f"*{kb}*", count=1000):
            keys[key] = _redis_value(r, key)
        stores["redis"][logical] = keys
        resp = requests.post(f"{qdrant}/collections/vectors_{kb}/points/scroll", timeout=30,
                             json={"limit": 10000, "with_payload": True, "with_vector": True})
        stores["qdrant"][logical] = (sorted(resp.json()["result"]["points"], key=_canon)
                                     if resp.status_code == 200 else {"status": resp.status_code})
    stores["redis"]["_sessions"] = {
        key: _redis_value(r, key)
        for sid in ctx.sessions.values()
        for key in (f"kato:session:{sid}", f"kato:learn_receipt:{sid}") if r.exists(key)
    }
    return stores


def _redis_value(r, key: str) -> dict[str, Any]:
    kind = r.type(key)
    ttl = r.ttl(key)
    if key.endswith(VOLATILE_REDIS_SUFFIXES):
        return {"type": kind, "ttl": "persistent" if ttl == -1 else "expiring", "value": "<clock>"}
    if kind == "string":
        raw = r.get(key)
        try:
            value: Any = json.loads(raw)
        except (TypeError, ValueError):
            value = raw
    elif kind == "hash":
        value = {k: _maybe_json(v) for k, v in sorted(r.hgetall(key).items())}
    elif kind == "set":
        value = sorted(r.smembers(key))
    elif kind == "zset":
        value = r.zrange(key, 0, -1, withscores=True)
    elif kind == "list":
        value = r.lrange(key, 0, -1)
    elif kind == "stream":
        value = [{k: _maybe_json(v) for k, v in fields.items()} for _id, fields in r.xrange(key)]
    else:
        value = None
    return {"type": kind, "ttl": "persistent" if ttl == -1 else "expiring", "value": value}


def _maybe_json(value: Any) -> Any:
    if isinstance(value, str) and value[:1] in ("{", "["):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


# --------------------------------------------------------------------------
# Normalising and comparing
# --------------------------------------------------------------------------

def _obs_ids_in_order(api: list[dict[str, Any]]) -> list[str]:
    """Server-generated observation ids, in the order the responses first show
    them. Both runs make the same requests, so ordinals line up across runs."""
    seen: dict[str, None] = {}
    for record in api:
        for found in OBS_ID.findall(json.dumps(record["body"], default=str)):
            seen.setdefault(found, None)
    return list(seen)


def normaliser(ctx: Context, api: list[dict[str, Any]] | None = None):
    from fixtures.livestack import kb_id_for

    swaps: list[tuple[str, str]] = []
    for i, obs in enumerate(_obs_ids_in_order(api or [])):
        swaps.append((obs, f"<OBS:{i}>"))
    for logical, node in ctx.nodes.items():
        swaps.append((kb_id_for(node), f"<KB:{logical}>"))
        swaps.append((node, f"<NODE:{logical}>"))
    for logical, sid in ctx.sessions.items():
        swaps.append((sid, f"<S:{logical}>"))
    swaps.sort(key=lambda kv: -len(kv[0]))

    def text(value: str) -> str:
        for old, new in swaps:
            if old in value:
                value = value.replace(old, new)
        for pattern, repl in PATTERNS:
            value = pattern.sub(repl, value)
        return value

    def norm(value: Any) -> Any:
        if isinstance(value, dict):
            return {text(str(k)): (sorted(norm(v), key=_canon) if k in SET_FIELDS and isinstance(v, list)
                                   else norm(v))
                    for k, v in value.items()
                    if k not in VOLATILE_KEYS and not str(k).endswith(VOLATILE_SUFFIXES)}
        if isinstance(value, (list, tuple)):
            return [norm(v) for v in value]
        if isinstance(value, str):
            return text(value)
        return value

    return norm


@dataclass
class Diff:
    where: str      # api | clickhouse | redis | qdrant
    locator: str    # step id, or node/table, or node/key
    pointer: str    # JSON pointer inside the value
    kind: str       # value | added | removed | status
    base: Any
    fix: Any

    def line(self) -> str:
        return (f"{self.where:10} {self.locator} {self.pointer or '/'} [{self.kind}] "
                f"{_short(self.base)} -> {_short(self.fix)}")


def _short(value: Any, limit: int = 160) -> str:
    text = json.dumps(value, sort_keys=True, default=str) if not isinstance(value, str) else repr(value)
    return text if len(text) <= limit else text[:limit] + "..."


def _diff(a: Any, b: Any, pointer: str, out: list[tuple[str, str, Any, Any]]) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            sub = f"{pointer}/{key}"
            if key not in b:
                out.append((sub, "removed", a[key], None))
            elif key not in a:
                out.append((sub, "added", None, b[key]))
            else:
                _diff(a[key], b[key], sub, out)
    elif isinstance(a, list) and isinstance(b, list):
        for i in range(max(len(a), len(b))):
            sub = f"{pointer}/{i}"
            if i >= len(b):
                out.append((sub, "removed", a[i], None))
            elif i >= len(a):
                out.append((sub, "added", None, b[i]))
            else:
                _diff(a[i], b[i], sub, out)
    elif a != b or type(a) is not type(b):
        out.append((pointer, "value", a, b))


def compare(run_a: dict[str, Any], run_b: dict[str, Any]) -> list[Diff]:
    diffs: list[Diff] = []
    for ra, rb in zip(run_a["api"], run_b["api"], strict=True):
        if ra["status"] != rb["status"]:
            diffs.append(Diff("api", ra["step"], "", "status", ra["status"], rb["status"]))
        found: list[tuple[str, str, Any, Any]] = []
        _diff(ra["body"], rb["body"], "", found)
        diffs.extend(Diff("api", ra["step"], ptr, kind, va, vb) for ptr, kind, va, vb in found)
    for where in ("clickhouse", "redis", "qdrant"):
        sa, sb = run_a["stores"][where], run_b["stores"][where]
        for node in sorted(set(sa) | set(sb)):
            na, nb = sa.get(node, {}), sb.get(node, {})
            if not isinstance(na, dict) or not isinstance(nb, dict):
                found = []
                _diff(na, nb, "", found)
                diffs.extend(Diff(where, node, ptr, kind, va, vb) for ptr, kind, va, vb in found)
                continue
            for item in sorted(set(na) | set(nb)):
                found = []
                if item not in nb:
                    found.append(("", "removed", na[item], None))
                elif item not in na:
                    found.append(("", "added", None, nb[item]))
                else:
                    _diff(na[item], nb[item], "", found)
                diffs.extend(Diff(where, f"{node}/{item}", ptr, kind, va, vb) for ptr, kind, va, vb in found)
    return diffs


# --------------------------------------------------------------------------
# Allow-lists
# --------------------------------------------------------------------------

@dataclass
class Allow:
    where: str        # api | clickhouse | redis | qdrant | *
    locator: str      # glob over the step id or node/item
    pointer: str = "*"
    change: str = "any"   # any | value | added | removed | status
    reason: str = ""

    def matches(self, d: Diff) -> bool:
        return (fnmatch.fnmatchcase(d.where, self.where)
                and fnmatch.fnmatchcase(d.locator, self.locator)
                and fnmatch.fnmatchcase(d.pointer or "/", self.pointer)
                and self.change in ("any", d.kind))


def load_allow(wave: str | None) -> list[Allow]:
    if not wave:
        return []
    path = LIVESTACK / "equivalence_allow" / f"{wave}.py"
    if not path.exists():
        return []
    spec = importlib.util.spec_from_file_location(f"equivalence_allow_{wave}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return list(getattr(module, "ALLOW", []))


def triage(diffs: list[Diff], allows: list[Allow]) -> tuple[list[Diff], list[Diff], list[Allow]]:
    unexpected, allowed, used = [], [], set()
    for d in diffs:
        hit = next((i for i, a in enumerate(allows) if a.matches(d)), None)
        if hit is None:
            unexpected.append(d)
        else:
            allowed.append(d)
            used.add(hit)
    return unexpected, allowed, [a for i, a in enumerate(allows) if i not in used]


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def execute(image: str, ctx: Context) -> dict[str, Any]:
    from fixtures.endpoints import get_endpoints

    if kato_image() != image:
        print(f"[equivalence] swapping KATO to {image}", flush=True)
        stack("swap-image", image)
    stack("verify")
    workers = int(os.environ.get("KATO_WORKERS", "4"))
    started = time.time()
    api = run_scenario(ctx, get_endpoints().kato_base_url, workers)
    stores = snapshot_stores(ctx)
    print(f"[equivalence] run {ctx.run} on {image}: {len(api)} steps in {time.time() - started:.0f}s", flush=True)
    norm = normaliser(ctx, api)
    return {"image": image, "api": norm(api), "stores": norm(stores)}


def compare_runs(run_a: dict[str, Any], run_b: dict[str, Any], allows: list[Allow]):
    return triage(compare(run_a, run_b), allows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help="stack.sh image SPEC for the reference build")
    ap.add_argument("--fix", help="stack.sh image SPEC for the build under test")
    ap.add_argument("--wave", default="", help="allow-list name in equivalence_allow/")
    ap.add_argument("--null-run", action="store_true", help="compare the base build with itself")
    args = ap.parse_args()
    if not args.null_run and not args.fix:
        ap.error("--fix is required unless --null-run")

    load_stack_env()
    refuse_concurrency()
    snapshot = stack("snapshot-deployment")
    original = kato_image()
    base_img = stack("build", args.base).splitlines()[-1]
    fix_img = base_img if args.null_run else stack("build", args.fix).splitlines()[-1]

    token = uuid.uuid4().hex[:6]
    try:
        run_a = execute(base_img, Context.new("a", token))
        run_b = execute(fix_img, Context.new("b", token))
    finally:
        if kato_image() != original:
            stack("swap-image", original)
        snap_file = ROOT / "logs" / "test-runs" / "equivalence" / f".deploy-{token}"
        snap_file.parent.mkdir(parents=True, exist_ok=True)
        snap_file.write_text(snapshot + "\n")
        stack("assert-deployment-untouched", str(snap_file))
        snap_file.unlink()

    allows = [] if args.null_run else load_allow(args.wave)
    unexpected, allowed, unused = compare_runs(run_a, run_b, allows)

    label = "null" if args.null_run else (args.wave or "adhoc")
    out = ROOT / "logs" / "test-runs" / "equivalence" / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{label}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "base.json").write_text(json.dumps(run_a, indent=1, sort_keys=True, default=str))
    (out / "fix.json").write_text(json.dumps(run_b, indent=1, sort_keys=True, default=str))
    lines = [f"base {args.base} -> {base_img}", f"fix  {args.fix or args.base} -> {fix_img}",
             f"steps {len(run_a['api'])}; differences: {len(unexpected)} unexpected, "
             f"{len(allowed)} allowed; {len(unused)} unused allow entries", ""]
    lines += ["UNEXPECTED:"] + [d.line() for d in unexpected] + [""]
    lines += ["ALLOWED:"] + [d.line() for d in allowed] + [""]
    lines += ["UNUSED ALLOW ENTRIES:"] + [f"{a}" for a in unused]
    (out / "diff.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:3]))
    for d in unexpected[:40]:
        print("  " + d.line())
    for a in unused:
        print(f"  unused allow: {a}")
    print(f"[equivalence] evidence in {out}")
    return 0 if not unexpected and not unused else 1


if __name__ == "__main__":
    sys.exit(main())
