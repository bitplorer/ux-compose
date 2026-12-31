"""The example apps take actions through Channel only, with and without ux-channel.js."""
from __future__ import annotations

import importlib
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
from starlette.testclient import TestClient

from tests.integration.test_example_posts import APPS, _takes_post
from tests.visitor_flow import Forms
from ux_compose.live_client import CHANNEL_ENDPOINT
from ux_compose.wire.caps import live_channel, register_live_channel


@pytest.fixture
def visit(request):
    """``visit(app, page)``: a browser without ux-channel.js on that page."""
    before = live_channel()
    request.addfinalizer(lambda: register_live_channel(before))

    def open_(app, page):
        server = importlib.import_module(f"apps.{app}.server")
        register_live_channel(server.UX._channel)  # another app of this process may be the live one
        http = TestClient(server.app, base_url="https://testserver", headers={"accept": "text/html"})
        sent = {"origin": "https://testserver", "referer": f"https://testserver{page}"}

        def click(name, times=1, **args):
            form = Forms(http.get(page).text).of(name, **args)
            return [http.post(form["to"], data=form["fields"], headers=sent) for _ in range(times)][-1]

        return SimpleNamespace(http=http, click=click, ux=server.UX, read=lambda: http.get(page).text)

    return open_


@pytest.mark.parametrize("app", APPS)
def test_only_channel_takes_a_post(app):
    asgi = importlib.import_module(f"apps.{app}.server").app
    assert _takes_post(asgi, CHANNEL_ENDPOINT)
    posts = [r.path for r in asgi.routes if "POST" in (getattr(r, "methods", None) or ())]
    assert not [path for path in posts if not path.startswith(CHANNEL_ENDPOINT.removesuffix("action"))]
    assert not _takes_post(asgi, "/act/cart.add") and not _takes_post(asgi, "/action/cart.add")


@pytest.mark.parametrize("app", APPS)
def test_no_page_loads_a_morph_of_its_own(app):
    """``ux-channel.js`` has Idiomorph inside. htmx would bring another one, and no example uses htmx."""
    page = TestClient(importlib.import_module(f"apps.{app}.server").app).get("/").text
    assert "ux-channel.js" in page and "idiomorph" not in page and "htmx" not in page


def test_an_order_without_the_script(visit):
    shop = visit("atelier_shop", "/")
    shop.click("cart.add", sku="linen-01")
    assert "Place this order" in shop.click("cart.open_checkout").text
    assert "Place this order" not in shop.click("cart.close_checkout").text
    shop.click("cart.open_checkout")
    done = shop.click("cart.checkout", times=2)
    assert done.status_code == 200 and "Order placed · 48" in done.text, "the second click changes nothing"
    assert "The bag is empty" in shop.read()


def test_checkout_asks_who_the_visitor_is_when_the_page_is_already_open(visit, monkeypatch):
    shop = visit("atelier_shop", "/")
    shop.click("cart.add", sku="linen-01")
    shop.click("cart.open_checkout")
    form = Forms(shop.read()).of("cart.checkout")
    cart = type(shop.ux.behavior.get("cart"))
    monkeypatch.setattr(cart, "may_order", lambda self: False)
    shop.http.post(form["to"], data=form["fields"], headers={"origin": "https://testserver"})
    assert 'data-count="1"' in shop.read(), "the bag is kept and nothing was ordered"


def test_a_visitor_sees_only_their_own_bag(visit):
    visit("atelier_shop", "/").click("cart.add", sku="oak-02")
    assert "The bag is empty" in visit("atelier_shop", "/").read()
