"""``class Desk(Component, signed_in="/login")``: nothing of it reaches a visitor who is not signed in."""
from __future__ import annotations

import logging
import sys
import textwrap

import pytest
from starlette.testclient import TestClient

from tests.visitor_flow import browser_intent, next_cookie, post, visit
from ux_behavior import AuthorityError
from ux_compose import Component, MorphState, action, div, update_with
from ux_compose.build import build

FILES = {
    "guarded_parts.py": """
        from ux_compose import Component, MorphState, action, bind, button, div, input_, post_form

        ran = []

        class Desk(Component, signed_in="/login"):
            notes = MorphState(0)

            def render(self):
                ran.append("render")
                return div(f"secret {self.notes}", button("Write", **bind(self.write)))

            @action
            def write(self, count: int = 1):
                ran.append("write")
                self.notes += count

            @action
            async def later(self):
                ran.append("later")

        class Rows(Desk):  # signed_in= is inherited, and so are the actions
            def render(self, title="Rows"):
                return div(f"secret {title}")
    """,
    "routes/desk.py": "from guarded_parts import Desk as Base\nclass Desk(Base):\n    pass\n",
    "routes/login.py": """
        from ux_compose import Component, action, bind, button, div, sign_in

        class Login(Component):
            def render(self):
                return div(button("In", **bind(self.enter)))

            @action
            def enter(self):
                return sign_in(7, to="/desk")
    """,
    "routes/home.py": """
        from guarded_parts import Rows
        from routes.desk import Desk
        from ux_compose import Component, action, bind, button, div, input_, morph_play, post_form, update_with

        class Home(Component):
            def render(self):
                desk = Desk()
                return div(
                    "welcome", desk, Rows(),
                    *(button(name, **bind(getattr(self, name))) for name in ("paint", "html", "html_class", "html_id", "html_selector", "play", "call", "none")),
                    button("Direct", **bind(desk.write, count=2)),
                    button("Later", **bind(desk.later)),
                    post_form(input_(name="count"), button("Typed", **bind(desk.write))),
                )

            @action
            def paint(self):
                return update_with(Desk())

            @action
            def html(self):
                return update_with(Desk(), html="<div id='desk'>secret</div>")

            @action
            def html_class(self):
                return update_with(Desk, html="<div id='desk'>secret</div>")

            @action
            def html_id(self):
                return update_with("desk", html="<div id='desk'>secret</div>")

            @action
            def html_selector(self):
                return update_with("#desk", html="<div id='desk'>secret</div>")

            @action
            def play(self):
                return morph_play("desk", None, component=Desk())

            @action
            def call(self):
                Desk().write()
                return []

            @action
            def none(self):
                return update_with(self)
    """,
}


