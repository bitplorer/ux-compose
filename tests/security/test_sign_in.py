"""sign_in / sign_out: one place that says who the visitor is, for the page, the Caps and the tickets."""
from __future__ import annotations

import logging
import threading

import pytest
from starlette.authentication import AuthCredentials, AuthenticationBackend, SimpleUser
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.responses import HTMLResponse
from starlette.testclient import TestClient

from tests.asgi_http import asgi_get, asgi_post_json
from tests.integration.test_form_door import ORIGIN, Forms
from tests.visitor_flow import CHANNEL, boot, browser_intent, browser_post, post, visit
from ux_compose import (
    Component,
    MorphState,
    ValidationError,
    action,
    button,
    current_user,
    div,
    post_form,
    sign_in,
    sign_out,
)
from ux_compose.components.login import Login
from ux_compose.helpers import bind, update_with
from ux_compose.visitor import SignIns, _load, current_address, current_subject

GOOD = {"email": "ada@example.test", "password": "correct horse 1"}


class Gate(Login):
    id = "login"

    def authenticate(self, *, email, password, name, signup):
        if password != GOOD["password"]:
            return self.Reject("Wrong address or password.")
        return self.Accept(7)


class Desk(Component):
    id = "desk"
    note = MorphState("")

    def render(self):
        return div(
            f"user={current_user()} note={self.note}",
            button("In", **bind(self.enter)),
            button("Out", **bind(self.leave)),
            button("Write", **bind(self.write)),
            id=self.id,
        )

    @action(caps=())
    def enter(self):
        return sign_in(7)

    @action(caps=())
    def leave(self):
        return sign_out()

    @action(caps=())
    def write(self):
        self.note = "mine"
        return update_with(self)


@pytest.fixture
def desk():
    return boot(Desk)


def _next(cookie, response):
    """The cookie the browser sends after *response*."""
    fresh = response.headers.get("set-cookie")
    return fresh.split(";", 1)[0] if fresh else cookie


def _click(asgi, cookie, name):
    r = browser_post(asgi, cookie, f"desk.{name}")
    assert r.status_code == 200, r.text
    return _next(cookie, r)


def _post_with(asgi, page, name, **headers):
    return asgi_post_json(
        asgi, "/ux-channel/action", {"v": "1", **browser_intent(page, name)},
        headers={"content-type": CHANNEL, "accept": CHANNEL, **headers},
    )


# --- the kit Login -----------------------------------------------------------


def test_login_signs_in_and_out_for_the_whole_app():
    _app, asgi, _inst = boot(Gate)
    cookie, page = visit(asgi)
    assert "Sign out" not in page
    r = browser_post(asgi, cookie, "login.submit", typed=GOOD)
    assert r.json()["ops"] == [{"op": "reload"}]
    signed_in = _next(cookie, r)
    assert signed_in != cookie
    assert "Sign out" in visit(asgi, signed_in)[1]
    r = browser_post(asgi, signed_in, "login.logout")
    assert r.json()["ops"] == [{"op": "reload"}]
    signed_out = _next(signed_in, r)
    assert signed_out not in (cookie, signed_in)
    for old in (signed_out, signed_in):  # a kept copy of the cookie is worth nothing
        assert "Sign out" not in visit(asgi, old)[1]


def test_a_wrong_password_does_not_sign_in():
    _app, asgi, _inst = boot(Gate)
    cookie, _ = visit(asgi)
    r = browser_post(asgi, cookie, "login.submit", typed={**GOOD, "password": "wrong horse 1"})
    assert "set-cookie" not in r.headers
    assert "Wrong address or password." in r.text


def test_nobody_signs_in_until_authenticate_is_written(caplog):
    _app, asgi, _inst = boot(Login)
    cookie, _ = visit(asgi)
    with caplog.at_level(logging.WARNING, "ux_compose"):
        r = browser_post(asgi, cookie, "login.submit", typed=GOOD)
    assert "set-cookie" not in r.headers and "not set up yet" in r.text
    assert "authenticate() is not written" in caplog.text


def _send(client, page, name, **typed):
    """The browser posts the form of *name* itself."""
    form = Forms(page).of(name)
    return client.post(form["to"], data={**form["fields"], **typed})


def _without_script(component):
    _app, asgi, _inst = boot(component)
    return TestClient(asgi, follow_redirects=False, headers={"accept": "text/html", **ORIGIN})


def test_login_works_without_the_script():
    client = _without_script(Gate)
    page = client.get("/?from=mail").text
    wrong = _send(client, page, "login.submit", **{**GOOD, "password": "wrong horse 1"})
    assert wrong.status_code == 422 and "Wrong address or password." in wrong.text
    assert "set-cookie" not in wrong.headers and "wrong horse 1" not in wrong.text
    right = _send(client, wrong.text, "login.submit", **GOOD)
    assert (right.status_code, right.headers["location"]) == (303, "/?from=mail")
    page = client.get("/").text
    assert "Sign out" in page
    assert _send(client, page, "login.logout").status_code == 303
    assert "Sign out" not in client.get("/").text


