"""Inputs of a component are in its constructor, and each object has an id of its own."""
from __future__ import annotations

import pytest

from tests.visitor_flow import boot, browser_post, visit
from ux_compose import Component, Content, MorphState, action, bind, button, div, h2, p


class Ask(Component):
    id = "ask"
    open = MorphState(False)

    def __init__(self, title: Content = "Title", id: str = "") -> None:
        super().__init__(id=id)
        self.title = title

    def render(self):
        return div(p(self.title) if self.open else "", id=self.id)

    @action
    def show(self, id: str = ""):
        self.open = True


def _desk(*parts):
    class Desk(Component):
        id = "desk"
        n = MorphState(0)

        def render(self):
            return div(*(button("Open", **bind(part.show, id="7")) for part in parts), *parts, id=self.id)

    return Desk


def _boot(*parts):
    app, asgi, _inst = boot(_desk(*parts))
    for part in parts:
        app.add(part)
    return asgi


def test_two_of_a_kind_are_two_objects_and_a_button_opens_its_own():
    order, user = Ask("Delete order?", id="delete_order"), Ask("Delete user?", id="delete_user")
    asgi = _boot(order, user)
    ann, _page = visit(asgi)
    assert browser_post(asgi, ann, "delete_order.show").status_code == 200
    hers = visit(asgi, ann)[1]
    assert "Delete order?" in hers and "Delete user?" not in hers
    assert "Delete order?" not in visit(asgi)[1]  # another visitor


def test_a_component_with_no_constructor_of_its_own_takes_an_id():
    class Counter(Component):
        def render(self):
            return div(id=self.id)

    assert (Counter().id, Counter(id="second").id, Counter.id) == ("counter", "second", "counter")


@pytest.mark.parametrize("made", [lambda: Ask(id="other"), lambda: Ask("Mine")], ids=["not added", "made in the page"])
def test_a_button_of_an_object_that_was_not_added_is_refused(made):
    app, *_ = boot(_desk())
    app.add(Ask)

    class Page(Component):
        id = "page"
        n = MorphState(0)

        def render(self):
            return div(button("Open", **bind(made().show)), id=self.id)

    app.add(Page)
    with pytest.raises((LookupError, TypeError), match=r"app\.add\("):
        app.behavior.get("page").render()


@pytest.mark.parametrize("name", ["title", "show_title"])
def test_a_subclass_cannot_hide_an_input(name):
    if name == "title":
        with pytest.raises(TypeError, match=r"Mine\.title would be ignored.*Ask\(title=\.\.\.\)"):
            type(Component)("Mine", (Ask,), {"title": "Mine"})
    else:
        type(Component)("Mine", (Ask,), {name: "Mine", "id": "mine"})


def test_a_subclass_with_a_constructor_of_its_own_decides():
    class Mine(Ask):
        title = "Mine"

        def __init__(self):
            super().__init__(self.title)

    assert Mine().title == "Mine"


@pytest.mark.parametrize(
    "given", [lambda: h2("Hello"), lambda: [("a", h2("Hello"))], lambda: {"a": h2("Hello")}], ids=["tag", "list", "dict"]
)
def test_a_tag_that_is_an_input_is_in_every_page(given):
    class Box(Component):
        def __init__(self, title):
            super().__init__()
            self.title = title

        def render(self):
            found = self.title
            while isinstance(found, (list, tuple, dict)):
                found = found["a"] if isinstance(found, dict) else found[-1]
            return div(found)

    box = Box(given())
    first, second = box.render(), box.render()  # two visitors at once
    assert "Hello" in str(first) and "Hello" in str(second)


def test_an_input_without_a_tag_is_not_copied():
    class Box(Component):
        def __init__(self, rows):
            super().__init__()
            self.rows = rows

        def render(self):
            seen.append(self.rows)
            return div()

    seen, rows = [], [("a", {"b": 1})]
    Box(rows).render()
    assert seen[0] is rows


def test_a_tag_given_as_a_parameter_of_render_is_in_every_paint():
    class Tabs(Component):
        def render(self, title="", items=()):
            title["data-seen"] = title.attributes.get("data-seen", "") + "x"
            return div(title, *items)

    tabs = Tabs(title=p("Hello"), items=[p("one")])
    first, second = tabs.render(), tabs.render()
    assert str(first) == str(second)
    assert "Hello" in str(first) and "one" in str(first) and 'data-seen="x"' in str(first)


def test_an_input_may_contain_itself():
    class Tree(Component):
        def __init__(self, root):
            super().__init__()
            self.root = root

        def render(self):
            return div(self.root["name"])

    root = {"name": p("top")}
    root["children"] = [{"parent": root}]
    assert "top" in str(Tree(root).render())


def test_a_component_with_render_parameters_takes_an_id():
    class Tabs(Component):
        def render(self, title="Title"):
            return div(title, id=self.id)

    class Live(Component):
        n = MorphState(0)

        def render(self, title="Title", **attrs):
            return div(title, id=self.id, **attrs)

    class Plain(Component):
        def render(self, **attrs):
            return div(**attrs)

    for cls in (Tabs, Live, Plain):
        assert cls(id="second").id == "second"
        assert 'id="second"' in str(cls(id="second").render())


def test_records_that_link_to_each_other_are_walked_once():
    class Friends(Component):
        def __init__(self, people):
            super().__init__()
            self.people = people

        def render(self):
            return div(*(one["name"] for one in self.people))

    people = [{"name": f"n{n}"} for n in range(30)]
    for one in people:
        one["friends"] = people
        one["each"] = [{"of": one, "all": other} for other in people]
    assert "n29" in str(Friends(people).render())  # once per path would not end
