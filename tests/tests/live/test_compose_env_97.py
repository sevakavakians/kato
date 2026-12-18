"""Backlog item 97 (DECISION-084): the settings set in .env reach KATO through
both compose files.

docker-compose.yml and deployment/docker-compose.yml passed none of
MAX_PATTERN_LENGTH, STM_MODE, PERSISTENCE, RECALL_THRESHOLD, MAX_PREDICTIONS,
SORT_SYMBOLS, PROCESS_PREDICTIONS, INDEXER_TYPE, CONNECTION_POOL_SIZE,
KATO_USE_FAST_MATCHING, LOG_FORMAT, LOG_OUTPUT and ENVIRONMENT, and hard-coded
LOG_LEVEL, SESSION_TTL, SESSION_AUTO_EXTEND and REQUEST_TIMEOUT, so setting them
in .env did nothing.

Each compose file is rendered with `docker compose config` and a scratch env
file: it reads the files and starts nothing. Both files use the deployment's
container, network and volume names, so neither is ever started here. A KATO
variant on the isolated live-test stack is then started with exactly the
environment the rendered compose file gives KATO, and its behaviour is checked.

The compose files are not part of the image: the red run is this test in a
checkout of main.
"""

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
import requests
from fixtures.livestack import docker, expect_fixed, kato_variant, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("COMPOSE-97")]

BUG = "COMPOSE-97"
REPO = Path(__file__).resolve().parents[3]
COMPOSE_FILES = ("docker-compose.yml", "deployment/docker-compose.yml")

# A value for each setting the compose files must pass, none of them KATO's
# or the compose file's default.
SETTINGS = {
    "MAX_PATTERN_LENGTH": "3",
    "STM_MODE": "ROLLING",
    "PERSISTENCE": "7",
    "RECALL_THRESHOLD": "0.37",
    "MAX_PREDICTIONS": "17",
    "SORT_SYMBOLS": "false",
    "PROCESS_PREDICTIONS": "false",
    "INDEXER_TYPE": "VI",
    "CONNECTION_POOL_SIZE": "77",
    "KATO_USE_FAST_MATCHING": "false",
    "LOG_LEVEL": "DEBUG",
    "LOG_FORMAT": "json",
    "LOG_OUTPUT": "stdout",
    "ENVIRONMENT": "production",
    "SESSION_TTL": "1234",
    "SESSION_AUTO_EXTEND": "false",
    "REQUEST_TIMEOUT": "45.5",
}

# The compose files' own values, kept when .env does not set them.
COMPOSE_DEFAULTS = {
    "SERVICE_NAME": "kato",
    "LOG_LEVEL": "INFO",
    "SESSION_TTL": "3600",
    "SESSION_AUTO_EXTEND": "true",
    "REQUEST_TIMEOUT": "120.0",
}


