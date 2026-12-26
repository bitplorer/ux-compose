"""An @action behind Channel gets its arguments converted, like an ux-channel action (ux-channel #248)."""
from __future__ import annotations

from enum import Enum

import pytest

from ux_channel import Principal
from ux_compose import App, Component, MorphState, action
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


def test_ux_behavior_on_its_own_stays_strict(live):
    live.app.dispatch("shop.add", n="5")
    assert got == []