@pytest.fixture
def site(tmp_path, monkeypatch):
    for name, text in FILES.items():
        file = tmp_path / name
        file.parent.mkdir(exist_ok=True)
        file.write_text(textwrap.dedent(text), encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    before = set(sys.modules)
    app, asgi, _ = build(tmp_path)
    app.add(sys.modules["guarded_parts"].Rows)
    ran = sys.modules["guarded_parts"].ran
    ran.clear()
    yield asgi, ran
    for name in set(sys.modules) - before:
        del sys.modules[name]


def _signed_in(asgi):
    cookie, page = visit(asgi, path="/login")
    answer = post(asgi, cookie, browser_intent(page, "login.enter"))
    assert answer.json()["ops"] == [{"op": "navigate", "href": "/desk"}]
    return next_cookie(cookie, answer)


def test_the_page_goes_to_the_login(site):
    asgi, ran = site
    client = TestClient(asgi, follow_redirects=False)
    for method in ("GET", "HEAD"):
        answer = client.request(method, "/desk")
        assert (answer.status_code, answer.headers["location"], answer.text) == (303, "/login", "")
    assert ran == []
    assert "secret 0" in visit(asgi, _signed_in(asgi), "/desk")[1]


def test_in_another_page_a_guest_gets_an_empty_tag_and_the_author_a_line_in_the_log(site, caplog):
    asgi, ran = site
    with caplog.at_level(logging.WARNING, "ux_compose"):
        pages = [visit(asgi, path="/home")[1] for _ in range(2)]
    for page in pages:
        assert "welcome" in page and "secret" not in page and page.count('<div hidden="hidden" id="') == 2
    said = [r.getMessage() for r in caplog.records if "not signed in" in r.getMessage()]
    assert len(said) == 2 and "Desk was shown" in said[0] and "signed_in='/login'" in said[0]
    assert ran == []
    page = visit(asgi, _signed_in(asgi), "/home")[1]
    assert "secret 0" in page and "secret Rows" in page and 'hidden="hidden"' not in page


@pytest.mark.parametrize("name", ["paint", "html", "html_class", "html_id", "html_selector", "play", "none"])
def test_an_update_from_another_component_holds_nothing_of_it(site, name):
    asgi, ran = site
    cookie, page = visit(asgi, path="/home")
    answer = post(asgi, cookie, browser_intent(page, f"home.{name}"))
    assert answer.status_code == 200 and "secret" not in answer.text and "hidden" in answer.text
    assert ran == []
    cookie = _signed_in(asgi)
    answer = post(asgi, cookie, browser_intent(visit(asgi, cookie, "/home")[1], f"home.{name}"))
    assert "secret" in answer.text


@pytest.mark.parametrize(("name", "sealed", "typed"), [
    ("desk.write", {"count": 2}, None),
    ("desk.write", {}, {"count": "7"}),
    ("desk.write", {}, {"count": "7", "mail": "x"}),  # refused values: the login comes first
    ("desk.write", {}, {"count": "many"}),
    ("desk.later", {}, None),
    ("home.call", {}, None),
])
def test_no_action_of_it_runs_and_the_visitor_goes_to_the_login(site, name, sealed, typed):
    asgi, ran = site
    cookie, page = visit(asgi, path="/home")
    controls = browser_intent(page, name, sealed) if typed is None else _typed(page, name, typed)
    answer = post(asgi, cookie, controls)
    assert (answer.status_code, answer.json()["ops"]) == (200, [{"op": "navigate", "href": "/login"}])
    assert ran == []


def _typed(page, name, typed):
    from tests.visitor_flow import page_controls

    control = next(c for c in page_controls(page) if c["action"] == name and c["form"])
    return {"action": name, "args": control["sealed"], "cap": control["cap"], "form": typed}


def test_after_the_sign_out_an_open_page_gets_nothing_more(site):
    asgi, ran = site
    cookie = _signed_in(asgi)
    page = visit(asgi, cookie, "/desk")[1]
    ran.clear()
    guest, _ = visit(asgi, path="/login")
    assert post(asgi, guest, browser_intent(page, "desk.write")).status_code == 401
    assert ran == []


def test_the_pure_asgi_host_sends_to_the_login_too(tmp_path):
    (tmp_path / "routes").mkdir()
    (tmp_path / "routes" / "vault.py").write_text(
        "from ux_compose import Component, div\n"
        "class Vault(Component, signed_in='/login'):\n    def render(self):\n        return div('secret')\n",
        encoding="utf-8",
    )
    answer = TestClient(build(tmp_path, host="asgi", live="null")[1], follow_redirects=False).get("/vault")
    assert (answer.status_code, answer.headers["location"], answer.text) == (303, "/login", "")


def test_without_a_request_nobody_is_signed_in():
    class Safe(Component, signed_in="/login"):
        n = MorphState(0)

        def render(self):
            return div("secret")

        @action
        def open(self): ...

    assert "secret" not in str(Safe().render()) + Safe().__render__() + str(div(Safe())) + str(update_with(Safe()))
    with pytest.raises(AuthorityError, match="Safe is for signed-in users only"):
        Safe().open()


@pytest.mark.parametrize("address", ["login", "", "//evil.test", "https://evil.test/", "/\\evil.test", "/a\nb", True])
def test_the_address_is_one_of_this_site(address):
    with pytest.raises(TypeError, match="signed_in= is the address of your login page"):
        type("Bad", (Component,), {}, signed_in=address)


@pytest.mark.parametrize("name", ["__render__", "__async_render__", "__iter__", "_before_action", "render"])
def test_a_class_whose_paint_or_action_would_go_past_it_is_refused(name):
    base = type("Plain", (), {name: lambda self, **kw: "secret"})
    with pytest.raises(TypeError, match=f"signed_in=, which {name} would go past"):
        type("Bad", (base, Component), {}, signed_in="/login")
