"""The slots of every kit widget: actions see them, and a render slot ends with its render."""
from __future__ import annotations

import ast
import inspect
import textwrap

import pytest

from tests.visitor_flow import boot, reading, visit
from ux_compose import App, MorphState
from ux_compose.cli.registry import CATALOG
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


def _slots_read_by_actions():
    """``(class, slot, attribute)`` for each kit slot an ``@action`` reads, also through a helper."""
    found = []
    for stem in sorted(set(CATALOG) - {"overlay"}):
        meta = CATALOG[stem]
        cls = getattr(__import__(meta["module"], fromlist=[meta["name"]]), meta["name"])
        body = ast.parse(textwrap.dedent(inspect.getsource(cls))).body[0].body
        methods = {n.name: n for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

        def reads(name, seen):
            attrs = {
                n.attr
                for n in ast.walk(methods[name])
                if isinstance(n, ast.Attribute) and getattr(n.value, "id", "") == "self"
            }
            for other in (attrs & methods.keys()) - seen - {"render"}:
                attrs |= reads(other, seen | {other})
            return attrs

        actions = [n for n, fn in methods.items() if "'action'" in "".join(map(ast.dump, fn.decorator_list))]
        used = set().union(*(reads(n, {n}) for n in actions))
        found += [(cls, slot, attr) for slot, attr in cls._SEAMS.items() if attr in used]
    return found


READ = _slots_read_by_actions()


def test_the_inspection_finds_the_widgets():
    names = {(cls.__name__, slot) for cls, slot, _ in READ}
    assert {("Stepper", "steps"), ("Combobox", "options"), ("Countdown", "remain")} <= names


@pytest.mark.parametrize(
    ("cls", "slot", "attr"), READ, ids=[f"{cls.__name__}.{slot}" for cls, slot, _ in READ]
)
def test_an_action_sees_a_constructor_slot(cls, slot, attr):
    """Actions run on the registered instance, on a worker that may not have rendered yet."""
    mine = object()
    app = App.boot("ctor", strict_caps=False)
    app.add(cls(**{slot: mine}))
    assert getattr(app.behavior.get(cls.id), attr) is mine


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


@pytest.mark.parametrize(("cls", "slot", "value"), SLOTS, ids=IDS)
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


@pytest.mark.parametrize("stem", sorted(set(CATALOG) - {"overlay"}))
def test_no_kit_widget_keeps_a_slot(stem):
    meta = CATALOG[stem]
    cls = getattr(__import__(meta["module"], fromlist=[meta["name"]]), meta["name"])
    app = App.boot("slots", strict_caps=False)
    app.add(cls)
    inst = app.behavior.get(cls.id)
    before = dict(inst.__dict__)
    for slot, attr in getattr(cls, "_SEAMS", {}).items():
        inst.render(shell=False, **{slot: getattr(inst, attr)})
    assert inst.__dict__ == before
