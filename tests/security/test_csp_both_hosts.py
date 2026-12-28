"""One CSP contract for both Product hosts (#146): same header, one nonce per request."""
from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path

import httpx
import pytest
from ux_dom import Channel, Csp, Document, XElement
from ux_dom.dom import script, style

from ux_compose.assets import WebAssets
from ux_compose.build import build
from ux_compose.htmx import Htmx
from ux_compose.live_client import CHANNEL_BRIDGE_URL, CHANNEL_JS_URL, attach_live_client
from ux_compose.wire.boot import attach_motion

ROUTES = {
    "index": """
import asyncio
from ux_compose.dom import div, script, style
class Index:
    async def render(self):
        await asyncio.sleep(0)  # yield, so concurrent requests interleave
        return div(script("page()"), style("p{}"), id="index")
""",
    "text": """
class Text:
    def render(self):
        return "<p>hi</p><script>evil()</script>"
""",
    "ticks": """
from ux_compose.dom import div, script
class Ticks:
    def render(self):
        def gen():
            yield "<p>one</p><script>evil()</script>"
            yield div(script("first()"))
            yield div(script("second()"))
        return gen()
""",
    "broken": """
class Broken:
    def render(self):
        def gen():
            raise RuntimeError("before the first byte")
            yield ""
        return gen()
""",
    "raises": """
class Raises:
    def render(self):
        raise RuntimeError("secret detail")
""",
    "health": """
class Health:
    def render(self):
        return {"ok": True}
""",
}
POLICIES = [Csp.dev, Csp.prod, Csp.report_only]


@pytest.fixture(params=["fastapi", "asgi"])
def host(request) -> str:
    return request.param


def _build(tmp_path: Path, host: str, csp: Csp, live: str = "null"):
    pkg = tmp_path / "cspapp"
    (pkg / "routes").mkdir(parents=True)
    for name, source in ROUTES.items():
        (pkg / "routes" / f"{name}.py").write_text(source, encoding="utf-8")
    document = Document(
        head=[style("body{}")], body=[script("shell()")], ensure_csrf_token=False
    ).use(XElement(), Htmx(), csp, Channel.optional(), *attach_motion())
    return build(pkg, host=host, live=live, document=document).asgi


