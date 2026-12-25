"""Integration: the serve dev origin keeps repeated HTTP headers apart.

A fake worker under uvicorn sets two cookies and echoes a repeated
request header. The origin is the real ``make_origin_asgi``. httpx used
to join the two ``Set-Cookie`` headers with ", " (a cookie ``Expires``
has a comma), and a dict kept only one of two request headers.
"""
from __future__ import annotations

import asyncio
import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

uvicorn = pytest.importorskip("uvicorn")
from starlette.testclient import TestClient

from tests.asgi_http import asgi_http
from ux_compose.cli.serve_dev import make_origin_asgi

COOKIES = [
    b"a=1; Path=/; Expires=Wed, 21 Oct 2099 07:28:00 GMT",
    b"b=2; Path=/; HttpOnly",
]


async def worker(scope, receive, send):
    if scope["path"].startswith("/raw/"):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": scope["raw_path"]})
        return
    if scope["path"] == "/redirect":
        own = b"http://" + dict(scope["headers"])[b"host"]
        location = scope["query_string"].replace(b"OWN", own).replace(b"EURO", "\u20ac".encode())
        await send({"type": "http.response.start", "status": 302, "headers": [(b"location", location)]})
        await send({"type": "http.response.body", "body": b""})
        return
    if scope["path"] == "/hop":
        # Report the hop-by-hop headers that reached us; reply chunked, with keep-alive.
        names = [k for k, _ in scope["headers"]]
        host = dict(scope["headers"])[b"host"]
        body = b"%s %d" % (host, names.count(b"content-length"))
        headers = [(b"content-type", b"text/plain"), (b"keep-alive", b"timeout=5")]
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": body[:3], "more_body": True})
        await send({"type": "http.response.body", "body": body[3:]})
        return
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


def test_hop_by_hop_headers_stop_at_the_origin(worker_url):
    """Content-Length plus a worker's Transfer-Encoding is the request-smuggling
    shape; the client's Host would also misaddress the worker."""
    origin = make_origin_asgi(ui_url=worker_url, channel_url=worker_url)
    with TestClient(origin) as client:
        r = client.post("/hop", content=b"hello", headers={"keep-alive": "timeout=9"})
    assert r.status_code == 200
    # Request side: the worker sees its own host and one content-length.
    assert r.text == f"{worker_url.removeprefix('http://')} 1"
    # Response side: the worker's chunked framing and keep-alive stay behind.
    assert "transfer-encoding" not in r.headers
    assert "keep-alive" not in r.headers
    assert r.headers.get_list("content-length") == [str(len(r.content))]


@pytest.mark.parametrize("path", ["/raw/%2561dmin", "/raw/a%2Fb", "/raw/a%3Fb", "/raw/100%25", "/raw/a+b", "/raw/%FF"])
def test_the_worker_gets_the_path_as_the_browser_sent_it(worker_url, path):
    origin = make_origin_asgi(ui_url=worker_url, channel_url=worker_url)
    with TestClient(origin) as client:
        assert client.get(path).text == path


def test_an_encoded_leading_slash_cannot_name_another_host(worker_url):
    """``GET %2F@host/x`` must not turn ``http://worker`` into ``http://worker%2F@host/x``."""
    origin = make_origin_asgi(ui_url=worker_url, channel_url=worker_url)

    async def server(scope, receive, send):
        await origin({**scope, "raw_path": b"%2F@127.0.0.1:1/x"}, receive, send)

    assert asgi_http(server, "/@127.0.0.1:1/x")[0] == 200


@pytest.mark.parametrize(
    ("sent", "location"),
    [
        ("OWN/a", b"http://testserver/a"),
        ("OWN/EURO", "http://testserver/\u20ac".encode()),
        ("OWN", b"http://testserver"),
        ("OWN?q=1", b"http://testserver?q=1"),
        ("/a?next=OWN/b", None),
        ("OWN0/a", None),
        ("OWN@other.example/", None),
        ("http://other.example/EURO", "http://other.example/\u20ac".encode()),
    ],
)
def test_a_redirect_to_the_worker_goes_to_the_origin(worker_url, sent, location):
    origin = make_origin_asgi(ui_url=worker_url, channel_url=worker_url)

    async def ask():  # not TestClient: that refuses a header that is not ASCII
        async with httpx.AsyncClient(transport=httpx.ASGITransport(origin), base_url="http://testserver") as client:
            return await client.get(f"/redirect?{sent}")

    r = asyncio.run(ask())
    assert r.status_code == 302
    assert dict(r.headers.raw)[b"location"] == (location or sent.replace("OWN", worker_url).encode())
