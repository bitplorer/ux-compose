"""The inputs of a component are the parameters of ``render``. Its actions read them as ``self.<name>``."""
from __future__ import annotations

import asyncio
import functools
import inspect
import textwrap

import pytest

from tests.visitor_flow import boot, browser_post, visit
from ux_compose import App, Component, MorphState, action, bind, button, div, p, update_with
from ux_compose.build import build


class Pick(Component):
    value = MorphState("one")

    def render(self, items=(("one", "One"), ("two", "Two")), label="Pick", on_change=None):
        return div(
            *(button(text, aria_pressed=str(key == self.value), **bind(self.choose, key=key)) for key, text in items),
            aria_label=label,
        )

    @action
    def choose(self, key: str = ""):
        if key in dict(self.items):
            if self.on_change:
                self.on_change(key)
            self.value = key


def _app(*components):
    app = App.boot("inputs", strict_caps=False)
    app.add(*components)
    return app


def test_an_action_reads_what_the_app_gave_and_the_defaults():
    got = []
    pick = Pick(on_change=got.append)
    app = _app(pick)
    app.dispatch("pick.choose", key="two")
    app.dispatch("pick.choose", key="none of them")
    assert (got, pick.value, pick.label) == (["two"], "two", "Pick")


def test_two_instances_have_their_own_inputs():
    first, second = Pick([("a", "A")], id="first"), Pick([("b", "B")], id="second", label="Second")
    app = _app(first, second)
    app.dispatch("first.choose", key="b")
    app.dispatch("second.choose", key="b")
    assert (first.value, second.value, first.label, second.label) == ("one", "b", "Pick", "Second")


def test_a_state_takes_its_start_value_by_name_and_each_visitor_has_their_own():
    _app_, asgi, pick = boot(Pick(value="two"))
    ann, page = visit(asgi)
    assert page.count('aria-pressed="True"') == 1 and pick.value == "two"
    assert browser_post(asgi, ann, "pick.choose", {"key": "one"}).status_code == 200
    chosen = [visit(asgi, who)[1].split('aria-pressed="True"')[1].split("<")[0].split(">")[1].strip() for who in (ann, "")]
    assert chosen == ["One", "Two"]


def test_what_one_visitor_does_leaves_nothing_on_the_shared_object():
    pick = Pick(label="Mine")
    app = _app(pick)
    before = dict(vars(pick))
    pick.render(items=[("ann", "Ann")])
    app.dispatch("pick.choose", key="two")
    assert {k: v for k, v in vars(pick).items() if k != "value"} == {k: v for k, v in before.items() if k != "value"}
    assert "ann" not in dict(pick.items)


@pytest.mark.parametrize("name", ["value", "choose", "bind_behavior"])
def test_an_input_has_a_name_of_its_own(name):
    def render(self, **_kw):
        return div()

    render.__signature__ = inspect.Signature(
        [inspect.Parameter("self", inspect.Parameter.POSITIONAL_ONLY), inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, default="")]
    )
    with pytest.raises(TypeError, match=rf"Mine\.{name} is .* and an input of render"):
        type(Component)("Mine", (Pick,), {"render": render})


@pytest.mark.parametrize("hidden", [(("three", "Three"),), MorphState(())], ids=["attribute", "state"])
def test_a_subclass_cannot_hide_an_input_of_render(hidden):
    with pytest.raises(TypeError, match=r"Mine\.items is .* and an input of render"):
        type(Component)("Mine", (Pick,), {"items": hidden})


def test_an_input_is_not_assigned():
    class Sets(Pick):
        @action
        def swap(self):
            self.items = ()

    sets = Sets()
    with pytest.raises(AttributeError, match=r"Sets\(items=\.\.\.\)"):
        sets.items = ()
    class Own(Pick):
        def __init__(self):
            super().__init__()
            self.items = ()

    with pytest.raises(AttributeError, match=r"super\(\).__init__\(items=\.\.\.\)"):
        Own()
    with pytest.raises(AttributeError, match=r"Sets\(items=\.\.\.\)"):
        _app(sets).behavior.dispatch("sets.swap")


