"""Hold must not leave the secret in the page.

Hold never stores the secret and paints ``value=""``: the typed secret is
gone from the DOM after it.

The secret input sits under a real kit root that sets
``data-channel-id``: Dialog, and Sheet. The input does not carry
``data-ux-keep-value``.
"""
from __future__ import annotations

import json
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from tests.security.test_login_typed_password import (
    _Chrome,
    _free_port,
    _wait,
)
from ux_compose import App, Component, MorphState, action, bind, button, dialog, div, update_with
from ux_compose.components.dialog import Dialog
from ux_compose.components.login import Login
from ux_compose.components.overlay import overlay
from ux_compose.components.passwordfield import PasswordField
from ux_compose.components.sheet import Sheet
from ux_compose.wire.caps import register_live_channel

_SECRET = "hunter2-long"
_PARENTS = {"dialog": Dialog, "sheet": Sheet}


class Desk(Component):
    """Login in an open dialog. ``Side`` has PasswordField in an open panel."""

    id = "desk"
    open = MorphState(True)

    def render(self):
        edge = overlay(self.id, kind="dialog")
        close = button("Close", type="button", id=edge.dismiss_id, **bind(self.close))
        return div(self.around(edge, close) if self.open else "closed", id=self.id)

    def around(self, edge, close):
        return dialog(Login(), close, **edge.modal_attrs())

    @action(caps=())
    def close(self):
        self.open = False
        return update_with(self)


class Side(Desk):
    id = "side"

    def around(self, edge, close):
        return div(PasswordField(), close, id=edge.panel_id, data_channel_popover=edge.dismiss_id)


def _nest(parent_html: str, child_html: str, channel_id: str) -> str:
    marker = f'data-channel-id="{channel_id}"'
    idx = parent_html.find(marker)
    if idx < 0:
        raise AssertionError(marker)
    end = parent_html.find(">", idx)
    return parent_html[: end + 1] + child_html + parent_html[end + 1 :]


def _page(inst, parent_html: str, channel_id: str) -> str:
    return _document(_nest(parent_html, str(inst.render()), channel_id))


def _document(body: str) -> str:
    return (
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\"></head>"
        "<body data-channel-endpoint=\"/ux-channel/action\">"
        f"{body}"
        "<script src=\"/ux-channel/static/ux-channel.js\"></script>"
        "</body></html>"
    )


@pytest.fixture(scope="module", params=(False, True), ids=("strict-caps-off", "strict-caps-on"))
def password_origin(request):
    app = App.boot(f"PasswordTyped{int(request.param)}", strict_caps=request.param)
    app.add(PasswordField)
    app.add(Dialog)
    app.add(Sheet, Login, Desk, Side)
    asgi = FastAPI()
    app.use_channel(asgi_app=asgi)
    inst = app.behavior.get("password")
    channel = app._channel
    shells = {
        name: str(app.behavior.get(name).render())
        for name in _PARENTS
    }

    @asgi.get("/")
    def home(parent: str = "dialog"):
        return HTMLResponse(_page(inst, shells[parent], parent))

    @asgi.get("/open/{name}")
    def opened(name: str):
        return HTMLResponse(_document(str(app.behavior.get(name).render())))

    async def _with_channel(scope, receive, send):
        register_live_channel(channel)
        await asgi(scope, receive, send)

    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(_with_channel, host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while time.time() < deadline:
        if getattr(server, "started", False):
            break
        time.sleep(0.05)
    else:
        raise RuntimeError("password server did not start")
    try:
        yield {"origin": f"http://127.0.0.1:{port}/", "inst": inst}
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


def _plain_secret(chrome: _Chrome) -> str:
    """Live field values plus visible text. Attribute HTML can stay empty."""
    return str(
        chrome.evaluate(
            """
            (() => {
              const fields = [...document.querySelectorAll("input, textarea")]
                .map((el) => el.value || "");
              return fields.join("\\n") + "\\n" + (document.body.innerText || "");
            })()
            """
        )
    )


def _secret_input(chrome: _Chrome) -> dict:
    return dict(
        chrome.evaluate(
            """
            (() => {
              const input = document.querySelector('input[name="secret"]');
              const host = input && input.closest("[data-channel-id]");
              return {
                marked: !!(input && input.hasAttribute("data-ux-keep-value")),
                channelId: host ? host.getAttribute("data-channel-id") : "",
                value: input ? input.value : null,
              };
            })()
            """
        )
    )


@pytest.mark.parametrize("parent", ["dialog", "sheet"])
def test_hold_leaves_no_plain_text_secret(chrome, password_origin, parent):
    # Nothing to reset: the secret is never stored; ``has_secret`` starts fresh per visitor.
    chrome.new_visitor()
    chrome.goto(password_origin["origin"] + f"?parent={parent}")
    placed = _secret_input(chrome)
    assert placed["channelId"] == parent
    assert placed["marked"] is False
    chrome.evaluate(
        f"""
        const field = document.querySelector('input[name="secret"]');
        field.focus();
        field.value = {json.dumps(_SECRET)};
        """
    )
    chrome.evaluate('document.querySelector(\'[data-channel-action="password.set"]\').click()')
    _wait(chrome, "document.body.innerText.includes('••••••••')")
    after_hold = _plain_secret(chrome)
    assert _SECRET not in after_hold
    assert _secret_input(chrome)["marked"] is False


@pytest.mark.parametrize("name", ["desk", "side"], ids=["login-in-a-dialog", "passwordfield-in-a-panel"])
def test_escape_hides_a_shown_password(chrome, password_origin, name):
    chrome.new_visitor()
    chrome.goto(password_origin["origin"] + f"open/{name}")
    shown = chrome.evaluate(
        f"""
        window.field = document.querySelector("#{name}-panel input[type=password]");
        field.value = {json.dumps(_SECRET)};
        document.querySelector("#{name}-panel [data-channel-reveal]").click();
        field.focus();
        field.type
        """
    )
    assert shown == "text"
    for kind in ("keyDown", "keyUp"):
        key = {"type": kind, "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27}
        chrome.call("Input.dispatchKeyEvent", key, chrome.session)
    _wait(chrome, f"document.getElementById('{name}').innerText === 'closed'")
    # The same input as before, not one that a paint made: the client hid it.
    assert chrome.evaluate("field.type") == "password"
