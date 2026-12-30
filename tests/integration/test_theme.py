"""set_theme / current_theme: the visitor's theme, on <html> of the first HTML and in the open page."""
from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from pathlib import Path

import pytest
import ux_channel
from starlette.authentication import AuthCredentials, AuthenticationBackend, SimpleUser
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.responses import HTMLResponse
from starlette.testclient import TestClient
from ux_dom import Document

from tests.chrome import Chrome
from tests.visitor_flow import CHANNEL, ORIGIN, browser_intent, send_form
from ux_compose import current_theme, set_theme, visitor
from ux_compose.build import build
from ux_compose.dom import body, html, html_text
from ux_compose.routing.core import apply_html_document
from ux_compose.wire.caps import ops_to_wire

UNIT = """\
from ux_compose import (
    Component, ValidationError, action, bind, button, current_theme, div, post_form, set_theme, sign_in, sign_out,
    update_with,
)


class Index(Component):
    id = "look"

    def render(self):
        return div(
            f"theme=[{current_theme()}]",
            *(button(name, **bind(self.choose, theme=name)) for name in ("dark", "light", "")),
            button("In", **bind(self.enter)),
            button("Out", **bind(self.leave)),
            post_form(button("Dark", type="submit", **bind(self.plain))),
            id=self.id,
        )

    @action(caps=())
    def choose(self, theme: str):
        return update_with(self, extra_ops=[set_theme(theme)])

    @action(caps=())
    def plain(self):
        return set_theme("dark")

    @action(caps=())
    def enter(self):
        return sign_in(7)

    @action(caps=())
    def leave(self):
        return sign_out()
"""