class Closing(Component):
    """Signs out and refuses in one call."""

    id = "closing"

    def render(self):
        return div(
            f"user={current_user()}",
            post_form(button("In", type="submit", **bind(self.enter))),
            post_form(button("Close", type="submit", **bind(self.close))),
            id=self.id,
        )

    @action(caps=())
    def enter(self):
        return sign_in(7)

    @action(caps=())
    def close(self):
        sign_out()
        raise ValidationError("Closed.")


def test_the_page_after_a_refusal_is_for_the_visitor_that_the_cookie_names():
    client = _without_script(Closing)
    _send(client, client.get("/").text, "closing.enter")
    refused = _send(client, client.get("/").text, "closing.close")
    assert refused.status_code == 422 and "user=None" in refused.text and "Closed." in refused.text
    assert len(refused.headers.get_list("set-cookie")) == 1
    assert _send(client, refused.text, "closing.enter").status_code == 303  # its Caps work
    assert "user=7" in client.get("/").text


# --- what changes with the sign-in -------------------------------------------


def test_the_visitors_state_starts_empty_after_each_change(desk):
    _app, asgi, _inst = desk
    cookie, _ = visit(asgi)
    for name in ("enter", "leave"):
        _click(asgi, cookie, "write")
        assert "note=mine" in visit(asgi, cookie)[1]
        cookie = _click(asgi, cookie, name)
        assert "note=mine" not in visit(asgi, cookie)[1]


def test_the_caps_of_a_page_stop_with_the_sign_in(desk):
    """Another tab: its page is from before the sign-in, or from before the sign-out."""
    _app, asgi, _inst = desk
    cookie, before = visit(asgi)
    signed_in = _click(asgi, cookie, "enter")
    assert post(asgi, signed_in, browser_intent(before, "desk.write")).status_code == 401
    _cookie, page = visit(asgi, signed_in)
    signed_out = _click(asgi, signed_in, "leave")
    for now in (signed_out, signed_in):
        assert post(asgi, now, browser_intent(page, "desk.write")).status_code == 401


def test_tickets_and_connections_of_the_subject_end(desk, monkeypatch):
    _app, asgi, _inst = desk
    seen = []

    @asgi.get("/subject")
    def subject():
        seen.append(current_subject())

    sign_ins = next(m.kwargs["sign_ins"] for m in asgi.user_middleware if "sign_ins" in m.kwargs)
    ended, real = [], sign_ins.revoke
    monkeypatch.setattr(sign_ins, "revoke", lambda sub: (ended.append(sub), real(sub)))
    cookie, _ = visit(asgi)
    signed_in = _click(asgi, cookie, "enter")
    asgi_get(asgi, "/subject", headers={"cookie": signed_in})
    assert ended == []  # nobody was signed in before
    _click(asgi, signed_in, "leave")
    assert ended == seen


def test_a_sign_out_that_fails_halfway_can_be_finished(desk, monkeypatch):
    app, asgi, _inst = desk
    sign_ins = next(m.kwargs["sign_ins"] for m in asgi.user_middleware if "sign_ins" in m.kwargs)
    tickets = []

    @asgi.get("/ticket")
    def ticket():
        tickets.append(app._channel.sign_push("room", sub=current_subject()))

    cookie, _ = visit(asgi)
    signed_in = _click(asgi, cookie, "enter")
    asgi_get(asgi, "/ticket", headers={"cookie": signed_in})
    revoked = app._channel.registry.revocations.is_revoked
    for name in ("revoke", "forget"):
        with monkeypatch.context() as away:
            away.setattr(sign_ins, name, _broken)
            r = browser_post(asgi, signed_in, "desk.leave")
            assert not r.json()["ok"] and "set-cookie" not in r.headers
    _click(asgi, signed_in, "leave")
    assert "user=None" in visit(asgi, signed_in)[1]
    assert revoked(tickets[0])


def test_a_second_sign_in_ends_the_first(desk):
    _app, asgi, _inst = desk
    cookie, _ = visit(asgi)
    first = _click(asgi, cookie, "enter")
    second = _click(asgi, first, "enter")
    assert "user=7" in visit(asgi, second)[1]
    assert "user=None" in visit(asgi, first)[1]


def test_nothing_the_server_keeps_or_sends_opens_the_sign_in(desk, caplog):
    app, asgi, _inst = desk
    cookie, _ = visit(asgi)
    with caplog.at_level(logging.DEBUG):
        signed_in = _click(asgi, cookie, "enter")
        _c, page = visit(asgi, signed_in)
    secret = signed_in.split("=", 1)[1].split(".")[0].removeprefix("in:")
    assert len(secret) >= 40
    for place in (page, repr(vars(app._channel.state)), caplog.text):
        assert secret not in place


