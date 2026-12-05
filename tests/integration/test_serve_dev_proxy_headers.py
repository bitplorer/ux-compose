"""Integration: the serve dev origin keeps repeated HTTP headers apart.

A fake worker under uvicorn sets two cookies and echoes a repeated
request header. The origin is the real ``make_origin_asgi``. httpx used
to join the two ``Set-Cookie`` headers with ", " (a cookie ``Expires``
has a comma), and a dict kept only one of two request headers.
"""
from __future__ import annotations

import socket
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

uvicorn = pytest.importorskip("uvicorn")
from starlette.testclient import TestClient

from ux_compose.cli.serve_dev import make_origin_asgi

COOKIES = [
    b"a=1; Path=/; Expires=Wed, 21 Oct 2099 07:28:00 GMT",
    b"b=2; Path=/; HttpOnly",
]


async def worker(scope, receive, send):
    dup = b"|".join(v for k, v in scope["headers"] if k == b"x-dup")
    headers = [(b"content-type", b"text/plain")] + [(b"set-cookie", c) for c in COOKIES]
    await send({"type": "http.response.start", "status": 200, "headers": headers})
    await send({"type": "http.response.body", "body": dup})


@pytest.fixture
def worker_url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(worker, host="127.0.0.1", port=port, lifespan="off", log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(5)


def test_repeated_headers_pass_through_the_origin(worker_url):
    origin = make_origin_asgi(ui_url=worker_url, channel_url=worker_url)
    with TestClient(origin) as client:
        r = client.get("/hello", headers=[("x-dup", "one"), ("x-dup", "two")])
    assert r.status_code == 200
    assert r.text == "one|two"
    assert [c.encode() for c in r.headers.get_list("set-cookie")] == COOKIES