def test_a_subclass_changes_a_default_and_adds_an_input():
    class Trees(Pick):
        value = MorphState("oak")

        def render(self, items=(("oak", "Oak"), ("ash", "Ash")), note="", **inputs):
            return div(super().render(items=items, **inputs), p(note))

    class Pines(Trees):
        pass

    for cls in (Trees, Pines):
        got = []
        trees = cls(note="Local", label="Trees", on_change=got.append)
        page = trees.__render__()
        assert "Oak" in page and "Local" in page and 'aria-label="Trees"' in page
        _app(trees).dispatch(f"{trees.id}.choose", key="ash")
        assert got == ["ash"] and trees.value == "ash"


def test_a_subclass_gives_a_method_of_its_own_as_an_input():
    class Mine(Pick):
        got = MorphState("")

        def __init__(self):
            super().__init__(on_change=self.keep, value="two")

        def keep(self, key):
            self.got = key

    mine = Mine()
    _app(mine).dispatch("mine.choose", key="one")
    assert (mine.got, mine.value) == ("one", "one")


def test_a_subclass_runs_the_constructor_that_its_parent_wrote():
    class Mine(Pick):
        def __init__(self, more=1, **inputs):
            super().__init__(label="Mine", **inputs)
            self.more = more

    class Plain(Mine):
        pass

    class Adds(Mine):
        def render(self, note="", **inputs):
            return div(super().render(**inputs), p(note))

    for cls in (Plain, Adds):
        assert (cls().label, cls().more, cls(more=2, value="two").value) == ("Mine", 1, "two")
        assert 'aria-label="Mine"' in cls().__render__()
    assert "Local" in Adds(note="Local").__render__()


def test_a_subclass_whose_render_takes_nothing_has_the_defaults():
    class Plain(Pick):
        def render(self):
            return div(super().render())

    plain = Plain(id="second", value="two")
    _app(plain).dispatch("second.choose", key="one")
    assert (plain.value, plain.label) == ("one", "Pick")
    with pytest.raises(TypeError, match="Plain: unexpected keyword argument 'label'"):
        Plain(label="Mine")


def test_super_render_with_another_value_is_for_this_paint_only():
    class Card(Pick):
        def render(self, label="Woods", **inputs):
            return super().render(label=f"{label}: {self.value}", **inputs)

    card = Card()
    _app(card).dispatch("card.choose", key="two")
    assert 'aria-label="Woods: two"' in card.__render__() and card.label == "Woods"


def _keep(key):
    """An on_change."""


@pytest.mark.parametrize(
    ("seen", "painted", "raises"),
    [
        (None, _keep, True),
        (None, "own", True),
        (_keep, lambda key: None, True),
        ("own", _keep, True),
        (_keep, _keep, False),
        ("own", "own", False),
        ("choose", "choose", False),
        (None, "choose", True),
        ("own", "choose", True),
        (_keep, None, False),
        (None, "a text", False),
        (None, div("a tag"), False),
    ],
)
def test_a_function_for_one_paint_only_raises_as_the_action_would_skip_it(seen, painted, raises):
    class Card(Pick):
        def __init__(self):
            super().__init__(on_change=self._mine(seen))

        def _mine(self, given):
            """The name of a method or of an action: that one of this component."""
            return getattr(self, given) if given in ("own", "choose") else given

        def own(self, key):
            """An on_change."""

        def render(self, **inputs):
            return super().render(**{**inputs, "on_change": self._mine(painted)})

    card = Card()
    _app(card)
    if not raises:
        assert "One" in card.__render__()
        return
    with pytest.raises(TypeError, match=r"actions of Card do not see.*make it the default of on_change in the render of Card"):
        card.__render__()


def test_a_function_as_the_default_of_a_subclass_is_seen_by_its_actions():
    got = []

    class Card(Pick):
        def render(self, on_change=got.append, **inputs):
            return super().render(on_change=on_change, **inputs)

    card = Card()
    app = _app(card)
    assert "One" in card.__render__()
    app.dispatch("card.choose", key="two")
    assert got == ["two"]


def test_a_component_without_actions_takes_a_function_for_one_paint():
    class Rows(Component):
        def render(self, rows=tuple):
            return div(*map(p, rows()))

    class Two(Rows):
        def render(self):
            return super().render(rows=lambda: ("one", "two"))

    assert "two" in Two().__render__()


