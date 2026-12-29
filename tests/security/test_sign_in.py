"""sign_in / sign_out: one place that says who the visitor is, for the page, the Caps and the tickets."""
from __future__ import annotations

import copy
import logging
import re
import threading
import time

import pytest
from fastapi import Depends, WebSocket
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
from ux_compose import visitor
from ux_compose.components.login import Login
from ux_compose.helpers import bind, update_with
from ux_compose.visitor import SignIns, _load, _own_name, current_address, current_subject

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


def _cookies(response):
    return re.split(", (?=(?:__Host-)?uxc_)", response.headers["set-cookie"])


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


def _sign_in_name(response):
    return next(c.partition("=")[0] for c in response.headers.get_list("set-cookie") if c.startswith("uxc_sign_in_"))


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
    assert [c.partition("=")[0] for c in refused.headers.get_list("set-cookie")] == ["uxc_visitor", _sign_in_name(refused)]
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
    secret = signed_in.split("=", 1)[1].split(".")[1]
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
    sign_in_, visitor_ = _cookies(r)
    assert sign_in_.startswith("uxc_sign_in_") and "=in:" in sign_in_
    assert sign_in_.endswith("; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000")
    assert visitor_ == "uxc_visitor=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"


def test_over_https_it_is_secure_and_for_this_host_only(desk):
    _app, asgi, _inst = desk
    https = {"x-forwarded-proto": "https"}
    first = asgi_get(asgi, "/", headers=https)
    cookie = first.headers["set-cookie"].split(";", 1)[0]
    r = _post_with(asgi, first.text, "desk.enter", cookie=cookie, **https)
    fresh = _cookies(r)
    assert fresh[0].startswith("__Host-uxc_sign_in_") and fresh[1].startswith("__Host-uxc_visitor=;")
    assert all(c.endswith("; Secure") and "; Path=/; HttpOnly; SameSite=Lax" in c for c in fresh)
    signed_in = fresh[0].split(";", 1)[0]
    assert "user=7" in asgi_get(asgi, "/", headers={"cookie": signed_in, **https}).text
    planted = signed_in.removeprefix("__Host-")  # over http, or by a sibling host
    assert "user=None" in asgi_get(asgi, "/", headers={"cookie": planted, **https}).text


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


# --- answers that come late -------------------------------------------------------


def _browser(asgi, cookies=()):
    client = TestClient(asgi, headers=ORIGIN)
    for name, value in dict(cookies).items():
        client.cookies.set(name, value, domain="testserver.local")  # as its answers do, so they can delete it
    return client


@pytest.fixture
def browser(desk):
    return _browser(desk[1])


def _act(browser, name, page=None):
    """A click as the script sends it, in this browser."""
    page = browser.get("/").text if page is None else page
    return browser.post(
        "/ux-channel/action", json={"v": "1", **browser_intent(page, f"desk.{name}")},
        headers={"content-type": CHANNEL, "accept": CHANNEL, "x-channel": "1"},
    )


def _late(browser, cookies=()):
    """A page that the browser asked for with *cookies*; call the result when its answer arrives."""
    answer = _browser(browser.app, cookies).get("/")
    return lambda: browser.cookies.extract_cookies(answer)


def test_a_late_anonymous_page_does_not_replace_a_sign_in(browser):
    arrives = _late(browser)
    assert _act(browser, "enter").json()["ok"]
    arrives()
    assert "user=7" in browser.get("/").text
    assert _act(browser, "write").json()["ok"]


def test_a_late_anonymous_page_does_not_bring_a_sign_in_back(browser):
    _act(browser, "enter")
    arrives = _late(browser)
    _act(browser, "leave")
    arrives()
    assert "user=None" in browser.get("/").text
    assert not [name for name in browser.cookies if name.startswith("uxc_sign_in")]
    assert _act(browser, "write").json()["ok"]


def test_a_late_page_of_an_ended_sign_in_does_not_drop_the_next_one(browser):
    _act(browser, "enter")
    first = dict(browser.cookies)
    _act(browser, "leave")
    arrives = _late(browser, first)  # it deletes the first cookie
    _act(browser, "enter")
    arrives()
    assert "user=7" in browser.get("/").text


def test_nothing_from_before_the_sign_in_comes_back(browser, desk):
    before = browser.get("/").text
    _act(browser, "write", before)
    old = browser.cookies["uxc_visitor"]
    assert "note=mine" in browser.get("/").text
    _act(browser, "enter")
    assert "uxc_visitor" not in browser.cookies
    _act(browser, "leave")
    assert browser.cookies["uxc_visitor"] != old
    assert "note=mine" not in browser.get("/").text
    assert _act(browser, "write", before).status_code == 401


