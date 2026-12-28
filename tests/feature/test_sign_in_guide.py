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
ANN = {"email": "Ann@example.test", "password": "correct horse 1"}


@pytest.fixture
def site(tmp_path, monkeypatch):
    users, login, desk = re.findall(r"```python\n(.*?)```", GUIDE.read_text(encoding="utf-8"), re.S)
    files = {
        "users.py": users.replace("n=2**16", "n=2**4"),  # the real cost is for real servers
        "components/login.py": "from ux_compose.components.login import Login\n",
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

    def click(self, path, action, sealed=None, typed=None):
        intent = browser_intent(self.get(path).text, action, sealed, typed)
        answer = self._keep(post(self.asgi, self.cookie, intent))
        assert answer.status_code == 200, answer.text
        return answer.json()["ops"]


def _sign_up(site):
    site.click("/login", "login.set_mode", {"mode": "signup"})
    return site.click("/login", "login.submit", typed={**ANN, "name": "Ann B"})


def test_sign_up_work_sign_out_sign_in(site):
    assert (site.get("/desk").status_code, site.get("/desk").headers["location"]) == (303, "/login")
    assert _sign_up(site) == [{"op": "navigate", "href": "/desk"}]
    assert "User 1 wrote 0 notes" in site.get("/desk").text
    site.click("/desk", "desk.write")
    assert "User 1 wrote 1 notes" in site.get("/desk").text
    assert site.click("/desk", "desk.leave") == [{"op": "navigate", "href": "/login"}]
    assert site.get("/desk").status_code == 303
    assert site.click("/login", "login.submit", typed=ANN) == [{"op": "navigate", "href": "/desk"}]
    assert "User 1 wrote 0 notes" in site.get("/desk").text  # the state of the last sign-in is gone


def test_a_wrong_password_an_unknown_address_and_a_taken_one(site):
    _sign_up(site)
    site.click("/desk", "desk.leave")
    refused = []
    for typed in ({**ANN, "password": "wrong horse 1"}, {**ANN, "email": "bob@example.test"}):
        refused.append("That did not work" in str(site.click("/login", "login.submit", typed=typed)))
    refused.append("That did not work" in str(_sign_up(site)))
    assert refused == [True] * 3
    assert site.get("/desk").status_code == 303


def test_ten_wrong_passwords_lock_the_address_for_a_while(site, monkeypatch):
    import users

    users.add(**ANN)
    for _ in range(10):
        assert users.check(ANN["email"], "wrong") is None
    assert users.check(**ANN) is None
    now = users.time.time
    monkeypatch.setattr(users.time, "time", lambda: now() + 16 * 60)
    assert users.check(**ANN) == 1


def test_the_table_does_not_hold_the_password(site, tmp_path):
    _sign_up(site)
    assert ANN["password"].encode() not in (tmp_path / "users.db").read_bytes()