def test_a_subclass_has_a_start_value_of_its_own_and_a_render_without_parameters():
    class Second(Pick):
        value = MorphState("two")

        def render(self):
            return div(super().render())

    assert 'aria-pressed="True"' in Second().__render__()
    assert (Second().value, Second(value="one").value) == ("two", "one")


@pytest.mark.parametrize("given", [{}, {"names": ["Ann"], "ages": {"Ann": 7}}], ids=["default", "given"])
def test_an_action_cannot_change_an_input_in_place(given):
    class Names(Component):
        n = MorphState(0)

        def render(self, names=["Ann"], ages={"Ann": 7}):
            return div(*names, *map(str, ages.values()))

        @action
        def add(self):
            self.names.append("Eve")

        @action
        def age(self):
            self.ages["Ann"] = 8

    names = Names(**given)
    app = _app(names)
    before = names.__render__()
    for name in ("add", "age"):
        with pytest.raises(RuntimeError, match="changed in place.*An input stays as the app gave it"):
            app.dispatch(f"names.{name}")
    assert names.__render__() == before


def test_an_action_does_not_get_a_default_for_what_the_address_of_the_page_gives(tmp_path):
    pages = tmp_path / "url_input_app" / "routes" / "shop"
    pages.mkdir(parents=True)
    (tmp_path / "url_input_app" / "__init__.py").write_text("", encoding="utf-8")
    source = """
        from ux_compose import Component, MorphState, action, bind, button, div

        class Sku(Component):
            bought = MorphState("")

            def _name(self):
                return self.sku

            def render(self, sku="none", note="local"):
                return div(self._name(), button("Buy", **bind(self.buy, sku=sku)))

            @action
            def buy(self, sku: str = ""):
                self.bought = sku + self.note
                return []

            @action
            def log(self, sku: str = ""):
                pass

            @action
            def wrong(self):
                self.bought = self.sku

            @action
            def repaint(self):
                self.bought = "x"
    """
    (pages / "[sku].py").write_text(textwrap.dedent(source), encoding="utf-8")
    app, asgi = build(tmp_path / "url_input_app", live="null")[:2]
    from starlette.testclient import TestClient

    # No paint before it: another worker may have painted the page.
    with pytest.raises(AttributeError, match=r"Sku.sku comes from the address of the page.*bind\(self\..*, sku=sku\)"):
        app.behavior.dispatch("sku.wrong")
    assert "oak" in TestClient(asgi).get("/shop/oak").text
    assert not app.behavior.dispatch("sku.log", sku="oak")  # nothing changed: this page is not painted
    app.behavior.dispatch("sku.buy", sku="oak")
    assert app.behavior.get("sku").bought == "oaklocal"
    with pytest.raises(RuntimeError, match="Sku: sku comes from the address of the page.*a component of its own"):
        app.behavior.dispatch("sku.repaint")


@pytest.mark.parametrize(("name", "near"), [("lable", "label"), ("itmes", "items"), ("valeu", "value"), ("zzz", None)])
def test_a_wrong_name_is_told_with_the_nearest_one(name, near):
    with pytest.raises(TypeError) as error:
        Pick(**{name: ""})
    end = f". Did you mean {near!r}?" if near else ""
    assert str(error.value) == f"Pick: unexpected keyword argument {name!r}{end}"


def test_a_method_that_paints_reads_what_this_paint_got():
    class Rows(Component):
        def _all(self):
            return [p(row) for row in self.rows]

        def render(self, rows=("start",)):
            return div(*self._all())

    class Mine(Rows):
        def render(self, note="", **inputs):
            return div(super().render(rows=("super",), **inputs), *self._all())

    assert "start" in Rows().__render__() and "given" in Rows(rows=["given"]).__render__()
    rows = Rows(rows=["given"])
    assert "now" in str(rows.render(rows=["now"])) and "given" in str(rows.render())
    assert "super" in Mine().__render__() and "start" in Mine().__render__()


