"""A slot backed by a state field writes no visitor state (#177).

``render(slot=...)`` shows for that render, over what the visitor has.
"""
from __future__ import annotations

import pytest

from tests.visitor_flow import boot, reading, visit
from ux_compose import MorphState
from ux_compose.components.alertdialog import AlertDialog
from ux_compose.components.avatar import Avatar
from ux_compose.components.countdown import Countdown
from ux_compose.components.dialog import Dialog
from ux_compose.components.sheet import Sheet
from ux_compose.components.toast import Toast
from ux_compose.components.usermenu import UserMenu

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
    return value[0]["message"] if isinstance(value, tuple) else str(value)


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
