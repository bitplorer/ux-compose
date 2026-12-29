"""What an app hands to a component's constructor: named inputs, the same for every visitor.

One instance serves everybody, so an input must not become a place where one visitor
leaves something for the next.
"""
from __future__ import annotations

import inspect
import threading

import pytest

from tests.visitor_flow import as_visitor, boot, browser_post, visit
from ux_compose import (
    App,
    Component,
    MorphState,
    RefState,
    ValidationError,
    action,
    bind,
    button,
    div,
    input_,
    p,
    post_form,
    update_with,
)

WAIT_S = 30  # only a broken test gets here


class Picker(Component):
    id = "picker"
    value = MorphState("")

    def __init__(self, items=("one", "two"), value="one", extra=""):
        super().__init__()
        self.items = items
        self.value = value  # a state field: each visitor's start value
        self.extra = extra

    def shown(self):
        return self.items() if callable(self.items) else self.items

    def render(self):
        return div(
            *(button(name, **bind(self.pick, name=name)) for name in self.shown()),
            self.extra,
            id=self.id,
            data_value=self.value,
        )

    @action(caps=())
    def pick(self, name: str = ""):
        if name in self.shown():
            self.value = name
        return update_with(self)


class Seen(Component):
    """Counts for one visitor, inside another component."""

    id = "seen"
    count = MorphState(0)

    def render(self):
        return div(f"seen {self.count}", button("+", **bind(self.more)), id=self.id)

    @action(caps=())
    def more(self):
        self.count += 1
        return update_with(self)


def test_a_wrong_name_fails_as_in_any_call():
    with pytest.raises(TypeError, match="unexpected keyword argument 'itmes'"):
        Picker(itmes=())
    assert list(inspect.signature(Picker).parameters) == ["items", "value", "extra"]


def test_an_action_paints_with_the_same_inputs_and_each_visitor_has_a_value_of_their_own():
    _app, asgi, _inst = boot(Picker(items=("oak", "ash"), value="ash"))
    ann, html = visit(asgi)
    assert 'data-value="ash"' in html
    after = browser_post(asgi, ann, "picker.pick", {"name": "oak"}).text
    assert "ash" in after and 'data-value=\\"oak\\"' in after
    assert 'data-value="oak"' in visit(asgi, ann)[1]
    assert 'data-value="ash"' in visit(asgi)[1]


def test_an_input_that_is_a_function_is_asked_for_each_visitor_also_by_the_action():
    app = inst = None
    names = {}

    def mine():
        return names.get(threading.current_thread().name, ())

    app, _asgi, inst = boot(Picker(items=mine, value=""))
    at_once, html = threading.Barrier(2, timeout=WAIT_S), {}

    def visitor():
        me = threading.current_thread().name
        at_once.wait()
        for _ in range(50):
            html[me] = html.get(me, "") + inst.__render__()

    names.update(ann=("ann-1",), bob=("bob-1",))
    threads = [threading.Thread(target=visitor, name=name) for name in names]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert "ann-1" in html["ann"] and "bob-1" not in html["ann"]
    assert "bob-1" in html["bob"] and "ann-1" not in html["bob"]
    assert "ann-1" not in str(vars(inst)) + str(vars(app))


def test_a_component_given_as_an_input_shows_each_visitor_their_own_state():
    app, asgi, inst = boot(Picker(extra=Seen()))
    app.add(Seen)
    ann, html = visit(asgi)
    assert "seen 0" in html
    browser_post(asgi, ann, "seen.more")
    assert "seen 1" in visit(asgi, ann)[1]
    assert "seen 0" in visit(asgi)[1]
    assert as_visitor(app, ann, lambda: "seen 1" in str(inst.render()))


def test_a_node_given_as_an_input_does_not_keep_what_a_visitor_typed():
    """``post_form`` paints a refused form again with the typed text: not into the app's own node."""

    class Ask(Component):
        id = "ask"

        def __init__(self, more=""):
            super().__init__()
            self.more = more

        def render(self):
            return div(post_form(self.more, button("Send", type="submit", **bind(self.send))), id=self.id)

        @action(caps=())
        def send(self, who: str = ""):
            raise ValidationError("Not sent", fields={"who": "Not this one."})

    _app, asgi, _inst = boot(Ask(more=div(input_(name="who"))))
    ann, _html = visit(asgi)
    refused = browser_post(asgi, ann, "ask.send", typed={"who": "ann-private"}).text
    assert "ann-private" in refused and "Not this one." in refused
    bob = visit(asgi)[1]
    assert "ann-private" not in bob and "Not this one." not in bob


def test_text_is_escaped_and_a_node_is_not():
    app = App.boot("inputs", strict_caps=False)
    app.add(Picker(extra="<b>x</b>"))
    assert "&lt;b&gt;x&lt;/b&gt;" in app.behavior.get("picker").__render__()
    assert '<input name="q"' in Picker(extra=input_(name="q")).__render__()


class Notes(Component):
    """Each kind of state, changed by an action that has no mark for it."""

    id = "notes"
    mine = MorphState(())
    hits = RefState(())
    board = RefState((), shared=True)

    def render(self):
        return div(*(p(f"{kind} {text}") for kind in ("mine", "hits", "board") for text in getattr(self, kind)), id=self.id)

    @action(caps=())
    def add(self, text: str = ""):
        self.mine = (*self.mine, text)
        self.hits = (*self.hits, text)
        self.board = (*self.board, text)
        return update_with(self)


def test_a_changed_ref_state_is_painted_without_a_mark(tmp_path, monkeypatch):
    """``update_with(self)`` paints all of it. What another visitor and another process see is the kind of state."""
    monkeypatch.setenv("UXCOMPOSE_STATE_STORE", str(tmp_path / "state.sqlite"))
    monkeypatch.delenv("REDIS_URL", raising=False)

    app, asgi, inst = boot(Notes)
    ann, _html = visit(asgi)
    painted = as_visitor(app, ann, lambda: str(inst.add(text="oak")))
    assert "mine oak" in painted and "hits oak" in painted and "board oak" in painted
    bob = visit(asgi)[1]
    assert "board oak" in bob and "mine oak" not in bob and "hits oak" not in bob

    _app, asgi, _inst = boot(Notes)  # the process that paints the pages under serve dev
    page = visit(asgi, ann)[1]
    assert "mine oak" in page and "board oak" in page
    assert "hits oak" not in page  # a plain RefState stays in the process of the action
