"""``div(Tasks())`` in a page: the app's component, with the state of the visitor who loads the page (#224)."""
from __future__ import annotations

import asyncio
import re
import threading
from collections import UserDict, UserList, defaultdict, deque
from dataclasses import dataclass
from types import MappingProxyType
from typing import NamedTuple, Sequence

import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from tests.asgi_http import asgi_get
from tests.visitor_flow import browser_intent, post
from ux_behavior.guard import acting
from ux_behavior.planes import DictBackend
from ux_compose import App, Component, MorphState, RefState, action, bind, button, div, form, input_, update_with
from ux_compose.build import build
from ux_compose.component import painting_for


class Tasks(Component):
    id = "tasks"
    items = MorphState(())

    def render(self):
        return div(
            form(input_(name="text"), button("Add", type="submit", **bind(self.add))),
            f"tasks: {', '.join(self.items) or 'none'}.",
            id=self.id,
        )

    @action(caps=())
    def add(self, text: str = ""):
        self.items = (*self.items, text)
        return update_with(self)


class Label(Component):
    def render(self, text="?"):
        return div(f"label {text}")


class Desk(Component):
    id = "desk"
    opened = MorphState(0)

    def render(self):
        return div(f"opened {self.opened}", button("Open", **bind(self.open)), div(Tasks()), id=self.id)

    @action(caps=())
    def open(self):
        self.opened += 1
        return update_with(self)


def _site(page, *components):
    """One page at ``/``, painted by the function *page*."""
    app = App.boot("Child")
    app.add(*components)
    asgi = FastAPI()
    app.use_channel(asgi_app=asgi)
    asgi.get("/")(page)
    return app, asgi


def _html(tree):
    return HTMLResponse(tree.__render__(pretty=False))


class Visitor:
    def __init__(self, asgi, path="/"):
        self.asgi, self.path, self.cookie = asgi, path, ""

    def page(self):
        r = asgi_get(self.asgi, self.path, headers={"cookie": self.cookie} if self.cookie else None)
        assert r.status_code == 200, r.text[:300]
        if fresh := r.headers.get("set-cookie"):
            self.cookie = fresh.split(";", 1)[0]
        return r.text

    def click(self, name, **typed):
        intent = browser_intent(self.page(), name, None, typed)  # the first page sets the cookie
        r = post(self.asgi, self.cookie, intent)
        assert r.status_code == 200, r.text
        return r.json()["ops"]


def _desk():
    return _html(div(Desk()))


async def _desk_in_a_task():
    async def paint():
        await asyncio.sleep(0)
        return _html(div(Tasks()))

    return await asyncio.create_task(paint())


def _tasks_in_the_thread_pool():
    return _html(div(Tasks()))


async def _tasks_rendered():
    return HTMLResponse(str(await asyncio.to_thread(lambda: Tasks().render())))


@pytest.mark.parametrize("page", [_desk, _desk_in_a_task, _tasks_in_the_thread_pool, _tasks_rendered])
def test_each_visitor_sees_their_own_tasks_after_a_reload(page):
    _app, asgi = _site(page, Desk, Tasks)
    ann, bob = Visitor(asgi), Visitor(asgi)
    ann.click("tasks.add", text="milk")
    bob.click("tasks.add", text="bread")
    assert "tasks: milk." in ann.page()
    assert "tasks: bread." in bob.page()
    assert "tasks: none." in Visitor(asgi).page()


def test_many_visitors_at_once():
    _app, asgi = _site(_desk_in_a_task, Desk, Tasks)
    visitors = [Visitor(asgi) for _ in range(8)]
    for n, visitor in enumerate(visitors):
        visitor.click("tasks.add", text=f"own-{n}")

    async def everyone():
        return await asyncio.gather(*(asyncio.to_thread(v.page) for v in visitors * 3))

    for n, html in enumerate(asyncio.run(everyone())):
        assert re.findall(r"own-\d", html) == [f"own-{n % 8}"]


def test_an_action_that_wrote_to_the_database_paints_the_list():
    rows = []

    class Notes(Component):
        def render(self):
            return div(f"notes: {len(rows)}.", button("Add", **bind(self.add)))

        @action
        def add(self):
            rows.append("milk")

    _app, asgi = _site(lambda: _html(div(Notes())), Notes)
    [paint] = Visitor(asgi).click("notes.add")
    assert paint["target"] == "#notes" and "notes: 1." in paint["html"]


