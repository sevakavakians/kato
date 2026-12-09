#!/usr/bin/env python3
"""Move nodes' stored data from the 8.x kb_id mapping to the 9.x encoding.

KATO 8.x turned every character of a node_id outside [A-Za-z0-9_] into '_',
so 'a-b', 'a.b' and 'a_b' shared one kb_id -- one memory. 9.x encodes node_ids
injectively (kato.storage.identifiers.build_kb_id). Node ids made of letters,
digits and single underscores (node0, test_abc_123) keep their kb_id; other
ids, ids containing '__', and ids over the length limit get a new one, and
their data must be moved to it before 9.x can see it.

The old mapping is lossy, so the raw node ids are needed: give them with
--node-id (repeatable), --node-ids-file (one per line), or --discover (the
node_ids in live session records).

Without --apply this prints the plan and changes nothing. With --apply (KATO
stopped) it moves, per node:
  - ClickHouse: patterns_data, patterns_metadata, pattern_stats, lsh_buckets
    (INSERT ... SELECT under the new kb_id, check the counts, DROP the old
    partition);
  - Redis: every '<old kb_id>:*' key and the 'stm:events:<old kb_id>' stream
    (RENAMENX; a key that already exists under the new name is reported, not
    overwritten);
  - Qdrant: the 'vectors_<old kb_id>' collection (copied point by point into
    'vectors_<new kb_id>', counts checked, then deleted).
Each step checks what is already done, so a run that stops part way can be
started again.

A node is refused when another of the given node ids shares its old kb_id
(their data is already merged and cannot be split; --assign-collided NODE_ID
gives the merged data to that one), or when its new kb_id already holds data.

Connection settings come from the environment, as KATO's do:
CLICKHOUSE_HOST/PORT/USER/PASSWORD/DB, REDIS_URL, QDRANT_URL (or
QDRANT_HOST/QDRANT_PORT).

Prints a JSON report.
"""

import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from kato.storage.identifiers import build_kb_id, legacy_kb_id, validate_kb_id  # noqa: E402

TABLES = ("patterns_data", "patterns_metadata", "pattern_stats", "lsh_buckets")


def _clickhouse():
    import clickhouse_connect

    return clickhouse_connect.get_client(
        host=os.environ.get("CLICKHOUSE_HOST", "localhost"),
        port=int(os.environ.get("CLICKHOUSE_PORT", "8123")),
        username=os.environ.get("CLICKHOUSE_USER", "default"),
        password=os.environ.get("CLICKHOUSE_PASSWORD", ""),
        database=os.environ.get("CLICKHOUSE_DB", "kato"),
        autogenerate_session_id=False,
    )


def _redis():
    import redis

    return redis.Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
                                decode_responses=True)


def _qdrant_url() -> str:
    url = os.environ.get("QDRANT_URL")
    if url:
        return url.rstrip("/")
    return f"http://{os.environ.get('QDRANT_HOST', 'localhost')}:{os.environ.get('QDRANT_PORT', '6333')}"


def _glob_escape(value: str) -> str:
    return "".join("\\" + c if c in "*?[]\\" else c for c in value)


# ------------------------------------------------------------------ inventory

def clickhouse_counts(ch, kb_id: str) -> dict[str, int]:
    return {t: int(ch.query(f"SELECT count() FROM kato.{t} WHERE kb_id = {{kb:String}}",
                            parameters={"kb": kb_id}).result_rows[0][0]) for t in TABLES}


def redis_keys(r, kb_id: str) -> list[str]:
    return sorted(r.scan_iter(match=f"{_glob_escape(kb_id)}:*", count=1000))


def qdrant_points(kb_id: str):
    import requests

    resp = requests.get(f"{_qdrant_url()}/collections/vectors_{kb_id}", timeout=30)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return int(resp.json()["result"].get("points_count") or 0)


def inventory(ch, r, kb_id: str) -> dict:
    counts = clickhouse_counts(ch, kb_id)
    keys = redis_keys(r, kb_id)
    stream = r.exists(f"stm:events:{kb_id}") == 1
    points = qdrant_points(kb_id)
    return {
        "clickhouse": counts,
        "redis_keys": len(keys),
        "stm_stream": stream,
        "qdrant_points": points,
        "has_data": any(counts.values()) or bool(keys) or bool(points),
    }


# ----------------------------------------------------------------------- plan

def discover_node_ids(r) -> list[str]:
    found = set()
    for key in r.scan_iter(match="kato:session:session-*", count=1000):
        try:
            node = json.loads(r.get(key) or "{}").get("node_id")
        except (TypeError, ValueError):
            continue
        if node:
            found.add(node)
    return sorted(found)


def plan(node_ids: list[str], service: str, ch, r, assign_collided: set[str]) -> list[dict]:
    by_old = defaultdict(list)
    for node in node_ids:
        by_old[legacy_kb_id(node, service)].append(node)

    items = []
    for node in node_ids:
        old, new = legacy_kb_id(node, service), build_kb_id(node, service)
        item = {"node_id": node, "old_kb_id": old, "new_kb_id": new}
        if old == new:
            item["action"] = "unchanged"
        else:
            sharers = [n for n in by_old[old] if n != node]
            old_inv, new_inv = inventory(ch, r, old), inventory(ch, r, new)
            item["old"], item["new"] = old_inv, new_inv
            if sharers and node not in assign_collided:
                item["action"] = "collided"
                item["shares_old_kb_id_with"] = sharers
            elif not old_inv["has_data"] and new_inv["has_data"]:
                item["action"] = "done"
            elif new_inv["has_data"] and old_inv["has_data"]:
                item["action"] = "conflict"
            elif not old_inv["has_data"]:
                item["action"] = "nothing_to_move"
            else:
                item["action"] = "migrate"
        items.append(item)
    return items


