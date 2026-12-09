"""B7: different node ids never share one memory.

The kb_id (ClickHouse partitions, Redis keys, Qdrant collection) was derived by
turning every character outside [A-Za-z0-9_] into '_', so 'a-x', 'a.x' and
'a_x' shared one kb_id: one memory, and one processor. node_id is the tenant
boundary.
"""

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fixtures.livestack import expect_fixed, kb_id_for

pytestmark = [pytest.mark.live, pytest.mark.bug("B7")]

REPO = Path(__file__).resolve().parents[3]


def _learn(live_stack, node, tokens, vectors=None):
    s = live_stack.session(node)
    assert s.observe(tokens, vectors=vectors).status_code == 200
    assert s.observe(["end"]).status_code == 200
    resp = s.learn()
    assert resp.status_code == 200, resp.text
    return resp.json()["pattern_name"].removeprefix("PTRN|")


def _partitions(live_stack, kb_ids):
    out = live_stack.ch(
        "SELECT kb_id, count() FROM kato.patterns_data WHERE kb_id IN {kbs:Array(String)} "
        "GROUP BY kb_id FORMAT JSONCompactEachRow", {"kbs": list(kb_ids)})
    return {row[0]: int(row[1]) for row in (json.loads(line) for line in out.splitlines() if line)}


def _predicted(live_stack, node, tokens):
    s = live_stack.session(node)
    assert s.observe(tokens).status_code == 200
    return {p["name"] for p in s.predictions().json()["predictions"]}


def test_nodes_differing_only_in_punctuation_have_separate_memories(live_stack):
    u = uuid.uuid4().hex[:8]
    nodes = [f"test_e1_{u}-x", f"test_e1_{u}.x", f"test_e1_{u}_x"]
    names = [_learn(live_stack, node, [f"s{i}a", f"s{i}b"]) for i, node in enumerate(nodes)]
    live_stack.flush_async_inserts()

    kb_ids = {kb_id_for(n) for n in nodes}
    found = _partitions(live_stack, kb_ids | {f"test_e1_{u}_x_kato"})
    expect_fixed("B7", len(kb_ids) == 3 and sorted(found.values()) == [1, 1, 1],
                 f"three node ids stored their patterns under {found}")
    leaked = names[1] in _predicted(live_stack, nodes[0], ["s1a", "s1b"])
    expect_fixed("B7", not leaked, f"{nodes[0]} predicts a pattern learned by {nodes[1]}")


def test_long_node_ids_stay_distinct(live_stack):
    u = uuid.uuid4().hex[:8]
    a, b = f"test_e2_{u}_" + "x" * 50 + "-1", f"test_e2_{u}_" + "x" * 50 + ".1"
    _learn(live_stack, a, ["la", "lb"])
    _learn(live_stack, b, ["lc", "ld"])
    live_stack.flush_async_inserts()
    ka, kb = kb_id_for(a), kb_id_for(b)
    found = _partitions(live_stack, {ka, kb})
    expect_fixed("B7", ka != kb and found.get(ka) == 1 and found.get(kb) == 1,
                 f"two long node ids stored under {found}")
    assert len(ka) == 60 and "__h" in ka and ka.startswith("test_e2_")


def test_a_plain_node_id_keeps_its_kb_id(live_stack):
    node = f"test_e3_{uuid.uuid4().hex[:8]}"
    _learn(live_stack, node, ["pa", "pb"])
    live_stack.flush_async_inserts()
    assert _partitions(live_stack, {f"{node}_kato"}) == {f"{node}_kato": 1}


def _vector() -> list[float]:
    return [((i * 13) % 101) / 101.0 for i in range(768)]


def _migrate(*args: str) -> dict:
    env = dict(os.environ)
    env.update({
        "CLICKHOUSE_HOST": "127.0.0.1", "CLICKHOUSE_PORT": "18123",
        "CLICKHOUSE_USER": "default", "CLICKHOUSE_PASSWORD": "livetest-admin",
        "REDIS_URL": "redis://default:livetest-admin@127.0.0.1:16379/0",
        "QDRANT_URL": "http://127.0.0.1:16333", "SERVICE_NAME": "kato",
    })
    result = subprocess.run([sys.executable, str(REPO / "scripts" / "migrate_kb_id_encoding.py"), *args],
                            capture_output=True, text=True, env=env, timeout=300)
    assert result.stdout.strip().startswith("{"), result.stderr[-1500:]
    return json.loads(result.stdout)


def test_the_migration_script_moves_old_data_where_kato_now_looks(live_stack):
    u = uuid.uuid4().hex[:8]
    raw = f"test_e4_{u}-a"
    legacy = f"test_e4_{u}_a_kato"  # where 8.x stored node `raw`
    # Seed 8.x-layout data: node `test_e4_<u>_a` is stored under that kb_id.
    clean_twin = f"test_e4_{u}_a"
    name = _learn(live_stack, clean_twin, ["ma", "mb"], vectors=[_vector()])
    _learn(live_stack, clean_twin, ["ma", "mb"], vectors=[_vector()])  # frequency 2
    live_stack.flush_async_inserts()
    assert _partitions(live_stack, {legacy}) == {legacy: 1}

    collided = _migrate("--node-id", raw, "--node-id", f"test_e4_{u}.a")
    assert {n["action"] for n in collided["nodes"]} == {"collided"}, collided
    assert _partitions(live_stack, {legacy}) == {legacy: 1}, "a refused plan must change nothing"

    report = _migrate("--node-id", raw, "--apply")
    [item] = report["nodes"]
    new = item["new_kb_id"]
    assert new == "test_e4_" + u + "__2da_kato", item
    assert item["action"] == "migrated", item
    live_stack.flush_async_inserts()
    assert _partitions(live_stack, {legacy, new}) == {new: 1}
    r = live_stack.redis()
    assert r.get(f"{new}:frequency:{name}") == "2"
    assert not list(r.scan_iter(match=f"{legacy}:*"))
    assert live_stack.qdrant("GET", f"/collections/vectors_{legacy}").status_code == 404
    assert live_stack.qdrant("GET", f"/collections/vectors_{new}").json()["result"]["points_count"] >= 1

    expect_fixed("B7", name in _predicted(live_stack, raw, ["ma", "mb"]),
                 f"after migration, node {raw!r} does not see its pattern")
