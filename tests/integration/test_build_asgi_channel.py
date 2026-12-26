"""``build(host="asgi")`` answers actions like the FastAPI host does (#194)."""
from __future__ import annotations

import asyncio

import pytest
from starlette.responses import PlainTextResponse
from starlette.testclient import TestClient

from ux_compose import App
from ux_compose.build import build
from ux_compose.wire.caps import mint_cap

SECRET = "k" * 48
UNIT = """\
from ux_compose import Component, MorphState, action


class Index(Component):
    id = "counter"
    n = MorphState(0)

    def render(self):
        return f'<p id="counter">{self.n}</p>'

    @action
    def inc(self):
        self.n += 1
"""


@pytest.fixture
def shop(tmp_path, monkeypatch):
    for name in ("REDIS_URL", "UX_BEHAVIOR_SECRET", "UXCOMPOSE_STATE_STORE", "DEBUG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", SECRET)
    routes = tmp_path / "asgi_channel_shop" / "routes"
    routes.mkdir(parents=True)
    (routes / "index.py").write_text(UNIT, encoding="utf-8")
    return routes.parent


@pytest.mark.parametrize("host", ["asgi", "fastapi"])
def test_a_button_on_the_page_works(shop, host):
    app, asgi, _ = build(shop, name="shop", host=host)
    assert app._channel.config.secret == SECRET
    assert app._channel.config.path == "/ux-channel"
    with TestClient(asgi) as http:
        assert '<p id="counter">0</p>' in http.get("/").text
        visitor = http.cookies["uxc_visitor"].rpartition(".")[0]
        intent = {"v": "1", "action": "counter.inc", "args": {}}
        headers = {"x-ux-channel": "1"}
        assert http.post("/ux-channel/action", json=intent, headers=headers).status_code == 401
        intent["cap"] = mint_cap(app._channel, "counter.inc", {}, sub=visitor)
        done = http.post("/ux-channel/action", json=intent, headers=headers)
        assert done.status_code == 200, done.text
        assert '<p id="counter">1</p>' in http.get("/").text
        assert http.get("/ux-channel/static/ux-channel.js").status_code == 200


def test_routes_added_after_the_build_answer_before_the_pages(shop):
    _app, asgi, _ = build(shop, name="shop", host="asgi")
    asgi.add_route("/late", lambda request: PlainTextResponse("late"))
    with TestClient(asgi) as http:
        assert http.get("/late").text == "late"
        assert http.get("/nowhere").status_code == 404


def test_an_app_that_cannot_carry_the_channel_is_refused(shop):
    async def own_app(scope, receive, send): ...

    with pytest.raises(ValueError, match="pass a FastAPI app, leave asgi_app out, or build with live='null'"):
        build(shop, name="shop", asgi_app=own_app)


@pytest.mark.parametrize("name", ["UX_CHANNEL_SECRET", "UX_BEHAVIOR_SECRET"])
@pytest.mark.parametrize(("debug", "environment"), [("", "production"), ("1", "development")])
def test_a_headless_channel_takes_the_secret_from_the_environment(monkeypatch, name, debug, environment):
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("UX_CHANNEL_SECRET", raising=False)
    monkeypatch.setenv(name, SECRET)
    monkeypatch.setenv("DEBUG", debug)
    config = App.boot("shop", level=2)._channel.config
    assert (config.secret, config.environment) == (SECRET, environment)

@pytest.mark.parametrize("debug", ["", "1"])
def test_a_headless_channel_refuses_the_public_dev_secret(monkeypatch, debug):
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", "dev-secret-key-32chars-minimum!!!!")
    monkeypatch.setenv("DEBUG", debug)
    with pytest.raises(RuntimeError, match="public dev secret"):
        App.boot("shop", level=2)


@pytest.mark.parametrize("live", ["auto", "null"])
def test_a_websocket_without_a_route_is_closed(shop, live):
    _app, asgi, _ = build(shop, name="shop", host="asgi", live=live)
    sent = []

    async def receive():
        return {"type": "websocket.connect"}

    async def send(message):
        sent.append(message["type"])

    scope = {"type": "websocket", "path": "/nowhere", "raw_path": b"/nowhere", "root_path": "", "scheme": "ws"}
    asyncio.run(asgi({**scope, "query_string": b"", "headers": [], "subprotocols": []}, receive, send))
    assert sent == ["websocket.close"]