def test_the_principal_says_which_user(desk):
    app, asgi, _inst = desk
    registry = app._channel.registry
    seen, real = [], registry.auth_resolver
    registry.auth_resolver = lambda request: seen.append(real(request)) or seen[-1]
    cookie, _ = visit(asgi)
    signed_in = _click(asgi, cookie, "enter")
    before = seen[-1]
    _click(asgi, signed_in, "write")
    assert (before.guest, before.claims) == (True, {})
    assert (seen[-1].guest, seen[-1].claims) == (False, {"user_id": 7})
    assert seen[-1].id.startswith("in:")


# --- the cookie ---------------------------------------------------------------


def test_the_cookie_is_closed_to_scripts_and_lasts_as_long_as_the_sign_in(desk):
    _app, asgi, _inst = desk
    cookie, _ = visit(asgi)
    r = browser_post(asgi, cookie, "desk.enter")
    assert r.headers["set-cookie"].endswith("; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000")


def test_over_https_it_is_secure_and_for_this_host_only(desk):
    _app, asgi, _inst = desk
    https = {"x-forwarded-proto": "https"}
    first = asgi_get(asgi, "/", headers=https)
    cookie = first.headers["set-cookie"].split(";", 1)[0]
    r = _post_with(asgi, first.text, "desk.enter", cookie=cookie, **https)
    assert r.headers["set-cookie"].startswith("__Host-uxc_visitor=in:")
    assert r.headers["set-cookie"].endswith("; Secure")


def test_a_page_of_a_signed_in_user_is_not_kept_by_the_browser(desk):
    _app, asgi, _inst = desk

    @asgi.get("/bill")
    def bill():
        return HTMLResponse("<p>12 EUR</p>")

    cookie, _ = visit(asgi)
    assert "cache-control" not in asgi_get(asgi, "/bill", headers={"cookie": cookie}).headers
    signed_in = _click(asgi, cookie, "enter")
    assert asgi_get(asgi, "/bill", headers={"cookie": signed_in}).headers["cache-control"] == "no-store"
    assert asgi_get(asgi, "/", headers={"cookie": signed_in}).headers["cache-control"] == "private, no-store"


def test_only_a_page_gives_a_new_visitor_its_cookie(desk):
    """The answer for a picture or a 404 may come late and replace the cookie of a newer page."""
    _app, asgi, _inst = desk
    assert "set-cookie" in asgi_get(asgi, "/").headers
    assert "set-cookie" not in asgi_get(asgi, "/favicon.ico").headers


# --- the store ------------------------------------------------------------------


def _broken(*_a, **_kw):
    raise ConnectionError("the store is away")


def test_a_store_that_is_away_signs_nobody_out(desk, monkeypatch):
    app, asgi, _inst = desk
    cookie, _ = visit(asgi)
    signed_in = _click(asgi, cookie, "enter")
    _c, page = visit(asgi, signed_in)
    with monkeypatch.context() as away:
        away.setattr(SignIns, "user", _broken)
        for r in (
            asgi_get(asgi, "/", headers={"cookie": signed_in}),
            post(asgi, signed_in, browser_intent(page, "desk.write")),
        ):
            assert r.status_code == 503 and "try again" in r.text
            assert "set-cookie" not in r.headers and "user=" not in r.text
        forged = {"cookie": "uxc_visitor=in:x.y"}
        assert asgi_get(asgi, "/", headers=forged).status_code == 200  # the store is not asked
    assert "user=7" in visit(asgi, signed_in)[1]


def test_a_sign_out_the_store_refuses_leaves_the_visitor_signed_in(desk, monkeypatch):
    app, asgi, _inst = desk
    cookie, _ = visit(asgi)
    signed_in = _click(asgi, cookie, "enter")
    with monkeypatch.context() as away:
        away.setattr(app._channel.state, "delete", _broken)
        r = browser_post(asgi, signed_in, "desk.leave")
        assert not r.json()["ok"] and "set-cookie" not in r.headers
    assert "user=7" in visit(asgi, signed_in)[1]


def test_the_store_is_not_read_on_the_event_loop(desk, monkeypatch):
    _app, asgi, _inst = desk
    cookie, _ = visit(asgi)
    signed_in = _click(asgi, cookie, "enter")
    threads = []
    monkeypatch.setattr(SignIns, "user", lambda self, sub: threads.append(threading.current_thread()) or 7)
    asgi_get(asgi, "/", headers={"cookie": signed_in})
    assert threads and threading.main_thread() not in threads


# --- how long ---------------------------------------------------------------------


