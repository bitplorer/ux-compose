"""A typed Login password survives a repaint in that visitor's browser.

The server still paints ``value=""``. ``data-ux-keep-value`` asks
``ux-channel.js`` ``applyMorph`` to copy the live value back after
``replaceWith`` and after Idiomorph. Sign-in posts that value.
"""
from __future__ import annotations

import json
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from tests.chrome import Chrome, free_port, wait_for
from ux_compose import App
from ux_compose.components.login import Login
from ux_compose.components.passwordfield import PasswordField
from ux_compose.wire.caps import register_live_channel

_EMAIL = "you@atelier.test"
_PASSWORD = "password12"


class Gate(Login):
    id = "login"

    def authenticate(self, *, email, password, name, signup):
        return self.Accept(email)


def _page(inst) -> str:
    body = str(inst.render())
    return (
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\"></head>"
        "<body data-channel-endpoint=\"/ux-channel/action\">"
        f"{body}"
        "<script src=\"/ux-channel/static/ux-channel.js\"></script>"
        "</body></html>"
    )


@pytest.fixture(scope="module", params=(False, True), ids=("strict-caps-off", "strict-caps-on"))
def login_origin(request):
    app = App.boot(f"LoginTyped{int(request.param)}", strict_caps=request.param)
    app.add(Gate, PasswordField)
    asgi = FastAPI()
    app.use_channel(asgi_app=asgi)
    inst = app.behavior.get("login")
    channel = app._channel

    @asgi.get("/")
    def home():
        return HTMLResponse(_page(inst))

    @asgi.get("/password")
    def password():
        return HTMLResponse(_page(app.behavior.get("password")))

    async def _with_channel(scope, receive, send):
        # use_channel sets the live channel on this context. The request
        # task is a different one, and bind() mints caps from that context.
        register_live_channel(channel)
        await asgi(scope, receive, send)

    port = free_port()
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
        raise RuntimeError("login server did not start")
    try:
        yield {"origin": f"http://127.0.0.1:{port}/", "inst": inst}
    finally:
        server.should_exit = True
        thread.join(timeout=5)


@pytest.fixture(scope="module")
def chrome():
    browser = Chrome()
    try:
        yield browser
    finally:
        browser.close()


def _reset(inst) -> None:
    """Login fields are per visitor and start fresh with ``new_visitor``. The password is never stored."""
    inst.signed_in_with = []


def _watch_authenticate(inst) -> None:
    if getattr(inst, "_auth_watched", False):
        return
    real = inst.authenticate

    def spy(*, email: str, password: str, name: str, signup: bool):
        inst.signed_in_with.append(password)
        return real(email=email, password=password, name=name, signup=signup)

    inst.authenticate = spy
    inst._auth_watched = True


def _sign_in_after(chrome: Chrome, page: dict, steps: list[str]) -> str:
    inst = page["inst"]
    _watch_authenticate(inst)
    _reset(inst)
    chrome.new_visitor()
    chrome.goto(page["origin"])
    chrome.evaluate(
        f"""
        document.querySelector('#login-email').value = {json.dumps(_EMAIL)};
        const pw = document.querySelector('#login-password');
        pw.focus();
        pw.value = {json.dumps(_PASSWORD)};
        """
    )
    for step in steps:
        if step == "tabs":  # each one paints the card again, without the typed text
            for tab in ("signup", "login"):
                chrome.evaluate(f"document.querySelector('#login-tab-{tab}').click()")
                wait_for(chrome, f"document.querySelector('#login-tab-{tab}').getAttribute('aria-selected') === 'true'")
            assert chrome.evaluate("document.querySelector('#login-email').value") == _EMAIL
        elif step == "sign":
            # Nothing stores the password, so sign-in has to post the typed one.
            inst.signed_in_with = []
            chrome.evaluate(
                "document.querySelector('[data-channel-action=\"login.submit\"]').click()"
            )
        else:
            raise AssertionError(step)
    wait_for(
        chrome,
        "document.body.innerText.includes(\"You're in\") || document.body.innerText.includes('Enter your password') || document.body.innerText.includes('at least 8')",
    )
    return str(chrome.evaluate("document.body.innerText"))


def _assert_typed_password(page: dict, text: str) -> None:
    assert "You're in" in text
    signed = list(page["inst"].signed_in_with)
    assert signed == [_PASSWORD]


def test_typed_password_survives_a_repaint_then_sign_in(chrome, login_origin):
    text = _sign_in_after(chrome, login_origin, ["tabs", "sign"])
    _assert_typed_password(login_origin, text)


def test_a_refused_sign_in_keeps_the_typed_text_and_the_focus(chrome, login_origin):
    chrome.new_visitor()
    chrome.goto(login_origin["origin"])
    chrome.evaluate(
        f"""
        document.querySelector('#login-email').value = "nope";
        const pw = document.querySelector('#login-password');
        pw.value = {json.dumps(_PASSWORD)};
        document.querySelector('[data-channel-reveal]').click();
        pw.focus();
        """
    )
    # Enter: the browser itself clicks the submit button, which requestSubmit() does not.
    key = {"key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13}
    chrome.call("Input.dispatchKeyEvent", {"type": "keyDown", "text": "\r", **key}, chrome.session)
    chrome.call("Input.dispatchKeyEvent", {"type": "keyUp", **key}, chrome.session)
    wait_for(chrome, "document.getElementById('login.submit-email-refused') !== null")
    seen = chrome.evaluate(
        """({
            error: document.getElementById("login.submit-email-refused").textContent.trim(),
            invalid: document.querySelector("#login-email").getAttribute("aria-invalid"),
            email: document.querySelector("#login-email").value,
            password: document.querySelector("#login-password").value,
            type: document.querySelector("#login-password").type,
            shown: document.querySelector("[data-channel-reveal]").getAttribute("aria-pressed"),
            focus: document.activeElement.id,
        })"""
    )
    assert seen == {
        "error": "Enter a valid email address.",
        "invalid": "true",
        "email": "nope",
        "password": _PASSWORD,
        "type": "password",
        "shown": "false",
        "focus": "login-password",
    }


@pytest.mark.parametrize("path, field", [("", "login-password"), ("password", "password-secret")])
def test_show_and_hide_the_typed_password_in_the_browser_alone(chrome, login_origin, path, field):
    chrome.new_visitor()
    chrome.goto(login_origin["origin"] + path)
    seen = chrome.evaluate(
        f"""(() => {{
            const pw = document.getElementById({json.dumps(field)});
            const button = document.querySelector("[data-channel-reveal]");
            pw.value = {json.dumps(_PASSWORD)};
            return [button.hasAttribute("data-channel-action"), ...[1, 2].map(() => {{
                button.click();
                return [pw.type, pw.value, button.getAttribute("aria-pressed")];
            }})];
        }})()"""
    )
    assert seen == [False, ["text", _PASSWORD, "true"], ["password", _PASSWORD, "false"]]
