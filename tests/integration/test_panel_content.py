"""A component inside a Dialog, Sheet, Popover, HoverCard or Card: ``content()``."""
from __future__ import annotations

import json
import re
import threading
from html.parser import HTMLParser

import pytest
import uvicorn
from fastapi.responses import HTMLResponse
from starlette.testclient import TestClient

from tests.integration.test_form_door import ORIGIN, Forms
from tests.security.test_login_typed_password import _Chrome, _free_port, _wait
from tests.visitor_flow import boot, browser_post, readable, visit
from ux_compose import (
    App,
    Component,
    MorphState,
    RefState,
    ValidationError,
    action,
    bind,
    button,
    control,
    div,
    input_,
    p,
    post_form,
    update_with,
)
from ux_compose.components.card import Card
from ux_compose.components.dialog import Dialog
from ux_compose.components.hovercard import HoverCard
from ux_compose.components.login import Login
from ux_compose.components.popover import Popover
from ux_compose.components.sheet import Sheet
from ux_compose.wire.caps import register_live_channel


class Name(Component):
    id = "name"
    saved = MorphState("nobody")

    def render(self):
        return div(
            p(f"saved: {self.saved}"),
            post_form(input_(name="who", id="who"), button("Save", type="submit", **bind(self.save))),
            id=self.id,
        )

    @action(caps=())
    def save(self, who: str = ""):
        if not who:
            raise ValidationError("Not saved", fields={"who": "Write a name."})
        self.saved = who
        return update_with(self)


# panel: (opens it, all that its open panel can run beside the content)
PANELS = {
    Dialog: ("ask", {"ask", "cancel"}),
    Sheet: ("open_sheet", {"open_sheet", "close"}),
    Popover: ("toggle", {"toggle"}),
    HoverCard: ("toggle", {"toggle"}),
    Card: (None, set()),
}
each_panel = pytest.mark.parametrize("panel", PANELS, ids=lambda panel: panel.__name__)


def _with(panel, content):
    return type("Mine", (panel,), {"id": "mine", "content": content})


def _opened(asgi, panel):
    """A new visitor who has opened the panel: the cookie and the page."""
    cookie, html = visit(asgi)
    if opens := PANELS[panel][0]:
        assert browser_post(asgi, cookie, f"mine.{opens}").status_code == 200
        cookie, html = visit(asgi, cookie)
    return cookie, html


class _Around(HTMLParser):
    """The tags around the element with this id."""

    def __init__(self, html, id):
        super().__init__()
        self.id, self.open, self.found = id, [], None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if dict(attrs).get("id") == self.id:
            self.found = list(self.open)
        if tag not in ("input", "br", "img"):
            self.open.append(tag)

    def handle_endtag(self, tag):
        while self.open and self.open.pop() != tag:
            pass


@each_panel
def test_the_panel_holds_the_component_and_only_its_own_closing_button(panel):
    app, asgi, _ = boot(_with(panel, lambda self: Name()))
    app.add(Name)
    _, html = _opened(asgi, panel)
    around = _Around(html, "name").found
    assert around is not None and "p" not in around
    ran = set(re.findall('data-channel-action="([^"]+)"', html))
    assert ran == {f"mine.{name}" for name in PANELS[panel][1]} | {"name.save"}
    assert "items.delete" not in readable(html)
    # The title still names the panel, and no attribute points at the text that is gone.
    [title] = re.findall('aria-labelledby="([^"]+)"', html)
    assert re.search(rf'<h2[^>]* id="{title}"[^>]*>\s*\S', html)
    assert "aria-describedby" not in html


@each_panel
def test_each_visitor_sees_the_state_of_their_own(panel):
    app, asgi, _ = boot(_with(panel, lambda self: Name()))
    app.add(Name)
    ada, _ = _opened(asgi, panel)
    saved = browser_post(asgi, ada, "name.save", typed={"who": "Ada"})
    assert "saved: Ada" in saved.text and "mine" not in saved.text  # the panel around it is left alone
    assert "saved: Ada" in visit(asgi, ada)[1]
    assert "saved: nobody" in _opened(asgi, panel)[1]


@each_panel
def test_a_refused_form_leaves_the_panel_open_with_its_message(panel):
    app, asgi, _ = boot(_with(panel, lambda self: Name()))
    app.add(Name)
    cookie, _ = _opened(asgi, panel)
    refused = browser_post(asgi, cookie, "name.save")
    assert "Write a name." in refused.text and "mine" not in refused.text
    assert 'name="who"' in visit(asgi, cookie)[1]


@each_panel
def test_none_is_the_text_as_before(panel):
    _, asgi, _ = boot(type("Mine", (panel,), {"id": "mine"}))
    _, before = _opened(asgi, panel)
    _, asgi, _ = boot(_with(panel, lambda self: None))
    _, none = _opened(asgi, panel)

    def plain(html):
        return re.sub(r'data-channel-cap="[^"]*"', "", html)

    assert plain(none) == plain(before)


@each_panel
def test_an_error_in_content_is_not_hidden(panel):
    app = App.boot("Shop", strict_caps=False)
    app.add(_with(panel, lambda self: Name()))  # Name is not part of this app
    with pytest.raises(LookupError, match=r"app\.add\(Name\)"):
        if opens := PANELS[panel][0]:
            app.dispatch(f"mine.{opens}")
        app.behavior.get("mine").render()


class AskName(Dialog):
    """A form of the panel's own: its action closes the panel."""

    id = "mine"

    def content(self):
        return post_form(input_(name="who"), button("Save", type="submit", **bind(self.save)))

    @action(caps=())
    def save(self, who: str = ""):
        if not who:
            raise ValidationError("Not saved", fields={"who": "Write a name."})
        self.open = False
        return update_with(self)


