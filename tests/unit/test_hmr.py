"""Unit: Dev HMR client, HTML insert, no in-process hub."""
from __future__ import annotations

import ast
import asyncio
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose.hmr import (
    CLIENT_JS,
    HMR_PATH,
    HmrClientMiddleware,
    client_script_tag,
    insert_hmr_client,
    load_asgi,
)


def test_hmr_path():
    assert HMR_PATH == "/__uxcompose/hmr"


def test_client_script_contains_path():
    tag = client_script_tag()
    assert "<script" in tag
    assert "data-uxcompose-hmr" in tag
    assert "WebSocket" in CLIENT_JS


def test_client_morphs_on_reconnect():
    assert "function softReload" in CLIENT_JS
    assert "function morphLive" in CLIENT_JS
    assert "function hardReload" in CLIENT_JS
    assert "location.reload()" in CLIENT_JS
    assert "DOMParser" in CLIENT_JS
    assert "Idiomorph" in CLIENT_JS
    assert "hmr-no-target" in CLIENT_JS
    assert "close(1000)" in CLIENT_JS
    assert 'new URL("/__uxcompose/hmr", location.href)' in CLIENT_JS
    assert "reloadPage" not in CLIENT_JS


def test_client_keeps_polling_and_shows_wait_banner():
    assert "function workerAway" in CLIENT_JS
    assert "function workerBack" in CLIENT_JS
    assert "waiting for ui worker" in CLIENT_JS
    assert "uxcompose-hmr-fail" in CLIENT_JS
    assert "if (n > 80) return;" not in CLIENT_JS


def test_client_restores_focus_and_scroll():
    assert "function snapshotUi" in CLIENT_JS
    assert "function restoreUi" in CLIENT_JS
    assert "selectionStart" in CLIENT_JS
    assert "setSelectionRange" in CLIENT_JS
    assert "scrollTo" in CLIENT_JS
    assert "restoreUi(snap)" in CLIENT_JS
    assert 'getAttribute("name")' in CLIENT_JS
    assert "[name=" in CLIENT_JS


def test_client_polls_css_and_swaps_sheet():
    assert "function watchCss" in CLIENT_JS
    assert "function swapStylesheets" in CLIENT_JS
    assert 'method: "HEAD"' in CLIENT_JS
    assert "/css/output.css" in CLIENT_JS
    assert "watchCss();" in CLIENT_JS


