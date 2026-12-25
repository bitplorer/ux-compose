"""A slot backed by a state field writes no visitor state (#177).

``render(slot=...)`` shows for that render, over what the visitor has.
"""
from __future__ import annotations

import pytest

from tests.visitor_flow import boot, browser_post, reading, visit
from ux_compose import App, Component, MorphState, RefState, action, button, div
from ux_compose.arrange import arrange_slots
from ux_compose.components.alertdialog import AlertDialog
from ux_compose.components.avatar import Avatar
from ux_compose.components.countdown import Countdown
from ux_compose.components.dialog import Dialog
from ux_compose.components.sheet import Sheet
from ux_compose.components.toast import Toast
from ux_compose.components.usermenu import UserMenu
from ux_compose.helpers import bind, update_with

SLOTS = [
    (Avatar, "name", "Grace"),
    (UserMenu, "name", "Grace"),
    (UserMenu, "email", "grace@navy.test"),
    (Dialog, "title", "Burn it?"),
    (Dialog, "body", "Ash stays ash."),
    (AlertDialog, "title", "Burn it?"),
    (AlertDialog, "body", "Ash stays ash."),
    (Sheet, "title", "Woods"),
    (Sheet, "body", "Pick a wood."),
    (Toast, "items", ({"id": "7", "message": "Kiln ready"},)),
    (Countdown, "remain", 777),
]
IDS = [f"{cls.__name__}.{slot}" for cls, slot, _ in SLOTS]


def _shown(cls):
    """The widget with its overlay open, so every slot is in the HTML."""
    if not hasattr(cls, "open"):
        return cls
    return type("Shown", (cls,), {"id": cls.id, "open": MorphState(True)})


def _text(value):
    if isinstance(value, int):  # digits alone also turn up in a random Cap
        return f'data-remain="{value}"'
    return value[0]["message"] if isinstance(value, tuple) else value


@pytest.mark.parametrize(("cls", "slot", "value"), SLOTS, ids=IDS)
def test_a_render_slot_shows_on_a_page_get_and_ends_with_it(cls, slot, value):
    _app, _asgi, inst = boot(_shown(cls))
    assert _text(value) in str(inst.render(**{slot: value}))
    assert _text(value) not in str(inst.render())


NEEDS_BEHAVIOR = pytest.mark.xfail(
    strict=True, reason="the pinned ux-behavior reads a session field without the instance's start value"
)


@pytest.mark.parametrize(
    ("cls", "slot", "value"), [pytest.param(*SLOTS[0], marks=NEEDS_BEHAVIOR), *SLOTS[1:]], ids=IDS
)
def test_a_constructor_slot_shows_on_a_page_get(cls, slot, value):
    _app, asgi, _inst = boot(_shown(cls)(**{slot: value}))
    assert _text(value) in visit(asgi)[1]


@pytest.mark.parametrize(("cls", "slot", "value"), SLOTS, ids=IDS)
def test_a_render_slot_wins_over_the_visitors_state_and_leaves_it(cls, slot, value):
    app, asgi, inst = boot(_shown(cls))
    cookie, _html = visit(asgi)
    with reading(app, cookie):
        before = getattr(inst, slot)
        assert _text(value) in str(inst.render(**{slot: value}))
        assert getattr(inst, slot) == before


@pytest.mark.parametrize(("cls", "slot", "value"), SLOTS, ids=IDS)
def test_without_a_channel_a_render_slot_does_not_show_in_the_next_render(cls, slot, value):
    app = App.boot("no_channel", strict_caps=False)
    app.add(_shown(cls))
    inst = app.behavior.get(cls.id)
    assert _text(value) in str(inst.render(**{slot: value}))
    assert _text(value) not in str(inst.render())


def test_arrange_slots_from_a_render_without_params_leaves_the_shared_instance_alone():
    class Mine(Avatar):
        id = "mine"

        def render(self):
            arrange_slots(self, name="Grace")
            return super().render()

    _app, _asgi, inst = boot(Mine())
    before = dict(inst.__dict__)
    assert "Grace" in str(inst.render())
    assert "Grace" in str(inst.render())
    assert inst.__dict__ == before
    assert inst.name == Avatar().name


def test_arrange_slots_from_an_action_sets_that_visitors_own_state():
    """An action runs on the instance every visitor shares, not on a render's copy."""

    class Badge(Component):
        id = "badge"
        _SEAMS = {"name": "name", "note": "note"}
        name = MorphState("Guest")
        note = RefState("no note")

        def render(self):
            return div(self.name, button("Rename", **bind(self.rename)), id=self.id)

        @action(caps=())
        def rename(self):
            arrange_slots(self, name="Ann Private", note="secret of Ann")
            return update_with(self)

    app, asgi, inst = boot(Badge())
    ann, _html = visit(asgi)
    bob, _html = visit(asgi)
    assert "Ann Private" in browser_post(asgi, ann, "badge.rename").text
    assert "Ann Private" in visit(asgi, ann)[1]
    assert "Ann Private" not in visit(asgi, bob)[1]
    with reading(app, ann):
        assert (inst.name, inst.note) == ("Ann Private", "secret of Ann")
    with reading(app, bob):
        assert (inst.name, inst.note) == ("Guest", "no note")