def test_an_action_as_a_plain_attribute_says_bind():
    class Go(Component):
        def render(self):
            return div(button("Go", onclick=self.go))

        @action
        def go(self): ...

    with pytest.raises(TypeError, match=r"\*\*bind\(self.go\)"):
        str(Go().render())


def test_the_page_paints_the_child_as_it_is_now_and_the_child_only_itself():
    _app, asgi = _site(_desk, Desk, Tasks)
    ann = Visitor(asgi)
    [child] = ann.click("tasks.add", text="milk")
    assert child["target"] == "#tasks" and "opened" not in child["html"]
    [page] = ann.click("desk.open")
    assert page["target"] == "#desk" and "opened 1" in page["html"] and "tasks: milk." in page["html"]


def test_a_child_has_no_page_of_its_own_and_its_action_needs_a_cap(tmp_path):
    (tmp_path / "routes").mkdir()
    (tmp_path / "routes" / "desk.py").write_text(
        "from ux_compose import Component, div\n"
        "from tests.feature.test_component_in_page import Tasks\n"
        "class Desk(Component):\n"
        "    id = 'desk'\n"
        "    def render(self):\n"
        "        return div(Tasks(), id=self.id)\n",
        encoding="utf-8",
    )
    app, asgi, _bundle = build(tmp_path, name="child", host="fastapi", live="channel", level="auto")
    app.add(Tasks)
    ann = Visitor(asgi, "/desk")
    ann.click("tasks.add", text="milk")
    assert "tasks: milk." in ann.page()
    assert asgi_get(asgi, "/tasks").status_code == 404
    refused = post(asgi, ann.cookie, {"action": "tasks.add", "args": {}, "form": {"text": "x"}})
    assert refused.status_code in (401, 403)
    stolen = browser_intent(ann.page(), "tasks.add")
    bob = Visitor(asgi, "/desk")
    bob.page()
    assert post(asgi, bob.cookie, stolen).status_code in (401, 403)


def test_what_the_page_would_get_wrong_raises_with_the_line_to_write():
    app = App.boot("Raises")

    class Page(Component):
        child = staticmethod(lambda: None)

        def render(self):
            return div(self.child(), id=self.id)

    class Other(Component):
        id = "tasks"
        n = MorphState(0)

        def render(self):
            return div(id=self.id)

    app.add(Page)
    page = app.behavior.get("page")
    for child, error, text in [
        (Tasks, ValueError, "Tasks"),
        (lambda: Tasks(), LookupError, r"app\.add\(Tasks\)"),
        (lambda: Tasks("milk"), TypeError, "positional"),
    ]:
        Page.child = staticmethod(child) if child is not Tasks else staticmethod(lambda: Tasks)
        with pytest.raises(error, match=text):
            page.render()
    app.add(Tasks)
    Page.child = staticmethod(lambda: [Tasks(), Tasks()])
    with pytest.raises(ValueError, match=r"Tasks\(id='second_tasks'\)"):
        page.render()
    Page.child = staticmethod(lambda: Other())
    with pytest.raises(LookupError, match="id 'tasks' of Other belongs to another component, Tasks"):
        page.render()
    Page.child = staticmethod(lambda: Tasks())
    assert page.render() is not None  # the errors before left no mark


def test_a_page_can_paint_a_component_again_after_an_error():
    class Flaky(Component):
        id = "flaky"
        n = MorphState(0)
        fail = True

        def render(self):
            if Flaky.fail:
                Flaky.fail = False
                raise OSError("no answer")
            return div("fine", id=self.id)

    class Home(Component):
        def render(self):
            try:
                return div(Flaky())
            except OSError:
                return div(Flaky())

    app = App.boot("Again")
    app.add(Flaky, Home)
    assert "fine" in app.behavior.get("home").__render__()


def test_two_classes_of_one_name_from_two_files_are_two():
    def written_in(file):
        scope = {"__name__": "routes", "Component": Component, "MorphState": MorphState, "div": div}
        code = "class Same(Component):\n    n = MorphState(0)\n    def render(self):\n        return div(id=self.id)\n"
        exec(compile(code, file, "exec"), scope)
        return scope["Same"]

    one, again, other = written_in("a.py"), written_in("a.py"), written_in("b.py")
    app = App.boot("Same")
    app.add(one)
    with painting_for(app.behavior):
        assert again().render() is not None
        with pytest.raises(LookupError, match="another component, Same"):
            other().render()


