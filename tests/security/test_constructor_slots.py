"""A slot given to the constructor is on the instance: actions see it, not only render (#176).

In a state field it is each visitor's start value: what an action has set wins.
"""
from __future__ import annotations

import re

from tests.visitor_flow import boot, browser_post, reading, visit
from ux_behavior import DictBackend
from ux_compose import App, Component, MorphState, RefState, action, bind, button, div, update_with
from ux_compose.arrange import arrange_slots


class Walk(Component):
    """Each kind of slot: a constant, session state and Ref state."""

    id = "walk"
    _SEAMS = {"steps": "STEPS", "at": "at", "notes": "notes"}
    STEPS = ("start",)
    at = MorphState(0)
    notes = RefState(())

    def render(self, **slots):
        arrange_slots(self, **slots)
        return div(
            self.STEPS[self.at],
            *self.notes,
            button("Next", **bind(self.next)),
            button("Dismiss", **bind(self.dismiss)),
            id=self.id,
            data_at=str(self.at),
        )

    @action(caps=())
    def next(self):
        self.at = min(self.at + 1, len(self.STEPS) - 1)
        return update_with(self)

    @action(caps=())
    def dismiss(self):
        self.notes = ()
        return update_with(self)


SIX = tuple(f"Label {n}" for n in range(6))


def test_each_visitor_starts_from_the_constructor_slot_and_keeps_their_own():
    app, asgi, inst = boot(Walk(steps=SIX, at=2))
    alice, _html = visit(asgi)
    bob, _html = visit(asgi)

    def step(cookie):
        return re.search(r"data-at=\W+(\d+)", browser_post(asgi, cookie, "walk.next").text)[1]

    assert [step(alice), step(alice), step(bob)] == ["3", "4", "3"]
    visit(asgi)  # a third visitor's page
    with reading(app, alice):
        assert inst.at == 4


def test_a_slot_that_an_action_emptied_stays_empty():
    _app, asgi, _inst = boot(Walk(notes=("Kiln ready",)))
    alice, html = visit(asgi)
    assert "Kiln ready" in html
    assert "Kiln ready" not in browser_post(asgi, alice, "walk.dismiss").text
    assert "Kiln ready" in visit(asgi)[1]  # another visitor still has it


def test_an_action_walks_the_steps_it_was_given():
    app, asgi, inst = boot(Walk(steps=SIX))
    alice, _html = visit(asgi)
    for _ in range(5):
        browser_post(asgi, alice, "walk.next")
    with reading(app, alice):
        assert inst.at == 5


def test_render_does_not_put_a_constructor_slot_back():
    """The slot is on the instance only: what the app sets there later wins."""
    inst = Walk(steps=("FIRST",))
    inst.STEPS = ("SECOND",)
    html = str(inst.render())
    assert "SECOND" in html and "FIRST" not in html


def test_a_restart_keeps_what_an_action_stored():
    stored = DictBackend()

    def start():
        app = App.boot("restart", strict_caps=False)
        app.behavior.state.use("session", stored)
        app.add(Walk(steps=SIX, at=2))
        return app.behavior.get("walk")

    first = start()
    assert first.at == 2
    first.at = 5
    again = start()
    assert "Label 5" in again.__render__()
    assert again.at == 5
