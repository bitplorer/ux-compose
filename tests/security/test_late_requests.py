"""A sign-in that ends while a request of it is still on its way."""
from __future__ import annotations

import json

import pytest

from tests.asgi_http import asgi_http
from tests.visitor_flow import ORIGIN, boot, next_cookie, page_controls, post, visit
from ux_compose import (
    Component, UploadFile, Uploads, action, bind, button, current_user, div, input_, post_form, sign_in, sign_out,
    sign_out_everywhere,
)

ran: list = []
editors: set = set()


class Desk(Component):
    id = "desk"

    def render(self):
        return div(
            post_form(input_(type="file", name="files"), button("Send", type="submit", **bind(self.send))),
            *(button("Do", type="button", **bind(a)) for a in (self.enter, self.leave, self.everywhere, self.write)),
        )

    @action
    def enter(self):
        return sign_in("ann")

    @action
    def leave(self):
        return sign_out()

    @action
    def everywhere(self):
        return sign_out_everywhere("ann")

    @action
    def write(self):
        ran.append(current_user())

    @action(uploads=Uploads("files", max_bytes=10))
    def send(self, files: list[UploadFile]):
        if current_user() in editors:
            ran.append(current_user())


@pytest.fixture
def site():
    ran.clear()
    editors.clear()
    editors.add("ann")
    return boot(Desk)


def intent(page: str, name: str) -> dict:
    control = next(c for c in page_controls(page) if c["action"] == f"desk.{name}")
    return {"action": control["action"], "args": control["sealed"], "cap": control["cap"]}


def signed_in(asgi) -> str:
    cookie, page = visit(asgi)
    return next_cookie(cookie, post(asgi, cookie, intent(page, "enter")))


def click(asgi, cookie: str, name: str) -> None:
    answer = post(asgi, cookie, intent(visit(asgi, cookie)[1], name))
    assert answer.json()["ok"], answer.text


def late(asgi, cookie: str, name: str, meanwhile, first: int) -> tuple[int, dict]:
    """*name* is sent, and *meanwhile* runs while its body is on its way."""
    body, path, kind = intent(visit(asgi, cookie)[1], name), "action", "application/json"
    if name == "send":
        body["files"], path, kind = [{"name": "a.txt", "size": 1}], "upload", "application/ux-channel+upload"
    raw = json.dumps(body).encode()
    if name == "send":
        raw = len(raw).to_bytes(4) + raw + b"A"
    heads = {**ORIGIN, "host": "testserver", "x-channel": "1", "cookie": cookie, "content-type": kind}
    code, _, answer = asgi_http(
        asgi, f"/ux-channel/{path}", method="POST", body=raw, headers=heads, meanwhile=meanwhile, first=first
    )
    return code, json.loads(answer)


@pytest.mark.parametrize("name", ["send", "write"])
@pytest.mark.parametrize("first", [-1, 0], ids=["last-byte", "whole-body"])
@pytest.mark.parametrize("end", ["leave", "everywhere"])
def test_a_request_whose_sign_in_ends_before_it_is_complete_does_not_run(site, name, first, end):
    _, asgi, _ = site
    slow, other = signed_in(asgi), signed_in(asgi)
    code, answer = late(asgi, slow, name, lambda: click(asgi, slow if end == "leave" else other, end), first)
    assert (code, answer["error"]["code"], ran) == (401, "unauthorized", [])


@pytest.mark.parametrize("name", ["send", "write"])
def test_a_sign_out_of_another_browser_does_not_stop_it(site, name):
    _, asgi, _ = site
    slow, other = signed_in(asgi), signed_in(asgi)
    code, answer = late(asgi, slow, name, lambda: click(asgi, other, "leave"), -1)
    assert code == 200 and answer["ok"] and ran == ["ann"]


def test_what_the_action_checks_itself_is_of_the_end_of_the_upload(site):
    _, asgi, _ = site
    late(asgi, signed_in(asgi), "send", editors.clear, -1)
    assert ran == []