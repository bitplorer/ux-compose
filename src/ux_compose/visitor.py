"""Visitor identity: who a page's Caps are minted for, and who is signed in.

Every visitor gets a subject. Without a sign-in it is an anonymous visitor
``anon:<random>`` that the server mints and signs into an HttpOnly cookie. The
client never chooses it: a GET or HEAD with a missing, malformed or forged
cookie gets a new visitor. Any other request without a valid cookie has no
subject, so per-visitor writes fail closed.

``sign_in(user_id)`` in an action keeps a record on the server and gives the
browser a second cookie with a random secret. Its name is that sign-in's own, so
the late answer of an older page can neither replace nor delete it. The subject is ``in:``, a keyed
hash of the user and the hash of that secret: a Cap, a ticket or a log line names the
sign-in and cannot open it, nor tell who it is. ``sign_out()`` takes the sign-in out of
the user's record and ends everything the subject could do;
``sign_out_everywhere(user_id)`` does it for every sign-in of the user.

A host with its own sign-in uses Starlette's ``AuthenticationMiddleware`` (the
identity port): then ``scope["user"].identity`` is the subject and the user.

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

import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import math
import re
import secrets
import time
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import Any, Callable, ContextManager, Iterable, Iterator, Mapping, Optional, Union
from urllib.parse import quote

logger = logging.getLogger(__name__)

COOKIE = "uxc_visitor"
HOST_COOKIE = "__Host-" + COOKIE
SIGN_IN_COOKIE = "uxc_sign_in"  # and _ with the start of the subject's hash
THEME_NAME = r"[a-z][a-z0-9-]{0,31}"
THEME_COOKIE = "uxc_theme"  # not signed: ``theme`` takes only a plain name
_GONE = ("", 0)
_MOST = 3  # sign-ins checked for one request; a browser has more than one only after tabs that signed in at once
_MOST_SENT = 20  # cookies set or deleted by one answer: a proxy makes a 502 of too many headers
SCOPE_KEY = "ux_compose.visit"
_ANON = "anon:"
_IN = "in:"
_SIGN_INS = "sec/sign-ins/"  # one record for each user; ux-channel's stores take most care of keys under sec/
_DAY = 24 * 3600
_MOST_OPEN = 50  # sign-ins of one user: each is a browser, and their one record must stay small
_CLOCKS_S = 5  # how much the clocks of two servers may differ; ux-channel allows a ticket the same
_RETRY_S = 30 * _DAY  # how long an unfinished end is remembered, as long as Channel keeps a finished one

UserId = Union[str, int]


@dataclass
class Visit:
    """Who one request is from. ``sign_in`` and the two ``sign_out`` change it."""

    subject: Optional[str] = None
    user: Optional[UserId] = None
    peer: Any = None
    # The host has an AuthenticationMiddleware, so it owns the sign-in.
    by_host: bool = False
    # How ``sign_in`` reaches the server's records; None where no cookie can be set.
    sign_ins: Optional["SignIns"] = None
    # The sign-in cookies that came: name -> subject, None for one that is invalid or has ended.
    came: dict[str, Optional[str]] = field(default_factory=dict)
    # To send: name -> (value, max age), what matters most first: only _MOST_SENT go out.
    cookies: dict[str, tuple[str, Optional[int]]] = field(default_factory=dict)
    fresh: str = ""  # the cookie value of a visitor minted for this request
    theme: str = ""
    theme_asked: bool = False  # the answer depends on the theme
    began: float = field(default_factory=lambda: time.time())
    # Signed out everywhere by this request: user -> what ``SignIns.end_all`` gave.
    cleared: dict[str, Optional[float]] = field(default_factory=dict)
    asked: bool = False  # the app read the subject, so the visitor must keep it
    answered: bool = False


_visit: ContextVar[Optional[Visit]] = ContextVar("ux_compose_visit", default=None)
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
    # Every Cap of the page carries it, so a long one is left out: first the query, then all of it.
    return next((a for a in ((f"{path}?{query}" if query else path), path) if len(a) < 500), None)


def current_subject() -> Optional[str]:
    """Subject bound for this request, or None outside one."""
    visit = _visit.get()
    if visit is None:
        return None
    visit.asked = True
    return visit.subject


def current_peer() -> Any:
    """``scope["client"]`` of this request, or None outside one."""
    visit = _visit.get()
    return visit.peer if visit is not None else None


def current_address() -> str:
    """Where this request comes from, to count tries: an IPv4 address or an IPv6 /64, else "".

    One home or server has a whole /64, so a single IPv6 address counts nothing.
    """
    peer = current_peer()
    try:
        ip = ipaddress.ip_address(peer[0])
    except (TypeError, ValueError):
        return str(peer[0]) if peer else ""
    if ip.version == 4:
        return str(ip)
    return str(ip.ipv4_mapped or ipaddress.ip_network((int(ip), 64), strict=False))


def current_user() -> Optional[UserId]:
    """The user who is signed in, as ``sign_in`` got it, or None. In a page and in an action."""
    visit = _visit.get()
    return visit.user if visit is not None else None


def sign_in(user_id: UserId, *, to: str = "", days: float = 30) -> Any:
    """Sign the visitor in as ``user_id``, in an action, after you checked the password.

    ``return sign_in(user.id)`` loads the page again, or the path ``to``. The
    visitor gets a new id, so its stored state starts empty. The sign-in ends
    after ``days``, or earlier after ``session_ttl_s`` (a channel setting, a week)
    without a visit.
    """
    _check_id("sign_in", user_id)
    if not days > 0:
        raise ValueError("sign_in: days must be more than 0")
    visit, sign_ins = _changeable("sign_in")
    _end(visit, sign_ins)
    visit.subject, value = sign_ins.open(user_id, days * _DAY, visit.began, visit.cleared.get(str(user_id)))
    visit.user = user_id
    name = _own_name(visit.subject)
    visit.came = {name: visit.subject}
    # The anonymous visitor goes: when the sign-in is over, nothing from before comes back.
    visit.cookies.pop(COOKIE, None)
    visit.cookies = {name: (value, int(days * _DAY)), COOKIE: _GONE, **visit.cookies}
    return _load(to)


def sign_out(*, to: str = "") -> Any:
    """Sign the visitor out, in an action: ``return sign_out()``.

    Its open connections close, and its Caps and tickets stop working. Without a
    sign-in it only loads the page.
    """
    _end(*_changeable("sign_out"))
    return _load(to)


def sign_out_everywhere(user_id: UserId, *, to: str = "") -> Any:
    """End every sign-in of a user, in an action. After a new password: save it first, then call this.

    If the visitor is that user, its own sign-in ends too; ``return sign_in(user.id)``
    after it keeps this browser signed in. A login that began before this call is
    refused: its password may be the old one. With several servers, one that begins up to
    5 seconds after it is refused too: their clocks may differ by that much.
    """
    _check_id("sign_out_everywhere", user_id)
    visit, sign_ins = _changeable("sign_out_everywhere")
    cleared = visit.cleared.get(str(user_id))
    visit.cleared[str(user_id)] = sign_ins.end_all(user_id, visit.began, cleared)
    if visit.user is not None and str(visit.user) == str(user_id):
        _end(visit, sign_ins, ended=sign_ins.who(user_id))
    return _load(to)


def _check_id(call: str, user_id: Any) -> None:
    if isinstance(user_id, bool) or not isinstance(user_id, (str, int)) or user_id == "":
        raise TypeError(f"{call} needs the user's id, a text or a number, got {type(user_id).__name__}")


def _changeable(call: str) -> tuple[Visit, "SignIns"]:
    visit = current_visit()
    if visit is not None and visit.by_host:
        raise RuntimeError(
            f"{call}() does not work beside your AuthenticationMiddleware: sign in and out there, or remove it"
        )
    visit = visit_with_cookies(call)
    return visit, visit.sign_ins


def current_visit() -> Optional[Visit]:
    """This request's visit, or None outside one."""
    return _visit.get()


