"""``class Desk(Component, signed_in="/login")``: nothing of it reaches a visitor who is not signed in."""
from __future__ import annotations

import inspect
import logging
import sys
import textwrap

import pytest
from starlette.testclient import TestClient

from tests.visitor_flow import boot, browser_intent, forget_modules_of, next_cookie, post, visit
from ux_behavior import AuthorityError
from ux_behavior.ops import Op
from ux_channel.protocol import ops as channel_ops
from ux_compose import App, Component, MorphState, action, bind, button, div, sign_in, update_with
from ux_compose.build import build
from ux_compose.component import painting_for
from ux_compose.helpers import _normalize_plan_ops
from ux_compose.wire.caps import ops_to_wire
from ux_motion import rise, scene

FILES = {
    "guarded_parts.py": """
        from ux_compose import App, Component, MorphState, action, bind, button, div, input_, post_form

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
        from ux_compose import App, Component, action, bind, button, div, sign_in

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
        from ux_compose import App, Component, action, bind, button, div, input_, morph_play, post_form, update_with

        class Home(Component):
            def render(self):
                desk = Desk()
                return div(
                    "welcome", desk, Rows(),
                    *(button(name, **bind(getattr(self, name))) for name in ("paint", "html", "html_class", "html_id", "html_selector", "play", "play_text", "call", "none")),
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
            def play_text(self):
                return morph_play("desk", None, component="<div id='desk'>secret</div>")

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
    app = build(tmp_path)
    asgi = app.asgi
    app.add(sys.modules["guarded_parts"].Rows)
    ran = sys.modules["guarded_parts"].ran
    ran.clear()
    yield asgi, ran
    forget_modules_of(tmp_path)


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


@pytest.mark.parametrize("name", ["paint", "html", "html_class", "html_id", "html_selector", "play", "play_text", "none"])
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
        "from ux_compose import App, Component, div\n"
        "class Vault(Component, signed_in='/login'):\n    def render(self):\n        return div('secret')\n",
        encoding="utf-8",
    )
    answer = TestClient(build(tmp_path, host="asgi", live="null")[1], follow_redirects=False).get("/vault")
    assert (answer.status_code, answer.headers["location"], answer.text) == (303, "/login", "")


@pytest.mark.parametrize("host", ["fastapi", "asgi"])
def test_a_page_with_inputs_and_one_with_an_address_go_to_the_login_too(tmp_path, monkeypatch, host):
    (tmp_path / "routes" / "shop").mkdir(parents=True)
    (tmp_path / "vault_card.py").write_text(
        "from ux_compose import App, Component, MorphState, action, bind, button, div\n"
        "ran = []\n"
        "class Vault(Component, signed_in='/login'):\n    n = MorphState(0)\n"
        "    def render(self, title='none', on_open=None):\n        ran.append('render')\n        return div(title, button('Open', **bind(self.open)))\n"
        "    @action\n    def open(self):\n        ran.append('open')\n        self.on_open()\n", encoding="utf-8")
    (tmp_path / "routes" / "safe.py").write_text(
        "from vault_card import Vault, ran\nsafe = Vault(title='secret', on_open=lambda: ran.append('app'))\n", encoding="utf-8")
    (tmp_path / "routes" / "shop" / "[sku].py").write_text(
        "from ux_compose import App, Component, div\nfrom vault_card import ran\n"
        "class Sku(Component, signed_in='/login'):\n    def render(self, sku: int):\n        ran.append('item')\n        return div('secret')\n",
        encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        live = {"live": "null"} if host == "asgi" else {}
        app = build(tmp_path, host=host, **live)
        asgi = app.asgi
        client = TestClient(asgi, follow_redirects=False)
        for path in ("/safe", "/shop/7"):
            answer = client.get(path)
            assert (answer.status_code, answer.headers["location"], answer.text) == (303, "/login", ""), path
        missing = client.get("/shop/seven")
        assert "secret" not in missing.text and missing.status_code in (303, 404)
        with pytest.raises(AuthorityError, match="signed-in users only"):
            app.dispatch("vault.open")
        assert sys.modules["vault_card"].ran == []
    finally:
        forget_modules_of(tmp_path)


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


def _every_op_with_a_place(at):
    """Each op that ux-channel has, now or later, with something secret in all it takes."""
    for name, make in inspect.getmembers(channel_ops, inspect.isfunction):
        params = inspect.signature(make).parameters
        if name.startswith("_") or make.__module__ != channel_ops.__name__ or not {"id", "target"} & params.keys():
            continue
        given = {p: {"title": "secret"} if p in ("props", "attrs", "detail") else "secret"
                 for p, param in params.items() if param.default is param.empty or p in ("detail", "props")}
        place = "target" if "target" in params else "id"
        yield name, dict(make(**{**given, place: at if place == "target" else at.removeprefix("#")}))
    yield "behavior", Op("ui", "morph", {"target": "safe" if at == "#safe" else at, "html": "secret"})
    bridge = channel_ops.bridge_update("safe", {"title": "secret"})
    yield "seq", channel_ops.seq(channel_ops.toast("x"), channel_ops.seq(bridge))
    yield "timer", channel_ops.timer_set("t", 5, bridge)
    yield "custom", {"op": "mine.fill", "target": at, "rows": ["secret"]}
    [play] = _normalize_plan_ops(scene("in").enter(at, rise.enter(ms=10), html="<b>secret</b>"))
    yield "plan", play
    yield "nested plan", {"op": "transition.play", "plan": {"steps": [{"target": at, "html": "secret"}]}}


@pytest.fixture
def parts():
    class Safe(Component, signed_in="/login"):
        n = MorphState(0)

        def render(self):
            return div("secret")

    class Other(Component):
        id = "safe-2"
        n = MorphState(0)

        def render(self):
            return div("open")

    app = App("Parts")
    app.add(Safe, Other)
    return app


@pytest.mark.parametrize("at", ["#safe", "#safe .rows", '[id="safe"] li'])
def test_no_op_for_it_reaches_a_guest_whatever_it_carries(parts, at, monkeypatch):
    seen = []
    for name, op in _every_op_with_a_place(at):
        if name.startswith(("bridge", "seq", "timer")) and at != "#safe":
            continue  # they have an id, not a selector
        with painting_for(parts.behavior):
            [sent] = ops_to_wire([op])
            assert sent["op"] == "morph" and sent["target"] == "#safe" and "secret" not in str(sent), name
            with monkeypatch.context() as patch:
                patch.setattr("ux_compose.component.current_user", lambda: 7)
                assert "hidden" not in str(ops_to_wire([op])), name
        seen.append(name)
    assert {"morph", "swap", "set_text", "set_attr", "behavior", "plan"} <= set(seen)


def test_the_op_of_another_component_stays(parts):
    for op in ({"op": "morph", "target": "#safe-2", "html": "open"}, {"op": "toast", "message": "#safe"},
               {"op": "bridge.update", "id": "list", "props": {"items": [{"id": "safe"}]}}):
        with painting_for(parts.behavior):
            assert ops_to_wire([op, op]) == [op, op]


def _shop(**signed_in):
    """A page for everybody with a guarded part that shows ``Rows``, and an action that shows ``Rows`` too."""
    class Rows(Component, **signed_in):
        def render(self, title="rows"):
            return div(title)

        @action
        def more(self): ...

    class Desk(Component, signed_in="/login"):
        def render(self):
            return div(div(Rows()))

    class Hall(Component):
        def render(self):
            return div(Desk(), *(button(name, **bind(getattr(self, name))) for name in ("enter", "rows")))

        @action
        def enter(self):
            return sign_in(7, to="/")

        @action
        def rows(self):
            return update_with(Rows())

    app, asgi, _ = boot(Hall)
    app.add(Desk, Rows, Rows(id="others"))
    return app, asgi


def _click(asgi, cookie, name):
    answer = post(asgi, cookie, browser_intent(visit(asgi, cookie)[1], f"hall.{name}"))
    assert answer.json()["ok"], answer.text
    return next_cookie(cookie, answer)


@pytest.mark.parametrize("guest_first", [True, False])
def test_the_author_hears_of_a_part_of_a_guarded_component_that_a_guest_gets_elsewhere(caplog, guest_first):
    app, asgi = _shop()
    guest, user = visit(asgi)[0], _click(asgi, visit(asgi)[0], "enter")
    see = [lambda: _click(asgi, guest, "rows"), lambda: visit(asgi, user)]
    with caplog.at_level(logging.WARNING, "ux_compose"):
        for step in see if guest_first else see[::-1]:
            assert "Rows" not in caplog.text
            step()
        for step in see:  # said once
            step()
    [said] = [r.getMessage() for r in caplog.records if "Rows" in r.getMessage()]
    assert "Desk" in said and 'signed_in="/login"' in said and "signed_in=False" in said


@pytest.mark.parametrize("signed_in", [False, "/login"])
def test_nothing_is_said_if_the_class_says_who_may_see_it(caplog, signed_in):
    app, asgi = _shop(signed_in=signed_in)
    visit(asgi, _click(asgi, visit(asgi)[0], "enter"))
    cookie, page = visit(asgi)
    answer = post(asgi, cookie, browser_intent(page, "hall.rows"))
    assert (">rows<" in "".join(answer.json()["ops"][0]["html"].split())) is (signed_in is False)
    assert "signed_in=False" not in caplog.text


def test_a_component_with_an_equality_of_its_own_has_a_page():
    class Same(Component):
        def __eq__(self, other):  # then the class has no hash, as with a plain @dataclass
            return type(other) is type(self)

        def render(self):
            return div("same")

        @action
        def more(self): ...

    assert "same" in visit(boot(Same)[1])[1]


def test_another_object_of_the_same_class_is_another_part(caplog):
    app, asgi = _shop()
    visit(asgi, _click(asgi, visit(asgi)[0], "enter"))
    str(app.behavior.get("others").render())  # nobody is signed in here
    assert "signed_in=False" not in caplog.text


def test_signed_in_false_takes_no_guard_off():
    class Desk(Component, signed_in="/login"):
        def render(self):
            return div()

    class Search(Component, signed_in=False):
        def render(self):
            return div()

    with pytest.raises(TypeError, match="signed_in=False.*Desk"):
        class Open(Desk, signed_in=False): ...

    class Both(Search, Desk): ...

    class Private(Search, signed_in="/in"): ...

    assert (Both._ux_signed_in, Private._ux_signed_in) == ("/login", "/in")