def test_a_component_inside_itself_raises():
    class Loop(Component):
        n = MorphState(0)

        def render(self):
            return div(Loop(), id=self.id)

    app = App.boot("Loop")
    app.add(Loop)
    with pytest.raises(ValueError, match="twice"):
        app.behavior.get("loop").render()


def test_arguments_belong_to_app_add():
    class Tabs(Component):
        current = RefState(0)

        def render(self, items=()):
            return div(*items, id=self.id)

    class Home(Component):
        given = False

        def render(self):
            return div(Tabs(items=["now"]) if self.given else Tabs(), id=self.id)

    app = App.boot("Args")
    app.add(Tabs(items=["one", "two"]), Home)
    home = app.behavior.get("home")
    assert "onetwo" in home.__render__()
    Home.given = True
    with pytest.raises(TypeError, match=r"tabs = Tabs\(\.\.\.\), write app\.add\(tabs\)"):
        home.render()


def test_without_state_and_actions_it_is_only_markup():
    assert div(Label("a"), Label(text="b")).__render__(pretty=False) == (
        "<div><div>label a</div><div>label b</div></div>"
    )


def test_outside_a_page_it_shows_the_start_values_and_the_log_says_so(caplog):
    assert "tasks: none." in Tasks().__render__()  # no app: a test, a static file
    app, _asgi = _site(_desk, Tasks)
    caplog.clear()
    assert "tasks: none." in Tasks().__render__()
    assert "Tasks() is painted outside a page" in caplog.text


def test_without_a_channel_a_page_paints_the_state_of_the_app():
    app = App.boot("Level 1", level=1)
    app.add(Desk, Tasks)
    with app.trust():
        app.dispatch("tasks.add", text="milk")
    assert "tasks: milk." in app.behavior.get("desk").__render__()

class Basket(Component):
    skus = MorphState(())
    seen = RefState(0)

    def render(self, on_change=None):
        return div(f"basket: {', '.join(self.skus) or 'empty'}.")

    @action
    def put(self, sku: str = ""):
        self.skus = (*self.skus, sku)


class Shelf(Component):
    def render(self, on_pick=None):
        return div(
            Basket(),
            button("Write", **bind(self.write)),
            button("Call", **bind(self.call)),
            button("Callback", **bind(self.pick)),
            button("Later", **bind(self.later)),
        )

    @action
    def write(self):
        Basket().skus = (*Basket().skus, "tea")
        Basket().seen += 1
        return update_with(Basket())

    @action
    def call(self):
        Basket().put("tea")
        return update_with(Basket())

    @action
    def pick(self):
        self.on_pick("tea")
        return update_with(Basket())

    @action
    async def later(self):
        await asyncio.to_thread(lambda: Basket().put("tea"))
        return update_with(Basket())


@pytest.mark.parametrize("name", ["write", "call", "pick", "later"])
def test_a_component_named_in_an_action_is_the_one_of_the_app(name):
    """``Basket()`` there was a new object: what the action wrote on it was gone, without an error."""
    shelf = Shelf(on_pick=lambda sku: Basket().put(sku))
    app, asgi = _site(lambda: _html(div(shelf)), Basket, shelf)
    ann, bob = Visitor(asgi), Visitor(asgi)
    for skus in ("tea", "tea, tea"):
        [paint] = ann.click(f"shelf.{name}")
        assert paint["target"] == "#basket" and f"basket: {skus}." in paint["html"]
    assert "basket: tea, tea." in ann.page() and "basket: empty." in bob.page()
    assert app.behavior.get("basket").skus == ()  # nothing of a visitor stays on the object


def test_the_same_without_a_server():
    app = App.boot("Child", level=1)
    app.add(Basket, Shelf)
    assert "basket: tea." in str(app.dispatch("shelf.write"))
    assert "basket: tea, tea." in str(app.dispatch("shelf.call"))
    assert Basket() is not app.behavior.get("basket")  # outside of a page and an action: a new one


