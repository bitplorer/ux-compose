"""ContextMenu in a real browser: a long press opens it and leaves it open (#263)."""
from __future__ import annotations

import threading

import pytest
import uvicorn
from fastapi.responses import HTMLResponse

from tests.security.test_login_typed_password import _Chrome, _free_port, _wait
from tests.visitor_flow import boot
from ux_compose.components.contextmenu import ContextMenu
from ux_compose.wire.caps import register_live_channel

OPEN = "!!document.querySelector('#contextmenu-menu')"
# What the visitor's pointer did, and which actions went to the server.
WATCH = """
window.seen = []; window.sent = [];
for (const name of ['mouseup', 'click'])
    window.addEventListener(name, () => seen.push(name), true);  // before the client can stop it
const send = window.fetch;
window.fetch = (url, init) => { sent.push(JSON.parse(init.body).action); return send(url, init); };
"""


@pytest.fixture(scope="module")
def browser():
    app, asgi, menu = boot(ContextMenu)

    @asgi.get("/live")
    def live():
        script = '<script src="/ux-channel/static/ux-channel.js"></script>'
        outside = '<button id="outside" onclick="window.clicked = true">Outside</button>'
        return HTMLResponse(
            f'<!DOCTYPE html><body data-channel-endpoint="/ux-channel/action">{outside}{menu.render()}{script}</body>'
        )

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


@pytest.fixture
def page(browser):
    chrome, url = browser
    chrome.new_visitor()
    chrome.goto(url)
    chrome.evaluate(WATCH)
    return chrome


def _spot(chrome, selector):
    x, y = chrome.evaluate(
        f"(() => {{ const r = document.querySelector({selector!r}).getBoundingClientRect(); return [r.x + 10, r.y + 10]; }})()"
    )
    return {"x": x, "y": y}


def _mouse(chrome, kind, at):
    event = {"type": kind, **at, "button": "left", "clickCount": 1, "buttons": int(kind == "mousePressed")}
    chrome.call("Input.dispatchMouseEvent", event, chrome.session)


def _click(chrome, selector):
    at = _spot(chrome, selector)
    _mouse(chrome, "mousePressed", at)
    _mouse(chrome, "mouseReleased", at)


def _hold(chrome, pointer):
    """A press on the trigger that lasts 1.5 s in the page's own time."""
    at = _spot(chrome, "#contextmenu-trigger")
    chrome.evaluate("window.pressed = performance.now()")
    if pointer == "mouse":
        _mouse(chrome, "mousePressed", at)
    else:
        chrome.call("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [at]}, chrome.session)
    _wait(chrome, f"{OPEN} && performance.now() - window.pressed > 1500")
    if pointer == "mouse":
        _mouse(chrome, "mouseReleased", at)
    else:
        chrome.call("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []}, chrome.session)


# With a mouse there is no click: the element under it was painted anew. With a finger there is one.
@pytest.mark.parametrize("pointer, last", [("mouse", "mouseup"), ("touch", "click")])
def test_a_long_press_leaves_the_menu_open_and_a_click_on_the_trigger_closes_it(page, pointer, last):
    _hold(page, pointer)
    _wait(page, f"seen.includes({last!r})")
    assert page.evaluate(OPEN)
    assert page.evaluate("sent") == ["contextmenu.open_menu"]
    _click(page, "#contextmenu-trigger")
    _wait(page, f"!({OPEN})")
    assert page.evaluate("sent") == ["contextmenu.open_menu", "contextmenu.close"]


def test_escape_closes_the_menu(page):
    _click(page, "#contextmenu-trigger")
    _wait(page, OPEN)
    for kind in ("keyDown", "keyUp"):
        key = {"type": kind, "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27}
        page.call("Input.dispatchKeyEvent", key, page.session)
    _wait(page, f"!({OPEN})")


def test_a_click_outside_closes_the_menu_and_does_its_own_thing(page):
    _click(page, "#contextmenu-trigger")
    _wait(page, OPEN)
    _click(page, "#outside")
    _wait(page, f"!({OPEN})")
    assert page.evaluate("window.clicked")