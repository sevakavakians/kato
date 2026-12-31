"""A 503 for a full Redis leaves the client's connection usable.

An observe that predicts writes its predictions to Redis. With Redis full that
failed as an ObservationError, which only the catch-all handler took: Starlette
sent the 503 and raised the error again, and uvicorn closed the connection with
no `Connection: close` in the answer. A client that keeps connections open then
lost its next request ("Remote end closed connection without response"), and
KATO's metrics counted the 503 as a 500.
"""

import json
import socket

import pytest
from fixtures.livestack import expect_fixed, new_node

pytestmark = [pytest.mark.live, pytest.mark.bug("CONNCLOSE")]


def _observe_raw(sock: socket.socket, url: str, word: str) -> tuple[str, dict]:
    """One observe on an open socket: its status line and headers, the body read."""
    path = "/sessions/" + url.split("/sessions/", 1)[1]
    body = json.dumps({"strings": [word]}).encode()
    sock.sendall(f"POST {path} HTTP/1.1\r\nHost: kato\r\nContent-Type: application/json\r\n"
                 f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(65536)
        if not chunk:
            return "closed without an answer", {}
        data += chunk
    head, _, rest = data.partition(b"\r\n\r\n")
    lines = head.decode().split("\r\n")
    headers = {k.lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
    while len(rest) < int(headers.get("content-length", 0)):
        rest += sock.recv(65536)
    return lines[0].split(" ", 1)[1], headers


def _stays_open(sock: socket.socket, seconds: float = 1.5) -> bool:
    """Whether the server leaves an idle connection open (it closes one after 5 s)."""
    sock.settimeout(seconds)
    try:
        return sock.recv(1) != b""
    except TimeoutError:
        return True
    finally:
        sock.settimeout(30)


def test_a_refused_observe_keeps_the_connection_and_is_counted_as_a_503(live_stack, faults):
    node = new_node("test_connclose")
    teacher = live_stack.session(node)
    for word in ("a", "b"):
        assert teacher.observe([word]).status_code == 200
    assert teacher.learn().status_code == 200
    predicting = live_stack.session(node)           # its observe of "a" predicts, and stores the predictions

    host, _, port = live_stack.base_url.removeprefix("http://").partition(":")
    with socket.create_connection((host, int(port)), timeout=30) as sock:
        with faults.redis_full():
            answer, headers = _observe_raw(sock, predicting.url("/observe"), "a")
            is_open = _stays_open(sock)
        assert answer.startswith("503"), answer
        expect_fixed("CONNCLOSE", is_open or headers.get("connection") == "close",
                     f"after `{answer}` the server closed the connection without saying so (headers {headers})")
        assert is_open, "KATO's own errors do not cost the client its connection"
        answer, _ = _observe_raw(sock, predicting.url("/observe"), "a")
        assert answer.startswith("200"), f"the next request on the same connection: {answer}"
