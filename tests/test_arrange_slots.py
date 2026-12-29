"""Render slots + shell=False usable units via ``ux_compose.arrange``.

Isolation: this file never imports ux_channel. No Cap kernel / cek-runtime / law.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose import App, Component, HAS_DOM, MorphState, action, bind, button, div, span, update_with
from ux_compose.helpers import _serialize_tree
from ux_compose.arrange import arrange_slots, build_heading, wrap_in_card

def _html(inst) -> str:
    if HAS_DOM:
        return inst.__render__(pretty=False)
    return _serialize_tree(inst.render())


class Make(Component):
    """A menu of actions in a card with a heading."""

    id = "make"
    _SEAMS = {"actions": "ACTIONS"}
    ACTIONS = (("note", "New note"),)
    open = MorphState(False)

    def render(self, *, shell=None, **slots):
        arrange_slots(self, shell=shell, **slots)
        return wrap_in_card(
            self,
            button("+", **bind(self.toggle)),
            *(span(label) for _, label in self.ACTIONS),
            id=self.id,
            heading=build_heading("Make", "A new thing", "The round button is the verb"),
        )

    @action(caps=())
    def toggle(self):
        self.open = not self.open
        return update_with(self)


def test_kit_base_class_gone():
    import ux_compose.arrange as arrange

    assert not hasattr(arrange, "Kit")
    assert not hasattr(arrange, "apply_kit_construct")
    assert callable(arrange_slots)
    assert callable(wrap_in_card)


def test_subclass_const_then_instance_wins():
    class Mine(Make):
        id = "make"
        ACTIONS = (("x", "X"),)

    plain = Mine()
    assert plain.ACTIONS == (("x", "X"),)
    html = _html(plain)
    assert ">X<" in html
    assert "A new thing" in html

    html = _html(Mine(actions=(("z", "Z"),), shell=False))
    assert ">Z<" in html
    assert ">X<" not in html
    assert "A new thing" not in html


def test_slots_given_to_the_constructor_survive_morph():
    app = App.boot("SlotsMorph", strict_caps=False)
    app.add(Make(actions=(("a", "Only this"),), shell=False))
    ops = app.dispatch("make.toggle")
    assert "Only this" in str(ops)
    assert "New note" not in str(ops) and "A new thing" not in str(ops)


def test_apply_slots_unknown_fails_closed():
    class Probe(Component):
        id = "probe"
        _SEAMS = {"actions": "ACTIONS"}
        ACTIONS = (("a", "A"),)

        def render(self, *, shell=None, **slots):
            arrange_slots(self, seams=self._SEAMS, shell=shell, **slots)
            return ""

    arrange_slots(Probe(), seams={"actions": "ACTIONS"})
    with pytest.raises(TypeError, match="unexpected slots"):
        Probe().render(ghost=True)


def test_arrange_never_imports_ux_channel():
    path = ROOT / "src" / "ux_compose" / "arrange.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    forbidden = ("ux_channel", "cek_runtime", "cek_host")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not any(alias.name.startswith(f) for f in forbidden)
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not any(node.module.startswith(f) for f in forbidden)
