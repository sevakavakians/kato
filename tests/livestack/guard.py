#!/usr/bin/env python3
"""Safety checks for the isolated live-test stack. Standard library only.

Subcommands:
  lint-compose     Read `docker compose config --format json` on stdin and refuse
                   anything that could touch the deployment stack.
  check-targets    Refuse when a test target in the environment points at a
                   deployment port or at a container of the `deployment` project.
  deployment-ports Print the host ports published by deployment containers.

The deployment stack is compose project `deployment` (KATO on :8000, kato-redis,
kato-clickhouse, kato-qdrant, kato-dashboard, network kato_kato-network). It
holds real data and must never be started, stopped, flushed or written to by
tests.
"""

from __future__ import annotations

import ipaddress
import json
import os
import subprocess
import sys
from urllib.parse import urlparse

PROJECT = "kato-livetest"
DEPLOYMENT_PROJECT = "deployment"
DEPLOYMENT_NAMES = {"kato", "kato-redis", "kato-clickhouse", "kato-qdrant", "kato-dashboard"}
FORBIDDEN_PORTS = {8000, 6379, 8123, 9000, 6333, 6334, 3001}
DEPLOYMENT_SUBNET = ipaddress.ip_network("172.28.0.0/16")

TARGET_URL_VARS = (
    "KATO_BASE_URL",
    "KATO_TEST_REDIS_URL",
    "KATO_TEST_CLICKHOUSE_URL",
    "QDRANT_URL",
    "REDIS_URL",
)
TARGET_PORT_VARS = ("CLICKHOUSE_PORT", "QDRANT_PORT", "QDRANT_GRPC_PORT", "REDIS_PORT")


def _fail(problems: list[str]) -> int:
    for p in problems:
        print(f"guard: {p}", file=sys.stderr)
    return 1 if problems else 0


def lint_compose(config: dict) -> list[str]:
    problems = []
    if config.get("name") != PROJECT:
        problems.append(f"compose project is {config.get('name')!r}, expected {PROJECT!r}")
    for svc_name, svc in (config.get("services") or {}).items():
        cname = svc.get("container_name")
        if not cname or not cname.startswith(f"{PROJECT}-"):
            problems.append(f"service {svc_name}: container_name {cname!r} must start with {PROJECT}-")
        if cname in DEPLOYMENT_NAMES:
            problems.append(f"service {svc_name}: container_name {cname!r} belongs to the deployment")
        if (svc.get("labels") or {}).get("com.kato.livetest") != "true":
            problems.append(f"service {svc_name}: missing label com.kato.livetest=true")
        if "build" in svc:
            problems.append(f"service {svc_name}: must not build (stack.sh builds images)")
        for port in svc.get("ports") or []:
            host_ip = port.get("host_ip")
            published = int(port.get("published") or 0)
            if host_ip != "127.0.0.1":
                problems.append(f"service {svc_name}: port {published} bound to {host_ip!r}, not 127.0.0.1")
            if published in FORBIDDEN_PORTS:
                problems.append(f"service {svc_name}: host port {published} is a deployment port")
        for net in (svc.get("networks") or {}):
            if net != "livetest":
                problems.append(f"service {svc_name}: joins network {net!r}")
    for key, net in (config.get("networks") or {}).items():
        name = net.get("name", "")
        if not name.startswith(PROJECT):
            problems.append(f"network {key}: name {name!r} must start with {PROJECT}")
        if net.get("external"):
            problems.append(f"network {key}: external networks are not allowed")
        for pool in ((net.get("ipam") or {}).get("config") or []):
            subnet = pool.get("subnet")
            if subnet and ipaddress.ip_network(subnet).overlaps(DEPLOYMENT_SUBNET):
                problems.append(f"network {key}: subnet {subnet} overlaps the deployment's {DEPLOYMENT_SUBNET}")
    for key, vol in (config.get("volumes") or {}).items():
        name = vol.get("name", "")
        if not name.startswith(f"{PROJECT}_"):
            problems.append(f"volume {key}: name {name!r} must start with {PROJECT}_")
        if vol.get("external"):
            problems.append(f"volume {key}: external volumes are not allowed")
    return problems


def _docker_ps() -> list[tuple[str, str, str]]:
    """(name, ports, compose project) for every running container."""
    try:
        out = subprocess.run(
            ["docker", "ps", "--format",
             '{{.Names}}\t{{.Ports}}\t{{.Label "com.docker.compose.project"}}'],
            capture_output=True, text=True, timeout=20, check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        while len(parts) < 3:
            parts.append("")
        rows.append((parts[0], parts[1], parts[2]))
    return rows


def _published_ports(ports_field: str) -> set[int]:
    """Host ports from a `docker ps` Ports field like '127.0.0.1:6379->6379/tcp'."""
    found = set()
    for chunk in ports_field.split(","):
        chunk = chunk.strip()
        if "->" not in chunk:
            continue
        host = chunk.split("->", 1)[0]
        port = host.rsplit(":", 1)[-1]
        if "-" in port:
            lo, hi = port.split("-", 1)
            if lo.isdigit() and hi.isdigit():
                found.update(range(int(lo), int(hi) + 1))
        elif port.isdigit():
            found.add(int(port))
    return found


def deployment_ports() -> set[int]:
    ports = set()
    for _name, ports_field, project in _docker_ps():
        if project == DEPLOYMENT_PROJECT:
            ports |= _published_ports(ports_field)
    return ports


def _target_ports() -> list[tuple[str, int]]:
    targets = []
    for var in TARGET_URL_VARS:
        value = os.environ.get(var)
        if not value:
            continue
        parsed = urlparse(value)
        port = parsed.port
        if port is None:
            port = {"http": 80, "https": 443, "redis": 6379, "rediss": 6379}.get(parsed.scheme)
        if port is not None:
            targets.append((var, port))
    for var in TARGET_PORT_VARS:
        value = os.environ.get(var)
        if value and value.isdigit():
            targets.append((var, int(value)))
    return targets


def check_targets() -> list[str]:
    problems = []
    blocked = FORBIDDEN_PORTS | deployment_ports()
    for var, port in _target_ports():
        if port in blocked:
            problems.append(f"{var} targets port {port}, which belongs to the deployment stack")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    cmd = argv[1]
    if cmd == "lint-compose":
        return _fail(lint_compose(json.load(sys.stdin)))
    if cmd == "check-targets":
        return _fail(check_targets())
    if cmd == "deployment-ports":
        print(" ".join(str(p) for p in sorted(deployment_ports())))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