def test_an_action_of_the_panel_itself_closes_it():
    _, asgi, _ = boot(AskName)
    cookie, _ = _opened(asgi, Dialog)
    refused = browser_post(asgi, cookie, "mine.save").text
    assert "Write a name." in refused and "<dialog" in refused
    assert "<dialog" not in browser_post(asgi, cookie, "mine.save", typed={"who": "Ada"}).text
    assert "<dialog" not in visit(asgi, cookie)[1]

# --- the sign-in example of docs/guides/UI.md --------------------------------

GOOD = {"email": "ada@example.test", "password": "correct horse 1"}


class Gate(Login):
    id = "login"

    def authenticate(self, *, email, password, name, signup):
        return self.Accept(7) if password == GOOD["password"] else self.Reject("Wrong address or password.")


class SignIn(Dialog):
    id = "sign_in"
    shell = False
    title = RefState("Sign in")

    def content(self):
        return Gate()


class Home(Component):
    id = "home"

    def render(self):
        return div(
            button("Sign in", type="button", id="open", **control("sign_in.ask")),
            button("Vote", type="button", id="vote", **control("sign_in.ask", title="Sign in to vote")),
            SignIn(),
            id=self.id,
        )


@pytest.fixture
def shop():
    app, asgi, _ = boot(Home)
    app.add(Gate, SignIn)
    return app, asgi


def test_the_dialog_is_closed_after_a_sign_in(shop):
    _, asgi = shop
    cookie, page = visit(asgi)
    assert "<dialog" not in page
    browser_post(asgi, cookie, "sign_in.ask")
    page = visit(asgi, cookie)[1]
    assert "<dialog" in page and "Delete" not in page
    done = browser_post(asgi, cookie, "login.submit", typed=GOOD)
    assert done.json()["ops"] == [{"op": "reload"}]
    assert "<dialog" not in visit(asgi, done.headers["set-cookie"].split(";", 1)[0])[1]


def test_it_works_without_the_script(shop):
    _, asgi = shop
    client = TestClient(asgi, follow_redirects=False, headers={"accept": "text/html", **ORIGIN})
    cookie, _ = visit(asgi)
    browser_post(asgi, cookie, "sign_in.ask")
    client.cookies.set(*cookie.split("=", 1))

    def send(page, typed):
        form = Forms(page).of("login.submit")
        return client.post(form["to"], data={**form["fields"], **typed})

    wrong = send(client.get("/").text, {**GOOD, "password": "wrong horse 1"})
    assert wrong.status_code == 422
    assert "<dialog" in wrong.text and "Wrong address or password." in wrong.text
    assert "wrong horse 1" not in wrong.text
    client.cookies.clear()
    client.cookies.set(*cookie.split("=", 1))
    right = send(wrong.text, GOOD)
    assert right.status_code == 303
    client.cookies.clear()
    assert "<dialog" not in visit(asgi, right.headers["set-cookie"].split(";", 1)[0])[1]


@pytest.fixture
def browser(shop):
    app, asgi = shop
    home = app.behavior.get("home")

    @asgi.get("/live")
    def live():
        script = '<script src="/ux-channel/static/ux-channel.js"></script>'
        return HTMLResponse(f'<!DOCTYPE html><body data-channel-endpoint="/ux-channel/action">{home.render()}{script}</body>')

    async def with_channel(scope, receive, send):
        register_live_channel(app._channel)  # each request runs in a context of its own
        await asgi(scope, receive, send)

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(with_channel, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    chrome = _Chrome()
    try:
        thread.start()
        yield chrome, f"http://127.0.0.1:{port}/live"
    finally:
        chrome.close()
        server.should_exit = True
        thread.join(timeout=5)


def test_typed_text_and_focus_stay_when_the_dialog_around_is_painted(browser):
    chrome, url = browser
    chrome.goto(url)
    chrome.evaluate("document.querySelector('#open').focus(); document.querySelector('#open').click()")
    _wait(chrome, "!!document.querySelector('dialog:modal #login-email')")
    assert chrome.evaluate("document.querySelector('dialog').contains(document.activeElement)")
    chrome.evaluate(
        f"""
        document.querySelector('#login-email').value = {json.dumps(GOOD["email"])};
        document.querySelector('#login-password').value = 'wrong horse 1';
        document.querySelector('#login-password').focus();
        """
    )
    seen = """({
        modal: !!document.querySelector('dialog:modal'),
        email: document.querySelector('#login-email').value,
        password: document.querySelector('#login-password').value,
        focus: document.activeElement.id,
    })"""
    typed = {"modal": True, "email": GOOD["email"], "password": "wrong horse 1", "focus": "login-password"}

    # The dialog and all in it is painted again, with another title.
    chrome.evaluate("document.querySelector('#vote').click()")
    _wait(chrome, "document.querySelector('#sign_in-title').textContent.includes('Sign in to vote')")
    assert chrome.evaluate(seen) == typed

    chrome.evaluate("document.querySelector('[data-channel-action=\"login.submit\"]').click()")
    _wait(chrome, "document.body.innerText.includes('Wrong address or password.')")
    assert chrome.evaluate(seen) == typed

    chrome.evaluate(f"document.querySelector('#login-password').value = {json.dumps(GOOD['password'])}")
    chrome.evaluate("document.querySelector('[data-channel-action=\"login.submit\"]').click()")
    _wait(chrome, "document.readyState === 'complete' && !document.querySelector('dialog')")
