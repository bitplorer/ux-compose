"""The kit Login signs the visitor in and out for the whole app."""
from __future__ import annotations

import logging

from tests.visitor_flow import boot, browser_post, next_cookie, send_form, visit, without_script
from ux_compose.components.login import Login

GOOD = {"email": "ada@example.test", "password": "correct horse 1"}


class Gate(Login):
    id = "login"

    def authenticate(self, *, email, password, name, signup):
        if password != GOOD["password"]:
            return self.Reject("Wrong address or password.")
        return self.Accept(7)


def test_login_signs_in_and_out_for_the_whole_app():
    _app, asgi, _inst = boot(Gate)
    cookie, page = visit(asgi)
    assert "Sign out" not in page
    r = browser_post(asgi, cookie, "login.submit", typed=GOOD)
    assert r.json()["ops"] == [{"op": "reload"}]
    signed_in = next_cookie(cookie, r)
    assert signed_in != cookie
    assert "Sign out" in visit(asgi, signed_in)[1]
    r = browser_post(asgi, signed_in, "login.logout")
    assert r.json()["ops"] == [{"op": "reload"}]
    signed_out = next_cookie(signed_in, r)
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


def test_login_works_without_the_script():
    client = without_script(Gate)
    page = client.get("/?from=mail").text
    wrong = send_form(client, page, "login.submit", **{**GOOD, "password": "wrong horse 1"})
    assert wrong.status_code == 422 and "Wrong address or password." in wrong.text
    assert "set-cookie" not in wrong.headers and "wrong horse 1" not in wrong.text
    right = send_form(client, wrong.text, "login.submit", **GOOD)
    assert (right.status_code, right.headers["location"]) == (303, "/?from=mail")
    page = client.get("/").text
    assert "Sign out" in page
    assert send_form(client, page, "login.logout").status_code == 303
    assert "Sign out" not in client.get("/").text
