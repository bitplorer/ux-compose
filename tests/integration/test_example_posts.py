"""Every button of the example apps sends its click once, to an address that exists."""
from __future__ import annotations

import functools
import importlib
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import pytest

pytest.importorskip("fastapi")
from starlette.routing import Match
from starlette.testclient import TestClient

from ux_compose.live_client import CHANNEL_ENDPOINT, CHANNEL_JS_URL
from ux_compose.wire.caps import live_channel, register_live_channel

APPS = sorted(p.parent.name for p in (Path(__file__).parents[2] / "apps").glob("*/server.py"))
#: ``fetch("/x/" + name`` and ``htmx.ajax("POST", "/x/" + name`` in a script.
SCRIPT_POST = re.compile(r"""(?:\bfetch\(|\.ajax\(\s*["']POST["'],)\s*["'](/[^"']*)["']""")


class Page(HTMLParser):
    def __init__(self, html: str):
        super().__init__()
        self.links, self.scripts, self.posts = set(), set(), set()
        self.loose = []  # controls that stand in no form
        self.controls = 0
        self.form = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        at = dict(attrs)
        if tag == "a":
            self.links.add(at.get("href") or "")
        if tag == "script" and at.get("src"):
            self.scripts.add(at["src"])
        if tag == "form" and (at.get("method") or "").lower() == "post":
            self.form = at.get("action") or ""
            self.posts.add(self.form)
        self.posts |= {at[k] for k in ("formaction", "hx-post") if at.get(k)}
        if at.get("data-channel-action"):
            self.controls += 1
            if self.form is None:
                self.loose.append(at["data-channel-action"])

    def handle_endtag(self, tag):
        if tag == "form":
            self.form = None


def _pages(browser):
    """Each page that a link leads to, from ``/`` on."""
    todo, seen = ["/"], set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        answer = browser.get(path)
        assert answer.status_code == 200, path
        if "text/html" not in answer.headers.get("content-type", ""):
            continue
        page = Page(answer.text)
        yield path, page
        for href in page.links:
            url = urlsplit(urljoin(f"https://testserver{path}", href))
            if url.netloc == "testserver":
                todo.append(url.path)


def _takes_post(asgi, path):
    # A script adds the action name to an address that ends in "/".
    scope = {"type": "http", "method": "POST", "path": path + "a.b" * path.endswith("/"), "headers": []}
    return any(route.matches(scope)[0] is Match.FULL for route in asgi.routes)


@pytest.mark.parametrize("app", APPS)
def test_every_click_is_sent_once_to_a_route(app, request):
    server = importlib.import_module(f"apps.{app}.server")
    asgi = server.app
    before = live_channel()
    register_live_channel(server.UX._channel)  # another app of this process may be the live one
    request.addfinalizer(lambda: register_live_channel(before))
    # https: the jar sends the Secure __Host- visitor cookie back.
    browser = TestClient(asgi, base_url="https://testserver")
    read = functools.cache(browser.get)
    controls, wrong = 0, []
    for path, page in _pages(browser):
        controls += page.controls
        client = CHANNEL_JS_URL in page.scripts
        from_scripts = set()
        for src in page.scripts - {CHANNEL_JS_URL}:
            if src.startswith("/"):
                script = read(src)
                assert script.status_code == 200, f"{path} loads {src}"
                from_scripts |= set(SCRIPT_POST.findall(script.text))
        for post in page.posts | from_scripts | ({CHANNEL_ENDPOINT} if client else set()):
            if not _takes_post(asgi, urljoin(path, post)):
                wrong.append(f"{path}: no POST route for {post}")
        if page.loose and not (client or from_scripts):
            wrong.append(f"{path}: nothing sends {page.loose}")
        if page.controls and from_scripts and (client or len(page.loose) < page.controls):
            wrong.append(f"{path}: a click is sent twice, also to {sorted(from_scripts)}")
        if client and page.posts - {CHANNEL_ENDPOINT}:  # there the client sends the form itself
            wrong.append(f"{path}: the Channel client takes the clicks from {sorted(page.posts)}")
    assert not wrong, "\n".join(wrong)
    assert controls or app == "nook", "no page with a button was found"
