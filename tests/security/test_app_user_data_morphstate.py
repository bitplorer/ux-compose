"""A visitor's own data in the apps and the taught carts is per-visitor MorphState.

The same check as for the kit (``test_kit_user_data_morphstate.py``), over Channel's JSON store.
"""
from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

from apps.atelier_shop.shop import Cart as ShopCart
from apps.pulse.routes.shop import Shop
from apps.pulseboard.widgets import PulseSlider, PulseWatchlist
from tests.visitor_flow import boot, browser_post, visit
from ux_compose import App, button, control, div


class Cart(ShopCart):
    """The atelier Cart plus an add control (the shop grid paints it elsewhere). Same name, same actions."""

    def render(self):
        return div(super().render(), button("Add", **control("cart.add", sku="linen-01")))


@pytest.fixture(autouse=True)
def _json_store(tmp_path, monkeypatch):
    """Channel.boot opens FileStateStore on this path (JSON values, as in serve dev)."""
    monkeypatch.setenv("UXCOMPOSE_STATE_STORE", str(tmp_path / "state.sqlite"))
    monkeypatch.delenv("REDIS_URL", raising=False)


def _click(asgi, cookie, action, sealed=None, form=None):
    r = browser_post(asgi, cookie, action, sealed, form)
    assert r.json()["ok"], (action, r.text[:300])


# component, clicks (action, sealed, form), what Alice's page shows afterwards and Bob's does not
CASES = [
    (PulseSlider, [("desk_horizon.set_value", {}, {"value": "55"})], re.compile('aria-valuenow="55"')),
    (PulseWatchlist, [("desk_watch.toggle", {"sku": "oslo"}, {}), ("desk_watch.toggle", {"sku": "harbor"}, {})],
     re.compile(r'bg-teal-700[^>]*&quot;sku&quot;:&quot;oslo&quot;')),
    (Cart, [("cart.add", {}, {}), ("cart.add", {}, {})], re.compile('data-count="2"')),
    (Shop, [("shop.add", {"sku": "oak-tray"}, {}), ("shop.add", {"sku": "oak-tray"}, {})], re.compile("2 items")),
]


@pytest.mark.parametrize("component,clicks,shows", CASES, ids=[case[0].__name__ for case in CASES])
def test_alice_sees_her_value_on_page_load_and_bob_does_not(component, clicks, shows):
    app, asgi, _inst = boot(component, "UserData")
    assert type(app._channel.state).__name__ == "FileStateStore"
    alice, _seed = visit(asgi)
    for click in clicks:
        _click(asgi, alice, *click)
    assert shows.search(visit(asgi, alice)[1])
    assert not shows.search(visit(asgi)[1])


@pytest.mark.parametrize("component,add", [(ShopCart, "cart.add"), (Shop, "shop.add")], ids=["atelier", "pulse"])
def test_a_cart_holds_skus_only_and_is_bounded(component, add):
    """One sku per piece (a count is derived, never stored), capped at ``MAX_ITEMS``."""
    app = App.boot("CartBound")
    app.add(component)
    inst = app.behavior.get(component.id)
    app.dispatch(add, sku="oak-tray")
    app.dispatch(add, sku="oak-tray")
    assert list(inst.lines) == ["oak-tray", "oak-tray"]
    inst.lines = ("oak-tray",) * component.MAX_ITEMS
    app.dispatch(add, sku="oak-tray")
    assert len(inst.lines) == component.MAX_ITEMS == 99


def _ui_md_cart():
    """The Cart taught in docs/guides/UI.md, exactly as written there."""
    text = (Path(__file__).resolve().parents[2] / "docs" / "guides" / "UI.md").read_text(encoding="utf-8")
    block = text.split("\n## Cart\n", 1)[1].split("```python\n", 1)[1].split("```", 1)[0]
    ns: dict = {"__name__": "ui_md_cart"}
    exec(compile(block, "docs/guides/UI.md", "exec"), ns)
    return ns["Cart"]


@pytest.mark.parametrize(
    "load", [lambda: importlib.import_module("examples.cart").Cart, _ui_md_cart], ids=["examples-cart", "ui-md-cart"]
)
def test_the_taught_cart_runs_live_on_channel(load):
    """The cart examples run on Channel unchanged, each visitor with an own cart."""
    cart = load()
    app, asgi, _inst = boot(cart, "LiveCart")
    alice, _ = visit(asgi)
    for _ in range(2):
        _click(asgi, alice, "cart.add", {"sku": "tee"})
    assert "Items: 2" in visit(asgi, alice)[1]
    assert "Items: 0" in visit(asgi)[1]