@pytest.mark.parametrize("write", [
    lambda basket: setattr(basket, "note", "of ann"),
    lambda basket: delattr(basket, "color"),
])
def test_a_page_cannot_write_on_the_component_that_every_visitor_shares(write):
    """``Basket().note = ...`` in a page would be on the page of the next visitor."""
    basket = Basket()
    basket.color = "red"  # at the start of the app: free

    class Writer(Component):
        def render(self):
            self.mine = "x"  # on the copy of this paint: free
            write(Basket())
            return div(Basket())

    for home in (lambda: _html(div(Writer())), lambda: write(Basket())):
        app, asgi = _site(home, basket)
        with pytest.raises(AttributeError, match=r"Basket\.(note|color) is no state, and every visitor has this one Basket"):
            Visitor(asgi).page()
        assert "note" not in vars(basket) and basket.color == "red"


class Rows(UserList): ...


@dataclass(frozen=True)
class Choice:
    names: object


class Option(NamedTuple):
    name: str
    choices: Sequence[str] = ()


ONE = ["x"]


# what it is, whether a component may keep it on ``self``, whether the app may give it as an input
@pytest.mark.parametrize(("value", "kept", "given"), [
    ([], False, True),  # an input that is a plain list or dict is read-only in a page and an action
    ({"a": [1]}, False, True),
    (([],), False, True),
    (set(), False, False),
    (deque(), False, False),
    (Rows(), False, False),
    (UserDict(), False, False),
    (defaultdict(list), False, False),
    (({"x"},), False, False),
    ([{"a": {"x"}}], False, False),
    (Choice([]), False, False),
    ([Option("size", ["s"])], False, True),  # a named tuple is read-only in the same way
    (Option("size", ({"s"},)), False, False),
    ([Choice(ONE), ONE], False, False),  # one list, read-only only in one of its places
    ((Choice(({"x"},)),), False, False),
    (MappingProxyType({"a": []}), False, False),
    (("a", frozenset("x")), True, True),
    (Choice(("a",)), True, True),
    (threading.Lock(), True, True),  # a handle, a function, a component: what they do is the app's affair
    (print, True, True),
    (Tasks(), True, True),
], ids=lambda value: type(value).__name__)
def test_what_every_visitor_shares_cannot_be_changed(value, kept, given):
    """``Basket().tags.append(...)`` in a page or an action would be on the page of the next visitor."""
    basket, running = Basket(), Basket(id="running")
    basket.tags = value
    app = App.boot("Child")
    app.add(running)

    def later():
        running.tags = value

    for start, allowed in (
        (lambda: app.add(basket), kept),
        (later, kept),
        (lambda: app.add(Shelf(on_pick=value)), given),
    ):
        if allowed:
            start()
        else:
            with pytest.raises(TypeError, match=r"\.(tags|on_pick) has a \w+, and every visitor has this one"):
                start()


def test_only_a_state_may_start_with_a_list():
    class Kept:
        def __get__(self, inst, owner=None):
            return self if inst is None else vars(inst)["kept"]

        def __set__(self, inst, value):
            vars(inst)["kept"] = value

    class Holder(Component):
        kept = Kept()

        def render(self):
            return div()

    holder = Holder()
    holder.kept = []
    with pytest.raises(TypeError, match="Holder.kept has a list"):
        App.boot("Child").add(holder)


def test_a_list_that_links_to_itself_does_not_hang_the_start():
    around = []
    around.append(around)
    with pytest.raises(TypeError, match="Shelf.on_pick has a set"):
        App.boot("Child").add(Shelf(on_pick=[around, set()]))
    App.boot("Child").add(Shelf(on_pick=[around, Option("size")]))


@pytest.mark.parametrize("change", [lambda got: got["a"].append("ann"), lambda got: got.update(b=1)])
def test_a_page_cannot_change_the_list_in_an_input_for_the_next_visitor(change):
    class Tray(Basket):
        id = "tray"

        def render(self, on_change={"a": ["x"]}):
            return div(str(on_change))

    app, asgi = _site(lambda: _html(div(change(Tray().on_change))), Tray)
    with pytest.raises(RuntimeError, match="Tray.on_change is changed in place"):
        Visitor(asgi).page()
    assert app.behavior.get("tray").on_change == {"a": ["x"]}


class Picks(Component):
    """A state and an input that the app gives as lists, the input also in a named tuple."""

    value = MorphState(())
    seen = RefState(())

    def render(self, options: Sequence[Option] = (Option("size", ["s"]),), more: Sequence[str] = ["m"]):
        shown = f"value {'+'.join(map(str, self.value))}, choices {'+'.join(options[0].choices)}, more {'+'.join(more)}."
        options[0].choices.append("painted")
        more.append("painted")
        return div(shown, button("add", **bind(self.add)), button("change", **bind(self.change)))

    @action
    def add(self):
        self.seen.append("mine")
        self.value = [*self.value, "mine", len(self.seen)]

    @action
    def change(self):
        with pytest.raises(RuntimeError, match="Picks.options is changed in place"):
            self.options[0].choices.append("mine")
        self.value = ["refused"]


