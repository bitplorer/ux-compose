"""Integration: a page works through serve dev under each name of this machine.

Real sockets: a FastAPI worker with a real Channel behind the real
``make_origin_asgi``. The worker compares ``Origin`` with ``Host``, so it needs
the browser's ``Host``, and origin answers only for names that are ours.
"""
from __future__ import annotations

import asyncio
import socket
import threading
import time
from contextlib import contextmanager

import httpx
import pytest

uvicorn = pytest.importorskip("uvicorn")
websockets = pytest.importorskip("websockets")
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import StreamingResponse
from starlette.responses import PlainTextResponse
from ux_channel import Channel, ChannelConfig
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from ux_compose.cli.serve_dev import make_origin_asgi

NAMES = ["127.0.0.1", "localhost", "shop.localhost", "192.168.1.20", "[::1]", "mypc.local"]
FOREIGN = [
    "shop.example", "localhost.example", "127.0.0.1.example", "notlocalhost", "2130706433", "127.1",
    "mypc.local.example", "x.mypc.local", "a@localhost", "localhost/x", "[::1].example",
]  # fmt: skip


@contextmanager
def _serve(app):
    with socket.create_server(("127.0.0.1", 0)) as sock:
        server = uvicorn.Server(uvicorn.Config(app, log_level="critical"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        deadline = time.monotonic() + 30
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        try:
            yield sock.getsockname()[1]
        finally:
            server.should_exit = True
            thread.join(10)


class Site:
    def __init__(self):
        self.reached: list[str] = []
        self.more = threading.Event()  # the event stream sends its second event
        self.gone = threading.Event()  # the event stream has lost its reader
        app = FastAPI()
        config = ChannelConfig.production("k" * 48, allow_memory_stores=True)
        self.channel = Channel.boot(app, config=config)
        self.channel.registry.register("Ping", lambda: None)

        @app.post("/form")
        async def form(request: Request):
            return PlainTextResponse((await request.body()).decode())

        @app.get("/seen")
        def seen(request: Request):
            names = ("host", "x-forwarded-for", "x-forwarded-host", "x-real-ip", "forwarded")
            return {"url": str(request.url), "client": request.client.host} | {
                name: request.headers.getlist(name) for name in names
            }

        @app.get("/events")
        def events():
            async def lines():
                try:
                    yield "data: one\n\n"
                    while not self.more.is_set():
                        await asyncio.sleep(0.01)
                    yield "data: two\n\n"
                    await asyncio.Event().wait()
                finally:
                    self.gone.set()

            return StreamingResponse(lines(), media_type="text/event-stream")

        @app.websocket("/echo")
        async def echo(ws: WebSocket):
            await ws.accept()
            await ws.send_json([ws.headers.getlist("host"), ws.headers.get("origin")])
            await ws.close()

        async def worker(scope, receive, send):
            if scope["type"] != "lifespan":
                self.reached.append(scope["path"])
            await app(scope, receive, send)

        self.worker = worker


@pytest.fixture(scope="module")
def running():
    site = Site()
    with _serve(site.worker) as worker:
        url = f"http://127.0.0.1:{worker}"
        with _serve(make_origin_asgi(ui_url=url, channel_url=url, hosts=["mypc.local"])) as port:
            site.port, site.worker_url = port, url
            yield site


@pytest.fixture
def site(running):
    running.reached.clear()
    running.more.clear()
    running.gone.clear()
    return running


def _ask(site, method, path, host, **kwargs):
    headers = {"host": host, **kwargs.pop("headers", {})}
    return httpx.request(method, f"http://127.0.0.1:{site.port}{path}", headers=headers, timeout=10, **kwargs)


def _click(site, host, origin):
    body = {"action": "Ping", "cap": site.channel.registry.mint("Ping", {})}
    return _ask(site, "POST", "/ux-channel/action", host, json=body, headers={"origin": origin, "x-channel": "1"})


@pytest.mark.parametrize("name", NAMES)
def test_a_click_works_under_each_name(site, name):
    host = f"{name}:{site.port}"
    assert _click(site, host, f"http://{host}").status_code == 200
    assert _click(site, host, "http://shop.example").status_code == 403


@pytest.mark.parametrize("name", ["127.0.0.1", "localhost", "shop.localhost", "[::1]"])
def test_a_form_from_another_port_is_refused(site, name):
    """The browser names the port only in ``Origin`` and says ``same-site``, on plain http for these names."""
    host = f"{name}:{site.port}"

    def post(origin, fetch_site):
        form = {"action": "Ping", "cap": site.channel.registry.mint("Ping", {})}
        headers = {"origin": origin, "sec-fetch-site": fetch_site}
        return _ask(site, "POST", "/ux-channel/action", host, data=form, headers=headers).status_code

    assert post(f"http://{host}", "same-origin") == 200
    assert post(f"http://{name}:1", "same-site") == 403


@pytest.mark.parametrize("name", NAMES)
def test_the_worker_sees_the_address_the_browser_used(site, name):
    host = f"{name}:{site.port}"
    assert _ask(site, "GET", "/seen", host).json()["url"] == f"http://{host}/seen"
    assert _ask(site, "POST", "/form", host, data={"a": "1"}).text == "a=1"
    # FastAPI's own redirect is an absolute URL, built from Host.
    assert _ask(site, "GET", "/seen/", host).headers["location"] == f"http://{host}/seen"


@pytest.mark.parametrize("name", NAMES)
def test_the_websocket_worker_gets_the_same_host(site, name):
    host = f"{name}:{site.port}"
    with socket.create_connection(("127.0.0.1", site.port)) as sock:
        with connect(f"ws://{host}/echo", sock=sock, origin=f"http://{host}") as ws:
            assert ws.recv(timeout=5) == f'[["{host}"],"http://{host}"]'


@pytest.mark.parametrize("name", NAMES)
def test_events_arrive_while_the_stream_is_open(site, name, monkeypatch):
    real = httpx.AsyncClient

    class Impatient(real):
        def __init__(self, **kwargs):
            super().__init__(**{**kwargs, "timeout": 1})

    monkeypatch.setattr(httpx, "AsyncClient", Impatient)
    url = f"http://127.0.0.1:{site.port}/events"
    with httpx.stream("GET", url, headers={"host": f"{name}:{site.port}"}, timeout=10) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        pieces = r.iter_text()
        assert next(pieces) == "data: one\n\n"
        if name == "localhost":
            time.sleep(1.5)  # longer than a page may take
        site.more.set()
        assert next(pieces) == "data: two\n\n"
    assert site.gone.wait(5)  # a closed tab ends the worker's stream too


@pytest.mark.parametrize("name", FOREIGN)
@pytest.mark.parametrize("path", ["/seen", "/ux-channel/health", "/__uxcompose/hmr", "/__uxcompose/worker"])
def test_another_name_never_reaches_a_worker(site, name, path):
    for host in (name, f"{name}:{site.port}"):
        r = _ask(site, "GET", path, host)
        assert (r.status_code, r.text.count("\n")) == (403, 0)
        assert _click(site, host, f"http://{host}").status_code == 403
    assert site.reached == []


def test_the_refusal_says_what_to_add(site):
    assert _ask(site, "GET", "/", "dev.shop.example").text == (
        "uxcompose: serve dev does not answer for dev.shop.example. "
        "If that name is yours, add: --allow-host dev.shop.example"
    )


@pytest.mark.parametrize("path", ["/echo", "/ux-channel/ws", "/__uxcompose/hmr"])
def test_a_websocket_for_another_name_never_reaches_a_worker(site, path):
    host = f"shop.example:{site.port}"
    with socket.create_connection(("127.0.0.1", site.port)) as sock:
        with pytest.raises(InvalidStatus) as refused:
            connect(f"ws://{host}{path}", sock=sock, origin=f"http://{host}")
    assert refused.value.response.status_code == 403
    assert site.reached == []


@pytest.mark.parametrize("lines", ["", "Host: localhost\r\nHost: shop.example\r\n", "Host: \r\n"])
def test_a_request_needs_one_host(site, lines):
    with socket.create_connection(("127.0.0.1", site.port), timeout=10) as conn:
        conn.sendall(f"GET /seen HTTP/1.1\r\n{lines}Connection: close\r\n\r\n".encode())
        assert conn.recv(65536).split()[1] in (b"400", b"403")
    assert site.reached == []


def test_forwarded_headers_are_origins_own(site):
    """A tunnel on this machine names its visitor; uvicorn believes only that peer."""
    sent = {
        "x-forwarded-for": "203.0.113.9",
        "x-forwarded-host": "shop.example",
        "x-real-ip": "203.0.113.9",
        "forwarded": "for=203.0.113.9",
    }
    seen = _ask(site, "GET", "/seen", "localhost", headers=sent).json()
    assert (seen["client"], seen["x-forwarded-for"]) == ("203.0.113.9", ["203.0.113.9"])
    assert seen["x-forwarded-host"] == seen["x-real-ip"] == seen["forwarded"] == []


def test_a_device_on_the_network_cannot_choose_its_address(site):
    origin = make_origin_asgi(ui_url=site.worker_url, channel_url=site.worker_url)
    device = httpx.ASGITransport(origin, client=("192.168.1.30", 5))

    async def ask():
        async with httpx.AsyncClient(transport=device, base_url="http://192.168.1.20") as phone:
            return (await phone.get("/seen", headers={"x-forwarded-for": "203.0.113.9"})).json()

    assert asyncio.run(ask())["client"] == "192.168.1.30"
