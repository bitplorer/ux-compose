"""A ``*.py`` save reaches the open page through origin, by morph.

Real ``uxcompose serve dev`` in a fresh scaffold, real Chrome (major 155
or newer, same check as the Login test) on the origin URL. Rewriting
``routes/hello.py`` restarts the ui worker. Its HMR socket closes with
1012, origin must pass that close to the browser, and the client then
morphs the new HTML in. No navigation: ``Page.frameNavigated`` stays at
0 and a window marker survives, so this is not ``location.reload()``.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
from importlib.resources import files
from pathlib import Path

import pytest

from tests.chrome import Chrome, free_port
from ux_compose.scaffold import create_app


class _Browser(Chrome):
    """``Chrome`` that counts main-frame navigations while it waits."""

    navigations = 0

    def _note(self, raw: dict) -> None:
        if raw.get("method") == "Page.frameNavigated":
            frame = raw.get("params", {}).get("frame", {})
            if not frame.get("parentId"):
                self.navigations += 1

    def call(self, method: str, params: dict | None = None, session: str | None = None):
        self._n += 1
        message = {"id": self._n, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        self.ws.send(json.dumps(message))
        while True:
            raw = json.loads(self.ws.recv())
            if raw.get("id") == self._n:
                if "error" in raw:
                    raise RuntimeError(raw["error"])
                return raw
            self._note(raw)


def _app_processes(root: Path) -> list[int]:
    if not os.path.isdir("/proc"):
        return []  # Windows ends them with the server (job object); macOS relies on its SIGTERM shutdown
    out = []
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                if Path(os.readlink(f"/proc/{entry}/cwd")) == root:
                    out.append(int(entry))
            except OSError:
                pass
    return out


@pytest.fixture
def serve_dev(tmp_path):
    root = create_app(tmp_path / "demo", name="demo", level="auto", host="auto").resolve()
    hello = root / "routes" / "hello.py"  # with an element that a JavaScript library fills
    hello.write_text(
        hello.read_text(encoding="utf-8").replace(
            'button("+1"', 'div(data_channel_bridge_id="w", data_channel_bridge_package="w"), button("+1"', 1
        ),
        encoding="utf-8",
    )
    port = free_port()
    log = tmp_path / "serve.log"
    env = {**os.environ, "UX_CHANNEL_SECRET": "only-for-tests-0123456789-abcdefghijklmnop"}
    env.pop("DEBUG", None)
    with log.open("wb") as out:
        proc = subprocess.Popen(
            [sys.executable, "-m", "ux_compose.cli", "serve", "dev", "--port", str(port)],
            cwd=root,
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
    try:
        deadline = time.time() + 60
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/hello", timeout=3) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(0.3)
        else:
            pytest.fail("serve dev did not answer /hello:\n" + log.read_text())
        yield root, port, log
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        for pid in _app_processes(root):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


@pytest.fixture
def browser():
    b = _Browser()
    try:
        yield b
    finally:
        b.close()


def test_py_save_morphs_open_page_through_origin(serve_dev, browser):
    root, port, log = serve_dev
    browser.goto(f"http://127.0.0.1:{port}/hello")
    deadline = time.time() + 10
    while not browser.evaluate("window.__UXCOMPOSE_HMR__ === true"):
        assert time.time() < deadline, "HMR client did not start"
        time.sleep(0.1)
    time.sleep(0.5)  # let the HMR socket open
    browser.evaluate("window.__hmrMark = 'kept'")
    assert "+1 HMR" not in browser.evaluate("document.body.innerText")
    browser.navigations = 0

    hello = root / "routes" / "hello.py"
    hello.write_text(
        hello.read_text(encoding="utf-8").replace('button("+1"', 'button("+1 HMR"', 1),
        encoding="utf-8",
    )

    deadline = time.time() + 60  # a new ui worker, as slow as the first start
    text = ""
    while time.time() < deadline:
        text = browser.evaluate("document.body.innerText")
        if "+1 HMR" in text:
            break
        time.sleep(0.2)
    assert "+1 HMR" in text, "page did not change within 60 s:\n" + log.read_text()
    assert browser.navigations == 0
    assert browser.evaluate("window.__hmrMark") == "kept"


def test_a_save_reaches_a_page_below_a_folder_and_one_of_a_mounted_app(serve_dev, browser):
    root, port, log = serve_dev

    def until(expression: str) -> None:
        deadline = time.time() + 60  # a new ui worker, as slow as the first start
        while not browser.evaluate(expression):
            assert time.time() < deadline, f"never: {expression}\n{log.read_text()}"
            time.sleep(0.2)

    deep = root / "routes" / "shop" / "deep.py"
    deep.parent.mkdir()
    deep.write_text(
        "from ux_compose import Component, div\n\n\nclass Deep(Component):\n    id = 'deep'\n\n"
        "    def render(self):\n        return div('deep one', id=self.id)\n",
        encoding="utf-8",
    )
    app = root / "app.py"
    app.write_text(
        app.read_text(encoding="utf-8")
        + "\n\nfrom starlette.applications import Starlette\nfrom starlette.responses import HTMLResponse\n"
        "from starlette.routing import Route\n\n"
        "admin = Starlette(routes=[Route('/users/all', lambda _: HTMLResponse('<body>admin one</body>'))])\n"
        "asgi.mount('/admin', admin)\n",
        encoding="utf-8",
    )
    for path, file, text in (("/shop/deep", deep, "deep"), ("/admin/users/all", app, "admin")):
        deadline = time.time() + 60
        while True:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as r:
                    if f"{text} one" in r.read().decode():
                        break
            except OSError:
                pass
            assert time.time() < deadline, log.read_text()
            time.sleep(0.3)
        browser.call("Page.navigate", {"url": f"http://127.0.0.1:{port}{path}"}, browser.session)  # no ux-channel.js here
        until(f"window.__UXCOMPOSE_HMR__ === true && document.body.innerText.includes('{text} one')")
        time.sleep(0.5)  # let the HMR socket open
        file.write_text(file.read_text(encoding="utf-8").replace(f"{text} one", f"{text} two"), encoding="utf-8")
        until(f"document.body.innerText.includes('{text} two')")


def test_a_javascript_widget_lives_on_over_a_save(serve_dev, browser):
    root, port, log = serve_dev
    hello = root / "routes" / "hello.py"

    def until(expression: str) -> None:
        deadline = time.time() + 60  # a new ui worker, as slow as the first start
        while not browser.evaluate(expression):
            assert time.time() < deadline, f"never: {expression}\n{log.read_text()}"
            time.sleep(0.2)

    browser.goto(f"http://127.0.0.1:{port}/hello")
    until("window.__UXCOMPOSE_HMR__ === true")
    time.sleep(0.5)  # let the HMR socket open
    browser.evaluate((files("ux_channel") / "static" / "ux-bridge.js").read_text(encoding="utf-8"))
    browser.evaluate(
        "uxBridge.register('w', {fills: true, mount: (el) => { el.innerHTML = '<b>built</b>'; return {}; }});"
        "uxBridge.scan(document); 0"
    )
    until("(window.built = document.querySelector('[data-channel-bridge-id] b')) !== null")

    # What a document can hold around the page: the server adds ``extra`` from now on.
    browser.evaluate("""
        document.body.insertAdjacentHTML("beforeend", '<svg><g id="dot"></g></svg><p id="note"></p>');
        window.extra = '<svg><g id="dot" class="new"></g></svg>';
        const get = window.fetch;
        window.fetch = async (...asked) => {
            const answer = await get(...asked);
            if (!(answer.headers.get("content-type") || "").includes("text/html")) return answer;
            const html = (await answer.text()).replace("</body>", window.extra + "</body>");
            return new Response(html, {status: answer.status, headers: {"content-type": "text/html"}});
        };
        0""")

    def save(label: str) -> None:
        old = hello.read_text(encoding="utf-8")
        hello.write_text(re.sub(r'button\("\+1[^"]*"', f'button("+1 {label}"', old, count=1), encoding="utf-8")
        until(f"document.body.innerText.includes('+1 {label}')")

    save("HMR")
    assert browser.evaluate("document.querySelector('[data-channel-bridge-id] b') === window.built")
    # A part of an svg stays one, and is the new one.
    assert browser.evaluate("document.querySelector('#dot.new') instanceof SVGElement")

    # Channel would drop the onclick, so the page is loaded anew.
    browser.evaluate("window.extra = '<p id=\"note\" onclick=\"1\"></p>'")
    save("again")
    assert browser.evaluate("window.built === undefined")


_FORM = """<form>
<input name='item'><textarea name='note'></textarea><input type='password' name='pw'>
<input type='checkbox' name='done'>
<input type='radio' name='way' value='a' checked><input type='radio' name='way' value='b'>
<select name='size'><option>S<option>M</select><select name='tags' multiple><option>S<option>M<option>L</select>
</form><select name='untouched'><option>S<option>M</select>"""


def test_a_save_keeps_what_is_typed_but_not_sent(serve_dev, browser):
    root, port, log = serve_dev
    hello = root / "routes" / "hello.py"
    first = hello.read_text(encoding="utf-8").replace("import div,", "import raw, div,", 1)

    def save(label: str, form: str) -> None:
        hello.write_text(first.replace('button("+1"', f'raw({form!r}), button("+1 {label}"', 1), encoding="utf-8")

    def until(expression: str) -> None:
        deadline = time.time() + 60  # a new ui worker, as slow as the first start
        while not browser.evaluate(expression):
            assert time.time() < deadline, f"never: {expression}\n{log.read_text()}"
            time.sleep(0.2)

    browser.goto(f"http://127.0.0.1:{port}/hello")
    until("window.__UXCOMPOSE_HMR__ === true")
    time.sleep(0.5)  # let the HMR socket open
    save("form", _FORM)
    until("document.body.innerText.includes('+1 form')")
    browser.evaluate("""
        const at = (name) => document.querySelector(`[name=${name}]`);
        const change = (el) => ["input", "change"].forEach((e) => el.dispatchEvent(new Event(e, {bubbles: true})));
        for (const name of ["item", "note", "pw"]) { at(name).value = "typed " + name; change(at(name)); }
        for (const el of [at("done"), document.querySelector("[name=way][value=b]")]) { el.checked = true; change(el); }
        at("size").value = "M"; change(at("size"));
        for (const i of [0, 2]) at("tags").options[i].selected = true;
        change(at("tags"));
        0""")

    head, tail = _FORM.rsplit("<option>M", 1)
    save("again", f"{head}<option selected>M{tail}")
    until("document.body.innerText.includes('+1 again')")
    assert browser.evaluate(
        "JSON.stringify([...document.querySelectorAll('#hello input, #hello textarea, #hello select')].map((el) =>"
        " /checkbox|radio/.test(el.type) ? el.checked : [...(el.selectedOptions || [el])].map((o) => o.value).join()))"
    ) == json.dumps(["typed item", "typed note", "typed pw", True, False, True, "M", "S,L", "M"], separators=(",", ":"))


def test_code_that_does_not_start_shows_on_the_page(serve_dev, browser):
    root, port, log = serve_dev
    browser.goto(f"http://127.0.0.1:{port}/hello")
    bar = "(document.getElementById('uxcompose-hmr-fail') || {}).textContent || ''"

    def wait_for(text: str) -> None:
        deadline = time.time() + 60  # a new ui worker, as slow as the first start
        while (shown := browser.evaluate(bar)) != text and not (text and text in shown):
            assert time.time() < deadline, f"bar shows {shown!r}, not {text!r}:\n{log.read_text()}"
            time.sleep(0.2)

    hello = root / "routes" / "hello.py"
    good = hello.read_text(encoding="utf-8")
    time.sleep(0.5)  # let the sockets open
    hello.write_text(good + "\nnope\n", encoding="utf-8")
    wait_for("name 'nope' is not defined")
    hello.write_text(good, encoding="utf-8")
    wait_for("")