class _Clock:
    now = 1_000_000.0

    def time(self):
        return self.now


class _Store:
    """The Channel's store as far as SignIns uses it, on the test's clock."""

    def __init__(self, clock):
        self.clock, self.rows = clock, {}

    def get(self, key):
        value, end = self.rows.get(key, (None, 0))
        return value if end > self.clock.now else None

    def set(self, key, value, *, ttl_s):
        self.rows[key] = (value, self.clock.now + ttl_s)

    def change(self, key, mutate, *, ttl_s):
        value = mutate(self.get(key))
        self.set(key, value, ttl_s=ttl_s(value))

    def delete(self, key):
        self.rows.pop(key, None)


@pytest.fixture
def clock(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr("ux_compose.visitor.time", clock)
    return clock


def _records(clock, idle_s):
    return SignIns(b"k" * 32, _Store(clock), lambda sub: None, idle_s)


def test_a_sign_in_ends_without_a_visit(clock):
    records = _records(clock, idle_s=100)
    subject, _value = records.open("ann", 1000)
    for _ in range(5):
        clock.now += 80
        assert records.user(subject) == "ann"
    clock.now += 101
    assert records.user(subject) is None


@pytest.mark.parametrize("idle_s", [0, 100])
def test_a_sign_in_ends_at_the_latest_after_its_days(clock, idle_s):
    records = _records(clock, idle_s)
    subject, _value = records.open("ann", 1000)
    for _ in range(12):
        clock.now += 80
        assert records.user(subject) == "ann"
    clock.now += 41
    assert records.user(subject) is None


def test_a_visit_at_the_moment_of_the_sign_out_does_not_bring_it_back(clock, monkeypatch):
    records = _records(clock, idle_s=100)
    subject, _value = records.open("ann", 1000)
    clock.now += 80
    real = records.store.change

    def change(*args, **kw):
        records.forget(subject)
        return real(*args, **kw)

    monkeypatch.setattr(records.store, "change", change)
    records.user(subject)
    assert records.user(subject) is None


# --- where it can be called, and where it goes ----------------------------------------


def test_outside_a_request_it_says_where_it_belongs():
    for call in (lambda: sign_in(7), sign_out):
        with pytest.raises(RuntimeError, match="call it in an @action"):
            call()
    assert current_user() is None


@pytest.mark.parametrize("bad", [None, "", True, 1.5, {"id": 7}])
def test_only_an_id_is_a_user(bad):
    with pytest.raises(TypeError, match="needs the user's id"):
        sign_in(bad)


class _Header(AuthenticationBackend):
    async def authenticate(self, conn):
        name = conn.headers.get("x-user")
        return (AuthCredentials(["authenticated"]), SimpleUser(name)) if name else None


def test_a_hosts_own_sign_in_keeps_the_say(desk, caplog):
    _app, asgi, _inst = desk
    asgi.add_middleware(AuthenticationMiddleware, backend=_Header())
    page = asgi_get(asgi, "/", headers={"x-user": "ann"}).text
    assert "user=ann" in page
    assert not _post_with(asgi, page, "desk.leave", **{"x-user": "ann"}).json()["ok"]
    assert "AuthenticationMiddleware" in caplog.text


def test_beside_a_hosts_sign_in_nobody_signs_in_here(desk):
    """Also while the host has nobody, and with a cookie from before the host had its own."""
    _app, asgi, _inst = desk
    cookie, _ = visit(asgi)
    signed_in = _click(asgi, cookie, "enter")
    asgi.middleware_stack = None  # built at the first request
    asgi.add_middleware(AuthenticationMiddleware, backend=_Header())
    assert "user=None" in visit(asgi, signed_in)[1]
    cookie, _ = visit(asgi)
    r = browser_post(asgi, cookie, "desk.enter")
    assert not r.json()["ok"] and "set-cookie" not in r.headers


@pytest.mark.parametrize("peer, address", [
    (("192.0.2.1", 5000), "192.0.2.1"), (("2001:db8::1:2", 5000), "2001:db8::/64"),
    (("::ffff:192.0.2.1", 5000), "192.0.2.1"), (("testclient", 1), "testclient"), (None, ""),
])
def test_the_address_to_count_by(monkeypatch, peer, address):
    monkeypatch.setattr("ux_compose.visitor.current_peer", lambda: peer)
    assert current_address() == address


@pytest.mark.parametrize("to, goes", [
    ("", ""), ("/desk", "/desk"), ("/desk?day=2#now", "/desk?day=2#now"),
    ("//evil.test", "/"), ("https://evil.test", "/"), ("/\\evil.test", "/"),
    ("javascript:alert(1)", "/"), ("/\t/evil.test", "/"), ("desk", "/"),
])
def test_it_only_goes_to_a_path_of_this_site(to, goes):
    assert _load(to).payload == {"href": goes}
