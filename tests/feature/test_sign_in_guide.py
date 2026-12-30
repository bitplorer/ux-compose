"""docs/guides/SIGN_IN.md: its three files, as they are written there, are a working login."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

from tests.asgi_http import asgi_get
from tests.visitor_flow import browser_intent, post
from ux_compose.build import build

GUIDE = Path(__file__).resolve().parents[2] / "docs/guides/SIGN_IN.md"
# What the guide uses of the Login card of ux-components, which tests its own.
CARD = """
from ux_compose import Component, MorphState, ValidationError, action, bind, button, div, input_, post_form, sign_in, update_with


class Login(Component):
    joining = MorphState(False)

    def __init__(self, *, after, on_login, on_signup, id=""):
        super().__init__(id=id)
        self.after, self.on_login, self.on_signup = after, on_login, on_signup

    def render(self):
        names = ("name", "email", "password") if self.joining else ("email", "password")
        does = self.signup if self.joining else self.login
        return div(
            button("Sign up", type="button", **bind(self.show, signup=True)),
            post_form(*(input_(name=name) for name in names), button("Go", type="submit", **bind(does))),
            id=self.id,
        )

    def _enter(self, user_id):
        if user_id is None:
            raise ValidationError("That did not work.")
        return sign_in(user_id, to=self.after)

    @action
    def show(self, signup: bool = False):
        self.joining = signup
        return update_with(self)

    @action(caps=("auth.login",))
    def login(self, email: str = "", password: str = ""):
        return self._enter(self.on_login(email, password))

    @action(caps=("auth.signup",))
    def signup(self, name: str = "", email: str = "", password: str = ""):
        return self._enter(self.on_signup(name, email, password))
"""
ANN = {"email": "Ann@example.test", "password": "correct horse 1"}


@pytest.fixture
def site(tmp_path, monkeypatch):
    users, login, desk = re.findall(r"```python\n(.*?)```", GUIDE.read_text(encoding="utf-8"), re.S)
    files = {
        "users.py": users.replace("n=2**16", "n=2**4"),  # the real cost is for real servers
        "components/login.py": CARD,
        "routes/__init__.py": "",
        "routes/login.py": login,
        "routes/desk.py": desk,
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    before = set(sys.modules)
    _app, asgi, _bundle = build(tmp_path, name="guide", host="fastapi", live="channel", level="auto", base="routes")
    yield Browser(asgi)
    for name in set(sys.modules) - before:
        del sys.modules[name]


class Browser:
    def __init__(self, asgi):
        self.asgi, self.cookie = asgi, ""

    def _keep(self, response):
        if fresh := response.headers.get("set-cookie"):
            self.cookie = fresh.split(";", 1)[0]
        return response

    def get(self, path):
        return self._keep(asgi_get(self.asgi, path, headers={"cookie": self.cookie} if self.cookie else None))

    def click(self, path, action, sealed=None, typed=None, status=200):
        intent = browser_intent(self.get(path).text, action, sealed, typed)
        answer = self._keep(post(self.asgi, self.cookie, intent))
        assert answer.status_code == status, answer.text
        return answer.json()["ops"]


def _sign_up(site, **kw):
    site.click("/login", "login.show")
    return site.click("/login", "login.signup", typed={**ANN, "name": "Ann B"}, **kw)


def test_sign_up_work_sign_out_sign_in(site):
    assert (site.get("/desk").status_code, site.get("/desk").headers["location"]) == (303, "/login")
    assert _sign_up(site) == [{"op": "navigate", "href": "/desk"}]
    assert "User 1 wrote 0 notes" in site.get("/desk").text
    site.click("/desk", "desk.write")
    assert "User 1 wrote 1 notes" in site.get("/desk").text
    assert site.click("/desk", "desk.leave") == [{"op": "navigate", "href": "/login"}]
    assert site.get("/desk").status_code == 303
    assert site.click("/login", "login.login", typed=ANN) == [{"op": "navigate", "href": "/desk"}]
    assert "User 1 wrote 0 notes" in site.get("/desk").text  # the state of the last sign-in is gone


def test_a_wrong_password_an_unknown_address_and_a_taken_one(site):
    _sign_up(site)
    site.click("/desk", "desk.leave")
    for typed in ({**ANN, "password": "wrong horse 1"}, {**ANN, "email": "bob@example.test"}):
        assert "That did not work" in str(site.click("/login", "login.login", typed=typed, status=422))
    assert "That did not work" in str(_sign_up(site, status=422))
    assert site.get("/desk").status_code == 303


@pytest.fixture
def users(site, monkeypatch):
    import users

    monkeypatch.setattr("ux_compose.visitor.current_peer", lambda: (users.address, 5000))
    users.address = "192.0.2.1"
    users.add(**ANN)
    return users


def _wrong(users, times, email=ANN["email"]):
    for _ in range(times):
        assert users.check(email, "wrong") is None


def test_ten_wrong_passwords_stop_one_address_not_the_user(users, monkeypatch):
    _wrong(users, 10)
    assert users.check(**ANN) is None
    users.address = "192.0.2.2"
    assert users.check(**ANN) == 1  # Ann, from her own network
    users.address = "192.0.2.1"
    now = users.time.time
    monkeypatch.setattr(users.time, "time", lambda: now() + 16 * 60)
    assert users.check(**ANN) == 1


def test_an_address_cannot_try_account_after_account(users):
    for n in range(100):
        _wrong(users, 1, f"user{n}@example.test")
    assert users.check(**ANN) is None
    users.address = "192.0.2.2"
    assert users.check(**ANN) == 1


def test_a_right_password_starts_the_count_anew(users):
    for _ in range(3):
        _wrong(users, 9)
        assert users.check(**ANN) == 1


def test_one_ipv6_network_is_one_address(users):
    for n in range(10):
        users.address = f"2001:db8::{n + 1:x}"
        _wrong(users, 1)
    assert users.check(**ANN) is None


@pytest.fixture
def hashed(users, monkeypatch):
    hashed, real = [], users._hash
    monkeypatch.setattr(users, "_hash", lambda *a: hashed.append(1) or real(*a))
    return hashed


def test_a_refusal_hashes_once_whether_the_email_exists_or_not(users, hashed):
    for email in (ANN["email"], "bob@example.test"):
        _wrong(users, 10, email)
        assert len(hashed) == 10
        _wrong(users, 5, email)  # over the limit
        assert len(hashed) == 10
        hashed.clear()


def test_sign_ups_have_a_limit_too(users, hashed):
    made = [users.add(f"user{n}@example.test", "correct horse 1") for n in range(20)]
    assert len(hashed) == len([user for user in made if user]) == 9  # Ann was the first of ten


def test_the_table_does_not_hold_the_password(site, tmp_path):
    _sign_up(site)
    assert ANN["password"].encode() not in (tmp_path / "users.db").read_bytes()
