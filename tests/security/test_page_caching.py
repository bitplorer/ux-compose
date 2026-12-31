"""No shared cache may give the page of one visitor to another."""
from __future__ import annotations

import pytest
from starlette.responses import HTMLResponse, JSONResponse, StreamingResponse
from starlette.testclient import TestClient

from tests.visitor_flow import CHANNEL, browser_intent
from ux_compose.build import build
from ux_compose.visitor import current_subject

UNIT = """\
from ux_compose import Component, MorphState, action, bind, button, div, sign_in


class Index(Component):
    id = "note"
    text = MorphState("empty")

    def render(self):
        return div(
            self.text,
            button("Write", **bind(self.write)),
            button("In", **bind(self.enter)),
            id=self.id,
        )

    @action(caps=())
    def write(self):
        self.text = "mine"

    @action(caps=())
    def enter(self):
        return sign_in(7)
"""


@pytest.fixture(params=["asgi", "fastapi"])
def browser(request, tmp_path, monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    routes = tmp_path / "caching_shop" / "routes"
    routes.mkdir(parents=True)
    (routes / "index.py").write_text(UNIT, encoding="utf-8")
    app = build(routes.parent, name="shop", host=request.param)
    asgi = app.asgi
    note = app.behavior.get("note")

    def html(**headers):
        return HTMLResponse(f"<p>{note.text}</p>", headers=headers)

    answers = {
        "/state": lambda request: html(),
        "/capitals": lambda request: html(**{"content-type": "Text/HTML; charset=utf-8"}),
        "/own": lambda request: html(**{"cache-control": "public, max-age=60"}),
        "/own-button": lambda request: HTMLResponse(str(note.render()), headers={"cache-control": "public, max-age=60"}),
        "/stream": lambda request: StreamingResponse(iter(["<p>", note.text]), media_type="text/html"),
        "/json": lambda request: JSONResponse({"text": note.text}),
        "/who": lambda request: JSONResponse({"new": current_subject() is not None}),
    }
    for path, answer in answers.items():
        asgi.add_route(path, answer)
    return TestClient(asgi)


def _act(browser, name):
    intent = {"v": "1", **browser_intent(browser.get("/").text, f"note.{name}")}
    done = browser.post("/ux-channel/action", json=intent, headers={"accept": CHANNEL, "x-channel": "1"})
    assert done.status_code == 200, done.text


def _caching(browser, *paths):
    return [browser.get(path).headers.get("cache-control") for path in paths]


def test_a_page_with_state_and_no_button_is_for_one_visitor(browser):
    _act(browser, "write")
    assert browser.get("/state").text == "<p>mine</p>"
    assert _caching(browser, "/state", "/capitals") == ["private, no-cache"] * 2


def test_a_page_with_a_button_or_a_stream_is_not_stored(browser):
    assert _caching(browser, "/", "/own-button", "/stream") == ["private, no-store"] * 3


def test_a_page_of_a_signed_in_user_is_not_stored(browser):
    _act(browser, "enter")
    assert _caching(browser, "/state", "/", "/own") == ["no-store", "private, no-store", "public, max-age=60"]


def test_the_apps_own_header_and_an_answer_that_is_no_page_stay(browser):
    browser.get("/")
    assert _caching(browser, "/own", "/json") == ["public, max-age=60", None]


@pytest.mark.parametrize(("path", "first", "then"), [
    ("/own", "private, no-store", "public, max-age=60"),
    ("/who", "private, no-cache", None),
])
def test_an_answer_that_brings_a_visitor_its_cookie_is_for_that_visitor(browser, path, first, then):
    answer = browser.get(path)
    assert "uxc_visitor" in answer.headers["set-cookie"]
    assert answer.headers.get_list("cache-control") == [first]
    answer = browser.get(path)
    assert "set-cookie" not in answer.headers
    assert answer.headers.get("cache-control") == then