# ---------------------------------------------------------------------- apply

def move_clickhouse(ch, old: str, new: str) -> dict:
    validate_kb_id(old)
    validate_kb_id(new)
    ch.command("SYSTEM FLUSH ASYNC INSERT QUEUE")
    moved = {}
    for t in TABLES:
        old_n = clickhouse_counts(ch, old)[t]
        new_n = clickhouse_counts(ch, new)[t]
        if old_n and new_n == 0:
            # Filter in a subquery: in a single SELECT, WHERE kb_id would
            # resolve to the REPLACE alias (the new id) and match nothing.
            ch.command(
                f"INSERT INTO kato.{t} SELECT * REPLACE ({{new:String}} AS kb_id) "
                f"FROM (SELECT * FROM kato.{t} WHERE kb_id = {{old:String}})",
                parameters={"new": new, "old": old})
            new_n = clickhouse_counts(ch, new)[t]
        if old_n and new_n != old_n:
            raise RuntimeError(f"{t}: copied {new_n} of {old_n} rows from {old} to {new}; old data kept")
        if old_n:
            # Cannot be bound; both ids are allowlist-validated above.
            ch.command(f"ALTER TABLE kato.{t} DROP PARTITION '{old}'")
        moved[t] = old_n
    return moved


def move_redis(r, old: str, new: str) -> dict:
    renamed, existing = 0, []
    for key in redis_keys(r, old):
        target = new + key[len(old):]
        if r.renamenx(key, target):
            renamed += 1
        else:
            existing.append(target)
    stream_old, stream_new = f"stm:events:{old}", f"stm:events:{new}"
    stream = False
    if r.exists(stream_old):
        if r.renamenx(stream_old, stream_new):
            stream = True
            try:
                r.xgroup_destroy(stream_new, f"stm_group_{old}")
            except Exception:  # noqa: BLE001 - the group may not exist
                pass
        else:
            existing.append(stream_new)
    return {"keys_renamed": renamed, "stm_stream_moved": stream, "already_existed": existing}


def move_qdrant(old: str, new: str) -> dict:
    import requests

    base = _qdrant_url()
    src, dst = f"vectors_{old}", f"vectors_{new}"
    info = requests.get(f"{base}/collections/{src}", timeout=30)
    if info.status_code == 404:
        return {"points_copied": 0}
    info.raise_for_status()
    params = info.json()["result"]["config"]["params"]
    if requests.get(f"{base}/collections/{dst}", timeout=30).status_code == 404:
        requests.put(f"{base}/collections/{dst}", json={"vectors": params["vectors"]},
                     timeout=60).raise_for_status()
    copied, offset = 0, None
    while True:
        body = {"limit": 256, "with_payload": True, "with_vector": True}
        if offset is not None:
            body["offset"] = offset
        page = requests.post(f"{base}/collections/{src}/points/scroll", json=body, timeout=60)
        page.raise_for_status()
        result = page.json()["result"]
        points = [{"id": p["id"], "vector": p["vector"], "payload": p.get("payload") or {}}
                  for p in result["points"]]
        if points:
            requests.put(f"{base}/collections/{dst}/points?wait=true", json={"points": points},
                         timeout=120).raise_for_status()
            copied += len(points)
        offset = result.get("next_page_offset")
        if offset is None:
            break
    src_n, dst_n = qdrant_points(old), qdrant_points(new)
    if dst_n is None or src_n is None or dst_n < src_n:
        raise RuntimeError(f"Qdrant: {dst} holds {dst_n} of {src_n} points; old collection kept")
    requests.delete(f"{base}/collections/{src}", timeout=60).raise_for_status()
    return {"points_copied": copied}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--service-name", default=os.environ.get("SERVICE_NAME", "kato"))
    ap.add_argument("--node-id", action="append", default=[])
    ap.add_argument("--node-ids-file")
    ap.add_argument("--discover", action="store_true")
    ap.add_argument("--assign-collided", action="append", default=[])
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    ch, r = _clickhouse(), _redis()
    node_ids = list(args.node_id)
    if args.node_ids_file:
        with open(args.node_ids_file) as f:
            node_ids += [line.strip() for line in f if line.strip()]
    if args.discover:
        node_ids += discover_node_ids(r)
    node_ids = sorted(set(node_ids))
    if not node_ids:
        ap.error("give node ids with --node-id, --node-ids-file or --discover")

    items = plan(node_ids, args.service_name, ch, r, set(args.assign_collided))
    if args.apply:
        for item in items:
            if item["action"] != "migrate":
                continue
            old, new = item["old_kb_id"], item["new_kb_id"]
            try:
                item["moved"] = {
                    "clickhouse": move_clickhouse(ch, old, new),
                    "redis": move_redis(r, old, new),
                    "qdrant": move_qdrant(old, new),
                }
                item["action"] = "migrated"
                item["after"] = {"old": inventory(ch, r, old), "new": inventory(ch, r, new)}
            except Exception as e:  # noqa: BLE001 - reported per node; re-run resumes
                item["action"] = "failed"
                item["error"] = str(e)
    print(json.dumps({"service_name": args.service_name, "applied": args.apply, "nodes": items}, indent=2))
    return 1 if any(i["action"] in ("failed", "conflict") for i in items) else 0


if __name__ == "__main__":
    sys.exit(main())
