"""Every visitor gets a server-minted subject, and page Caps are bound to it.

An anonymous visitor is ``anon:<random>`` in a signed, HttpOnly,
SameSite=Lax cookie (``__Host-`` and Secure off localhost). A page GET with
a missing or forged cookie gets a new visitor; a cookieless POST gets none. A logged-in user (``scope["user"]``) replaces the anonymous
one. A Cap minted on one visitor's page does not run for another visitor.
"""
from __future__ import annotations

import asyncio
import re
from html.parser import HTMLParser

import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from tests.asgi_http import asgi_get, asgi_post_json
from ux_compose import App
from ux_compose.components.counter import Counter
from ux_compose.visitor import COOKIE, HOST_COOKIE, VisitorMiddleware, new_visitor, verify

KEY = b"k" * 32
_CHANNEL = "application/ux-channel+json"


class _Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.caps: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("data-channel-action") and a.get("data-channel-cap"):
            self.caps[a["data-channel-action"]] = a["data-channel-cap"]


def _boot():
    app = App.boot("Visitors", strict_caps=True)
    app.add(Counter)
    asgi = FastAPI()
    app.use_channel(asgi_app=asgi)
    inst = app.behavior.get(Counter.id)

    @asgi.get("/")
    def page():
        return HTMLResponse(str(inst.render()))

    return asgi


def _visit(asgi, cookie: str | None = None):
    """GET the page. Returns (cookie to send next, caps by action, Set-Cookie)."""
    r = asgi_get(asgi, "/", headers={"cookie": cookie} if cookie else None)
    assert r.status_code == 200
    parser = _Controls()
    parser.feed(r.text)
    set_cookie = r.headers.get("set-cookie")
    if set_cookie:
        cookie = set_cookie.split(";", 1)[0]
    return cookie, parser.caps, set_cookie


def _click(asgi, cap: str, cookie: str | None):
    headers = {"content-type": _CHANNEL, "accept": _CHANNEL}
    if cookie:
        headers["cookie"] = cookie
    r = asgi_post_json(
        asgi,
        "/ux-channel/action",
        {"v": "1", "action": "counter.inc", "args": {"sku": "tick"}, "cap": cap},
        headers=headers,
    )
    return r.status_code, r.json()


# --- signing ---------------------------------------------------------------


def test_visitor_cookie_round_trips_and_rejects_tampering():
    visitor, value = new_visitor(KEY)
    assert visitor.startswith("anon:")
    assert verify(KEY, value) == visitor
    assert verify(b"x" * 32, value) is None  # another key
    name, _, mac = value.rpartition(".")
    assert verify(KEY, f"anon:chosen.{mac}") is None  # chosen id, copied mac
    assert verify(KEY, f"user:1.{mac}") is None
    for bad in (None, "", "anon:x", ".", "anon:x.", value + "x", "anon:x.é"):
        assert verify(KEY, bad) is None


# --- page GET ----------------------------------------------------------------


def test_first_visit_sets_a_signed_http_only_lax_cookie():
    _cookie, caps, set_cookie = _visit(_boot())
    assert set_cookie is not None
    assert re.fullmatch(
        rf"{HOST_COOKIE}=anon:[\w-]+\.[\w-]+; Path=/; HttpOnly; SameSite=Lax; Secure", set_cookie
    ), set_cookie
    assert "counter.inc" in caps


def test_returning_visitor_keeps_the_cookie():
    asgi = _boot()
    cookie, _caps, _ = _visit(asgi)
    again, _caps2, set_cookie = _visit(asgi, cookie)
    assert set_cookie is None
    assert again == cookie


@pytest.mark.parametrize(
    "forged",
    [
        f"{HOST_COOKIE}=anon:attacker.AAAA",
        f"{HOST_COOKIE}=garbage",
        f"{HOST_COOKIE}=",
        f'{HOST_COOKIE}="unterminated',
        f'{HOST_COOKIE}="anon:x.\\351"',  # quoted octal: the parser unescapes it to non-ASCII
    ],
)
def test_forged_cookie_gets_a_fresh_visitor(forged):
    asgi = _boot()
    cookie, _caps, set_cookie = _visit(asgi, forged)
    assert set_cookie is not None
    assert cookie != forged
    assert "anon:attacker" not in cookie


def _run(method="GET", host=b"example.com", cookie=None, scheme="http"):
    """One request through VisitorMiddleware. Returns (subject seen, Set-Cookie or None)."""
    from ux_compose.visitor import current_subject

    seen = {}

    async def inner(scope, receive, send):
        seen["subject"] = current_subject()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def send(message):
        if message["type"] == "http.response.start":
            seen["set-cookie"] = dict(message["headers"]).get(b"set-cookie")

    headers = [(b"host", host)] if host else []
    if cookie:
        headers.append((b"cookie", cookie.encode()))
    scope = {"type": "http", "method": method, "scheme": scheme, "headers": headers}
    asyncio.run(VisitorMiddleware(inner, key=KEY)(scope, None, send))
    return seen["subject"], seen["set-cookie"]


def test_https_cookie_is_secure():
    _subject, set_cookie = _run(scheme="https")
    assert set_cookie.endswith(b"; HttpOnly; SameSite=Lax; Secure")


