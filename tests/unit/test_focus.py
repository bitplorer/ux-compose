"""``focus``: an action moves the focus, after the update that shows the element."""

import pytest

from tests.visitor_flow import boot, browser_post, visit
from ux_compose import App, Component, MorphState, action, bind, button, div, focus, update_with
from ux_compose.wire.caps import ops_to_wire


class Question(Component):
    done = MorphState(False)

    def render(self):
        return div(button("Change", id="question-again") if self.done else button("Yes", id="question-yes", **bind(self.answer)), id=self.id)

    @action
    def answer(self):
        self.done = True
        return update_with(self, extra_ops=[focus("question-again")])


def test_the_update_comes_before_the_focus():
    app = App.boot("focus", strict_caps=False)
    app.add(Question)
    paint, moved = ops_to_wire(app.dispatch("question.answer"))
    assert paint["op"] == "morph" and 'id="question-again"' in paint["html"]
    assert moved == {"op": "focus", "target": "#question-again", "select": False}


def test_the_browser_gets_it():
    _app, asgi, _ = boot(Question)
    cookie, _page = visit(asgi)
    ops = browser_post(asgi, cookie, "question.answer").json()["ops"]
    assert [op["op"] for op in ops][-2:] == ["morph", "focus"]
    assert ops[-1]["target"] == "#question-again"


def test_the_target():
    for target in ("name", "#name"):
        [op] = ops_to_wire(focus(target, select=True))
        assert op == {"op": "focus", "target": "#name", "select": True}
    with pytest.raises(ValueError, match="id of an element"):
        focus("")
