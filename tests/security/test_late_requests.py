"""A sign-in that ends while a request of it is still on its way."""
from __future__ import annotations

import asyncio
import json

import pytest
from fastapi import Request

from tests.asgi_http import asgi_http
from tests.visitor_flow import ORIGIN, boot, next_cookie, page_controls, post, visit
from ux_compose import (
    Component, UploadFile, Uploads, action, bind, button, current_user, div, input_, post_form, sign_in, sign_out,
    sign_out_everywhere,
)
from ux_compose.visitor import SignIns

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
def asgi():
    ran.clear()
    editors.clear()
    editors.add("ann")
    return boot(Desk)[1]


def intent(page: str, name: str) -> dict:
    control = next(c for c in page_controls(page) if c["action"] == f"desk.{name}")
    return {"action": control["action"], "args": control["sealed"], "cap": control["cap"]}


def signed_in(asgi) -> str:
    cookie, page = visit(asgi)
    return next_cookie(cookie, post(asgi, cookie, intent(page, "enter")))


def click(asgi, cookie: str, name: str) -> None:
    answer = post(asgi, cookie, intent(visit(asgi, cookie)[1], name))
    assert answer.json()["ok"], answer.text


def late(
    asgi, cookie: str, meanwhile, first: int = -1, path: str = "/ux-channel/action", name: str = "write"
) -> tuple[int, dict]:
    """A click on *name*, or "send" with a file; *meanwhile* runs while its body is on its way."""
    sent = intent(visit(asgi, cookie)[1], name)
    kind = "application/ux-channel+json"
    if name == "send":
        path, kind = "/ux-channel/upload", "application/ux-channel+upload"
        sent["files"] = [{"name": "a.txt", "size": 1}]
    body = json.dumps(sent).encode()
    if name == "send":
        body = len(body).to_bytes(4) + body + b"A"
    heads = {**ORIGIN, "host": "testserver", "x-channel": "1", "cookie": cookie, "content-type": kind, "accept": "application/ux-channel+json"}
    code, _, answer = asgi_http(asgi, path, method="POST", body=body, headers=heads, meanwhile=meanwhile, first=first)
    return code, json.loads(answer)


@pytest.mark.parametrize("name", ["write", "send"])
@pytest.mark.parametrize("first", [-1, 0], ids=["last-byte", "whole-body"])
@pytest.mark.parametrize("end", ["leave", "everywhere"])
def test_a_request_whose_sign_in_ends_before_it_is_complete_does_not_run(asgi, name, first, end):
    slow, other = signed_in(asgi), signed_in(asgi)
    code, answer = late(asgi, slow, lambda: click(asgi, slow if end == "leave" else other, end), first, name=name)
    assert (code, answer["error"]["code"], ran) == (401, "unauthorized", [])


@pytest.mark.parametrize("name", ["write", "send"])
def test_a_sign_out_of_another_browser_does_not_stop_it(asgi, name):
    slow, other = signed_in(asgi), signed_in(asgi)
    code, answer = late(asgi, slow, lambda: click(asgi, other, "leave"), name=name)
    assert code == 200 and answer["ok"] and ran == ["ann"]


def test_what_the_action_checks_itself_is_of_the_end_of_the_upload(asgi):
    late(asgi, signed_in(asgi), editors.clear, name="send")
    assert ran == []


def test_a_route_of_the_app_sees_nobody_after_the_body_not_an_older_sign_in(asgi):
    @asgi.post("/own")
    async def own(request: Request):
        before = current_user()
        await request.body()
        return [before, current_user()]

    older, newer = signed_in(asgi), signed_in(asgi)
    code, users = late(asgi, f"{older}; {newer}", lambda: click(asgi, newer, "leave"), path="/own")
    assert (code, users) == (200, ["ann", None])


def test_without_an_answer_of_the_store_nothing_runs_and_the_visitor_can_try_again(asgi, monkeypatch):
    @asgi.post("/own")
    async def own(request: Request):
        try:
            await request.body()
        except Exception:
            users.append(current_user())
            return {"the app": "caught it"}
        ran.append("own")

    users, cookie = [], signed_in(asgi)

    def broken(*_):
        raise ConnectionError("no store")

    for path in ("/ux-channel/action", "/own"):
        with monkeypatch.context() as patch:
            code, answer = late(asgi, cookie, lambda: patch.setattr(SignIns, "user", broken), path=path)
        assert (code, answer["error"]["message"], ran) == (503, "Please try again in a moment.", [])
    assert users == [None]
    assert late(asgi, cookie, lambda: None)[0] == 200 and ran == ["ann"]


@pytest.mark.parametrize("more, user", [(True, None), (False, "ann")], ids=["body-cut-off", "body-complete"])
def test_who_is_signed_in_when_the_sender_is_gone(asgi, more, user):
    users = []

    @asgi.post("/own")
    async def own(request: Request):
        messages = [await request.receive(), await request.receive()]
        assert [message["type"] for message in messages] == ["http.request", "http.disconnect"]
        users.append(current_user())

    sent = [{"type": "http.request", "body": b"{", "more_body": more}, {"type": "http.disconnect"}]

    async def receive():
        return sent.pop(0)

    async def send(message):
        pass

    heads = [(b"host", b"testserver"), (b"cookie", signed_in(asgi).encode())]
    scope = {"type": "http", "method": "POST", "path": "/own", "query_string": b"", "headers": heads}
    asyncio.run(asgi(scope, receive, send))
    assert users == [user]
