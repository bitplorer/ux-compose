"""sign_out_everywhere: every sign-in of a user ends in one step, also with several workers."""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import fakeredis
import pytest
from ux_channel.host.stores import MemoryStateStore
from ux_channel.redis_extra import RedisStateStore

from tests.security.test_sign_in import _act, _broken, _browser, _Clock, _Header, _post_with, _Store
from tests.visitor_flow import boot
from ux_compose import Component, ValidationError, action, button, current_user, div, sign_in, sign_out, sign_out_everywhere
from ux_compose.helpers import bind
from ux_compose.visitor import SignIns, current_subject

ANN = "ann-7f3@example.test"


class Desk(Component):
    id = "desk"
    meanwhile = staticmethod(lambda: None)

    def render(self):
        names = ("enter", "admin", "leave", "everywhere", "password", "slow", "one_device")
        return div(f"user={current_user()}", *(button(n, **bind(getattr(self, n))) for n in names), id=self.id)

    @action(caps=())
    def enter(self):
        return sign_in(ANN)

    @action(caps=())
    def admin(self):
        return sign_in(1)

    @action(caps=())
    def leave(self):
        return sign_out()

    @action(caps=())
    def everywhere(self):
        return sign_out_everywhere(ANN)

    @action(caps=())
    def password(self):
        sign_out_everywhere(ANN)
        return sign_in(ANN)

    @action(caps=())
    def slow(self):
        type(self).meanwhile()  # as long as the password check takes
        return sign_in(ANN)

    @action(caps=())
    def one_device(self):
        type(self).meanwhile()
        sign_out_everywhere(ANN)
        sign_out_everywhere(ANN)  # twice is as good as once
        return sign_in(ANN)


@pytest.fixture
def site():
    app, asgi, _inst = boot(Desk)
    tickets = asgi.state.tickets = []

    @asgi.get("/ticket")
    def ticket():
        tickets.append(app._channel.sign_push("room", sub=current_subject()))

    return app, asgi


def _in(asgi, name="enter"):
    browser = _browser(asgi)
    assert _act(browser, name).json()["ok"]
    return browser


def _user(browser):
    return browser.get("/").text.partition("user=")[2].partition("<")[0]


def _sign_ins(asgi):
    return next(m.kwargs["sign_ins"] for m in asgi.user_middleware if "sign_ins" in m.kwargs)


# --- what the author gets ---------------------------------------------------------


def test_every_sign_in_of_the_user_ends_and_nobody_elses(site):
    app, asgi = site
    here, there, other = _in(asgi), _in(asgi), _in(asgi, "admin")
    for browser in (here, there, other):
        browser.get("/ticket")
    page = there.get("/").text
    done = _act(here, "everywhere")
    assert done.json()["ops"] == [{"op": "reload"}]
    assert [c.partition(":")[0] for c in done.headers.get_list("set-cookie")][0] == "uxc_visitor=anon"
    assert [_user(b) for b in (here, there, other)] == ["None", "None", "1"]
    assert _act(there, "leave", page).status_code == 401  # a page that is still open
    revoked = app._channel.registry.revocations.is_revoked
    assert [revoked(ticket) for ticket in asgi.state.tickets] == [True, True, False]


def test_the_browser_that_changed_the_password_stays_signed_in(site):
    _app, asgi = site
    here, there = _in(asgi), _in(asgi)
    before = dict(here.cookies)
    assert _act(here, "password").json()["ok"]
    assert (_user(here), _user(there)) == (ANN, "None")
    assert len(here.cookies) == 1 and dict(here.cookies) != before
    assert _user(_browser(asgi, before)) == "None"


def test_a_new_password_by_mail_for_a_visitor_who_is_not_signed_in(site):
    _app, asgi = site
    there, here = _in(asgi), _browser(asgi)
    assert _act(here, "password").json()["ok"]
    assert (_user(here), _user(there)) == (ANN, "None")