def visit_with_cookies(call: str) -> Visit:
    """This request's visit, while its answer can still set a cookie."""
    visit = current_visit()
    if visit is None or visit.sign_ins is None:
        raise RuntimeError(f"{call}() needs the visitor's request: call it in an @action that a page runs")
    if visit.answered:
        raise RuntimeError(f"{call}() came after the answer was sent, so the browser cannot get its new cookie")
    return visit


def _end(visit: Visit, sign_ins: "SignIns", ended: str = "") -> None:
    """End the sign-ins of this browser. Those of the user *ended* have ended already."""
    # More than one only if two tabs signed in at the same moment.
    live = [subject for subject in visit.came.values() if subject and _parts(subject)[0] != ended]
    # In this order: if one fails, the visitor is still signed in and the next click ends everything.
    for end in (sign_ins.revoke, sign_ins.forget):
        for subject in live:
            end(subject)
    if visit.user is not None:
        visit.subject, value = new_visitor(sign_ins.key)
        visit.user, visit.cookies[COOKIE] = None, (value, None)
    visit.cookies.update(dict.fromkeys(sorted(visit.came, key=lambda name: visit.came[name] is None), _GONE))
    visit.came = {}


def is_local(to: str) -> bool:
    """A path of this site, also as a browser reads it."""
    return to.startswith("/") and to.isprintable() and not to.startswith("//") and "\\" not in to


