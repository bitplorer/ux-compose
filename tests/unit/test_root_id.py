"""The outer tag of a component has its id, or no update would reach the page."""
from __future__ import annotations

import pytest

from tests.visitor_flow import boot, browser_post, visit
from ux_compose import (
    App,
    Component,
    MorphState,
    action,
    bind,
    button,
    div,
    p,
    raw,
    span,
)
from ux_dom.response import sanitize_html


def _component(tree, name="box"):
    class Box(Component):
        id = name
        n = MorphState(0)

        def render(self):
            return tree(self)

        @action
        def inc(self):
            self.n += 1

    return Box


def _html(tree):
    app = App.boot("root-id")
    app.add(_component(tree))
    return str(app.behavior.get("box").render())


def test_an_update_reaches_a_component_whose_author_gave_no_id():
    _app, asgi, _inst = boot(_component(lambda self: div(self.n, button("+1", **bind(self.inc)))))
    ann, page = visit(asgi)
    assert '<div id="box">0' in page.replace("\n", "")
    sent = browser_post(asgi, ann, "box.inc").json()["ops"][0]
    assert "box" in str(sent.get("target")) and 'id=\\"box\\"' in str(browser_post(asgi, ann, "box.inc").text)


@pytest.mark.parametrize(
    "tree",
    [
        lambda self: div("x", id="box"),
        lambda self: div(p("title"), div("x", id="box")),
    ],
    ids=["outer", "a tag in it"],
)
def test_an_id_that_is_there_is_not_written_twice(tree):
    html = _html(tree)
    assert html.count("id=") == 1


@pytest.mark.parametrize(
    "written",
    [lambda: p("a comment: id=box , nice"), lambda: raw(sanitize_html('<p id="box">hi</p>')), lambda: raw('<p id="box">x</p>')],
    ids=["text", "cleaned markup", "markup"],
)
def test_text_and_markup_do_not_decide_about_the_id(written):
    assert _html(lambda self: div(written())).startswith('<div id="box">')


def test_an_id_that_only_starts_alike_does_not_count():
    assert 'id="box"' in _html(lambda self: div(span("x", id="box-title"), raw('<i id="boxes">x</i>')))


def test_another_id_of_the_author_stays():
    assert 'id="mine"' in _html(lambda self: div("x", id="mine"))


def test_a_component_without_state_and_actions_is_left_alone():
    class Plain(Component):
        def render(self):
            return div("x")

    assert "id=" not in str(Plain().render())
