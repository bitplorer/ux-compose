"""``App.channel`` hands the Channel to an add-on, whose routes come after ``build()``."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from starlette.responses import PlainTextResponse
from starlette.routing import WebSocketRoute
from starlette.testclient import TestClient

from ux_compose import App
from ux_compose.build import build

PAGE = "from ux_compose import Component\n\nclass Item(Component):\n    def render(self, **address):\n        return '<p>page</p>'\n"


@pytest.fixture
def shop(tmp_path, monkeypatch):
    for name in ("REDIS_URL", "UX_BEHAVIOR_SECRET", "UX_CHANNEL_STATE_FILE", "DEBUG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    routes = tmp_path / "add_on_shop" / "routes" / "[shop]"
    routes.mkdir(parents=True)
    (routes / "[item].py").write_text(PAGE, encoding="utf-8")  # it has the shape of /ux-channel/<name>
    return routes.parent.parent


@pytest.mark.parametrize("host", ["fastapi", "asgi"])
def test_the_routes_of_an_add_on_work_after_build(shop, host):
    app = build(shop, name="shop", host=host)
    asgi = app.asgi
    assert asgi.state.ux_channel_registry is app.channel.registry

    async def call(socket):
        await socket.accept()
        await socket.send_text(await socket.receive_text())
        await socket.close()

    async def offer(request):
        return PlainTextResponse("answer")

    path = app.channel.config.path + "/calls"
    asgi.router.routes.append(WebSocketRoute(path, call))  # as ux-channel's add_socket does
    asgi.add_route(path, offer, methods=["POST"])
    with TestClient(asgi) as http:
        assert "<p>page</p>" in http.get("/any/thing").text
        assert http.post(path).text == "answer"
        with http.websocket_connect(path) as socket:
            socket.send_text("hello")
            assert socket.receive_text() == "hello"


def test_without_a_channel_it_raises_and_attaches_none(shop):
    app = build(shop, name="shop", live="null").app
    with pytest.raises(RuntimeError, match="has no Channel"):
        app.channel
    assert int(app.level) == 1


def test_it_is_the_channel_of_use_channel_and_read_only(shop):
    app = App("Alone")
    app.use_channel(asgi_app=FastAPI())
    ch = app.channel
    with pytest.raises(AttributeError):
        app.channel = None
    assert app.channel is ch
