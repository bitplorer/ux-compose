"""What a visitor types into a kit form never lands in the page address.

A form with no ``method`` is a GET form: when the browser sends it itself,
every field goes into the address, the history and the access log. The
browser does that on Enter when the form has no submit button, and on any
submit while ``ux-channel.js`` has not loaded.
"""
from __future__ import annotations

import ast
import json
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from tests.security.test_login_typed_password import _Chrome, _free_port, _wait
from ux_compose import App
from ux_compose.author import act
from ux_compose.components.chat import Chat
from ux_compose.components.combobox import Combobox
from ux_compose.components.command import Command
from ux_compose.components.filterbar import FilterBar
from ux_compose.components.formlayout import FormLayout
from ux_compose.components.login import Login
from ux_compose.components.newsletter import Newsletter
from ux_compose.components.otp import Otp
from ux_compose.components.searchbar import SearchBar
from ux_compose.components.slider import Slider
from ux_compose.components.tagsinput import TagsInput
from ux_compose.wire.caps import register_live_channel

_ROOT = Path(__file__).resolve().parents[2]


def _calls(node: ast.AST, name: str) -> list[ast.Call]:
    return [n for n in ast.walk(node) if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == name]


def _constant(call: ast.Call, name: str):
    return next((k.value.value for k in call.keywords if k.arg == name and isinstance(k.value, ast.Constant)), None)


def _forms():
    for folder in ("src/ux_compose", "apps", "examples"):
        for path in sorted((_ROOT / folder).rglob("*.py")):
            for call in _calls(ast.parse(path.read_text(encoding="utf-8")), "form"):
                if not (call.args or call.keywords):  # await request.form()
                    continue
                name = path.relative_to(_ROOT).as_posix()
                yield pytest.param(name, call, id=f"{name}:{call.lineno}")


def test_the_slider_sends_its_value_with_the_arrow_keys_too():
    """A key on a range input makes a ``change`` and no click, which is what a control sends on by default."""
    assert 'data-channel-on="change"' in str(Slider().render())


@pytest.mark.parametrize("path,call", _forms())
def test_every_form_posts_and_has_a_submit_button(path, call):
    """Read from the source, so a form that shows only in some state counts too."""
    if any(k.arg is None for k in call.keywords):
        assert path == "src/ux_compose/author.py", "write method=\"post\" in the call, so this test can see it"
        assert 'method="post"' in str(act("a.b", "Go"))
        return
    assert _constant(call, "method") == "post", 'write method="post"'
    assert "submit" in [_constant(b, "type") for b in _calls(call, "button")], 'the main button needs type="submit"'


_TYPED = "zz77typed@x.test"
# component, opener action, field to press Enter in, main action
KIT = [
    (Chat, None, "text", "chat.send"),
    (Combobox, None, "q", "combobox.type_query"),
    (Command, "command.open_pal", "q", "command.type_query"),
    (FilterBar, None, "q", "filterbar.set_field"),
    (FormLayout, None, "email", "formlayout.submit"),
    (Login, None, "password", "login.submit"),
    (Newsletter, None, "email", "newsletter.subscribe"),
    (Otp, None, "code", "otp.verify"),
    (SearchBar, None, "q", "searchbar.search"),
    (TagsInput, None, "tag", "tagsinput.add"),
]
_IDS = [c[0].id for c in KIT]