def _fetch(asgi, *paths: str, method: str = "GET") -> list[httpx.Response]:
    async def run():
        transport = httpx.ASGITransport(asgi, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await asyncio.gather(*(client.request(method, p) for p in paths))

    return asyncio.run(run())


def _assert_csp(response: httpx.Response, csp: Csp) -> str:
    """The header is exactly the Document's policy; every script/style has its nonce."""
    policy = csp.to_policy()
    name = "content-security-policy" + ("-report-only" if policy.report_only else "")
    header = response.headers[name]
    nonce = re.search(r"script-src 'nonce-([^']+)' 'strict-dynamic'", header)[1]
    assert response.headers.get_list(name) == [policy.build(nonce)]
    for tag in re.findall(r"<(?:script|style)\b[^>]*>", response.text):
        assert f'nonce="{nonce}"' in tag
    return nonce


@pytest.mark.parametrize("live", ["null", "auto"])
@pytest.mark.parametrize("preset", POLICIES)
def test_every_response_carries_the_document_policy(tmp_path, monkeypatch, host, preset, live):
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    csp = preset()
    asgi = _build(tmp_path, host, csp, live)
    paths = {"/": 200, "/text": 200, "/ticks": 200, "/health": 200, "/broken": 500, "/nope": 404}
    responses = dict(zip(paths, _fetch(asgi, *paths)))
    nonces = {_assert_csp(r, csp) for r in responses.values()}
    assert {path: r.status_code for path, r in responses.items()} == paths
    assert len(nonces) == len(paths)

    page = responses["/"].text
    for expected in ("page()", "shell()", "htmx", "x_element.js", "ux-motion"):
        assert expected in page
    assert ("ux-channel.js" in page) is (live == "auto")
    assert page.count("nonce=") == len(re.findall(r"<(?:script|style)\b", page))
    assert responses["/ticks"].text.count("<script nonce=") == 2
    assert "evil()" not in responses["/ticks"].text + responses["/text"].text


def test_nonce_is_fresh_per_request_even_interleaved(tmp_path, host):
    csp = Csp.prod()
    responses = _fetch(_build(tmp_path, host, csp), *["/"] * 8)
    assert len({_assert_csp(r, csp) for r in responses}) == 8


def test_head_and_stylesheet(tmp_path, host):
    csp = Csp.prod()
    assets = WebAssets(tmp_path / "assets")
    asgi = assets.mount_css(_build(tmp_path, host, csp))
    assets.output_css.write_text("p{}", encoding="utf-8")
    head, = _fetch(asgi, "/", method="HEAD")
    _assert_csp(head, csp)
    # FastAPI page routes are GET only, so HEAD is a 405 there.
    assert head.status_code == {"fastapi": 405, "asgi": 200}[host]
    css, missing, page = _fetch(asgi, "/css/output.css", "/css/nope.css", "/")
    assert (css.status_code, css.text) == (200, "p{}")
    assert missing.status_code == 404
    assert len({_assert_csp(r, csp) for r in (css, missing, page)}) == 3


FILES = ["/css/output.css", "/css/%2e%2e/secret.txt", "/css/..%5csecret.txt", "/css/nope.css"] + [
    f"/ux-dom/static/{name}"
    for name in ("x_element.js", "nope.js", "", "%2e%2e/x_element.py", "..%5cx_element.py")
]
HEADERS = (
    "content-type content-length cache-control etag last-modified allow "
    "x-content-type-options x-ux-dom-static"
).split()


@pytest.mark.parametrize("method", ["GET", "HEAD", "POST"])
def test_asgi_serves_files_exactly_as_fastapi_does(tmp_path, method):
    assets = WebAssets(tmp_path / "assets")
    seen = {}
    for host in ("fastapi", "asgi"):
        asgi = assets.mount_css(_build(tmp_path / host, host, Csp.prod()))
        assets.output_css.write_text("p{}", encoding="utf-8")
        (assets.static.css.parent / "secret.txt").write_text("secret", encoding="utf-8")
        os.utime(assets.output_css, (0, 0))
        seen[host] = {}
        for path, r in zip(FILES, _fetch(asgi, *FILES, method=method)):
            assert "'nonce-" in r.headers["content-security-policy"]
            # Error bodies are JSON on FastAPI and plain text here.
            file = (r.content, {h: r.headers.get(h) for h in HEADERS}) if r.is_success else None
            seen[host][path] = (r.status_code, r.headers.get("allow"), file)
    assert seen["asgi"] == seen["fastapi"]
    want = 405 if method == "POST" else 200
    ok = {path for path, (status, *_) in seen["asgi"].items() if status == want}
    assert {"/css/output.css", "/ux-dom/static/x_element.js"} <= ok
    if method != "POST":
        assert ok == {"/css/output.css", "/ux-dom/static/x_element.js"}


def test_live_client_tags_carry_the_nonce(tmp_path, host):
    csp = Csp.prod()
    pkg = tmp_path / "liveapp"
    (pkg / "routes").mkdir(parents=True)
    (pkg / "routes" / "index.py").write_text(ROUTES["index"], encoding="utf-8")
    document = Document(head=[], body=[], ensure_csrf_token=False).use(csp)
    asgi = build(pkg, host=host, live="null", document=document).asgi
    page, = _fetch(attach_live_client(asgi, bridge=True), "/")
    assert CHANNEL_JS_URL in page.text and CHANNEL_BRIDGE_URL in page.text
    _assert_csp(page, csp)


def test_no_csp_runtime_means_no_policy(tmp_path, host):
    page, = _fetch(_build(tmp_path, host, Csp(enabled=False)), "/")
    assert page.status_code == 200
    assert not [h for h in page.headers if "security-policy" in h]
    assert "nonce=" not in page.text


def test_asgi_unhandled_error_carries_the_policy(tmp_path):
    csp = Csp.prod()
    response, = _fetch(_build(tmp_path, "asgi", csp), "/raises")
    assert (response.status_code, response.text) == (500, "Internal Server Error")
    _assert_csp(response, csp)
