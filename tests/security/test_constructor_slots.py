"""What the constructor got is seen by actions, not only by render (#176).

For a state it is each visitor's start value: what an action has set wins.
"""
from __future__ import annotations

import re

from tests.visitor_flow import as_visitor, boot, browser_post, visit
from ux_behavior import DictBackend
from ux_compose import App, Component, MorphState, RefState, action, bind, button, div, update_with


class Walk(Component):
    """An input, session state and Ref state."""

    id = "walk"
    at = MorphState(0)
    notes = RefState(())

    def render(self, steps=("start",)):
        return div(
            steps[self.at],
            *self.notes,
            button("Next", **bind(self.next)),
            button("Dismiss", **bind(self.dismiss)),
            id=self.id,
            data_at=str(self.at),
        )

    @action(caps=())
    def next(self):
        self.at = min(self.at + 1, len(self.steps) - 1)
        return update_with(self)

    @action(caps=())
    def dismiss(self):
        self.notes = ()
        return update_with(self)


SIX = tuple(f"Label {n}" for n in range(6))


def test_each_visitor_starts_from_what_the_constructor_got_and_keeps_their_own():
    app, asgi, inst = boot(Walk(steps=SIX, at=2))
    alice, _html = visit(asgi)
    bob, _html = visit(asgi)

    def step(cookie):
        return re.search(r"data-at=\W+(\d+)", browser_post(asgi, cookie, "walk.next").text)[1]

    assert [step(alice), step(alice), step(bob)] == ["3", "4", "3"]
    visit(asgi)  # a third visitor's page
    assert as_visitor(app, alice, lambda: inst.at) == 4


def test_a_state_that_an_action_emptied_stays_empty():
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
    assert as_visitor(app, alice, lambda: inst.at) == 5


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
