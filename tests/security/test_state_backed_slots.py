"""A slot backed by a state field writes no visitor state (#177).

``render(slot=...)`` shows for that render, over what the visitor has.
"""
from __future__ import annotations

from tests.visitor_flow import as_visitor, boot, browser_post, visit
from ux_compose import Component, MorphState, RefState, action, button, div
from ux_compose.arrange import arrange_slots
from ux_compose.helpers import bind, update_with


def test_arrange_slots_from_a_render_without_params_leaves_the_shared_instance_alone():
    class Mine(Component):
        id = "mine"
        _SEAMS = {"name": "name"}
        name = MorphState("Guest")

        def render(self):
            arrange_slots(self, name="Grace")
            return div(self.name, id=self.id)

    _app, _asgi, inst = boot(Mine())
    before = dict(inst.__dict__)
    assert "Grace" in str(inst.render())
    assert "Grace" in str(inst.render())
    assert inst.__dict__ == before
    assert inst.name == "Guest"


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
    assert as_visitor(app, ann, lambda: (inst.name, inst.note)) == ("Ann Private", "secret of Ann")
    assert as_visitor(app, bob, lambda: (inst.name, inst.note)) == ("Guest", "no note")


def test_a_render_slot_wins_over_the_visitors_state_and_leaves_it():
    class Badge(Component):
        id = "badge"
        _SEAMS = {"name": "name", "note": "note"}
        name = MorphState("Guest")
        note = RefState("no note")

        def render(self, **slots):
            arrange_slots(self, **slots)
            return div(self.name, self.note, button("Rename", **bind(self.rename)), id=self.id)

        @action(caps=())
        def rename(self):
            self.name, self.note = "Ann", "hers"
            return update_with(self)

    app, asgi, inst = boot(Badge())
    ann, _html = visit(asgi)
    assert browser_post(asgi, ann, "badge.rename").status_code == 200
    html, *kept = as_visitor(
        app, ann, lambda: (str(inst.render(name="Grace", note="for one render")), inst.name, inst.note)
    )
    assert "Grace" in html and "for one render" in html
    assert kept == ["Ann", "hers"]
