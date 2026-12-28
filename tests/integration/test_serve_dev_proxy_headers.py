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
    origin = make_origin_asgi(ui_url=worker_url, channel_url=worker_url, hosts=["testserver"])
    with TestClient(origin) as client:
        r = client.get("/hello", headers=[("x-dup", "one"), ("x-dup", "two")])
    assert r.status_code == 200
    assert r.text == "one|two"
    assert [c.encode() for c in r.headers.get_list("set-cookie")] == COOKIES


def test_hop_by_hop_headers_stop_at_the_origin(worker_url):
    """Content-Length plus a worker's Transfer-Encoding is the request-smuggling
    shape. The client's Host is no hop header: the worker compares Origin with it."""
    origin = make_origin_asgi(ui_url=worker_url, channel_url=worker_url, hosts=["testserver"])
    with TestClient(origin) as client:
        r = client.post("/hop", content=b"hello", headers={"keep-alive": "timeout=9"})
    assert r.status_code == 200
    # Request side: the worker sees the client's host and one content-length.
    assert r.text == "testserver 1"
    # Response side: the worker's chunked framing and keep-alive stay behind.
    assert "transfer-encoding" not in r.headers
    assert "keep-alive" not in r.headers
    assert r.headers.get_list("content-length") == [str(len(r.content))]


@pytest.mark.parametrize("path", ["/raw/%2561dmin", "/raw/a%2Fb", "/raw/a%3Fb", "/raw/100%25", "/raw/a+b", "/raw/%FF"])
def test_the_worker_gets_the_path_as_the_browser_sent_it(worker_url, path):
    origin = make_origin_asgi(ui_url=worker_url, channel_url=worker_url, hosts=["testserver"])
    with TestClient(origin) as client:
        assert client.get(path).text == path


def test_an_encoded_leading_slash_cannot_name_another_host(worker_url):
    """``GET %2F@host/x`` must not turn ``http://worker`` into ``http://worker%2F@host/x``."""
    origin = make_origin_asgi(ui_url=worker_url, channel_url=worker_url, hosts=["test"])

    async def server(scope, receive, send):
        await origin({**scope, "raw_path": b"%2F@127.0.0.1:1/x"}, receive, send)

    assert asgi_http(server, "/@127.0.0.1:1/x")[0] == 200


def _refuse_connects(monkeypatch, times: float) -> list:
    """The next ``times`` connects of the origin are refused, as while the worker restarts."""
    import anyio

    real, refused = anyio.connect_tcp, []

    async def connect_tcp(*args, **kwargs):
        if len(refused) < times:
            refused.append(args)
            raise ConnectionRefusedError("restarting")
        return await real(*args, **kwargs)

    monkeypatch.setattr(anyio, "connect_tcp", connect_tcp)
    return refused


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_request_waits_for_a_restarting_worker(worker_url, monkeypatch, method):
    refused = _refuse_connects(monkeypatch, 2)
    origin = make_origin_asgi(ui_url=worker_url, channel_url=worker_url, hosts=["testserver"])
    with TestClient(origin) as client:
        r = client.request(method, "/hello", headers={"x-dup": "one"})
    assert (r.status_code, r.text) == (200, "one")
    assert len(refused) == 2


def test_a_worker_that_stays_away_is_a_503(monkeypatch):
    _refuse_connects(monkeypatch, float("inf"))
    origin = make_origin_asgi(ui_url="http://127.0.0.1:1", channel_url="http://127.0.0.1:1", hosts=["testserver"])
    with TestClient(origin) as client:
        page, post = client.get("/hello"), client.post("/ux-channel/action")
    assert [r.status_code for r in (page, post)] == [503, 503]
    assert [r.headers["retry-after"] for r in (page, post)] == ["1", "1"]
    assert '<meta http-equiv="refresh"' in page.text and "the ui worker" in page.text
    assert "refresh" not in post.text and "the channel worker" in post.text
    assert "look at the terminal" in page.text


@pytest.mark.parametrize(("method", "status"), [("GET", 504), ("POST", 500)])
def test_a_request_that_takes_too_long_is_not_reloaded(monkeypatch, method, status):
    """The worker has it: a page that reloads itself would run it again and again."""

    async def too_slow(*args, **kwargs):
        raise httpx.ReadTimeout("")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", too_slow)
    with TestClient(make_origin_asgi(ui_url="http://ui", channel_url="http://ui", hosts=["testserver"])) as client:
        r = client.request(method, "/hello")
    assert r.status_code == status
    # First: ux-channel.js shows only the start of the answer.
    assert r.text.startswith("The request may have run. ") is (method == "POST")
    assert "within 15 s" in r.text and "refresh" not in r.text and "retry-after" not in r.headers


@pytest.mark.parametrize(("method", "status"), [("GET", 503), ("HEAD", 503), ("POST", 500)])
def test_a_request_the_worker_dropped_is_not_sent_again(method, status):
    """ux-channel.js sends a POST again on 502, 503 and 504, and this one may have run."""
    got = []

    def drop(listener):
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            with conn:
                got.append(conn.recv(65536))

    with socket.create_server(("127.0.0.1", 0)) as listener:
        threading.Thread(target=drop, args=(listener,), daemon=True).start()
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        with TestClient(make_origin_asgi(ui_url=url, channel_url=url, hosts=["testserver"])) as client:
            assert client.request(method, "/hello").status_code == status
    assert len(got) == 1


@pytest.mark.parametrize(
    ("sent", "location"),
    [
        ("OWN/a", b"http://testserver/a"),
        ("OWN/EURO", "http://testserver/\u20ac".encode()),
        ("OWN?q=1", b"http://testserver?q=1"),
        ("/a?next=OWN/b", b"/a?next=http://testserver/b"),
        ("http://other.example/EURO", "http://other.example/\u20ac".encode()),
    ],
)
def test_a_redirect_the_worker_builds_from_its_host_goes_to_the_origin(worker_url, sent, location):
    origin = make_origin_asgi(ui_url=worker_url, channel_url=worker_url, hosts=["testserver"])

    async def ask():  # not TestClient: that refuses a header that is not ASCII
        async with httpx.AsyncClient(transport=httpx.ASGITransport(origin), base_url="http://testserver") as client:
            return await client.get(f"/redirect?{sent}")

    r = asyncio.run(ask())
    assert r.status_code == 302
    assert dict(r.headers.raw)[b"location"] == location
