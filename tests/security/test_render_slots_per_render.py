"""One instance serves every visitor: what a render is given ends with that render."""
from __future__ import annotations

import textwrap
import threading

from ux_compose import App, Component, div
from ux_compose.build import build

WAIT_S = 30  # only a broken test gets here


class Titled(Component):
    id = "titled"

    def render(self, title="Piece"):
        return div(self.title, id=self.id)


def _app(*components):
    app = App.boot("slots", strict_caps=False)
    app.add(*components)
    return app.behavior


def test_a_visitors_inputs_do_not_show_in_the_next_render():
    titled = _app(Titled).get("titled")
    before = titled.__render__()
    assert "ALICE" in str(titled.render(title="ALICE"))
    assert titled.__render__() == before


def test_what_a_render_without_params_writes_ends_with_it():
    visitor = ["Alice"]

    class Hello(Component):
        id = "hello"

        def render(self):
            if visitor[0]:
                self.greeting = f"Hi {visitor[0]}"
            return div(getattr(self, "greeting", "Hi guest"), id=self.id)

    hello = _app(Hello).get("hello")
    assert "Hi Alice" in hello.__render__()
    visitor[0] = None  # the next visitor is not signed in
    assert "Hi guest" in hello.__render__()


def test_a_render_without_params_paints_what_it_gave_to_super():
    class Mine(Titled):
        id = "mine"

        def render(self):
            return super().render(title="Mine")

    mine = _app(Mine).get("mine")
    assert "Mine" in mine.__render__()
    assert mine.title == "Piece"


def test_one_visitors_url_does_not_show_in_the_next_page(tmp_path):
    """``routes/visit/[title].py``: the host calls ``render(title=...)`` on the shared unit."""
    from starlette.testclient import TestClient

    pages = tmp_path / "slot_route_app" / "routes" / "visit"
    pages.mkdir(parents=True)
    (tmp_path / "slot_route_app" / "__init__.py").write_text("", encoding="utf-8")
    (pages / "[title].py").write_text(
        textwrap.dedent(
            """
            from ux_compose import Component, div

            class Title(Component):
                id = "visit"

                def render(self, title="Piece"):
                    return div(title, id=self.id)
            """
        ),
        encoding="utf-8",
    )
    built = build(tmp_path / "slot_route_app", live="null")
    asgi = built[1]
    assert "alice-secret" in TestClient(asgi).get("/visit/alice-secret").text
    assert "alice-secret" not in TestClient(asgi).get("/visit/bob").text


def test_two_renders_at_once_both_get_the_stored_params():
    first_in, go = threading.Event(), threading.Event()

    class Greeting(Component):
        id = "greeting"

        def render(self, title):
            if threading.current_thread().name == "first":
                first_in.set()
                assert go.wait(WAIT_S)
            return div(title, id=self.id)

    inst = _app(Greeting(title="Hello")).get("greeting")
    first = threading.Thread(target=inst.render, name="first")
    first.start()
    try:
        assert first_in.wait(WAIT_S)
        assert "Hello" in inst.__render__()
    finally:
        go.set()
        first.join()


def test_two_renders_at_once_keep_what_each_wrote():
    """The second render starts after the first has written on self and before it reads that."""
    first_set, go = threading.Event(), threading.Event()
    seen = {}

    class Rows(Component):
        id = "rows"
        ROWS = ()

        def render(self, *, rows=()):
            self.ROWS = rows
            if rows == ("ALICE",):
                first_set.set()
                assert go.wait(WAIT_S)
            seen[rows] = self.ROWS
            return div(id=self.id)

    inst = _app(Rows).get("rows")
    first = threading.Thread(target=inst.render, kwargs={"rows": ("ALICE",)})
    first.start()
    try:
        assert first_set.wait(WAIT_S)
        inst.render(rows=("BOB",))
    finally:
        go.set()
        first.join()
    assert seen == {("ALICE",): ("ALICE",), ("BOB",): ("BOB",)}
