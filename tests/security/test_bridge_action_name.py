"""A Cap for one bridged action runs that action and no other."""
from __future__ import annotations

import pytest
from fastapi import FastAPI

from tests.asgi_http import asgi_post_json
from ux_compose import App, Component, action


@pytest.fixture
def shop():
    ran: list[str] = []

    class Shop(Component):
        id = "shop"

        def render(self):
            return '<div id="shop"></div>'

        @action(caps=("shop.look",))
        def look(self):
            ran.append("look")
            return []

        @action(caps=("shop.wipe",))
        def wipe(self):
            ran.append("wipe")
            return []

    app = App.boot("Shop", strict_caps=True)
    app.add(Shop)
    asgi = FastAPI()
    app.use_channel(asgi_app=asgi)
    return app, asgi, ran


NAMES = ["_action", "action", "name", "_name", "handler"]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("place", ["form", "args", "args in form"])
@pytest.mark.parametrize("route", ["action", "batch"])
def test_no_field_changes_which_action_runs(shop, route, place, name):
    app, asgi, ran = shop
    fields = {name: "shop.wipe"}
    intent = {"v": "1", "action": "shop.look", "args": {}, "cap": app.mint_cap("shop.look", {})}
    intent |= {"form": fields} if place == "form" else {"args": fields} if place == "args" else {"form": {"args": fields}}
    body = {"intents": [intent]} if route == "batch" else intent
    asgi_post_json(asgi, f"/ux-channel/{route}", body)
    assert "wipe" not in ran


def test_the_cap_still_runs_its_own_action(shop):
    app, asgi, ran = shop
    for name in ("look", "wipe"):
        intent = {"v": "1", "action": f"shop.{name}", "args": {}, "cap": app.mint_cap(f"shop.{name}", {})}
        assert asgi_post_json(asgi, "/ux-channel/action", intent).status_code == 200
    assert ran == ["look", "wipe"]


def test_the_handler_has_no_parameter_for_its_own_data(shop):
    app, _, _ = shop
    code = app._channel.registry.get("shop.look").__code__
    assert set(code.co_varnames[: code.co_argcount + code.co_kwonlyargcount]) == {"ctx", "args", "principal"}
