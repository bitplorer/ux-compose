"""A page answers only for the exact ``scope["path"]`` a middleware saw (#171).

Any other request is a redirect to the same host, or refused. The requests go
over a raw socket, because no HTTP client sends most of these targets.
"""
from __future__ import annotations

import json
import socket
import threading
import time
from contextlib import contextmanager
from urllib.parse import unquote, urljoin, urlsplit

import pytest
import uvicorn
from starlette.routing import compile_path

from ux_compose.build import build
from ux_compose.cli.serve_dev import make_origin_asgi

# Each page answers with the path it stands for: file -> (class, render arguments, path).
PAGES = {
    "index": ("Index", "", "'/'"),
    "admin": ("Admin", "", "'/admin'"),
    "item/[id]": ("Id", "id", "'/item/' + id"),
    "team/[t]/edit": ("Edit", "t", "f'/team/{t}/edit'"),
    "[a]/[b]/[c]/deep": ("Deep", "a, b, c", "f'/{a}/{b}/{c}/deep'"),
}
SERVED = ["/", "/admin", "/%61dmin", "/item/{id}", "/item/%7Bid%7D", "/item/100%2525", "/team/1/edit"]
REFUSED = [
    "admin", "%61dmin", "admin/", "/%2561dmin", "//admin", "/ADMIN", "*", "//", "///", "//evil.example/", "//evil.example/%2e%2e/", "http://evil.example/admin",
    "/item/", "/team//edit", "@evil.example/admin", "%2F@evil.example/",
]  # fmt: skip
# FastAPI redirects "" to "/"; the dev origin resolves dots and refuses a newline itself.
RULE_ONLY = ["/item/a%0D%0AX:1/", "?q=1", "/./admin", "/x/../admin", "%2Fadmin"]
REDIRECTED = [
    "/admin/", "/admin//", "/admin%2F", "/%61dmin/", "/team/1/edit/", "/item/%5Cevil/", "/item/100%25/",
    "/%5Cevil.example/x/y/deep/",
    "/admin/?next=%2Fa&b=1", "/team/1/edit/?q", "/item/a+b/?q=//evil.example/",
]  # fmt: skip


@contextmanager
def _serve(app):
    with socket.create_server(("127.0.0.1", 0)) as sock:
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="critical"))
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


def _raw(port: int, method: str, target: str) -> tuple[int, str, bytes]:
    """(status, Location, body)"""
    with socket.create_connection(("127.0.0.1", port), timeout=30) as conn:
        conn.sendall(f"{method} {target} HTTP/1.1\r\nHost: good.example\r\nConnection: close\r\n\r\n".encode())
        reply = b"".join(iter(lambda: conn.recv(65536), b""))
    head, _, body = reply.partition(b"\r\n\r\n")
    status, *lines = head.decode("latin-1").split("\r\n")
    headers = {name.lower(): value.strip() for name, _, value in (line.partition(":") for line in lines)}
    return int(status.split()[1]), headers.get("location", ""), body


# With a Channel, host="asgi" serves its pages behind a FastAPI app.
@pytest.fixture(scope="module", params=["fastapi", "asgi", "asgi-channel"])
def app(request, tmp_path_factory):
    """(app, paths its outermost middleware saw, host name)"""
    routes = tmp_path_factory.mktemp(request.param) / "exactapp" / "routes"
    for stem, (name, args, path) in PAGES.items():
        file = routes / f"{stem}.py"
        file.parent.mkdir(parents=True, exist_ok=True)
        source = f"class {name}:\n    def render(self, {args}):\n        return {{'path': {path}}}\n"
        file.write_text(source, encoding="utf-8")
    host, _, channel = request.param.partition("-")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
        patch.delenv("REDIS_URL", raising=False)
        inner = build(routes.parent, host=host, live=channel or "null").asgi
    seen: list[str] = []

    async def middleware(scope, receive, send):
        seen.append(scope["path"])
        await inner(scope, receive, send)

    return middleware, seen, request.param


@pytest.fixture(scope="module", params=["direct", "serve dev"])
def port(request, app):
    with _serve(app[0]) as worker:
        if request.param == "direct":
            yield worker
            return
        url = f"http://127.0.0.1:{worker}"
        with _serve(make_origin_asgi(ui_url=url, channel_url=url, hosts=["good.example"])) as origin:
            yield origin


def _status(port: int, seen: list[str], method: str, target: str) -> int:
    seen.clear()
    status, location, body = _raw(port, method, target)
    if status == 200:
        assert [json.loads(body)["path"]] == seen
    elif status == 307:
        # A browser reads "\" as "/".
        to = urlsplit(urljoin("http://good.example/", location.replace("\\", "/")))
        assert (to.scheme, to.netloc) == ("http", "good.example"), location
        asked = seen[0] if seen else unquote(target.partition("?")[0])  # the dev origin may answer itself
        assert unquote(urlsplit(location).path).rstrip("/") == asked.rstrip("/")
        assert to.query == target.partition("?")[2]
    else:
        assert status in (400, 404), status
    return status


@pytest.mark.parametrize("target", SERVED)
def test_the_exact_path_is_served(port, app, target):
    assert _status(port, app[1], "GET", target) == 200


@pytest.mark.parametrize("target", REFUSED)
def test_no_other_target_is_repaired_into_a_page(port, app, target):
    assert _status(port, app[1], "GET", target) in (400, 404)


@pytest.mark.parametrize("target", RULE_ONLY)
def test_the_rule_holds_where_the_answers_may_differ(port, app, target):
    _status(port, app[1], "GET", target)


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize("target", REDIRECTED)
def test_a_trailing_slash_redirects_on_the_same_host(port, app, method, target):
    assert _status(port, app[1], method, target) == 307  # 307 keeps the method


@pytest.mark.parametrize("target", ["/admin%0A", "/team/1/edit%0A"])
def test_a_trailing_newline_is_not_the_page(port, app, target):
    if app[2] == "fastapi" and compile_path("/a")[0].match("/a\n"):
        pytest.skip("Starlette before 1.11.1 accepts it (#173)")
    assert _status(port, app[1], "GET", target) == 404