def test_an_admin_ends_the_sign_ins_of_somebody_else_and_stays(site):
    _app, asgi = site
    admin, there = _in(asgi, "admin"), _in(asgi)
    assert _act(admin, "everywhere").json()["ok"]
    assert (_user(admin), _user(there)) == ("1", "None")


def test_two_users_in_one_browser_both_go_with_the_current_one(site):
    _app, asgi = site
    both = _browser(asgi, {**_in(asgi, "admin").cookies, **_in(asgi).cookies})
    assert _user(both) == ANN
    _act(both, "everywhere")
    assert _user(both) == "None"  # not suddenly the other one


@pytest.mark.parametrize("login", ["slow", "one_device"])
def test_a_login_under_way_with_the_old_password_is_refused(site, monkeypatch, login):
    _app, asgi = site
    owner, thief = _in(asgi), _browser(asgi)
    monkeypatch.setattr(Desk, "meanwhile", staticmethod(lambda: _act(owner, "password")))
    refused = _act(thief, login)
    assert refused.status_code == 422 and "Please wait a few seconds, then sign in again." in refused.text
    assert _user(thief) == "None"
    assert _user(owner) == (ANN if login == "slow" else "None")  # one_device ended it before it was refused
    monkeypatch.undo()
    assert _act(thief, login).json()["ok"]  # one that begins later has checked the new password


def test_a_number_and_its_text_are_one_user(site):
    records = _sign_ins(site[1])
    subject, _value = records.open(7, 1000, time.time())
    assert records.user(subject) == 7
    records.end_all("7", time.time())
    assert records.user(subject) is None


def test_the_user_is_in_no_cookie_no_key_no_page_and_no_log(site, caplog, monkeypatch):
    app, asgi = site
    with caplog.at_level(logging.DEBUG):
        browser = _in(asgi)
        page = browser.get("/").text.replace(f"user={ANN}", "")
        cookies = str(dict(browser.cookies))
        monkeypatch.setattr(_sign_ins(asgi), "revoke", _broken)
        _act(browser, "everywhere")
    keys = [key for key in app._channel.state._data if key.startswith("sec/sign-ins/")]
    assert len(keys) == 1 and "may still be open" in caplog.text
    for place in (page, cookies, keys[0], caplog.text):
        assert "ann-7f3" not in place


def test_without_a_request_or_beside_the_hosts_own_sign_in_it_says_so(site, caplog):
    from starlette.middleware.authentication import AuthenticationMiddleware

    with pytest.raises(RuntimeError, match="call it in an @action"):
        sign_out_everywhere(7)
    for bad in (None, "", True, {"id": 7}):
        with pytest.raises(TypeError, match="needs the user's id"):
            sign_out_everywhere(bad)
    _app, asgi = site
    asgi.add_middleware(AuthenticationMiddleware, backend=_Header())
    page = _browser(asgi).get("/", headers={"x-user": "ann"}).text
    assert not _post_with(asgi, page, "desk.everywhere", **{"x-user": "ann"}).json()["ok"]
    assert "sign_out_everywhere() does not work beside your AuthenticationMiddleware" in caplog.text


# --- when the store fails halfway ---------------------------------------------------


def test_when_the_record_cannot_be_written_nothing_has_changed(site, monkeypatch):
    app, asgi = site
    here, there = _in(asgi), _in(asgi)
    page = here.get("/").text
    with monkeypatch.context() as away:
        away.setattr(app._channel.state, "change", _broken)
        failed = _act(here, "everywhere", page)
    assert not failed.json()["ok"] and "set-cookie" not in failed.headers
    assert _user(here) == _user(there) == ANN


@pytest.mark.parametrize("later", ["enter", "everywhere"])
def test_connections_that_could_not_be_closed_are_closed_later(site, monkeypatch, caplog, later):
    app, asgi = site
    here, there = _in(asgi), _in(asgi)
    there.get("/ticket")
    revoked = app._channel.registry.revocations.is_revoked
    with monkeypatch.context() as away:
        away.setattr(_sign_ins(asgi), "revoke", _broken)
        assert _act(here, "everywhere").json()["ok"]
    assert _user(here) == _user(there) == "None"  # no request gets in
    assert "may still be open" in caplog.text and not revoked(asgi.state.tickets[0])
    _act(here, later)
    assert revoked(asgi.state.tickets[0])
    [record] = [app._channel.state.get(key) for key in app._channel.state._data if key.startswith("sec/sign-ins/")]
    assert record["ending"] == {}