def test_no_hub_or_watcher():
    src = (ROOT / "src" / "ux_compose" / "hmr.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    classes = {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    assert "start_watcher" not in names
    assert "inject_html" not in names
    assert "HmrHub" not in classes


def test_insert_hmr_client_before_last_body():
    script = b"<script data-uxcompose-hmr>X</script>"
    page = b"<html><body>hi</body></html>"
    out = insert_hmr_client(page, script)
    assert out == b"<html><body>hi<script data-uxcompose-hmr>X</script></body></html>"
    assert insert_hmr_client(out, script) == out


def test_insert_hmr_client_skips_without_body():
    script = b"<script data-uxcompose-hmr>X</script>"
    page = b"<html>no close"
    assert insert_hmr_client(page, script) == page


def test_cli_serve_does_not_xor():
    src = (ROOT / "src" / "ux_compose" / "cli" / "__init__.py").read_text(encoding="utf-8")
    serve_cmd = (ROOT / "src" / "ux_compose" / "cli" / "serve.py").read_text(encoding="utf-8")
    serve = (ROOT / "src" / "ux_compose" / "cli" / "serve_dev.py").read_text(encoding="utf-8")
    assert "needs --no-reload" not in src
    assert "hmr and not reload" not in src
    assert "run_serve_dev" not in src
    assert "run_serve_dev" in serve_cmd
    assert "--one-process" not in src
    assert "hmr:asgi_factory" in serve


def test_cli_css_watch_is_sibling_not_hmr_watcher():
    cli = (ROOT / "src" / "ux_compose" / "cli" / "__init__.py").read_text(encoding="utf-8")
    tw = (ROOT / "src" / "ux_compose" / "tailwind.py").read_text(encoding="utf-8")
    hmr = (ROOT / "src" / "ux_compose" / "hmr.py").read_text(encoding="utf-8")
    assert "def start_tailwind_watch" in tw
    assert "def _start_tailwind_watch" not in cli
    serve = (ROOT / "src" / "ux_compose" / "cli" / "serve_dev.py").read_text(encoding="utf-8")
    assert "start_tailwind_watch" not in cli
    assert "start_tailwind_watch" in serve
    assert "start_css_watcher" not in cli
    assert "start_css_watcher" not in serve
    assert "argv_with_io" in tw
    assert "Popen" in tw
    assert "Popen" not in cli
    assert "Popen" not in hmr
    assert "subprocess" not in hmr
    assert "discover_css_io" not in hmr


def test_docs_do_not_teach_css_mtime_hmr():
    tw = (ROOT / "docs" / "guides" / "TAILWIND.md").read_text(encoding="utf-8")
    assert "watches `.css`" not in tw
    assert "reloads on `.css` mtime" not in tw
    cli = (ROOT / "docs" / "guides" / "CLI.md").read_text(encoding="utf-8")
    assert "watches `.css`" not in cli


def test_agents_lock_three_clocks():
    """Stop the next agent collapsing clocks back into a hub + watcher."""
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    flow = (ROOT / "docs" / "OWNERSHIP.md").read_text(encoding="utf-8")
    assert "Dev clocks under `uxcompose serve`" in agents
    assert "HmrHub" in agents
    assert "sibling Tailwind" in agents
    assert "Popen` inside `hmr.py" in flow
    assert "CSS sibling --watch" in flow


def test_load_asgi_requires_module_attr():
    try:
        load_asgi("not-a-spec")
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "module:attr" in str(exc)


def _run_asgi(app, *, path="/", method="GET", content_type: bytes, body: bytes, extra_headers=None, scope_extra=None):
    captured = []

    async def inner(scope, receive, send):
        headers = [(b"content-type", content_type), (b"content-length", str(len(body)).encode())]
        if extra_headers:
            headers.extend(extra_headers)
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": body, "more_body": False})

    async def send(msg):
        captured.append(msg)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    mw = HmrClientMiddleware(inner, client_script_tag())
    scope = {"type": "http", "path": path, "method": method, "headers": []}
    if scope_extra:
        scope.update(scope_extra)
    asyncio.run(mw(scope, receive, send))
    return captured


def test_middleware_injects_html_and_drops_length():
    page = b"<html><body>hi</body></html>"
    captured = _run_asgi(None, content_type=b"text/html; charset=utf-8", body=page)
    start = next(m for m in captured if m["type"] == "http.response.start")
    body = next(m for m in captured if m["type"] == "http.response.body")
    headers = dict(start["headers"])
    assert b"content-length" not in headers
    assert b"data-uxcompose-hmr" in body["body"]
    assert body["body"].endswith(b"</body></html>")


def test_middleware_keeps_length_on_non_html():
    captured = _run_asgi(
        None,
        content_type=b"text/css; charset=utf-8",
        body=b"body{color:red}",
        extra_headers=[(b"last-modified", b"Wed, 01 Jan 2020 00:00:00 GMT")],
    )
    start = next(m for m in captured if m["type"] == "http.response.start")
    body = next(m for m in captured if m["type"] == "http.response.body")
    headers = dict(start["headers"])
    assert headers.get(b"content-length") == b"15"
    assert headers.get(b"last-modified") == b"Wed, 01 Jan 2020 00:00:00 GMT"
    assert body["body"] == b"body{color:red}"
    assert b"data-uxcompose-hmr" not in body["body"]


def test_start_tailwind_watch_none_without_input(tmp_path):
    from ux_compose.tailwind import start_tailwind_watch

    assert start_tailwind_watch(cwd=str(tmp_path)) is None


def test_stamp_script_nonce_on_hmr_tag():
    from ux_compose.hmr import stamp_script_nonce

    raw = client_script_tag().encode()
    stamped = stamp_script_nonce(raw, "abc_DEF-123")
    assert stamped.startswith(b'<script nonce="abc_DEF-123" data-uxcompose-hmr>')
    assert stamp_script_nonce(stamped, "other") == stamped
    assert stamp_script_nonce(raw, "") == raw
    assert stamp_script_nonce(raw, 'bad"nonce') == raw
    assert stamp_script_nonce(raw, "bad nonce") == raw
    assert stamp_script_nonce(raw, "nönce") == raw


def test_middleware_stamps_request_nonce():
    captured = _run_asgi(
        None,
        content_type=b"text/html; charset=utf-8",
        body=b"<html><body>hi</body></html>",
        scope_extra={"ux_dom_csp_nonce": "reqNonce_1"},
    )
    body = next(m for m in captured if m["type"] == "http.response.body")
    assert b'<script nonce="reqNonce_1" data-uxcompose-hmr>' in body["body"]


# A page with the client in it, and a clock that the test moves. ``answer`` is what a worker says to the page.
_STAND_IN = """
const timers = [], sockets = [], window = globalThis;
let now = 0, asked = 0, painted = 0, reloaded = 0, answer;
window.setTimeout = (run, ms) => timers.push({run, at: now + ms});
window.clearTimeout = () => {};
window.addEventListener = () => {};
window.scrollTo = () => {};
window.location = {href: "http://x/hello", protocol: "http:", reload: () => reloaded++};
window.document = {getElementById: () => null, createElement: () => ({setAttribute() {}, style: {}}), documentElement: {appendChild() {}}};
window.DOMParser = class { parseFromString() { return {body: {}}; } };
window.Idiomorph = {morph: () => painted++};
window.WebSocket = class { constructor(url) { if (url.endsWith("/hmr")) sockets.push(this); } };
window.fetch = async (url) => {
    if (url !== location.href) return {ok: false};
    asked++;
    const [status, type] = answer;
    return {ok: status === 200, headers: {get: () => type}, text: async () => type === "text/html" ? "<p>" : new Promise(() => {})};
};
async function pass(ms) {
    for (const end = now + ms; now < end; now += 10) {
        for (const due of timers.filter((timer) => timer.at <= now)) { timers.splice(timers.indexOf(due), 1); due.run(); }
        await new Promise(setImmediate);  // what the answers start
    }
}
async function save(...next) {  // the worker goes away, and the new one takes the socket
    sockets.at(-1).onclose({code: 1012});
    answer = next;  // it can answer the page before the page has its socket
    await pass(500);
    sockets.at(-1).onopen();
}
"""


def _in_node(steps: str) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("needs Node.js")
    code = f"{_STAND_IN}\n{CLIENT_JS}\n(async () => {{ {steps} console.log(JSON.stringify({{asked, painted, reloaded}})); }})();"
    done = subprocess.run([node, "-"], input=code, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_page_is_asked_for_in_one_loop_however_many_saves():
    saves = 'for (const n of [1, 2, 3]) await save(500, "text/html"); asked = 0; await pass(1000);'
    assert _in_node(saves)["asked"] <= 11  # each 100 ms
    good = _in_node(saves + 'await save(200, "text/html"); await pass(1000);')
    assert (good["painted"], good["reloaded"]) == (1, 0)


def test_an_answer_that_is_no_page_loads_the_page_anew_and_is_not_read():
    got = _in_node('await save(200, "text/event-stream"); await pass(1000);')
    assert (got["painted"], got["reloaded"]) == (0, 1)
