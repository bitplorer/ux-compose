"""A new visitor cookie is not a new rate limit (#206)."""
from __future__ import annotations

import pytest
from fastapi.responses import JSONResponse
from starlette.authentication import AuthCredentials, AuthenticationBackend, SimpleUser
from starlette.middleware.authentication import AuthenticationMiddleware
from ux_channel.security import rate_limiter

from tests.asgi_http import asgi_get, asgi_post_json
from tests.visitor_flow import boot, browser_intent, post, visit
from ux_compose import Component, action, button
from ux_compose.helpers import bind, update_with

LIMIT = 2
MINE, OTHER = ("192.0.2.1", 1), ("192.0.2.2", 1)


class Bell(Component):
    id = "bell"

    def render(self):
        return button("Ring", id=self.id, **bind(self.ring))

    @action(caps=())
    def ring(self):
        return update_with(self)


class HeaderAuth(AuthenticationBackend):
    async def authenticate(self, conn):
        name = conn.headers.get("x-user")
        return (AuthCredentials(["authenticated"]), SimpleUser(name)) if name else None


@pytest.fixture
def bell():
    app, asgi, _inst = boot(Bell)
    asgi.add_middleware(AuthenticationMiddleware, backend=HeaderAuth())
    # A refill this slow never matters to a test, however long it runs.
    registry = app._channel.registry
    registry.action_limiter = rate_limiter(registry, "test", rate_per_minute=0.001, burst=LIMIT)

    @asgi.api_route("/act", methods=["GET", "POST"])
    async def act():
        result = await app.submit_intent_async("bell.ring", mint=True)
        return JSONResponse({"code": None if result.ok else result.error.code})

    return asgi


def _act(asgi, client, **headers):
    return asgi_get(asgi, "/act", client=client, headers=headers).json()["code"]


def test_a_new_page_before_every_call_is_refused_at_the_limit(bell):
    statuses = []
    for _ in range(LIMIT + 1):
        cookie, html = visit(bell)  # no cookie sent: a new visitor
        statuses.append(post(bell, cookie, browser_intent(html, "bell.ring")).status_code)
    assert statuses == [200] * LIMIT + [429]


def test_a_new_visitor_per_in_process_call_is_refused_at_the_limit(bell):
    assert [_act(bell, MINE) for _ in range(LIMIT + 1)] == [None] * LIMIT + ["rate_limited"]
    assert _act(bell, OTHER) is None  # another address has its own limit


def test_an_in_process_call_without_a_visitor_is_refused_at_the_limit(bell):
    # A POST without a cookie has no visitor at all.
    codes = [asgi_post_json(bell, "/act", {}, client=MINE).json()["code"] for _ in range(LIMIT + 1)]
    assert codes == [None] * LIMIT + ["rate_limited"]


def test_signed_in_users_behind_one_address_each_have_their_own_limit(bell):
    for user in ("ann", "bob"):
        codes = [_act(bell, MINE, **{"x-user": user}) for _ in range(LIMIT + 1)]
        assert codes == [None] * LIMIT + ["rate_limited"]
    headers = {"content-type": "application/ux-channel+json", "accept": "application/ux-channel+json"}
    statuses = []
    for user in ("cid", "cid", "cid", "dan"):  # the same through Channel's own route
        page = asgi_get(bell, "/", headers={"x-user": user})
        body = {"v": "1", **browser_intent(page.text, "bell.ring")}
        statuses.append(
            asgi_post_json(bell, "/ux-channel/action", body, headers={**headers, "x-user": user}).status_code
        )
    assert statuses == [200, 200, 429, 200]


def test_a_call_outside_a_request_is_limited_too():
    app, _asgi, _inst = boot(Bell)
    registry = app._channel.registry
    registry.action_limiter = rate_limiter(registry, "test", rate_per_minute=0.001, burst=LIMIT)
    results = [app.submit_intent("bell.ring", mint=True) for _ in range(LIMIT + 1)]
    assert [r.ok for r in results] == [True] * LIMIT + [False]
    assert results[-1].error.code == "rate_limited"