# --- A: only a page read mints a visitor (no CSRF session swap) ----------------


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_cookieless_write_mints_no_visitor(method):
    subject, set_cookie = _run(method)
    assert subject is None
    assert set_cookie is None


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_cookieless_read_mints_a_visitor(method):
    subject, set_cookie = _run(method)
    assert subject.startswith("anon:")
    assert set_cookie.startswith(f"{HOST_COOKIE}={subject}.".encode())


def test_cookieless_post_cannot_click_a_cap():
    """A cross-site POST with no cookie gets no subject, so the Cap is refused."""
    asgi = _boot()
    _alice, caps, _ = _visit(asgi)
    status, body = _click(asgi, caps["counter.inc"], None)
    assert status == 401 and body["ok"] is False, body


# --- C: __Host- cookie, Secure off localhost ------------------------------------


def test_proxied_https_gets_a_host_prefixed_secure_cookie():
    """Behind a TLS-terminating proxy the scheme is http: still Secure, __Host-."""
    _subject, set_cookie = _run(host=b"app.example.com:8000")
    name, _, attrs = set_cookie.decode().partition("=")
    assert name == HOST_COOKIE
    assert attrs.split("; ")[1:] == ["Path=/", "HttpOnly", "SameSite=Lax", "Secure"]
    assert "Domain" not in attrs


@pytest.mark.parametrize("host", [b"localhost", b"localhost:8000", b"127.0.0.1:8000", b"[::1]", b"[::1]:8000"])
def test_local_http_dev_gets_the_plain_cookie(host):
    _subject, set_cookie = _run(host=host)
    assert set_cookie.startswith(f"{COOKIE}=anon:".encode())
    assert b"Secure" not in set_cookie


def test_plain_cookie_is_not_read_off_localhost():
    """A plain (non-__Host-) cookie can be planted by a sibling host: ignore it."""
    planted = f"{COOKIE}={new_visitor(KEY)[1]}"
    subject, set_cookie = _run(cookie=planted)
    assert subject != planted.split("=", 1)[1].rpartition(".")[0]
    assert set_cookie is not None
    value = f"{HOST_COOKIE}={new_visitor(KEY)[1]}"
    subject, set_cookie = _run(cookie=value)
    assert subject == value.split("=", 1)[1].rpartition(".")[0]
    assert set_cookie is None


def test_logged_in_user_replaces_the_anonymous_visitor():
    from ux_compose.visitor import current_subject

    class User:
        is_authenticated = True
        identity = "user:42"

    seen = {}

    async def inner(scope, receive, send):
        seen["subject"] = current_subject()
        await send({"type": "http.response.start", "status": 200, "headers": []})

    async def send(message):
        seen["headers"] = dict(message["headers"])

    anon_cookie = f"{COOKIE}={new_visitor(KEY)[1]}".encode()
    scope = {"type": "http", "scheme": "http", "user": User(), "headers": [(b"cookie", anon_cookie)]}
    asyncio.run(VisitorMiddleware(inner, key=KEY)(scope, None, send))
    assert seen["subject"] == "user:42"
    assert b"set-cookie" not in seen["headers"]


def test_auth_middleware_added_before_use_channel_is_the_subject():
    """The usual order: auth first, then use_channel. The logged-in user's Cap runs."""
    from starlette.authentication import AuthCredentials, AuthenticationBackend, SimpleUser
    from starlette.middleware.authentication import AuthenticationMiddleware

    class HeaderAuth(AuthenticationBackend):
        async def authenticate(self, conn):
            name = conn.headers.get("x-user")
            return (AuthCredentials(["authenticated"]), SimpleUser(name)) if name else None

    app = App.boot("Visitors", strict_caps=True)
    app.add(Counter)
    asgi = FastAPI()
    asgi.add_middleware(AuthenticationMiddleware, backend=HeaderAuth())
    app.use_channel(asgi_app=asgi)
    inst = app.behavior.get(Counter.id)

    @asgi.get("/")
    def page():
        return HTMLResponse(str(inst.render()))

    r = asgi_get(asgi, "/", headers={"x-user": "user:42"})
    assert "set-cookie" not in r.headers, "logged-in user was seen as anonymous"
    parser = _Controls()
    parser.feed(r.text)
    r = asgi_post_json(
        asgi,
        "/ux-channel/action",
        {"v": "1", "action": "counter.inc", "args": {"sku": "tick"}, "cap": parser.caps["counter.inc"]},
        headers={"content-type": _CHANNEL, "accept": _CHANNEL, "x-user": "user:42"},
    )
    assert r.status_code == 200 and r.json()["ok"] is True, r.text


# --- Cap bound to the visitor ------------------------------------------------


def test_cap_runs_only_for_the_visitor_it_was_minted_for():
    asgi = _boot()
    alice, alice_caps, _ = _visit(asgi)
    bob, _bob_caps, _ = _visit(asgi)
    assert alice != bob
    cap = alice_caps["counter.inc"]

    status, body = _click(asgi, cap, bob)
    assert body["ok"] is False, body
    assert body["error"]["code"] == "unauthorized", body

    status, body = _click(asgi, cap, None)
    assert body["ok"] is False, body

    status, body = _click(asgi, cap, alice)
    assert status == 200 and body["ok"] is True, body