@pytest.fixture(scope="module")
def site():
    """Each kit form on its own page; ``/plain/<id>`` is the page whose script did not load."""
    app = App.boot("KitForms", strict_caps=True)
    for component, *_ in KIT:
        app.add(component)
    asgi = FastAPI()
    app.use_channel(asgi_app=asgi)
    channel = app._channel
    seen: list[tuple[str, str, str]] = []  # method, address, body

    def _html(name: str, script: str) -> HTMLResponse:
        return HTMLResponse(
            '<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
            f'<body data-channel-endpoint="/ux-channel/action">{app.behavior.get(name).render()}{script}</body></html>'
        )

    @asgi.get("/kit/{name}")
    def kit(name: str):
        return _html(name, '<script src="/ux-channel/static/ux-channel.js"></script>')

    @asgi.get("/plain/{name}")
    def plain(name: str):
        return _html(name, "")

    async def recorded(scope, receive, send):
        register_live_channel(channel)
        if scope["type"] != "http":
            return await asgi(scope, receive, send)
        address = scope["path"] + "?" + scope["query_string"].decode()
        body = bytearray()

        async def reading():
            message = await receive()
            body.extend(message.get("body", b""))
            return message

        await asgi(scope, reading, send)
        seen.append((scope["method"], address, body.decode("utf-8", "replace")))

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(recorded, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started:
        assert time.time() < deadline, "server did not start"
        time.sleep(0.05)
    try:
        yield {"origin": f"http://127.0.0.1:{port}", "seen": seen}
    finally:
        server.should_exit = True
        thread.join(timeout=5)


@pytest.fixture(scope="module")
def chrome():
    browser = _Chrome()
    try:
        yield browser
    finally:
        browser.close()


def _open(chrome, site, component, opener) -> None:
    chrome.new_visitor()
    chrome.goto(f"{site['origin']}/kit/{component.id}")
    if opener:
        chrome.evaluate(f"document.querySelector('[data-channel-action=\"{opener}\"]').click()")
        _wait(chrome, "!!document.querySelector('form')")


def _type(chrome, field: str) -> None:
    """Type with the keyboard, so the field reports its change as it does for a person."""
    chrome.evaluate(f"document.querySelector('form [name={json.dumps(field)}]').focus()")
    chrome.call("Input.insertText", {"text": _TYPED}, chrome.session)


def _enter(chrome) -> None:
    key = {"key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13}
    chrome.call("Input.dispatchKeyEvent", {"type": "keyDown", "text": "\r", **key}, chrome.session)
    chrome.call("Input.dispatchKeyEvent", {"type": "keyUp", **key}, chrome.session)


def _until(check, what: str) -> None:
    deadline = time.time() + 8
    while not check():
        assert time.time() < deadline, what
        time.sleep(0.05)


def _address_is_clean(chrome, site, path: str) -> None:
    assert chrome.evaluate("location.pathname + location.search") == path
    assert [a for _, a, _ in site["seen"] if "zz77" in a] == []


@pytest.mark.parametrize("component,opener,field,action", KIT, ids=_IDS)
def test_enter_runs_the_action_once(chrome, site, component, opener, field, action):
    _open(chrome, site, component, opener)
    site["seen"].clear()
    button = "document.querySelector('form button[type=submit]').dataset"
    assert chrome.evaluate(f"{button}.channelAction") == action
    sealed = json.loads(chrome.evaluate(f"{button}.channelArgs || '{{}}'"))
    _type(chrome, field)
    _enter(chrome)

    def ran():
        sent = [json.loads(b) for m, a, b in site["seen"] if m == "POST" and a.startswith("/ux-channel/action")]
        return [s for s in sent if s["action"] == action and (s.get("args") or {}) == sealed]

    _until(ran, f"Enter did not run {action}")
    time.sleep(0.4)  # a second one would follow at once
    assert len(ran()) == 1
    assert ran()[0]["form"][field].startswith("zz77")
    _address_is_clean(chrome, site, f"/kit/{component.id}")


@pytest.mark.parametrize("how", ["enter", "click"])
@pytest.mark.parametrize("component,opener,field,action", KIT, ids=_IDS)
def test_without_the_script_the_address_stays_clean(chrome, site, component, opener, field, action, how):
    _open(chrome, site, component, opener)
    path = f"/plain/{component.id}"
    chrome.call("Page.navigate", {"url": site["origin"] + path}, chrome.session)
    _wait(chrome, f"location.pathname === '{path}' && document.readyState === 'complete' && !!document.querySelector('form')")
    # Only the address is under test here, not the browser's own check of an email field.
    chrome.evaluate("document.querySelector('form').noValidate = true")
    site["seen"].clear()
    _type(chrome, field)
    if how == "enter":
        _enter(chrome)
    else:
        chrome.evaluate("document.querySelector('form button[type=submit]').click()")
    _until(lambda: site["seen"], "the browser sent nothing")
    # These three refuse what was typed: the page with the error is the answer to the post.
    after = "/ux-channel/action" if action in ("login.submit", "formlayout.submit", "otp.verify") else path
    _wait(chrome, f"location.pathname === '{after}' && document.readyState === 'complete'")
    assert site["seen"][0][0] == "POST"
    _address_is_clean(chrome, site, after)
