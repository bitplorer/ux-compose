"""Act as one browser visitor against a live app (ux-channel session state is per visitor).

Session-plane MorphState belongs to the verified Cap subject. A test that
writes it has to act like a browser: GET the page (the cookie mints the
visitor and the page Caps carry ``sub=``), POST with the cookie, and read
state back as that visitor.
"""
from __future__ import annotations

import json
import re
import sys
from html import escape
from html.parser import HTMLParser
from typing import Any, Callable

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from starlette.testclient import TestClient

from tests.asgi_http import asgi_get, asgi_post_json
from ux_compose import App
from ux_compose.visitor import verify
from ux_compose.wire.boot import visitor_key

CHANNEL = "application/ux-channel+json"
_VOID = {
    "input", "br", "img", "meta", "link", "hr", "area", "base",
    "col", "embed", "source", "track", "wbr",
}


_CAP = re.compile(r"((?:[0-9a-f]{2}){20,})\.[0-9a-f]{64}(?![0-9a-f])")
_NEW_IN_EVERY_CAP = {"iat", "not_after", "jti"}


def readable(text: str) -> str:
    """*text* with every Cap decoded, so a value inside a Cap can be found.

    A Cap is hex, and a page has several. The signature, the times and the
    ``jti`` are left out: they are new in every Cap, and hold any few digits
    now and then.
    """

    def decoded(cap: re.Match) -> str:
        fields = json.loads(bytes.fromhex(cap[1]))
        return escape(json.dumps({k: v for k, v in fields.items() if k not in _NEW_IN_EVERY_CAP}, ensure_ascii=False))

    return _CAP.sub(decoded, text)


def sightings(html: str, marker: str) -> list[str]:
    """Each place that shows *marker*: the tag, the attribute (or text), and what is around it."""
    html = readable(html)
    found = []
    for hit in re.finditer(re.escape(marker), html):
        tag = html[max(html.rfind("<", 0, hit.start()), 0) : hit.start()]
        attr = re.search(r'([\w:-]+)="[^"]*$', tag)
        around = html[max(hit.start() - 40, 0) : hit.end() + 40]
        found.append(f"{tag.split()[0] if tag.split() else ''} {attr[1] if attr else 'text'}: {around!r}")
    return found


def boot(component: Any, name: str = "Visitor") -> tuple[Any, Any, Any]:
    """``(app, asgi, inst)`` with ``GET /`` painting *component* for the visitor."""
    app = App(name, strict_caps=True)
    app.add(component)
    asgi = FastAPI()
    app.use_channel(asgi_app=asgi)
    inst = app.behavior.get(component.id)

    @asgi.get("/")
    def page():
        return HTMLResponse(str(inst.render()))

    return app, asgi, inst


def visit(asgi: Any, cookie: str | None = None, path: str = "/") -> tuple[str, str]:
    """GET *path*. Returns ``(cookie for the next request, page HTML)``."""
    r = asgi_get(asgi, path, headers={"cookie": cookie} if cookie else None)
    assert r.status_code == 200, r.text[:240]
    set_cookie = r.headers.get("set-cookie")
    if set_cookie:
        cookie = set_cookie.split(";", 1)[0]
    assert cookie, "no visitor cookie"
    return cookie, r.text


def post(asgi: Any, cookie: str, body: dict) -> Any:
    """POST an Intent the way ux-channel.js does, as this visitor."""
    headers = {"content-type": CHANNEL, "accept": CHANNEL, "cookie": cookie}
    return asgi_post_json(asgi, "/ux-channel/action", {"v": "1", **body}, headers=headers)


class _Node:
    def __init__(self, tag, attrs, parent):
        self.tag = tag
        self.attrs = dict(attrs)
        self.parent = parent
        self.kids = []


class PageTree(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = _Node("#root", {}, None)
        self.cur = self.root
        self.all = []

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs, self.cur)
        self.cur.kids.append(node)
        self.all.append(node)
        if tag not in _VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        node = _Node(tag, attrs, self.cur)
        self.cur.kids.append(node)
        self.all.append(node)

    def handle_endtag(self, tag):
        cur = self.cur
        while cur is not self.root and cur.tag != tag:
            cur = cur.parent
        if cur is not self.root:
            self.cur = cur.parent


def _walk(node):
    for kid in node.kids:
        yield kid
        yield from _walk(kid)


def _closest_form(node):
    while node is not None and node.tag != "form":
        node = node.parent
    return node


