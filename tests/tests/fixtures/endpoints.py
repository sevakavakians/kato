"""One place that says where the tests' KATO server and stores are.

Every test helper that talks to KATO, Redis, ClickHouse or Qdrant should get
its address from here, so one set of environment variables moves the whole
suite to another stack:

    KATO_BASE_URL             KATO HTTP API           default http://localhost:8000
    KATO_TEST_REDIS_URL       Redis (admin identity)  default redis://localhost:6379/0
    KATO_TEST_CLICKHOUSE_URL  ClickHouse HTTP         default http://localhost:8123
    QDRANT_URL                Qdrant REST             default http://localhost:6333

`tests/livestack/stack.sh env` exports these for the isolated live-test stack.
The defaults keep the suite's historical behaviour (the services on localhost's
standard ports) when nothing is set. Credentials may be embedded in the URLs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

DEFAULT_KATO_BASE_URL = "http://localhost:8000"
DEFAULT_REDIS_URL = "redis://localhost:6379/0"
DEFAULT_CLICKHOUSE_URL = "http://localhost:8123"
DEFAULT_QDRANT_URL = "http://localhost:6333"


@dataclass(frozen=True)
class Endpoints:
    target: str
    kato_base_url: str
    redis_url: str
    clickhouse_url: str
    qdrant_url: str

    @property
    def clickhouse_host(self) -> str:
        return urlparse(self.clickhouse_url).hostname or "localhost"

    @property
    def clickhouse_port(self) -> int:
        return urlparse(self.clickhouse_url).port or 8123

    @property
    def clickhouse_user(self) -> str:
        return urlparse(self.clickhouse_url).username or "default"

    @property
    def clickhouse_password(self) -> str:
        return urlparse(self.clickhouse_url).password or ""

    @property
    def clickhouse_base(self) -> str:
        """The ClickHouse URL without credentials, for requests' `auth=`."""
        p = urlparse(self.clickhouse_url)
        return f"{p.scheme}://{p.hostname}:{self.clickhouse_port}"

    @property
    def clickhouse_auth(self) -> tuple[str, str] | None:
        p = urlparse(self.clickhouse_url)
        if p.username is None:
            return None
        return (p.username, p.password or "")


def _clickhouse_url_from_env() -> str:
    url = os.environ.get("KATO_TEST_CLICKHOUSE_URL")
    if url:
        return url
    # Older variables some tests read.
    host = os.environ.get("KATO_TEST_CLICKHOUSE_HOST") or os.environ.get("CLICKHOUSE_HOST")
    port = os.environ.get("KATO_TEST_CLICKHOUSE_PORT") or os.environ.get("CLICKHOUSE_PORT")
    if host or port:
        return f"http://{host or 'localhost'}:{port or 8123}"
    return DEFAULT_CLICKHOUSE_URL


def _redis_url_from_env() -> str:
    url = os.environ.get("KATO_TEST_REDIS_URL")
    if url:
        return url
    host = os.environ.get("REDIS_HOST")
    port = os.environ.get("REDIS_PORT")
    if host or port:
        return f"redis://{host or 'localhost'}:{port or 6379}/0"
    return DEFAULT_REDIS_URL


def get_endpoints() -> Endpoints:
    return Endpoints(
        target=os.environ.get("KATO_TEST_TARGET", "default"),
        kato_base_url=os.environ.get("KATO_BASE_URL", DEFAULT_KATO_BASE_URL).rstrip("/"),
        redis_url=_redis_url_from_env(),
        clickhouse_url=_clickhouse_url_from_env(),
        qdrant_url=os.environ.get("QDRANT_URL", DEFAULT_QDRANT_URL).rstrip("/"),
    )


def kato_base_url() -> str:
    return get_endpoints().kato_base_url


def redis_client(decode_responses: bool = True, **kwargs: Any):
    """A synchronous Redis client for the test target (admin identity)."""
    import redis

    return redis.Redis.from_url(get_endpoints().redis_url, decode_responses=decode_responses, **kwargs)


def clickhouse_client(**kwargs: Any):
    """A clickhouse-connect client for the test target (admin identity)."""
    import clickhouse_connect

    ep = get_endpoints()
    return clickhouse_connect.get_client(
        host=ep.clickhouse_host,
        port=ep.clickhouse_port,
        username=ep.clickhouse_user,
        password=ep.clickhouse_password,
        database=kwargs.pop("database", "kato"),
        autogenerate_session_id=False,
        **kwargs,
    )


def _param_text(value: Any) -> Any:
    """A query parameter in ClickHouse's text format: lists become array
    literals (['a','b']); other values pass through."""
    if isinstance(value, (list, tuple)):
        def quote(item: Any) -> str:
            if isinstance(item, str):
                return "'" + item.replace("\\", "\\\\").replace("'", "\\'") + "'"
            return str(item)
        return "[" + ",".join(quote(item) for item in value) + "]"
    return value


def clickhouse_http(sql: str, params: dict | None = None, timeout: float = 30.0) -> str:
    """Run SQL over ClickHouse's HTTP interface and return the response body.

    Parameters bind as {name:Type} placeholders (passed as param_<name>), never
    by string formatting. Raises RuntimeError with ClickHouse's message on error.
    """
    import requests

    ep = get_endpoints()
    query_params = {f"param_{k}": _param_text(v) for k, v in (params or {}).items()}
    resp = requests.post(
        ep.clickhouse_base + "/",
        params=query_params,
        data=sql.encode(),
        auth=ep.clickhouse_auth,
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"ClickHouse error {resp.status_code}: {resp.text.strip()[:500]}")
    return resp.text