@pytest.mark.parametrize("given", [
    {},
    {"options": [Option("size", ["s"])], "more": ["m"]},
    {"options": (Option("size", ["s"]),)},
], ids=["defaults", "lists", "tuple"])
def test_lists_that_the_app_gives_are_not_shared_by_visitors(given):
    """A start value: each visitor has a copy. An input: each paint has a copy, and in an action it is read-only."""
    start = ["a"]
    _app, asgi = _site(lambda: _html(div(Picks())), Picks(value=start, seen=["x"], **given))
    fresh = "value a, choices s, more m."
    ann, bob = Visitor(asgi), Visitor(asgi)
    assert fresh in ann.page()
    assert "value a+mine+2, choices s, more m." in str(ann.click("picks.add"))
    assert "value a+mine+2+mine+3, choices s, more m." in str(ann.click("picks.add"))
    assert fresh in bob.page()
    assert "value refused, choices s, more m." in str(ann.click("picks.change"))
    assert fresh in bob.page()
    assert start == ["a"]


class Fewer(Picks):
    def render(self):  # leaves the inputs out and reads their defaults
        shown = f"choices {'+'.join(self.options[0].choices)}, more {'+'.join(self.more)}."
        self.options[0].choices.append("painted")
        self.more.append("painted")
        return div(shown, f"then {'+'.join(self.more)}.")


def test_a_default_that_a_subclass_leaves_out_is_not_shared_by_visitors():
    _app, asgi = _site(lambda: _html(div(Fewer())), Fewer)
    for _ in range(2):
        page = Visitor(asgi).page()
        assert "choices s, more m." in page
        assert "then m+painted." in page  # one paint sees what it changed


@pytest.mark.parametrize("state", [
    MorphState((), backend="client"), MorphState((), backend="store"), MorphState((), backend=DictBackend()),
], ids=["client", "store", "own"])
def test_a_state_that_gives_no_copy_does_not_start_with_a_list(state):
    kind = type("Kept", (Component,), {"value": state, "render": lambda self, note="": div(note)})
    App.boot("Child").add(kind(value=("a",)))
    with pytest.raises(TypeError, match=r"Kept.value has a list.*backend=.* starts with a tuple"):
        App.boot("Child").add(kind(value=["a"]))


@pytest.mark.parametrize("state", [
    MorphState(()), MorphState((), shared=True), RefState(()), RefState((), shared=True),
], ids=["MorphState", "MorphState-shared", "RefState", "RefState-shared"])
def test_a_list_that_a_state_starts_with_is_copied_for_each_visitor(state):
    def render(self, note=""):
        shown = f"value {'+'.join(self.value)}."
        self.value.append("painted")
        return div(shown, note)

    kind = type("Kept", (Component,), {"value": state, "render": render})
    _app, asgi = _site(lambda: _html(div(kind())), kind(value=["a"]))
    for _ in range(2):
        assert "value a." in Visitor(asgi).page()


def test_an_equal_tuple_beside_a_named_one_stays_what_it_is():
    class Row(NamedTuple):
        size: Sequence[str]
        option: object

    picks = Picks(options=[Row([], Option("s", "m")), Row([], ("s", "m"))])
    App.boot("Child").add(picks)
    with acting():
        assert [type(row.option) for row in picks.options] == [Option, tuple]


def test_a_page_cannot_change_a_list_in_a_named_tuple_or_a_start_value():
    _app, asgi = _site(lambda: _html(div(Picks().options[0].choices.append("x"))), Picks(value=["a"]))
    with pytest.raises(RuntimeError, match="Picks.options is changed in place"):
        Visitor(asgi).page()

    _app, asgi = _site(lambda: _html(div(Picks().value.append("x") or Picks())), Picks(value=["a"]))
    for _ in range(2):
        assert "value a," in Visitor(asgi).page()


def test_an_action_that_names_a_component_the_app_does_not_have():
    app = App.boot("Child", level=1)
    app.add(Shelf)
    with pytest.raises(LookupError, match=r"Basket is not part of the app: write app.add\(Basket\) after build\(\)"):
        app.dispatch("shelf.write")