def _load(to: str) -> Any:
    """Load ``to``, or this page again. ``to`` may come from the address, so only a path of this site counts."""
    from ux_behavior.ops import Op

    return Op("nav", "push", {"href": to if is_local(to) else "/" if to else ""})


class SignIns:
    """The server's records of who is signed in, in the Channel's state store.

    One record for each user, so one atomic change can end all sign-ins:
    ``in``, sign-in -> its user, end and last visit; ``out``, when the user was last
    signed out everywhere, and ``by``, whose clock said so; ``ending``, sign-in -> until
    when its end is tried again.
    """

    def __init__(self, key: bytes, store: Any, revoke: Callable[[str], None], idle_s: float) -> None:
        self.key, self.store, self.revoke = key, store, revoke
        self.idle_s = idle_s  # 0: only the end counts
        self.clock = secrets.token_hex(8)  # names this worker's clock in the records

    def who(self, user: UserId) -> str:
        """The user in a subject and in the name of the record. Keyed, so it tells nobody the id."""
        text = f"user:{user}".encode("utf-8", "surrogatepass")
        return _IN + hmac.new(self.key, text, hashlib.sha256).hexdigest()[:32]

    def _live(self, sign_in: Mapping[str, Any], now: float) -> bool:
        return now < sign_in["end"] and (not self.idle_s or now < sign_in["seen"] + self.idle_s)

    def _change(self, who: str, step: Callable[[dict[str, Any], float], Any]) -> dict[str, Any]:
        """Change the user's record with ``step(record, now)``, which gives the sign-ins to end.

        One atomic write: when *step* raises, nothing has changed. It runs again when
        another worker wrote first.
        """

        def change(record: Any) -> dict[str, Any]:
            now = time.time()
            record = record or {"in": {}, "out": 0, "ending": {}}

            def end(ones: list[str]) -> None:
                for one in ones:
                    del record["in"][one]
                    record["ending"][one] = now + _RETRY_S

            end([one for one, sign_in in record["in"].items() if not self._live(sign_in, now)])
            end(step(record, now) or [])
            record["ending"] = {one: until for one, until in record["ending"].items() if until > now}
            return record

        record = self.store.change(_SIGN_INS + who, change, ttl_s=self._ttl)
        if record["ending"]:
            self._finish(who, record["ending"])
        return record

    @staticmethod
    def _ttl(record: Any) -> float:
        if not record:
            return 1
        # out counts for an hour: no login takes that long.
        until = [record["out"] + 3600, *record["ending"].values(), *(one["end"] for one in record["in"].values())]
        return max(max(until) - time.time(), 1)

    def _finish(self, who: str, ending: Iterable[str]) -> None:
        """Close the connections and end the tickets of sign-ins that are over.

        No request gets in with them any more, so an error here does not fail the
        action: they stay in the record, and its next change tries again.
        """
        done, error = set(), None
        # shortcut: a store that hangs now costs its time limit (Channel: 2 s) for each of up to 50
        # sign-ins; end them side by side if that ever happens.
        for one in ending:  # also after an error: each call closes this worker's connections
            try:
                self.revoke(f"{who}.{one}")
                done.add(one)
            except Exception as e:
                error = e

        def forget(record: Any) -> Any:
            if record:
                record["ending"] = {one: until for one, until in record["ending"].items() if one not in done}
            return record

        try:
            self.store.change(_SIGN_INS + who, forget, ttl_s=self._ttl)
        except Exception as e:
            error = e
        if error:
            logger.error(
                "sign-ins have ended, but their open connections may still be open: "
                "the next sign-in or sign-out of that user tries again", exc_info=error,
            )

    def _late(self, record: Mapping[str, Any], began: float, cleared: Optional[float]) -> bool:
        """The user was signed out everywhere, perhaps after this request began.

        *cleared* is what ``end_all`` gave to the same request: then only a later one counts.
        """
        if cleared is not None:
            return cleared < record["out"]
        return began <= record["out"] + (0 if record.get("by") == self.clock else _CLOCKS_S)

    def open(
        self, user: UserId, longest_s: float, began: float, cleared: Optional[float] = None
    ) -> tuple[str, str]:
        """``(subject, cookie value)`` of a new sign-in, by a request that *began* then."""
        name = f"{self.who(user)}.{secrets.token_urlsafe(32)}"
        subject = _subject_of(name)
        who, new = _parts(subject)

        def add(record: dict[str, Any], now: float) -> list[str]:
            if self._late(record, began, cleared):
                from ux_behavior import ValidationError

                raise ValidationError("Please wait a few seconds, then sign in again.")
            oldest = sorted(record["in"], key=lambda one: record["in"][one]["seen"])
            record["in"][new] = {"user": user, "end": now + longest_s, "seen": now}
            return oldest[: 1 - _MOST_OPEN]  # all but the newest 49

        self._change(who, add)
        return subject, f"{name}.{_sign(self.key, name)}"

    def user(self, subject: str) -> Optional[UserId]:
        """Who this sign-in is, or None when it has ended. Counts as a visit."""
        who, one = _parts(subject)
        record = self.store.get(_SIGN_INS + who)
        now = time.time()
        sign_in = record["in"].get(one) if record else None
        if not sign_in or not self._live(sign_in, now):
            return None
        # A write for every request would be too many: a tenth of the time is exact enough.
        # Without idle_s only the 51st sign-in asks which one is unused.
        if now - sign_in["seen"] > (self.idle_s or 7 * _DAY) / 10:

            def visit(record: dict[str, Any], now: float) -> None:
                if one in record["in"]:  # a sign-out that comes first must stay
                    record["in"][one]["seen"] = now

            self._change(who, visit)
        return sign_in["user"]

    def forget(self, subject: str) -> None:
        who, one = _parts(subject)

        def drop(record: dict[str, Any], now: float) -> None:
            record["in"].pop(one, None)

        self._change(who, drop)

    def end_all(self, user: UserId, began: float, cleared: Optional[float] = None) -> Optional[float]:
        """End every sign-in of *user*. A login that began before it is refused.

        Returns the *cleared* that lets the same request sign in. None if somebody else
        did this since the request began, so a late login cannot clear itself.
        """
        late = False

        def end(record: dict[str, Any], now: float) -> list[str]:
            nonlocal late
            late = self._late(record, began, cleared)
            # Always a new value, also when this clock is behind: *cleared* is compared with it.
            record["out"], record["by"] = max(math.nextafter(record["out"], math.inf), now), self.clock
            return list(record["in"])

        out = self._change(self.who(user), end)["out"]
        return None if late else out


