"""Visitor identity: who a page's Caps are minted for.

Every visitor gets a subject. A logged-in user is ``scope["user"].identity``
(Starlette ``AuthenticationMiddleware``, the identity port). Anyone else is
an anonymous visitor ``anon:<random>`` that the server mints and signs into
an HttpOnly cookie. The client never chooses it: a GET or HEAD with a
missing, malformed or forged cookie gets a new visitor. Any other request
without a valid cookie has no subject, so per-visitor writes fail closed.

``VisitorMiddleware`` binds the subject for the request so ``wire.caps``
mints each page Cap with ``sub=<subject>``, and sets the cookie on the
response when it minted a new visitor. It must run inside any
``AuthenticationMiddleware`` so it sees ``scope["user"]``. ``wire.boot`` resolves the same
subject as the Channel principal, so the Cap runs only for that visitor.

The request's ``Page`` holds the address that goes into those Caps, and, when a page or a
component is painted again after a refused form, what ``author.post_form`` shows on it.

No ``ux_channel`` import here; the signing key is derived in ``wire/``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from http.cookies import CookieError, SimpleCookie
from typing import Any, Callable, ContextManager, Iterator, Mapping, Optional
from urllib.parse import quote

COOKIE = "uxc_visitor"
HOST_COOKIE = "__Host-" + COOKIE
_ANON = "anon:"

_subject: ContextVar[Optional[str]] = ContextVar("ux_compose_visitor_subject", default=None)
_peer: ContextVar[Any] = ContextVar("ux_compose_visitor_peer", default=None)
REFUSED = "ux_compose.refused"  # scope key; only wire/ sets it


@dataclass
class Refused:
    """A form whose action refused it."""

    action: str
    args: Optional[dict[str, Any]]  # the signed values
    message: str
    fields: dict[str, list[str]] = field(default_factory=dict)
    typed: dict[str, Any] = field(default_factory=dict)
    running: bool = False  # the first click may still run, so no second form
    shown: bool = False


@dataclass
class Page:
    address: Optional[str] = None  # path and query of a page read
    has_caps: bool = False
    refused: Optional[Refused] = None


_page: ContextVar[Optional[Page]] = ContextVar("ux_compose_page", default=None)


def current_page() -> Optional[Page]:
    """The page that this request paints, or None outside one."""
    return _page.get()


@contextmanager
def showing(refused: Refused) -> Iterator[None]:
    """What is painted inside shows *refused* at its form."""
    token = _page.set(replace(_page.get() or Page(), refused=refused))
    try:
        yield
    finally:
        _page.reset(token)


def _address(scope: Mapping[str, Any]) -> Optional[str]:
    if scope.get("method") not in ("GET", "HEAD"):
        return None
    path = (scope.get("raw_path") or quote(scope.get("path", "/")).encode()).decode("latin-1")
    query = (scope.get("query_string") or b"").decode("latin-1")
    # Every Cap of the page carries it.
    return f"{path}?{query}" if query and len(query) < 500 else path


def current_subject() -> Optional[str]:
    """Subject bound for this request, or None outside one."""
    return _subject.get()


def current_peer() -> Any:
    """``scope["client"]`` of this request, or None outside one."""
    return _peer.get()


def _sign(key: bytes, visitor: str) -> str:
    mac = hmac.new(key, visitor.encode("ascii"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


def new_visitor(key: bytes) -> tuple[str, str]:
    """``(subject, cookie value)`` for a fresh anonymous visitor."""
    visitor = _ANON + secrets.token_urlsafe(18)
    return visitor, f"{visitor}.{_sign(key, visitor)}"


def verify(key: bytes, value: Optional[str]) -> Optional[str]:
    """The visitor a cookie value names, or None unless its signature holds."""
    visitor, sep, mac = (value or "").rpartition(".")
    # compare_digest raises TypeError on non-ASCII str: a forged cookie must not 500.
    if not sep or not visitor.startswith(_ANON) or not (visitor + mac).isascii():
        return None
    return visitor if hmac.compare_digest(mac, _sign(key, visitor)) else None


def _header(scope: Mapping[str, Any], name: bytes) -> list[str]:
    return [v.decode("latin-1") for k, v in scope.get("headers") or () if k.lower() == name]


def cookie_name(scope: Mapping[str, Any]) -> str:
    """``__Host-uxc_visitor`` over https, else ``uxc_visitor``.

    https is the request scheme or the first ``X-Forwarded-Proto`` value (a
    TLS-terminating proxy). The ``__Host-`` name is Secure, Path=/, no
    Domain: only this exact host over TLS can set it. A spoofed header only
    gives the sender a cookie its own browser drops on http.
    """
    proto = (_header(scope, b"x-forwarded-proto") or [""])[0].split(",")[0].strip().lower()
    https = scope.get("scheme") in ("https", "wss") or proto == "https"
    return HOST_COOKIE if https else COOKIE


def _cookie(scope: Mapping[str, Any]) -> Optional[str]:
    jar = SimpleCookie()
    try:
        jar.load("; ".join(_header(scope, b"cookie")))
    except CookieError:
        return None
    morsel = jar.get(cookie_name(scope))
    return morsel.value if morsel is not None else None


def identity(scope: Mapping[str, Any]) -> Optional[str]:
    """Logged-in subject from the identity port, else None."""
    user = scope.get("user")
    if user is not None and getattr(user, "is_authenticated", False):
        subject = str(user.identity)
        # anon: is the server-minted namespace; a login must not claim a visitor's state.
        return None if subject.startswith(_ANON) else subject
    return None


def resolve(key: bytes, scope: Mapping[str, Any]) -> Optional[str]:
    """Subject for a request: the logged-in user, else a verified visitor."""
    return identity(scope) or verify(key, _cookie(scope))


def _is_html_stream(headers: list[tuple[bytes, bytes]]) -> bool:
    """HTML that is painted after its headers went out: it may mint a Cap later."""
    names = {k.lower(): v for k, v in headers}
    return b"content-length" not in names and names.get(b"content-type", b"").startswith(b"text/html")


class VisitorMiddleware:
    """ASGI middleware: bind the request's subject; mint a visitor when absent.

    ``reading(subject)`` is a context manager that makes session reads in
    the request (the page render, a streamed body) that visitor's values,
    and the defaults when ``subject`` is None. ``wire/`` passes Channel's
    ``reading_as`` / ``no_visitor``; inside an action the Cap subject still wins.
    """

    def __init__(
        self,
        app: Any,
        *,
        key: bytes,
        reading: Optional[Callable[[Optional[str]], ContextManager[Any]]] = None,
    ) -> None:
        self.app = app
        self.key = key
        self.reading = reading

    @contextmanager
    def _bound(
        self, subject: Optional[str], peer: Any = None, page: Optional[Page] = None
    ) -> Iterator[None]:
        token = _subject.set(subject)
        peer_token = _peer.set(peer)
        page_token = _page.set(page)
        try:
            with self.reading(subject) if self.reading is not None else nullcontext():
                yield
        finally:
            _page.reset(page_token)
            _peer.reset(peer_token)
            _subject.reset(token)

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        subject = resolve(self.key, scope)
        set_cookie: Optional[bytes] = None
        # Mint only on a page read: a cross-site POST must not plant a session.
        if subject is None and scope["type"] == "http" and scope.get("method") in ("GET", "HEAD"):
            subject, value = new_visitor(self.key)
            name = cookie_name(scope)
            attrs = f"{name}={value}; Path=/; HttpOnly; SameSite=Lax"
            if name == HOST_COOKIE:
                attrs += "; Secure"
            set_cookie = attrs.encode("latin-1")

        page = Page(_address(scope), refused=scope.get(REFUSED)) if scope["type"] == "http" else None

        # uvicorn can start the next request of the connection with a copy of the
        # context that its receive or send ran in, so neither runs as this visitor.
        async def receive_as_nobody() -> dict:
            with self._bound(None):
                return await receive()

        async def send_page(message: dict) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                if set_cookie is not None:
                    headers.append((b"set-cookie", set_cookie))
                if page is not None and (page.has_caps or _is_html_stream(headers)):
                    # A shared cache would hand the Caps of one visitor to another.
                    headers = [h for h in headers if h[0].lower() != b"cache-control"]
                    headers.append((b"cache-control", b"private, no-store"))
                message = {**message, "headers": headers}
            with self._bound(None):
                await send(message)

        with self._bound(subject, scope.get("client"), page):
            await self.app(scope, receive_as_nobody, send_page)


__all__ = [
    "COOKIE",
    "HOST_COOKIE",
    "Page",
    "Refused",
    "VisitorMiddleware",
    "cookie_name",
    "current_page",
    "current_peer",
    "current_subject",
    "identity",
    "new_visitor",
    "resolve",
    "showing",
    "verify",
]
