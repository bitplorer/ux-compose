"""A page answers GET and HEAD, also when a route on its path takes other methods. Both hosts agree."""
from __future__ import annotations

import pytest
from starlette.responses import PlainTextResponse
from starlette.testclient import TestClient
from ux_dom import Csp, Document

from ux_compose.build import build

PAGE = "from ux_compose import Component\n\nclass Login(Component):\n    def render(self):\n        return '<p>page</p>'\n"
STREAM = """\
from ux_compose import Component

class Ticks(Component):
    def render(self):
        def ticks():
            while True:
                yield "<p>tick</p>"
        return ticks()
"""
METHODS = "GET HEAD POST PUT OPTIONS".split()


@pytest.fixture(params=[("fastapi", "null"), ("fastapi", "auto"), ("asgi", "null"), ("asgi", "auto")], ids="-".join)
def site(request, tmp_path, monkeypatch):
    for name in ("REDIS_URL", "UX_BEHAVIOR_SECRET", "UXCOMPOSE_STATE_STORE", "DEBUG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    routes = tmp_path / "methods_shop" / "routes"
    routes.mkdir(parents=True)
    (routes / "login.py").write_text(PAGE, encoding="utf-8")
    (routes / "ticks.py").write_text(STREAM, encoding="utf-8")
    host, live = request.param
    document = Document(head=[], body=[], ensure_csrf_token=False).use(Csp.prod())
    return build(routes.parent, name="shop", host=host, live=live, document=document)


def endpoint(name):
    async def answer(request):
        return PlainTextResponse(name)

    return answer


def seen(asgi, path):
    """method -> (status, the methods in Allow)"""
    http = TestClient(asgi)
    answers = {method: http.request(method, path) for method in METHODS}
    for method, answer in answers.items():
        assert "'nonce-" in answer.headers["content-security-policy"], method
    return {m: (r.status_code, r.headers.get("allow", "")) for m, r in answers.items()}


def test_a_page_alone(site):
    no = (405, "GET, HEAD")
    assert seen(site.asgi, "/login") == {"GET": (200, ""), "HEAD": (200, ""), "POST": no, "PUT": no, "OPTIONS": no}


@pytest.mark.parametrize("path", ["/login", "/{name}"])
@pytest.mark.parametrize("order", [("POST", "PUT"), ("PUT", "POST")])
def test_a_page_and_routes_with_other_methods(site, path, order):
    for method in order:
        site.asgi.add_route(path, endpoint(method), methods=[method])
    assert seen(site.asgi, "/login") == {
        "GET": (200, ""), "HEAD": (200, ""), "POST": (200, ""), "PUT": (200, ""),
        "OPTIONS": (405, "GET, HEAD, POST, PUT"),
    }
    http = TestClient(site.asgi)
    assert "<p>page</p>" in http.get("/login").text
    assert http.post("/login").text == "POST"


def test_a_path_without_a_page(site):
    site.asgi.add_route("/{name}", endpoint("POST"), methods=["POST"])
    no = (405, "POST")
    assert seen(site.asgi, "/other") == {"GET": no, "HEAD": no, "POST": (200, ""), "PUT": no, "OPTIONS": no}
    assert {status for status, _ in seen(site.asgi, "/no/where").values()} == {404}


def test_head_of_a_stream_without_an_end(site):
    answer = TestClient(site.asgi).head("/ticks")
    assert (answer.status_code, answer.headers["content-type"], answer.content) == (200, "text/html; charset=utf-8", b"")


def test_the_cross_site_check_of_a_route_stays(site):
    if site.app._channel is None:
        pytest.skip("needs a Channel")

    async def save(request):
        site.app.csrf_guard(request)
        return PlainTextResponse("saved")

    site.asgi.add_route("/login", save, methods=["POST"])
    with TestClient(site.asgi, base_url="http://shop.example") as http:
        assert http.get("/login").status_code == 200
        assert http.post("/login", headers={"origin": "https://other.example"}).status_code == 403
        assert http.post("/login", headers={"origin": "http://shop.example", "x-channel": "1"}).text == "saved"