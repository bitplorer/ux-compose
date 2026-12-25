"""A slot given to the constructor is on the instance: actions see it, not only render (#176).

In a state field it is each visitor's start value: what an action has set wins.
"""
from __future__ import annotations

import ast
import inspect
import re
import textwrap

import pytest

from tests.visitor_flow import boot, browser_post, reading, visit
from ux_behavior import DictBackend
from ux_compose import App
from ux_compose.cli.registry import CATALOG
from ux_compose.components.avatar import Avatar
from ux_compose.components.countdown import Countdown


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


def test_each_visitor_starts_from_the_constructor_slot_and_keeps_their_own():
    app, asgi, inst = boot(Countdown(remain=5))
    alice, _html = visit(asgi)
    bob, _html = visit(asgi)

    def tick(cookie):
        return re.search(r"data-remain=\W+(\d+)", browser_post(asgi, cookie, "countdown.tick").text)[1]

    assert [tick(alice), tick(alice), tick(bob)] == ["4", "3", "4"]
    visit(asgi)  # a third visitor's page
    with reading(app, alice):
        assert inst.remain == 3


def test_a_restart_keeps_what_an_action_stored():
    stored = DictBackend()

    def start():
        app = App.boot("restart", strict_caps=False)
        app.behavior.state.use("session", stored)
        app.add(Avatar(name="Grace"))
        return app.behavior.get("avatar")

    first = start()
    assert first.name == "Grace"
    first.name = "Oak Atelier"
    again = start()
    assert "Oak Atelier" in again.__render__()
    assert again.name == "Oak Atelier"