@pytest.mark.parametrize("why", ["ended", "forged", "renamed"])
def test_a_sign_in_cookie_that_is_not_good_is_refused_and_deleted(browser, desk, why):
    _app, asgi, _inst = desk
    anonymous = browser.get("/")
    kept = dict(browser.cookies)
    _act(browser, "enter")
    [(name, value)] = browser.cookies.items()
    if why == "ended":
        _act(browser, "leave")
    elif why == "forged":
        value = value[:-3] + "abc"
    else:
        name = "uxc_sign_in_01234567"
    # Beside a good anonymous cookie, whose own page asks: still not run as that visitor.
    both = _browser(asgi, {**kept, name: value})
    assert _act(both, "write", anonymous.text).status_code == 401
    page = both.get("/")
    assert "user=None" in page.text and name not in both.cookies
    assert both.cookies["uxc_visitor"] != kept["uxc_visitor"]
    assert _act(both, "write").json()["ok"]


def test_a_sign_out_ends_both_sign_ins_of_two_tabs(browser, desk):
    _app, asgi, _inst = desk
    page = browser.get("/").text
    cookies = dict(browser.cookies)
    tabs = [_browser(asgi, cookies) for _ in range(2)]
    for tab in tabs:  # both sent before either answer
        assert _act(tab, "enter", page).json()["ok"]
        browser.cookies.update(tab.cookies)
    browser.cookies.delete("uxc_visitor")
    assert len(browser.cookies) == 2 and "user=7" in browser.get("/").text
    _act(browser, "leave")
    for tab in (browser, *tabs):
        assert "user=None" in tab.get("/").text


def _planted(count):
    return [f"uxc_sign_in_{n:08x}" for n in range(count)]


def test_planted_cookies_go_twenty_at_a_time(desk):
    _app, asgi, _inst = desk
    client = _browser(asgi, dict.fromkeys(_planted(100), "in:x.y"))
    for left in (81, 62, 43, 24, 5, 0):  # each answer sets the new visitor's cookie too
        r = client.get("/")
        assert len(r.headers.get_list("set-cookie")) <= 20
        assert len([name for name in client.cookies if name.startswith("uxc_sign_in")]) == left
    assert _act(client, "enter").json()["ok"] and "user=7" in client.get("/").text


@pytest.mark.parametrize("change, first", [
    ("enter", ["uxc_sign_in_", "uxc_visitor=;"]), ("leave", ["uxc_visitor=anon:"]),
])
def test_among_planted_cookies_a_change_does_what_matters_first(desk, change, first):
    _app, asgi, _inst = desk
    good = _browser(asgi)
    _act(good, "enter")
    [(name, value)] = good.cookies.items()
    client = _browser(asgi, {**dict.fromkeys(_planted(100), "in:x.y"), name: value})
    sent = _act(client, change, good.get("/").text).headers.get_list("set-cookie")
    assert len(sent) == 20
    assert all(cookie.startswith(start) for cookie, start in zip(sent, [*first, f"{name}=;"]))
    assert "user=None" in good.get("/").text  # that sign-in has ended


@pytest.fixture
def work(monkeypatch):
    """What the requests cost: how often the header is read, a signature checked, the store asked."""
    done = {"read": 0, "sign": 0, "user": 0}

    def count(owner, name, what):
        real = getattr(owner, name)

        def counted(*args):
            done[what] += 1
            return real(*args)

        monkeypatch.setattr(owner, name, counted)

    count(visitor, "_sent", "read")
    count(visitor, "_sign", "sign")
    count(SignIns, "user", "user")
    return done


def test_of_many_sign_ins_the_newest_counts_and_three_are_checked(desk, work):
    _app, asgi, _inst = desk
    sign_ins = next(m.kwargs["sign_ins"] for m in asgi.user_middleware if "sign_ins" in m.kwargs)
    opened = [sign_ins.open(user, 1000, time.time()) for user in range(1, 101)]
    many = [f"{_own_name(subject)}={value}" for subject, value in opened]
    planted = [f"{name}=in:x.y" for name in _planted(100)]
    work.update(read=0, sign=0, user=0)
    r = asgi_get(asgi, "/", headers={"cookie": "; ".join(planted + many)})
    assert "user=100" in r.text
    assert work == {"read": 1, "sign": 3, "user": 3}
    gone = [c.partition("=")[0] for c in _cookies(r) if c.endswith("; Max-Age=0")]
    assert len(gone) == 20  # the next page deletes the next ones
    assert not {c.partition("=")[0] for c in many[-3:]} & set(gone)
    # The other order: again the last one.
    assert "user=1 " in asgi_get(asgi, "/", headers={"cookie": f"{many[1]}; {many[0]}"}).text


def test_forged_sign_ins_cost_three_checks_and_no_store(desk, work):
    _app, asgi, _inst = desk
    forged = "; ".join(f"uxc_sign_in_{n:08x}=in:x.y" for n in range(1000))
    r = _post_with(asgi, asgi_get(asgi, "/").text, "desk.write", cookie=forged)
    assert r.status_code == 401
    work.update(read=0, sign=0, user=0)
    _post_with(asgi, asgi_get(asgi, "/", headers={"cookie": forged}).text, "desk.write", cookie=forged)
    # The page: one read, three checks, and one signature for its new visitor. The click: again three.
    assert work == {"read": 2, "sign": 7, "user": 0}


