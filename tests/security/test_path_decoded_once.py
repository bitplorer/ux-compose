"""The server decodes a request path once; no host decodes it again (#171)."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from urllib.parse import unquote

import pytest

from tests.asgi_http import asgi_http
from ux_compose.assets import WebAssets
from ux_compose.build import build

# Raw request path -> the ``id`` the page got, or None for a 404.
PATHS = {
    "/%61dmin": "admin page",
    "/%2561dmin": None,
    "/item/%252e%252e": "%2e%2e",
    "/item/a%2Fb": None,
    "/item/a%252Fb": "a%2Fb",
    "/item/a+b": "a+b",
    "/item/a%2Bb": "a+b",
    "/item/%FF": "\ufffd",
    "/item/%25FF": "%FF",
    "/item/100%25": "100%",
    "/item/100%2525": "100%25",
    "/css/%252e%252e/secret.txt": None,
    "/css/%252e%252e%252fsecret.txt": None,
}


@pytest.fixture(params=["fastapi", "asgi"])
def app(request, tmp_path: Path):
    routes = tmp_path / "decodeapp" / "routes"
    (routes / "item").mkdir(parents=True)
    page = "class {name}:\n    def render(self, {arg}):\n        return {{'id': {value}}}\n"
    (routes / "admin.py").write_text(page.format(name="Admin", arg="", value="'admin page'"), encoding="utf-8")
    (routes / "item" / "[id].py").write_text(page.format(name="Id", arg="id", value="id"), encoding="utf-8")
    assets = WebAssets(tmp_path / "assets")
    asgi = assets.mount_css(build(routes.parent, host=request.param, live="null").asgi)
    (assets.static.css.parent / "secret.txt").write_text("secret", encoding="utf-8")
    return asgi


@pytest.mark.parametrize("raw", PATHS)
def test_page_path_is_decoded_once(app, raw):
    # uvicorn: scope["path"] = unquote(raw)
    status, _, body = asgi_http(app, unquote(raw))
    want = PATHS[raw]
    assert (status, json.loads(body)["id"] if status == 200 else None) == (200 if want else 404, want)


def test_a_guard_on_the_scope_path_covers_the_page(app):
    async def guarded(scope, receive, send):
        if scope["path"] == "/admin":
            await send({"type": "http.response.start", "status": 403, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            return
        await app(scope, receive, send)

    for raw in ("/admin", "/%61dmin", "/%2561dmin", "/%252561dmin"):
        assert asgi_http(guarded, unquote(raw))[0] in (403, 404), raw


def test_unknown_websocket_is_refused(app):
    sent = []

    async def receive():
        return {"type": "websocket.connect"}

    async def send(message):
        sent.append(message)

    scope = {"type": "websocket", "path": "/nope", "root_path": "", "query_string": b"", "headers": []}
    asyncio.run(app(scope, receive, send))
    # Closed before accept: the server answers 403.
    assert sent == [{"type": "websocket.close", "code": 1000, "reason": ""}]
