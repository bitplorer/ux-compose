"""Two apps in one process, each with its own secret: a button is signed for the app that shows it."""
import asyncio
import gc
import secrets
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

import pytest
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from tests.visitor_flow import page_controls, post, visit
from ux_compose import App, Component, action, bind, button, div
from ux_compose.build import build

HELLO = """
from ux_compose import Component, MorphState, action, bind, button, div

class Hello(Component):
    n = MorphState(0)

    def render(self):
        return div(str(self.n), button("Method", **bind(self.inc)), button("Name", **bind("hello.inc")))

    @action
    def inc(self):
        self.n += 1
"""


@pytest.fixture
def start(tmp_path, monkeypatch):
    def app(name, host="fastapi"):
        monkeypatch.setenv("UX_CHANNEL_SECRET", secrets.token_urlsafe(48))
        routes = tmp_path / name / "routes"
        routes.mkdir(parents=True)
        (routes / "hello.py").write_text(HELLO, encoding="utf-8")
        app = build(tmp_path / name, name=name, host=host)
        return app, app.asgi

    return app


def _click(asgi, cookie, control):
    return post(asgi, cookie, {"action": control["action"], "args": control["sealed"], "cap": control["cap"]})


@pytest.mark.parametrize("host", ["fastapi", "asgi"])
def test_each_app_takes_the_buttons_of_its_own_pages(start, host):
    for asgi in [start(name, host)[1] for name in ("first", "second")]:
        cookie, page = visit(asgi, path="/hello")
        controls = page_controls(page)
        assert len(controls) == 2
        for control in controls:
            answer = _click(asgi, cookie, control)
            assert answer.status_code == 200, answer.text
            for painted in page_controls(answer.json()["ops"][0]["html"]):
                assert _click(asgi, cookie, painted).status_code == 200


def test_a_route_of_your_own_that_shows_no_component_too(start):
    for asgi in [start(name)[1] for name in ("first", "second")]:
        asgi.router.routes.append(Route("/own", lambda request: HTMLResponse(str(button("x", **bind("hello.inc"))))))
        cookie, page = visit(asgi, path="/own")
        assert _click(asgi, cookie, page_controls(page)[0]).status_code == 200


def test_outside_a_request_the_method_says_which_app_and_a_name_is_an_error(start):
    apps = [start(name)[0] for name in ("first", "second")]
    for app in apps:
        cap = bind(app.behavior.get("hello").inc)["data-channel-cap"]
        assert [_signed_by(one, cap) for one in apps] == [one is app for one in apps]
    with pytest.raises(LookupError, match=r"bind\('hello.inc'\).*2 apps.*bind\(cart.add\)"):
        bind("hello.inc")


def test_outside_a_request_a_name_is_for_the_only_app(start):
    app, _ = start("only")
    app.use_channel()  # again: still one app
    assert _signed_by(app, bind("hello.inc")["data-channel-cap"])


class Cart(Component):
    def render(self):
        return div(button("Add", **bind(self.add)))

    @action
    def add(self): ...


def test_a_component_paints_without_a_request_whatever_apps_there_are(start):
    apps = [start(name)[0] for name in ("first", "second")]
    assert "cart.add" in str(Cart().render()) and "data-channel-cap" not in str(Cart().render())
    apps[0].add(Cart)
    cap = page_controls(str(Cart().render()))[0]["cap"]  # of the app that has this class
    assert [app.submit_intent("cart.add", cap=cap).ok for app in apps] == [True, False]


def test_a_page_signs_for_its_own_app_also_with_an_object_that_was_not_added(start):
    both = [start(name) for name in ("first", "second")]
    cart = Cart()  # as in a module
    for app, asgi in both:
        app.add(Cart)
        asgi.router.routes.append(Route("/own", lambda request: HTMLResponse(str(button("x", **bind(cart.add))))))
    for app, asgi in both:
        cookie, page = visit(asgi, path="/own")
        assert _click(asgi, cookie, page_controls(page)[0]).status_code == 200


signed = []


class Shop(Component):
    def render(self):
        return div()

    @action
    def show(self):
        signed.append(bind("shop.show")["data-channel-cap"])

    @action
    async def show_later(self):
        self.show()


@pytest.mark.parametrize("name", ["shop.show", "shop.show_later"])
def test_an_action_that_the_app_starts_itself_signs_for_this_app(start, name):
    first, second = start("first"), start("second")
    for app, _ in (first, second):
        app.add(Shop())

    def signs_for_itself(app):
        async def call():
            return await app.submit_intent_async(name, mint=True)

        with ThreadPoolExecutor(1) as pool:  # a route of the other app has its own loop
            answer = pool.submit(copy_context().run, asyncio.run, call()).result()
        assert answer.ok, answer.error
        cap = signed.pop()
        return [one.submit_intent("shop.show", cap=cap).ok for one, _ in (first, second)] == [one is app for one, _ in (first, second)]

    assert signs_for_itself(first[0]) and signs_for_itself(second[0])
    first[1].router.routes.append(Route("/other", lambda request: JSONResponse(signs_for_itself(second[0]))))
    assert visit(first[1], path="/other")[1] == "true"


def test_an_app_that_is_gone_does_not_count():
    def one():
        app = App("one")
        app.add(Cart)
        return app.use_channel(secret=secrets.token_urlsafe(48))

    gc.disable()  # else it could come in between, by chance
    try:
        one()
        app = one()
        assert app.submit_intent("cart.add", cap=bind("cart.add")["data-channel-cap"]).ok
    finally:
        gc.enable()


def _signed_by(app, cap):
    answer = app.submit_intent("hello.inc", cap=cap)  # refused in both, as there is no visitor
    return "signature" not in answer.error.message
