"""The error screen and the terminal of ``serve dev``: what they show, to whom, and what never."""
from __future__ import annotations

import html
import io
import json
import logging
import os
import subprocess
import sys
import time

import httpx
import pytest
from starlette.testclient import TestClient

from ux_compose.cli import serve_dev, serve_report
from ux_compose.cli.serve_channel import Gate
from ux_compose.cli.serve_report import Reports, problem

KEY = "k" * 32
CAP = "eyJhY3Rpb24iOiJjYXJ0LmFkZCJ9.abcdef.q3Zx0J9mW1kPq3Zx0J9mW1kPq3Zx0J9mW1k"
HERE = "http://127.0.0.1:8080"


@pytest.fixture
def reports():
    kept = Reports(KEY, out=io.StringIO())
    yield kept
    kept.close()


def _said(reports: Reports) -> str:
    return reports._out.getvalue()


def _broken(tmp_path, source: str, call: str = "run", *args):
    """The exception that code of an app raises, and which files are the app's."""
    file = tmp_path / "shop.py"
    file.write_text(source, encoding="utf-8")
    space: dict = {}
    exec(compile(source, str(file), "exec"), space)
    with pytest.raises(BaseException) as caught:
        space[call](*args)
    return caught.value, lambda path: path == str(file)


def _failed(reports: Reports, exc, owns, **more) -> None:
    reports.hear("ui", {"what": "problem", **problem(exc, owns, **{"kind": "page", "path": "/shop", **more})})


def _site(reports, monkeypatch, *, answer=(500, b"Internal Server Error"), peer="127.0.0.1"):
    async def ui(self, request):
        if answer is None:
            raise httpx.ConnectError("down")
        return httpx.Response(answer[0], content=answer[1], headers={"content-type": "text/plain"})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", ui)
    app = serve_dev.make_origin_asgi(ui_url="http://ui", channel_url="http://ch", gate=Gate(), reports=reports)
    return TestClient(app, client=(peer, 5000), base_url=HERE)


def test_the_message_the_place_and_the_lines_of_the_app(tmp_path):
    exc, owns = _broken(tmp_path, "def run():\n    prices = {'tea': 3}\n    return prices['coffee']\n")
    exc.add_note("Fix: add coffee")
    p = problem(exc, owns, kind="page", path="/shop")
    assert (p["title"], p["line"], p["in"], p["notes"]) == ("KeyError: 'coffee'", 3, "run", ["Fix: add coffee"])
    assert p["file"].endswith("shop.py") and p["code"][2] == [3, "    return prices['coffee']"]
    assert p["others"] == 1  # this test file is not the app's