def _parts(subject: str) -> tuple[str, str]:
    """The user's part of a subject and the sign-in's own."""
    who, _, one = subject.partition(".")
    return who, one


def _subject_of(name: str) -> str:
    return f"{_parts(name)[0]}.{hashlib.sha256(name.encode('ascii')).hexdigest()[:32]}"


def _own_name(subject: str) -> str:
    return f"{SIGN_IN_COOKIE}_{_parts(subject)[1][:8]}"


def _sign(key: bytes, visitor: str) -> str:
    mac = hmac.new(key, visitor.encode("ascii"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


def new_visitor(key: bytes) -> tuple[str, str]:
    """``(subject, cookie value)`` for a fresh anonymous visitor."""
    visitor = _ANON + secrets.token_urlsafe(18)
    return visitor, f"{visitor}.{_sign(key, visitor)}"


def verify(key: bytes, value: Optional[str]) -> Optional[str]:
    """The subject a cookie value names, or None unless its signature holds.

    An ``in:`` subject may have ended: ``SignIns.user`` knows.
    """
    visitor, sep, mac = (value or "").rpartition(".")
    # compare_digest raises TypeError on non-ASCII str: a forged cookie must not 500.
    if not sep or not visitor.startswith((_ANON, _IN)) or not (visitor + mac).isascii():
        return None
    if not hmac.compare_digest(mac, _sign(key, visitor)):
        return None
    return _subject_of(visitor) if visitor.startswith(_IN) else visitor


def _header(scope: Mapping[str, Any], name: bytes) -> list[str]:
    return [v.decode("latin-1") for k, v in scope.get("headers") or () if k.lower() == name]


def cookie_name(scope: Mapping[str, Any], name: str = COOKIE) -> str:
    """``__Host-uxc_visitor`` over https, else ``uxc_visitor``; the same for a sign-in's ``name``.

    https is the request scheme or the first ``X-Forwarded-Proto`` value (a
    TLS-terminating proxy). The ``__Host-`` name is Secure, Path=/, no
    Domain: only this exact host over TLS can set it. A spoofed header only
    gives the sender a cookie its own browser drops on http.
    """
    proto = (_header(scope, b"x-forwarded-proto") or [""])[0].split(",")[0].strip().lower()
    https = scope.get("scheme") in ("https", "wss") or proto == "https"
    return "__Host-" + name if https else name


def _sent(scope: Mapping[str, Any]) -> dict[str, str]:
    """Our own cookies of the request. Not ``SimpleCookie``: that is slow, and gives up at a cookie it cannot read."""
    ours = rf"(?:^|;)[ \t]*{cookie_name(scope, '')}({COOKIE}|{SIGN_IN_COOKIE}_[0-9a-f]{{8}})=([^;]*)"
    return {name: value.strip() for name, value in re.findall(ours, ";".join(_header(scope, b"cookie")))}


def _theme(scope: Mapping[str, Any]) -> str:
    """The name in the theme's cookie. Anybody can change a cookie, so any other text is no theme."""
    ours = rf"(?:^|;)[ \t]*{cookie_name(scope, THEME_COOKIE)}=({THEME_NAME})[ \t]*(?:;|$)"
    found = re.search(ours, ";".join(_header(scope, b"cookie")))
    return found[1] if found else ""


def _read(key: bytes, scope: Mapping[str, Any]) -> tuple[Optional[str], dict[str, Optional[str]]]:
    """What the cookies say: the anonymous visitor, and the sign-ins, name -> subject.

    The subject is None for a cookie that is not genuine, or older than the newest
    ``_MOST``. ``SignIns.user`` knows if one has ended.
    """
    sent = _sent(scope)
    value = sent.pop(COOKIE, None)
    came: dict[str, Optional[str]] = dict.fromkeys(sent)
    for name in list(sent)[-_MOST:]:
        subject = verify(key, sent[name])
        if subject and subject.startswith(_IN) and _own_name(subject) == name:
            came[name] = subject
    # Beside a sign-in the anonymous visitor does not count.
    subject = None if came else verify(key, value)
    return subject if subject and subject.startswith(_ANON) else None, came


def identity(scope: Mapping[str, Any]) -> Optional[str]:
    """Logged-in subject from the identity port, else None."""
    user = scope.get("user")
    if user is not None and getattr(user, "is_authenticated", False):
        subject = str(user.identity)
        # anon: and in: are minted here; a host's login must not claim a visitor's state.
        return None if subject.startswith((_ANON, _IN)) else subject
    return None


def resolve(key: bytes, scope: Mapping[str, Any], sign_ins: Optional[SignIns] = None, read: Any = None) -> Visit:
    """Who a request is from. ``read`` is what ``_read`` said. Reads the store for a signed-in visitor, so not on the event loop."""
    peer = scope.get("client")
    if host_user := identity(scope):
        return Visit(host_user, host_user, peer, by_host=True)
    anonymous, came = read or _read(key, scope)
    visit = Visit(anonymous, None, peer, by_host=scope.get("user") is not None, came=came)
    for name, subject in came.items():
        if subject is None:
            continue
        # With a host's own sign-in, one from before it counts as ended.
        user = sign_ins.user(subject) if sign_ins is not None and not visit.by_host else None
        if user is None:
            visit.came[name] = None
        else:
            visit.subject, visit.user = subject, user  # the last one counts: browsers send the newest last
    # All ended: no subject, so an action is refused and does not run as somebody else.
    return visit


def _unavailable(scope: Mapping[str, Any]) -> list[dict]:
    """The answer while nobody can tell who is signed in. No cookie: the visitor's own stays."""
    text = "Please try again in a moment."
    if b"ux-channel" in b"".join(v for k, v in scope.get("headers") or () if k.lower() == b"accept"):
        kind = "application/ux-channel+json"
        error = {"code": "unavailable", "message": text, "retryable": True}
        body = json.dumps({"ok": False, "ops": [], "error": error}).encode()
    else:
        kind, body = "text/plain; charset=utf-8", text.encode()
    headers = [("content-type", kind), ("retry-after", "5"), ("cache-control", "no-store"),
               ("x-content-type-options", "nosniff"), ("content-length", str(len(body)))]
    return [
        {"type": "http.response.start", "status": 503, "headers": [(k.encode(), v.encode()) for k, v in headers]},
        {"type": "http.response.body", "body": body},
    ]


def _is_html(headers: list[tuple[bytes, bytes]]) -> bool:
    return any(k.lower() == b"content-type" and v.lower().startswith(b"text/html") for k, v in headers)


def _is_html_stream(headers: list[tuple[bytes, bytes]]) -> bool:
    """HTML that is painted after its headers went out: it may mint a Cap later."""
    return _is_html(headers) and b"content-length" not in {k.lower() for k, _ in headers}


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
        sign_ins: Optional[SignIns] = None,
    ) -> None:
        self.app = app
        self.key = key
        self.reading = reading
        self.sign_ins = sign_ins

    @contextmanager
    def _bound(self, visit: Optional[Visit], page: Optional[Page] = None) -> Iterator[None]:
        token = _visit.set(visit)
        page_token = _page.set(page)
        subject = visit.subject if visit is not None else None
        try:
            with self.reading(subject) if self.reading is not None else nullcontext():
                yield
        finally:
            _page.reset(page_token)
            _visit.reset(token)

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        http = scope["type"] == "http"
        outer = scope.get(SCOPE_KEY)
        # The form door reads the page again inside a request, for the same visitor.
        again = outer is not None and outer.sign_ins is self.sign_ins
        try:
            if again:
                visit = outer
            else:
                read = _read(self.key, scope)
                if any(read[1].values()):
                    visit = await asyncio.to_thread(resolve, self.key, scope, self.sign_ins, read)
                else:
                    visit = resolve(self.key, scope, read=read)
        except Exception:
            logger.exception("the store cannot say who is signed in")
            if http:
                for message in _unavailable(scope):
                    await send(message)
                return
            visit = Visit(peer=scope.get("client"))
        # Mint only on a page read: a cross-site POST must not plant a session.
        reads = http and scope.get("method") in ("GET", "HEAD")
        if visit.subject is None and reads:
            visit.subject, visit.fresh = new_visitor(self.key)
        if http:
            visit.sign_ins = self.sign_ins
        if not again:
            visit.theme = _theme(scope)
        page = Page(_address(scope), refused=scope.get(REFUSED)) if http else None

        started = unknown = False  # the answer; who is signed in, as the store failed
        complete = reads or not http  # the body

        # uvicorn can start the next request of the connection with a copy of the
        # context that its receive or send ran in, so neither runs as this visitor.
        async def receive_as_nobody() -> dict:
            nonlocal unknown, complete
            with self._bound(None):
                message = await receive()
            if complete or message.get("more_body"):
                return message
            complete = True
            if visit.user is not None and not visit.by_host:
                # The body can come long after the headers: ask again, before anything acts on it.
                user = None  # also if the sender is gone before its end, or the store fails: the app may go on
                try:
                    if message["type"] == "http.request":
                        user = await asyncio.to_thread(self.sign_ins.user, visit.subject)
                except Exception:
                    logger.exception("the store cannot say who is signed in")
                    unknown = not started
                    visit.subject = visit.user = None
                    raise
                if user is None:  # nobody then: not another sign-in of this browser, whose state is not the one read here
                    visit.came = {name: None if one == visit.subject else one for name, one in visit.came.items()}
                    visit.subject = visit.user = None
            return message

        async def send_page(message: dict) -> None:
            nonlocal started
            if unknown:  # what the app makes of the failed read; ours goes out below
                return
            if message["type"] == "http.response.start":
                started = True
                headers = list(message.get("headers", []))
                if b"x-content-type-options" not in {k.lower() for k, _ in headers}:
                    headers.append((b"x-content-type-options", b"nosniff"))
                if not again:
                    visit.answered = True
                    # fresh without reads: a refused form read its page again.
                    if (reads or visit.fresh) and (visit.asked or page.has_caps or _is_html(headers)):
                        # Not with a picture or a 404: its answer could replace the cookie of a later page.
                        if visit.fresh:
                            visit.cookies.setdefault(COOKIE, (visit.fresh, None))
                        # The newest first: they stand before a good one. The next page deletes the next ones.
                        for name, subject in reversed(visit.came.items()):
                            if subject is None:
                                visit.cookies.setdefault(name, _GONE)
                    if visit.cookies:
                        start = cookie_name(scope, "")
                        send_now = list(visit.cookies.items())[:_MOST_SENT]
                        headers += [_cookie_header(start + name, *cookie) for name, cookie in send_now]
                message = {**message, "headers": _uncached(headers, visit, page)}
            with self._bound(None):
                await send(message)

        scope[SCOPE_KEY] = visit
        try:
            with self._bound(visit, page):
                await self.app(scope, receive_as_nobody, send_page)
        except Exception:
            if not unknown:
                raise
        if unknown:
            for message in _unavailable(scope):
                await send(message)


def _cookie_header(name: str, value: str, max_age: Optional[int]) -> tuple[bytes, bytes]:
    attrs = f"{name}={value}; Path=/; HttpOnly; SameSite=Lax"
    if max_age is not None:
        attrs += f"; Max-Age={max_age}"
    if name.startswith("__Host-"):
        attrs += "; Secure"
    return b"set-cookie", attrs.encode("latin-1")


def _uncached(headers: list, visit: Visit, page: Optional[Page]) -> list:
    own = b"cache-control" in {k.lower() for k, _ in headers}
    if page is not None and (page.has_caps or _is_html_stream(headers)) or own and visit.cookies:
        # A shared cache would hand the Caps or the cookie of one visitor to another.
        return [h for h in headers if h[0].lower() != b"cache-control"] + [(b"cache-control", b"private, no-store")]
    if not own and (visit.cookies or _is_html(headers)):
        # A page can show what is only this visitor's, also without a Cap. After a sign-out
        # the Back button must not show the page of the user again.
        return [*headers, (b"cache-control", b"private, no-cache" if visit.user is None else b"no-store")]
    if visit.theme_asked:
        # The app's own header may allow a shared cache: it must not mix the themes, nor "none" with one.
        return [*headers, (b"vary", b"Cookie")]
    return headers


__all__ = [
    "COOKIE",
    "HOST_COOKIE",
    "Page",
    "Refused",
    "SCOPE_KEY",
    "SIGN_IN_COOKIE",
    "SignIns",
    "Visit",
    "VisitorMiddleware",
    "cookie_name",
    "current_address",
    "current_page",
    "current_peer",
    "current_subject",
    "current_user",
    "identity",
    "new_visitor",
    "resolve",
    "sign_in",
    "sign_out",
    "sign_out_everywhere",
    "showing",
    "verify",
]