@pytest.fixture
def start(tmp_path, monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    routes = tmp_path / "theme_shop" / "routes"
    routes.mkdir(parents=True)
    (routes / "index.py").write_text(UNIT, encoding="utf-8")

    def start(**wrap):
        _app, asgi, _ = build(routes.parent, name="shop", document=Document(head=[], body=[]), **wrap)
        return asgi

    return start


def _browser(asgi, base_url="http://testserver"):
    return TestClient(asgi, base_url=base_url, follow_redirects=False)


def _act(browser, name, **args):
    intent = {"v": "1", **browser_intent(browser.get("/").text, f"look.{name}", sealed=args)}
    done = browser.post("/ux-channel/action", json=intent, headers={"accept": CHANNEL, "x-channel": "1"})
    assert done.status_code == 200, done.text
    return done


def _root(page: str) -> str:
    return page[page.index("<html"):].split(">", 1)[0] + ">"


def test_the_choice_is_in_the_open_page_and_in_the_next_first_html(start):
    browser = _browser(start())
    assert _root(browser.get("/").text) == "<html>"

    done = _act(browser, "choose", theme="dark")
    paint, attr = done.json()["ops"]
    assert "theme=[dark]" in paint["html"]  # already in the same action
    assert (attr["op"], attr["target"], attr["attrs"]) == ("set_attr", "html", {"data-theme": "dark"})
    [cookie] = [c for c in done.headers.get_list("set-cookie") if c.startswith("uxc_theme=")]
    assert cookie == "uxc_theme=dark; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000"

    page = browser.get("/").text
    assert _root(page) == '<html data-theme="dark">' and "theme=[dark]" in page


def test_nothing_chosen_again(start):
    browser = _browser(start())
    _act(browser, "choose", theme="dark")
    done = _act(browser, "choose", theme="")
    assert done.json()["ops"][-1]["attrs"] == {"data-theme": None}
    assert _root(browser.get("/").text) == "<html>"
    assert "uxc_theme" not in browser.cookies


def test_a_sign_in_a_sign_out_and_a_restart_keep_it(start):
    browser = _browser(start())
    _act(browser, "choose", theme="dark")
    for name in ("enter", "leave"):
        _act(browser, name)
        assert _root(browser.get("/").text) == '<html data-theme="dark">'
    after = _browser(start())
    after.cookies = browser.cookies
    assert _root(after.get("/").text) == '<html data-theme="dark">'


def test_beside_the_sign_in_of_the_host(start):
    class Ann(AuthenticationBackend):
        async def authenticate(self, conn):
            return AuthCredentials(["authenticated"]), SimpleUser("ann")

    asgi = start()
    asgi.add_middleware(AuthenticationMiddleware, backend=Ann())
    browser = _browser(asgi)
    _act(browser, "choose", theme="dark")
    assert _root(browser.get("/").text) == '<html data-theme="dark">'


def test_one_visitors_choice_is_not_on_the_page_of_another(start):
    asgi = start()
    one, other = _browser(asgi), _browser(asgi)
    _act(one, "choose", theme="dark")
    assert _root(other.get("/").text) == "<html>"


def test_over_https_only_this_host_can_set_it(start):
    browser = _browser(start(), "https://testserver")
    done = _act(browser, "choose", theme="dark")
    [cookie] = [c for c in done.headers.get_list("set-cookie") if "uxc_theme" in c]
    assert cookie.startswith("__Host-uxc_theme=dark; ") and cookie.endswith("; Secure")
    assert _root(browser.get("/").text) == '<html data-theme="dark">'
    planted = browser.get("/", headers={"cookie": "uxc_theme=light"})
    assert _root(planted.text) == "<html>"


def test_a_form_without_the_script(start):
    browser = _browser(start())
    done = send_form(browser, browser.get("/").text, "look.plain")
    assert done.status_code == 403, "a browser sends an Origin"
    browser.headers.update({"accept": "text/html", **ORIGIN})
    done = send_form(browser, browser.get("/").text, "look.plain")
    assert done.status_code == 303, done.text
    assert _root(browser.get(done.headers["location"]).text) == '<html data-theme="dark">'


BAD = ["Dark", "1a", "-a", "a b", "a_b", 'a"b', "a;b", "a\n", "é", "a" * 33]


@pytest.mark.parametrize("name", BAD)
def test_a_name_that_is_none(name):
    with pytest.raises(ValueError, match="theme"):
        set_theme(name)


@pytest.mark.parametrize("value", ['"dark"', "x\"><script>", "Dark", "a" * 33, "", "dark light"])
def test_a_changed_cookie_is_ignored(start, value):
    page = _browser(start()).get("/", headers={"cookie": f"uxc_theme={value}"}).text
    assert _root(page) == "<html>" and "theme=[]" in page


def test_outside_of_a_click():
    assert current_theme() == ""
    with pytest.raises(RuntimeError, match=r"set_theme\(\)"):
        set_theme("dark")


def test_a_shared_cache_keeps_the_choices_apart(start):
    """In both directions: also the page of a visitor without a choice says that it depends on it."""
    asgi = start()
    public = {"cache-control": "public, max-age=60"}
    asgi.add_route("/themed", lambda request: HTMLResponse(f"<p>{current_theme()}</p>", headers=public))
    asgi.add_route("/same", lambda request: HTMLResponse("<p>same</p>", headers=public))
    browser = _browser(asgi)
    browser.get("/")  # brings the visitor cookie
    for choose in (False, True):
        if choose:
            _act(browser, "choose", theme="dark")
        themed, same = browser.get("/themed"), browser.get("/same")
        assert (themed.headers["cache-control"], themed.headers.get("vary")) == ("public, max-age=60", "Cookie")
        assert (same.headers["cache-control"], same.headers.get("vary")) == ("public, max-age=60", None)


@pytest.mark.parametrize("env", ["development", "production"])
def test_a_wrap_that_gives_text_is_told_once_and_only_in_dev(start, caplog, monkeypatch, env):
    monkeypatch.setenv("UX_CHANNEL_ENV", env)
    monkeypatch.setattr("ux_compose.theme._told", False)
    browser = _browser(start(wrap=lambda child: f"<html><body>{child}</body></html>"))
    with caplog.at_level(logging.WARNING, logger="ux_compose"):
        browser.get("/")
        assert not [r for r in caplog.records if "data-theme" in r.message]  # nobody chose one
        _act(browser, "choose", theme="dark")
        for _ in range(2):
            assert "theme=[dark]" in browser.get("/").text
    assert len([r for r in caplog.records if "data-theme" in r.message]) == (env == "development")


def test_a_wrap_that_gives_an_html_tag(start):
    browser = _browser(start(wrap=lambda child: html(child)))
    _act(browser, "choose", theme="dark")
    assert _root(browser.get("/").text) == '<html data-theme="dark">'


def test_one_tag_for_every_page_keeps_the_default_of_the_app(start):
    """The page of a visitor with a choice is painted, not yet sent, while another one gets the same tag."""
    shared = html(body("Welcome"), lang="en", data_theme="light")
    asgi = start(wrap=lambda child: shared)
    chose, other = _browser(asgi), _browser(asgi)
    chose.cookies["uxc_theme"] = "dark"
    dark, light = '<html data-theme="dark" lang="en">', '<html data-theme="light" lang="en">'
    assert [_root(b.get("/").text) for b in (chose, other, chose)] == [dark, light, dark]

    pages = []
    for theme in ("dark", "", "blue"):
        with _visiting(theme):
            pages.append(apply_html_document(lambda child: shared, "x"))
    roots = [_root(html_text(page, sink="test")) for page in pages]
    assert roots == [dark, light, '<html data-theme="blue" lang="en">']
    assert "Welcome" in html_text(pages[0], sink="test")


def test_the_open_page_in_a_browser():
    wire = [ops_to_wire([op]) for op in _ops("dark", "")]
    browser = Chrome()
    try:
        client = Path(ux_channel.__file__).with_name("static") / "ux-channel.js"
        browser.evaluate(client.read_text(encoding="utf-8") + "\n;0")
        for ops, now in zip(wire, ("dark", None)):
            browser.evaluate(f"uxChannel.applyResult({json.dumps({'v': '1', 'ok': True, 'ops': ops})}).then(() => 0)")
            assert browser.evaluate("document.documentElement.getAttribute('data-theme')") == now
    finally:
        browser.close()


def _ops(*names):
    with _visiting(""):
        return [set_theme(name) for name in names]


@contextmanager
def _visiting(theme):
    token = visitor._visit.set(visitor.Visit(sign_ins=object(), theme=theme))
    try:
        yield
    finally:
        visitor._visit.reset(token)