def test_an_ordinary_request_costs_one_check(desk, work):
    _app, asgi, _inst = desk
    cookie, _ = visit(asgi)
    signed_in = _click(asgi, cookie, "enter")
    for sent, asked in ((cookie, 0), (signed_in, 1)):
        work.update(read=0, sign=0, user=0)
        visit(asgi, sent)
        assert work == {"read": 1, "sign": 1, "user": asked}


def test_other_cookies_do_not_hide_ours(desk):
    _app, asgi, _inst = desk
    cookie, _ = visit(asgi)
    signed_in = _click(asgi, cookie, "enter")
    around = f'a="x; y"; b[1]=2; (bad)=\\;no-value; {signed_in} ;my_{cookie}; =; z=1'
    assert "user=7" in visit(asgi, around)[1]
    assert "user=None" in asgi_get(asgi, "/", headers={"cookie": f"my_{signed_in}; x{signed_in}"}).text


def test_a_second_sign_in_in_one_action_still_deletes_the_old_cookie():
    class Twice(Desk):
        id = "desk"

        @action(caps=())
        def leave(self):
            sign_in(8)
            return sign_in(9)

    _app, asgi, _inst = boot(Twice)
    client = _browser(asgi)
    _act(client, "enter")
    _act(client, "leave")
    assert len(client.cookies) == 1 and "user=9" in client.get("/").text


def test_a_browser_does_not_collect_sign_ins(browser):
    for _ in range(5):
        _act(browser, "enter")
        assert len(browser.cookies) == 1
        _act(browser, "leave")
        assert list(browser.cookies) == ["uxc_visitor"]
    for _ in range(5):  # without a sign-out
        _act(browser, "enter")
    assert len(browser.cookies) == 1


def test_a_socket_and_a_guarded_route_know_both_cookies(desk):
    app, asgi, _inst = desk

    def who():
        return {"user": current_user(), "subject": (current_subject() or "")[:3]}

    @asgi.websocket("/live")
    async def live(ws: WebSocket):
        await ws.accept()
        await ws.send_json(who())

    @asgi.post("/order", dependencies=[Depends(app.csrf_guard)])
    def order():
        return who()

    def both(client):
        with client.websocket_connect("/live") as ws:
            return ws.receive_json(), client.post("/order", headers={"x-channel": "1"}).json()

    browser = _browser(asgi)
    browser.get("/")
    kept = dict(browser.cookies)
    assert both(browser) == ({"user": None, "subject": "ano"},) * 2
    _act(browser, "enter")
    ended = {**kept, **browser.cookies}
    assert both(_browser(asgi, ended)) == ({"user": 7, "subject": "in:"},) * 2
    _act(browser, "leave")
    assert both(_browser(asgi, ended)) == ({"user": None, "subject": ""},) * 2  # not the anonymous one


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
        forged = {"cookie": "uxc_sign_in_01234567=in:x.y"}
        assert asgi_get(asgi, "/", headers=forged).status_code == 200  # the store is not asked
    assert "user=7" in visit(asgi, signed_in)[1]


def test_a_sign_out_the_store_refuses_leaves_the_visitor_signed_in(desk, monkeypatch):
    app, asgi, _inst = desk
    cookie, _ = visit(asgi)
    signed_in = _click(asgi, cookie, "enter")
    with monkeypatch.context() as away:
        away.setattr(app._channel.state, "change", _broken)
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

    def change(self, key, mutate, *, ttl_s):
        value = mutate(copy.deepcopy(self.get(key)))
        self.rows[key] = (value, self.clock.now + ttl_s(value))
        return copy.deepcopy(value)


@pytest.fixture
def clock(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr("ux_compose.visitor.time", clock)
    return clock


def _records(clock, idle_s):
    return SignIns(b"k" * 32, _Store(clock), lambda sub: None, idle_s)


def test_a_sign_in_ends_without_a_visit(clock):
    records = _records(clock, idle_s=100)
    subject, _value = records.open("ann", 1000, clock.now)
    for _ in range(5):
        clock.now += 80
        assert records.user(subject) == "ann"
    clock.now += 101
    assert records.user(subject) is None


@pytest.mark.parametrize("idle_s", [0, 100])
def test_a_sign_in_ends_at_the_latest_after_its_days(clock, idle_s):
    records = _records(clock, idle_s)
    subject, _value = records.open("ann", 1000, clock.now)
    for _ in range(12):
        clock.now += 80
        assert records.user(subject) == "ann"
    clock.now += 41
    assert records.user(subject) is None


def test_a_visit_at_the_moment_of_the_sign_out_does_not_bring_it_back(clock, monkeypatch):
    records = _records(clock, idle_s=100)
    subject, _value = records.open("ann", 1000, clock.now)
    clock.now += 80
    real = records.store.change

    def change(*args, **kw):
        monkeypatch.setattr(records.store, "change", real)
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