def render(compose_file: str, env: dict[str, str], tmp_path: Path) -> dict[str, str | None]:
    """The kato service's environment as `docker compose config` resolves it.

    The scratch env file replaces the .env next to the compose file, and the
    command runs with no KATO variables in its own environment.
    """
    env_file = tmp_path / f"{compose_file.replace('/', '_')}.env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in env.items()))
    clean = {k: v for k, v in os.environ.items()
             if k in ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT", "TMPDIR")}
    result = subprocess.run(
        ["docker", "compose", "-p", "kato-livetest-render97", "-f", str(REPO / compose_file),
         "--env-file", str(env_file), "config", "--format", "json"],
        capture_output=True, text=True, timeout=60, env=clean, check=False)
    assert result.returncode == 0, result.stderr
    environment = json.loads(result.stdout)["services"]["kato"]["environment"]
    return {k: (None if v is None else str(v)) for k, v in environment.items()}


@pytest.mark.parametrize("compose_file", COMPOSE_FILES)
def test_each_env_setting_reaches_the_kato_container(compose_file, tmp_path):
    rendered = render(compose_file, SETTINGS, tmp_path)
    wrong = {k: rendered.get(k) for k, v in SETTINGS.items() if rendered.get(k) != v}
    expect_fixed(BUG, not wrong,
                 f"{compose_file} does not pass these .env settings to KATO "
                 f"(setting: what KATO gets instead): {wrong}")


@pytest.mark.parametrize("compose_file", COMPOSE_FILES)
def test_unset_settings_keep_the_compose_values_and_kato_defaults(compose_file, tmp_path):
    rendered = render(compose_file, {}, tmp_path)
    for key, value in COMPOSE_DEFAULTS.items():
        assert rendered.get(key) == value, f"{key}: {rendered.get(key)!r}, not {value!r}"
    passed_bare = [k for k in SETTINGS if k not in COMPOSE_DEFAULTS]
    set_anyway = {k: rendered[k] for k in passed_bare if rendered.get(k) is not None}
    assert not set_anyway, f"set although .env does not set them: {set_anyway}"


@pytest.mark.parametrize("compose_file", COMPOSE_FILES)
def test_service_name_and_store_addresses_stay_fixed(compose_file, tmp_path):
    rendered = render(compose_file, {"SERVICE_NAME": "other", "CLICKHOUSE_HOST": "elsewhere",
                                     "QDRANT_HOST": "elsewhere", "REDIS_URL": "redis://elsewhere:6379"},
                      tmp_path)
    assert rendered.get("SERVICE_NAME") == "kato"
    assert rendered.get("CLICKHOUSE_HOST") == "clickhouse"
    assert rendered.get("QDRANT_HOST") == "qdrant"
    assert rendered.get("REDIS_URL") == "redis://redis:6379"


# -- KATO started with what the compose file gives it -------------------------------

@pytest.fixture(scope="module")
def composed_kato(tmp_path_factory):
    rendered = render("deployment/docker-compose.yml", SETTINGS, tmp_path_factory.mktemp("render"))
    # Exactly what the compose file gives KATO for these settings; the store
    # addresses stay the live-test stack's.
    env = {k: rendered[k] for k in SETTINGS if rendered.get(k) is not None}
    with kato_variant("compose-97", **env) as url:
        yield url, env


def test_kato_applies_the_settings_from_env(composed_kato):
    url, env = composed_kato
    created = requests.post(f"{url}/sessions", json={"node_id": new_node("test_compose97")}, timeout=30)
    assert created.status_code == 200, created.text
    body = created.json()
    config = body.get("session_config") or {}
    seen = {
        "MAX_PATTERN_LENGTH": config.get("max_pattern_length"),
        "STM_MODE": config.get("stm_mode"),
        "PERSISTENCE": config.get("persistence"),
        "RECALL_THRESHOLD": config.get("recall_threshold"),
        "MAX_PREDICTIONS": config.get("max_predictions"),
        "SORT_SYMBOLS": config.get("sort_symbols"),
        "PROCESS_PREDICTIONS": config.get("process_predictions"),
        "SESSION_TTL": body.get("ttl_seconds"),
    }
    expected = {"MAX_PATTERN_LENGTH": 3, "STM_MODE": "ROLLING", "PERSISTENCE": 7,
                "RECALL_THRESHOLD": 0.37, "MAX_PREDICTIONS": 17, "SORT_SYMBOLS": False,
                "PROCESS_PREDICTIONS": False,
                "SESSION_TTL": 1234}
    wrong = {k: seen[k] for k in expected if seen[k] != expected[k]}
    expect_fixed(BUG, not wrong,
                 f"a KATO given what the compose file passes ({sorted(env)}) does not apply these "
                 f".env settings (setting: what the session got): {wrong}")


def test_kato_auto_learns_at_the_max_pattern_length_from_env(composed_kato):
    url, _ = composed_kato
    node = new_node("test_compose97")
    sid = requests.post(f"{url}/sessions", json={"node_id": node}, timeout=30).json()["session_id"]
    for symbol in ("c97a", "c97b", "c97c"):
        observed = requests.post(f"{url}/sessions/{sid}/observe",
                                 json={"strings": [symbol], "vectors": [], "emotives": {}}, timeout=30)
        assert observed.status_code == 200, observed.text
    count = requests.get(f"{url}/patterns/count", params={"node_id": node}, timeout=30).json()
    learned = count.get("pattern_count")
    expect_fixed(BUG, learned == 1,
                 f"3 observations with MAX_PATTERN_LENGTH=3 in .env learned {learned} patterns: {count}")


def test_kato_logs_at_the_level_and_format_from_env(composed_kato):
    url, _ = composed_kato
    requests.get(f"{url}/health", timeout=10)
    time.sleep(1)
    logs = docker("logs", "--tail", "200", "kato-livetest-var-compose-97", check=False)
    lines = (logs.stdout + logs.stderr).splitlines()
    debug_json = [line for line in lines
                  if line.startswith("{") and '"DEBUG"' in line]
    expect_fixed(BUG, bool(debug_json),
                 "LOG_LEVEL=DEBUG and LOG_FORMAT=json in .env, yet KATO logged no JSON DEBUG line; "
                 f"last lines: {lines[-5:]}")