def test_one_that_cannot_be_closed_does_not_keep_the_others_open():
    ended = []

    def revoke(subject):
        if subject == subjects[0]:
            raise ConnectionError
        ended.append(subject)

    records = SignIns(b"k" * 32, MemoryStateStore(), revoke, 0)
    subjects = [records.open(ANN, 1000, time.time())[0] for _ in range(3)]
    records.end_all(ANN, time.time())
    assert ended == subjects[1:]
    assert len(records.store.get("sec/sign-ins/" + records.who(ANN))["ending"]) == 1


# --- the record ---------------------------------------------------------------------


@pytest.fixture
def clock(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr("ux_compose.visitor.time", clock)
    return clock


def _on(clock, idle_s=0):
    ended = []
    return SignIns(b"k" * 32, _Store(clock), ended.append, idle_s), ended


@pytest.mark.parametrize("idle_s", [0, 7 * 24 * 3600])
def test_the_51st_sign_in_ends_the_one_that_is_unused_longest(clock, idle_s):
    records, ended = _on(clock, idle_s)
    subjects = []
    for _ in range(50):
        clock.now += 1
        subjects.append(records.open(ANN, 900_000, clock.now)[0])
    assert ended == []
    clock.now += 70_000
    records.user(subjects[0])  # the oldest, but in use
    subjects.append(records.open(ANN, 900_000, clock.now)[0])
    assert ended == [subjects[1]]
    assert [s for s in subjects if records.user(s) is None] == ended


def test_what_has_ended_or_expired_leaves_the_record_at_the_next_write(clock):
    records, ended = _on(clock, idle_s=100)
    unused = records.open(ANN, 1000, clock.now)[0]
    short = records.open(ANN, 50, clock.now)[0]
    out = records.open(ANN, 1000, clock.now)[0]
    records.forget(out)
    clock.now += 101
    now = records.open(ANN, 1000, clock.now)[0]
    assert ended == [unused, short]  # a page of theirs may still be open
    record = records.store.get("sec/sign-ins/" + records.who(ANN))
    assert [records.who(ANN) + "." + one for one in record["in"]] == [now] and record["ending"] == {}


def test_the_record_lasts_as_long_as_somebody_needs_it(clock):
    records, _ended = _on(clock)
    key = "sec/sign-ins/" + records.who(ANN)
    records.open(ANN, 9000, clock.now)
    records.open(ANN, 5000, clock.now)
    assert records.store.rows[key][1] == clock.now + 9000
    began = clock.now
    clock.now += 1
    records.end_all(ANN, clock.now)
    assert records.store.rows[key][1] == clock.now + 3600  # for a login that is under way
    clock.now += 3599
    with pytest.raises(ValidationError):
        records.open(ANN, 5000, began)


def test_a_clock_that_is_behind_does_not_move_the_mark_back(clock):
    records, _ended = _on(clock)
    first = records.end_all(ANN, clock.now)
    clock.now -= 5
    records.end_all(ANN, clock.now)
    assert records.store.get("sec/sign-ins/" + records.who(ANN))["out"] >= first
    with pytest.raises(ValidationError):
        records.open(ANN, 1000, clock.now)


# --- two servers whose clocks differ ----------------------------------------------------


@pytest.fixture
def servers(clock):
    """Two on one store. The tests move the clock when they go from one to the other."""
    store = _Store(clock)
    return [SignIns(b"k" * 32, store, lambda subject: None, 0) for _ in range(2)]


@pytest.mark.parametrize("ahead", [-3, 0, 0.5, 3])
def test_a_login_from_before_a_sign_out_everywhere_is_refused_on_another_clock(clock, servers, ahead):
    here, there = servers
    began = clock.now + ahead
    clock.now += 0.1
    here.end_all(ANN, clock.now)
    clock.now += ahead
    with pytest.raises(ValidationError, match="wait a few seconds"):
        there.open(ANN, 1000, began)
    assert there.end_all(ANN, began) is None  # it cannot clear itself either
    with pytest.raises(ValidationError):
        there.open(ANN, 1000, began)
    clock.now += 10
    assert here.user(here.open(ANN, 1000, clock.now)[0]) == ANN  # one that begins later has the new password


@pytest.mark.parametrize("ahead", [-3, 0, 0.5, 3])
def test_the_request_that_signs_out_everywhere_can_sign_in(clock, servers, ahead):
    here, there = servers
    there.end_all(ANN, clock.now)  # long ago
    clock.now += 60 + ahead
    began = clock.now
    clock.now += 0.1
    cleared = here.end_all(ANN, began)
    cleared = here.end_all(ANN, began, cleared)  # twice is as good as once
    assert here.user(here.open(ANN, 1000, began, cleared)[0]) == ANN


@pytest.mark.parametrize("ahead", [-3, 0, 3])
def test_but_not_after_somebody_else_did_it_too(clock, servers, ahead):
    here, there = servers
    began = clock.now
    cleared = here.end_all(ANN, began)
    clock.now += ahead
    there.end_all(ANN, clock.now)
    clock.now += 0.1 - ahead
    with pytest.raises(ValidationError):
        here.open(ANN, 1000, began, cleared)
    assert here.end_all(ANN, began, cleared) is None
    with pytest.raises(ValidationError):
        here.open(ANN, 1000, began)


def test_the_worker_that_did_it_lets_the_user_in_again_at_once(clock, servers):
    here, _there = servers
    here.end_all(ANN, clock.now)
    clock.now += 0.1
    assert here.user(here.open(ANN, 1000, clock.now)[0]) == ANN


# --- several workers ------------------------------------------------------------------


def _memory():
    return [MemoryStateStore()] * 2


def _redis():
    server = fakeredis.FakeServer()
    return [RedisStateStore(fakeredis.FakeRedis(server=server, decode_responses=True)) for _ in range(2)]


def _two(stores):
    return [SignIns(b"k" * 32, store, lambda subject: None, 1000) for store in stores]


@pytest.fixture(params=[_memory, _redis])
def workers(request):
    """Two of them, on one store."""
    return _two(request.param())


def _at_once(*calls):
    start = Barrier(len(calls))

    def run(call):
        start.wait()
        try:
            return call()
        except ValidationError:
            return None

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def test_two_sign_ins_at_once_both_count(workers):
    a, b = workers
    for n in range(20):
        began = time.time()
        opened = _at_once(*(lambda w=w: w.open(n, 1000, began)[0] for w in (a, b)))
        assert [a.user(subject) for subject in opened] == [n, n]
        b.end_all(n, began)
        assert [a.user(subject) for subject in opened] == [None, None]


def test_a_sign_in_against_a_sign_out_everywhere_does_not_survive_it(workers):
    a, b = workers
    for n in range(40):
        began = time.time() - 0.001
        subject, _out = _at_once(lambda: a.open(n, 1000, began)[0], lambda: b.end_all(n, began))
        assert subject is None or b.user(subject) is None


def test_a_sign_out_everywhere_between_the_read_and_the_write_of_a_sign_in(monkeypatch):
    a, b = _two(_redis())  # the memory store holds its lock over both
    real, tries = a.store.change, []

    def change(key, mutate, **kw):
        def step(record):
            tries.append(record)
            if len(tries) == 1:
                b.end_all(ANN, time.time())
            return mutate(record)

        return real(key, step, **kw)

    monkeypatch.setattr(a.store, "change", change)
    with pytest.raises(ValidationError):
        a.open(ANN, 1000, time.time())
    assert len(tries) == 2 and b.store.get("sec/sign-ins/" + b.who(ANN))["in"] == {}