def page_controls(html):
    """Every control on *html* with what the browser posts for it (``fireControl``)."""
    tree = PageTree()
    tree.feed(html)
    found = []
    for node in tree.all:
        action = node.attrs.get("data-channel-action")
        if not action:
            continue
        form = {}
        types = {}
        host = _closest_form(node)
        if host is not None:
            for kid in _walk(host):
                if kid.tag not in {"input", "textarea", "select"}:
                    continue
                name = kid.attrs.get("name")
                if not name or name.startswith("_ux_") or kid.attrs.get("type") in {"button", "submit"}:
                    continue
                form[name] = kid.attrs.get("value", "")
                types[name] = kid.attrs.get("type", "")
        if node.tag in {"input", "textarea", "select"} and node.attrs.get("name"):
            form.setdefault(node.attrs["name"], node.attrs.get("value", ""))
            types.setdefault(node.attrs["name"], node.attrs.get("type", ""))
        found.append(
            {
                "action": action,
                "sealed": json.loads(node.attrs.get("data-channel-args") or "{}"),
                "cap": node.attrs.get("data-channel-cap"),
                "form": form,
                "types": types,
            }
        )
    return found


def browser_intent(html: str, action: str, sealed: dict | None = None, typed: dict | None = None) -> dict:
    """The Intent ux-channel.js ``fireControl`` sends for *action*'s control on *html*.

    ``args`` is the control's ``data-channel-args``. ``form`` is every named
    field of its enclosing form (``collectForm``) plus the control's own
    name and value, each under the input's own name. *typed* is what the
    visitor typed into those inputs first. *sealed* picks the control.
    """
    ctrl = next(
        c for c in page_controls(html)
        if c["action"] == action and all(c["sealed"].get(k) == v for k, v in (sealed or {}).items())
    )
    form = dict(ctrl["form"])
    for name, value in (typed or {}).items():
        assert name in form, f"{action}: no input named {name!r} in its form {sorted(form)}"
        form[name] = value
    return {"action": action, "args": ctrl["sealed"], "cap": ctrl["cap"], "form": form}


def browser_post(asgi: Any, cookie: str, action: str, sealed: dict | None = None, typed: dict | None = None) -> Any:
    """GET this visitor's page, then fire *action*'s control exactly as the browser does."""
    cookie, html = visit(asgi, cookie)
    return post(asgi, cookie, browser_intent(html, action, sealed, typed))


ORIGIN = {"origin": "http://testserver"}  # a browser sends it with every form post


class Forms(HTMLParser):
    """The forms of a page: action, and name → value of what a submit sends."""

    def __init__(self, html: str):
        super().__init__()
        self.forms: list[dict] = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.forms.append({"to": attrs.get("action"), "method": attrs.get("method"), "fields": {}})
        elif tag == "input" and self.forms and attrs.get("name"):
            self.forms[-1]["fields"][attrs["name"]] = attrs.get("value", "")

    def of(self, name: str, **args) -> dict:
        return next(
            f for f in self.forms
            if f["fields"].get("_ux_action") == name
            and all(json.loads(f["fields"].get("_ux_args", "{}")).get(k) == v for k, v in args.items())
        )


def without_script(component: Any) -> TestClient:
    """A browser on the page of *component* that did not get ux-channel.js."""
    _app, asgi, _inst = boot(component)
    return TestClient(asgi, follow_redirects=False, headers={"accept": "text/html", **ORIGIN})


def send_form(client: TestClient, page: str, name: str, **typed: str) -> Any:
    """The browser posts the form of *name* itself."""
    form = Forms(page).of(name)
    return client.post(form["to"], data={**form["fields"], **typed})


def next_cookie(cookie: str, response: Any) -> str:
    """The cookie the browser sends after *response*."""
    fresh = response.headers.get("set-cookie")
    return fresh.split(";", 1)[0] if fresh else cookie


def as_visitor(app: Any, cookie: str, look: Callable[[], Any]) -> Any:
    """What *look* returns inside an action of the visitor that *cookie* names.

    RefState is keyed by the verified Cap of the running action, so a real one runs.
    """
    from ux_channel import Intent

    from ux_compose.wire.caps import principal_for

    value = cookie.split("=", 1)[-1]  # "name=value" or the bare value; a value has no "="
    subject = verify(visitor_key(app._channel), value)
    assert subject, f"cookie does not verify: {cookie!r}"
    registry, seen = app._channel.registry, []
    registry.register("test.look", lambda: seen.append(look()))
    try:
        cap = app._channel.mint("test.look", {}, sub=subject)
        result = registry.dispatch(Intent(action="test.look", cap=cap), principal=principal_for(subject))
    finally:
        registry.unregister("test.look")
    assert result.ok, result.error
    return seen[0]


def forget_modules_of(folder) -> None:
    """The app in *folder* is gone. Only its modules: a library that is loaded twice does not know its own classes."""
    def places(module):
        return [getattr(module, "__file__", None), *getattr(module, "__path__", ())]

    # First all, then away with them: a folder without __init__.py asks its parent for its place.
    for name in [n for n, m in list(sys.modules.items()) if any(str(p).startswith(str(folder)) for p in places(m))]:
        del sys.modules[name]
