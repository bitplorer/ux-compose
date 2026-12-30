"""An @action behind Channel gets its arguments converted, like an ux-channel action (ux-channel #248)."""
from __future__ import annotations

import asyncio
from enum import Enum
from typing import Literal

import pytest

from tests.visitor_flow import boot, browser_intent, post, visit
from ux_behavior import ValidationError
from ux_channel import Principal
from ux_compose import App, Component, MorphState, action, button, div, update_with
from ux_compose.helpers import bind
from ux_compose.wire.caps import submit_intent

got: list = []


class Size(Enum):
    S = "s"


class Shop(Component):
    id = "shop"
    n = MorphState(0)

    def render(self):
        return f"<p id='shop'>{self.n}</p>"

    @action
    def add(self, n: int, gift: bool = False, size: Size = Size.S, note: int | None = 0):
        got.append((n, gift, size, note))

    @action(once=True)
    def pay(self, n: int):
        if n < 1:
            raise ValidationError("Check the amount", fields={"n": "Must be 1 or more"})
        got.append(n)

    @action
    def who(self, principal: Principal | None = None):
        got.append(principal)

    @action
    def rest(self, n: int = 0, caller=None, **more):
        got.append((n, caller))


@pytest.fixture
def live(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    got.clear()
    app = App.boot("shop", strict_caps=False)
    app.add(Shop())
    app.use_channel()

    def send(name, args):
        return submit_intent(app._channel, f"shop.{name}", mint=True, args=args)

    send.app = app
    return send


def test_text_from_a_form_fits_the_action(live):
    assert live("add", {"n": "5", "gift": "on", "size": "s", "note": ""}).ok
    assert got == [(5, True, Size.S, None)]


def test_a_value_that_does_not_fit_names_its_field(live):
    result = live("add", {"n": "five"})
    assert (result.ok, result.error.code, list(result.error.fields)) == (False, "validation", ["n"])
    assert got == []


def test_a_missing_argument_is_refused(live):
    assert live("add", {}).error.code == "bad_request"
    assert got == []


def test_the_visitor_comes_from_the_server(live, monkeypatch):
    live("who", {"principal": "someone", "args": {"principal": "someone"}})
    monkeypatch.setattr("ux_compose.wire.caps.current_subject", lambda: "ada")
    live("who", {})
    assert [caller and caller.id for caller in got] == [None, "ada"]


def test_a_nested_args_object_does_not_get_past_the_check(live):
    live("rest", {"n": "2", "args": {"n": 9, "caller": "someone"}})
    assert got == [(2, None)]


def test_a_refused_value_and_once_reach_the_channel(live):
    refused = live("pay", {"n": 0})
    assert (refused.error.code, refused.error.message) == ("validation", "Check the amount")
    assert refused.error.fields == {"n": ["Must be 1 or more"]}
    for cap in (live.app.mint_cap("shop.pay", {"n": 2}), live.app.control("shop.pay", n=2)["data-channel-cap"]):
        got.clear()
        twice = [submit_intent(live.app._channel, "shop.pay", cap=cap, args={"n": 2}).ok for _ in range(2)]
        assert twice == [True, False] and got == [2]


def test_ux_behavior_on_its_own_stays_strict(live):
    with pytest.raises(ValidationError):
        live.app.dispatch("shop.add", n="5")
    assert got == []


class Loose(Component):
    """Actions whose own signature has an ``args`` that takes what is left."""

    id = "loose"

    def render(self):
        return div(button("a", **bind(self.star)), button("b", **bind(self.named)), id=self.id)

    @action(caps=())
    def star(self, n: int = 0, size: Literal["s", "m"] = "s", _admin: bool = False, principal: Principal | None = None, *args):
        got.append((n, size, _admin, principal))

    @action(caps=())
    def named(self, n: int = 0, size: Literal["s", "m"] = "s", _admin: bool = False, principal: Principal | None = None, **args):
        got.append((n, size, _admin, principal))


INNER = {"n": "x", "size": "xl", "_admin": True, "principal": "someone"}


@pytest.mark.parametrize("name", ["star", "named"])
def test_an_action_with_args_of_its_own_is_checked_too(name):
    got.clear()
    app, asgi, _inst = boot(Loose)
    cookie, html = visit(asgi)
    intent = browser_intent(html, f"loose.{name}")

    post(asgi, cookie, {**intent, "form": {"n": "2", "size": "m", "args": INNER}})
    ((n, size, admin, caller),) = got
    assert (n, size, admin) == (2, "m", False)
    assert caller.id.startswith("anon:")

    for wrong in ({"n": "x"}, {"size": "xl"}):
        assert post(asgi, cookie, {**intent, "form": wrong}).status_code == 422
    assert len(got) == 1

    submit_intent(app._channel, f"loose.{name}", mint=True, args={"args": INNER})  # nobody is signed in
    assert got[1:] == [(0, "s", False, None)]


class Slow(Component):
    id = "slow"
    n = MorphState(0)

    def render(self):
        return div(str(self.n), button("+", **bind(self.add, n=2)), id=self.id)

    @action(caps=())
    async def add(self, n: int, size: Literal["s", "m"] = "s"):
        await asyncio.sleep(0)
        if size == "m":
            raise ValidationError("Not in this size", fields={"size": "Take s"})
        self.n = self.n + n
        return update_with(self)


def test_an_async_action_runs_paints_and_refuses_like_a_sync_one():
    _app, asgi, _inst = boot(Slow)
    cookie, html = visit(asgi)
    intent = browser_intent(html, "slow.add")

    done = post(asgi, cookie, intent)
    assert done.status_code == 200, done.text
    [op] = [op for op in done.json()["ops"] if op["op"] == "morph"]
    assert op["target"] == "#slow" and ">2<" in op["html"]

    refused = post(asgi, cookie, {**intent, "form": {"size": "m"}})
    assert refused.status_code == 422 and refused.json()["error"]["fields"] == {"size": ["Take s"]}
    assert post(asgi, cookie, {**intent, "form": {"size": "xl"}}).status_code == 422
    assert ">2<" in visit(asgi, cookie)[1]