def test_no_secret_and_nothing_the_request_carried(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOP_API_KEY", "key-of-the-shop-123")
    source = f"""def run(typed):
    password = "hunter2hunter2"
    raise ValueError(f"bad {{typed}} {CAP} redis://me:pw-of-redis@host key-of-the-shop-123")
"""
    exc, owns = _broken(tmp_path, source, "run", "my own words")
    p = problem(exc, owns, kind="page", carried=["my own words", "ab"])
    text = json.dumps(p, ensure_ascii=False)
    for secret in ("my own words", CAP, "pw-of-redis", "key-of-the-shop-123", "hunter2hunter2"):
        assert secret not in text
    assert "ValueError: bad" in p["title"] and "redis://me:" in p["title"]


def test_no_value_of_a_variable(tmp_path):
    exc, owns = _broken(tmp_path, "def run(customer):\n    raise KeyError\n", "run", "a-private-value")
    assert "a-private-value" not in json.dumps(problem(exc, owns, kind="page"))


def test_the_form_of_the_action_is_left_out(tmp_path):
    from ux_channel import Intent

    source = "def run(intent):\n    int(intent.form['age'] + ' ' + intent.args['card'])\n"
    exc, owns = _broken(tmp_path, source, "run", Intent(action="a.b", form={"age": "born in May"}, args={"card": "4111"}))
    p = problem(exc, owns, kind="action")
    assert "born in May" not in json.dumps(p) and "4111" not in json.dumps(p) and p["title"].startswith("ValueError: invalid literal")


def test_a_page_that_fails_gets_the_screen_with_a_strict_csp(reports, monkeypatch, tmp_path):
    text = """</script><img src=x onerror=alert(1)>"' data-x=\""""
    exc, owns = _broken(tmp_path, "def run(text):\n    raise ValueError(text)\n", "run", text)
    _failed(reports, exc, owns)
    page = _site(reports, monkeypatch).get("/shop", headers={"accept": "text/html"})
    policy = page.headers["content-security-policy"]
    nonce = policy.split("'nonce-")[1].split("'")[0]
    assert page.status_code == 500 and page.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in policy and "unsafe" not in policy and "frame-ancestors 'none'" in policy
    assert "<img" not in page.text and "data-x=\"" not in page.text
    inside = page.text.split('data-uxcompose-failed="')[1].split('"')[0]
    assert json.loads(html.unescape(inside))[0]["title"] == f"ValueError: {text}"
    assert page.text.count("<script") == 1 and f'<script nonce="{nonce}"' in page.text


@pytest.mark.parametrize("answer", [(500, b"Internal Server Error"), None])
@pytest.mark.parametrize(
    "peer,headers",
    [
        ("192.0.2.4", {}),
        ("127.0.0.1", {"x-forwarded-for": "203.0.113.9"}),  # a tunnel
        ("127.0.0.1", {"cf-connecting-ip": "203.0.113.9"}),
        ("127.0.0.1", {"host": "192.168.1.5:8080"}),
    ],
)
def test_nobody_else_gets_the_screen(reports, monkeypatch, tmp_path, answer, peer, headers):
    exc, owns = _broken(tmp_path, "def run():\n    raise KeyError('price')\n")
    _failed(reports, exc, owns, kind="load")
    site = _site(reports, monkeypatch, answer=answer, peer=peer)
    page = site.get("/shop", headers={"accept": "text/html", **headers})
    assert "__UXCOMPOSE_SCREEN__" not in page.text and "price" not in page.text
    host = headers.get("host", "127.0.0.1:8080")
    with site.websocket_connect(f"ws://{host}/__uxcompose/note", headers=headers) as ws:
        ws.send_text("an error of a page")  # the answer to nothing: no problem was sent
        ws.close()
    assert "an error of a page" not in _said(reports)


def test_another_website_reads_nothing(reports, monkeypatch, tmp_path):
    from starlette.websockets import WebSocketDisconnect

    exc, owns = _broken(tmp_path, "def run():\n    raise KeyError('price')\n")
    _failed(reports, exc, owns)
    site = _site(reports, monkeypatch)
    with site.websocket_connect("ws://127.0.0.1:8080/__uxcompose/note", headers={"origin": HERE}) as ws:
        assert json.loads(ws.receive_text())["problems"][0]["title"] == "KeyError: 'price'"
    for headers in ({"origin": "http://evil.example"}, {"origin": "http://evil.example", "host": "evil.example"}):
        with pytest.raises(WebSocketDisconnect), site.websocket_connect("/__uxcompose/note", headers=headers) as ws:
            ws.receive_text()


def test_an_error_page_of_the_app_stays(reports, monkeypatch):
    site = _site(reports, monkeypatch, answer=(500, b"<h1>Our own page</h1>"))
    assert site.get("/shop", headers={"accept": "text/html"}).text == "<h1>Our own page</h1>"


def test_a_problem_is_said_once_and_goes_when_new_code_runs(reports, tmp_path):
    exc, owns = _broken(tmp_path, "def run():\n    raise KeyError('price')\n")
    for source in ("ui", "channel"):
        reports.hear(source, {"what": "problem", **problem(exc, owns, kind="load")})
    assert _said(reports).count("the app does not load") == 1 and len(reports.problems()) == 1
    reports.hear("ui", {"what": "started"})
    assert reports.problems() == []


def test_a_text_of_a_caller_cannot_write_its_own_line(reports):
    evil = "/a\n12:00:00  ok  forged\x1b[2J"
    reports.request("GET", evil, 404, 1)
    reports.browser(evil)
    reports.hear("channel", {
        "what": "action", "name": evil, "ok": False, "code": "not_found", "message": evil, "ms": 1.0, "painted": [],
    })
    assert len(_said(reports).splitlines()) == 3 and "\x1b" not in _said(reports)


def test_a_page_cannot_fill_the_terminal(reports):
    for _ in range(100):
        reports.browser("x" * 10_000)
    assert len(_said(reports)) < 20 * 600


def test_noise_is_left_out_and_the_level_counts():
    for level, lines in {"quiet": 1, "info": 2, "debug": 3}.items():
        reports = Reports(KEY, level=level, out=io.StringIO())
        reports.request("HEAD", "/css/output.css", 404, 1)
        reports.request("GET", "/shop", 200, 1)
        reports.request("GET", "/gone", 404, 1)
        reports.close()
        assert len(_said(reports).splitlines()) == lines, level


def test_only_our_workers_are_heard(reports, monkeypatch):
    monkeypatch.setenv(serve_report.REPORT_ENV, reports.env[serve_report.REPORT_ENV])
    for key in ("wrong", KEY):
        tell = serve_report.Reporter("ui", key)
        tell("log", level="warning", name="app", text=f"from {key}")
        tell.flush()
    end = time.monotonic() + 10
    while f"from {KEY}" not in _said(reports) and time.monotonic() < end:
        time.sleep(0.01)
    assert "from wrong" not in _said(reports) and f"from {KEY}" in _said(reports)


def test_what_the_framework_logs_becomes_one_problem():
    told: list = []
    records = serve_report._Records(lambda what, **said: told.append((what, said)), lambda path: True)
    records.loaded()
    exc = ValueError("no")
    for name, text in (("ux_channel", "action_internal action=cart.add"), ("uvicorn.error", "Exception in ASGI application")):
        records.emit(logging.LogRecord(name, logging.ERROR, "", 0, text, (), (ValueError, exc, None)))
    [_, (what, said)] = told
    assert (what, said["who"], said["kind"], said["title"]) == ("problem", "cart.add", "action", "ValueError: no")


def test_the_editor_link_is_only_there_in_the_terminal_of_vs_code_and_only_for_the_app(monkeypatch):
    ours = {"full": os.path.abspath("my shop#1?.py"), "line": 7}
    monkeypatch.delenv("TERM_PROGRAM", raising=False)
    assert serve_dev._with_editor(dict(ours)) == {"line": 7}  # the full path stays in serve dev
    monkeypatch.setenv("TERM_PROGRAM", "vscode")
    link = serve_dev._with_editor(dict(ours))["edit"]
    assert link.startswith("vscode://file/") and link.endswith("/my%20shop%231%3F.py:7")
    assert serve_dev._with_editor({"full": "", "line": 7}) == {"line": 7}  # a file of a library


def test_serve_prod_and_an_app_never_load_it():
    """The switch is the code that runs, not a setting that can be left behind."""
    code = (
        "import sys, ux_compose, ux_compose.build, ux_compose.cli.serve, ux_compose.wire.boot\n"
        "print([m for m in sys.modules if 'serve_report' in m or 'serve_dev' in m])"
    )
    env = {**os.environ, "UXCOMPOSE_LOG": "debug", "UXCOMPOSE_REPORT_PORT": "1", "UXCOMPOSE_WORKER_KEY": KEY, "DEBUG": "1"}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
    assert done.stdout.strip() == "[]", done.stderr
