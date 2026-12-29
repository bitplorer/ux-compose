"""HMR keeps a field the visitor changed, but takes server defaults otherwise.

A live field whose value differs from what the server painted (text, textarea,
checkbox, radio, select, password) survives the HMR morph. A field the visitor
did not change takes the new server value. The test runs the real CLIENT_JS in
Chrome and drives one reconnect through a fake WebSocket and fetch.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tests.security.test_login_typed_password import _Chrome
from ux_compose.hmr import CLIENT_JS

_BEFORE = """
<form>
  <input id="name" name="name" value="server">
  <textarea id="note" name="note">server note</textarea>
  <input id="agree" name="agree" type="checkbox">
  <input id="plan-a" name="plan" type="radio" value="a" checked>
  <input id="plan-b" name="plan" type="radio" value="b">
  <select id="choice" name="choice">
    <option value="one">One</option>
    <option value="two" selected>Two</option>
  </select>
  <input id="pw" name="pw" type="password" value="">
  <input id="untouched" name="untouched" value="old">
</form>
"""

_AFTER = """
<form>
  <input id="name" name="name" value="new-server">
  <textarea id="note" name="note">new note</textarea>
  <input id="agree" name="agree" type="checkbox">
  <input id="plan-a" name="plan" type="radio" value="a" checked>
  <input id="plan-b" name="plan" type="radio" value="b">
  <select id="choice" name="choice">
    <option value="one">One</option>
    <option value="two" selected>Two</option>
  </select>
  <input id="pw" name="pw" type="password" value="">
  <input id="untouched" name="untouched" value="changed">
</form>
"""


def _page(use_idiomorph: bool) -> bytes:
    after = json.dumps(_AFTER)
    fake_idiomorph = (
        "window.Idiomorph = { morph: function (target, next) { target.innerHTML = next.innerHTML; } };"
        if use_idiomorph
        else ""
    )
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"></head><body>
{_BEFORE}
<script>
{fake_idiomorph}
window.__sockets = [];
window.__nextHtml = {after};
window.WebSocket = function (url) {{
  this.url = String(url);
  this.close = function () {{}};
  window.__sockets.push(this);
}};
window.fetch = function (url, opts) {{
  var head = opts && opts.method === "HEAD";
  return Promise.resolve(new Response(head ? "" : window.__nextHtml, {{
    status: 200,
    headers: {{"content-type": head ? "text/plain" : "text/html"}}
  }}));
}};
</script>
<script>
{CLIENT_JS}
</script>
</body></html>"""
    return html.encode("utf-8")


@pytest.fixture
def field_site():
    servers = []

    def start(use_idiomorph: bool) -> str:
        body = _page(use_idiomorph)

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_address[1]
        return f"http://127.0.0.1:{port}/"

    try:
        yield start
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


@pytest.fixture
def chrome():
    browser = _Chrome()
    try:
        yield browser
    finally:
        browser.close()


def _wait(browser: _Chrome, predicate: str, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if browser.evaluate(predicate):
            return
        time.sleep(0.05)
    pytest.fail(f"condition did not hold: {predicate}")



@pytest.mark.parametrize("use_idiomorph", [False, True], ids=["fallback", "idiomorph"])
def test_hmr_keeps_changed_fields_and_takes_new_defaults(field_site, chrome, use_idiomorph):
    origin = field_site(use_idiomorph)
    chrome.call("Page.enable", session=chrome.session)
    chrome.call("Page.navigate", {"url": origin}, chrome.session)
    _wait(chrome, "document.readyState === 'complete' && window.__UXCOMPOSE_HMR__ === true")

    # Change the fields a visitor would edit.
    chrome.evaluate(
        """
        document.getElementById('name').value = 'typed';
        document.getElementById('agree').checked = true;
        document.getElementById('plan-b').checked = true;
        document.getElementById('choice').value = 'one';
        document.getElementById('pw').value = 's3cret';
        true;
        """
    )

    # Drop the HMR socket; the client reconnects, fetches _AFTER and morphs.
    chrome.evaluate(
        """
        var hmr = window.__sockets.filter(function (s) { return s.url.indexOf('/__uxcompose/hmr') !== -1; });
        window.__beforeCount = hmr.length;
        hmr[0].onclose({ code: 1012 });
        true;
        """
    )
    _wait(
        chrome,
        "window.__sockets.filter(function (s) { return s.url.indexOf('/__uxcompose/hmr') !== -1; }).length > window.__beforeCount",
    )
    chrome.evaluate(
        """
        var hmr = window.__sockets.filter(function (s) { return s.url.indexOf('/__uxcompose/hmr') !== -1; });
        hmr[hmr.length - 1].onopen();
        true;
        """
    )
    _wait(chrome, "document.getElementById('untouched').value === 'changed'")

    assert chrome.evaluate("document.getElementById('name').value") == "typed"
    assert chrome.evaluate("document.getElementById('note').value") == "new note"
    assert chrome.evaluate("document.getElementById('agree').checked") is True
    assert chrome.evaluate("document.getElementById('plan-b').checked") is True
    assert chrome.evaluate("document.getElementById('plan-a').checked") is False
    assert chrome.evaluate("document.getElementById('choice').value") == "one"
    assert chrome.evaluate("document.getElementById('pw').value") == "s3cret"
    assert chrome.evaluate("document.getElementById('untouched').value") == "changed"