def test_a_function_is_an_input_like_any_other_and_runs_at_each_paint():
    rows = ["one"]

    class Rows(Component):
        def render(self, rows=lambda: ()):
            return div(*map(p, rows()))

    shown = Rows(rows=lambda: tuple(rows))
    assert "two" not in shown.__render__()
    rows.append("two")
    assert "two" in shown.__render__() and Rows().rows() == ()


def test_an_input_that_is_needed_and_missing_says_so():
    class Needs(Component):
        def render(self, title):
            return div(title)

    with pytest.raises(AttributeError, match=r"Needs\(title=\.\.\.\)"):
        Needs().title
    assert Needs("Hello").title == "Hello"


def test_the_class_shows_its_inputs_and_start_values():
    assert list(inspect.signature(Pick).parameters) == ["items", "label", "on_change", "id", "value"]


async def _send(text):
    raise AssertionError("nothing awaits this")


class _Mailer:
    async def send(self, text):
        raise AssertionError("nothing awaits this")


class _AsyncCall:
    async def __call__(self, text):
        raise AssertionError("nothing awaits this")


class Send(Component):
    done = MorphState("")

    def render(self, on_send=None):
        return div(self.done)

    @action
    def send(self):
        self.on_send("x")
        self.done = "sent"


@pytest.mark.parametrize("given", [_send, functools.partial(_send), _Mailer().send, _AsyncCall()], ids=["def", "partial", "method", "object"])
def test_an_async_input_is_refused_where_no_action_can_await_it(given):
    with pytest.raises(TypeError, match=r"Send\(on_send=...\) is async"):
        Send(on_send=given)
    with pytest.raises(TypeError, match=r"Mine\(on_send=...\) is async"):

        class Mine(Send):
            def render(self, on_send=given):
                return super().render()


def test_an_async_input_of_one_paint_is_refused_as_well():
    with pytest.raises(TypeError, match="got a function that the actions of Send do not see"):
        Send().render(on_send=_send)


def test_an_async_default_of_a_parent_without_actions_is_refused_in_the_action():
    class Shown(Component):
        def render(self, on_send=_send):
            return div()

    class Sender(Shown):
        @action
        def send(self):
            self.on_send("x")

    app = App.boot("async", strict_caps=False)
    app.add(Sender)
    with pytest.raises(TypeError, match=r"Sender\(on_send=...\) is async"):
        app.dispatch("sender.send")


def test_an_async_input_is_fine_where_render_awaits_or_only_passes_it_on():
    class Rows(Component):
        async def render(self, items=None):
            return div(*await items())

    class Page(Component):
        def render(self, on_send=None):
            return div()

    assert Rows(items=_send) and Page(on_send=_send)


async def _async_render(self):
    return div()


@pytest.mark.parametrize("kind", ["def", "async def", "of its parent", "of its child"])
def test_a_component_with_actions_and_an_async_render_is_an_error_where_it_is_written(kind):
    def sync(self): ...

    async def wait(self): ...

    go = {"go": action(wait if kind == "async def" else sync)}
    bases, body = (Component,), {"render": _async_render, **go}
    if kind == "of its parent":
        bases, body = (type("Base", (Component,), {"render": lambda self: div(), **go}),), {"render": _async_render}
    if kind == "of its child":
        bases, body = (type("Base", (Component,), {"render": _async_render}),), go
    with pytest.raises(TypeError, match=r"Rows.go paints Rows again.*Write def render"):
        type("Rows", bases, body)


def test_an_async_render_that_nothing_can_wait_for_says_so():
    class Slow(Component):
        async def render(self):
            return div()

    for paint in (lambda: update_with(Slow()), lambda: str(div(Slow()))):
        with pytest.raises(TypeError, match="Slow.render is async, and only the page itself"):
            paint()


def test_an_async_action_awaits_its_async_input():
    got = []

    async def keep(text):
        got.append(text)

    class Later(Component):
        done = MorphState("")

        def render(self, on_send=None):
            return div(self.done)

        @action
        async def send(self):
            await self.on_send("x")

    app = App.boot("async", strict_caps=False)
    app.add(Later(on_send=keep))
    asyncio.run(app._behavior.async_dispatch("later.send"))
    assert got == ["x"]
