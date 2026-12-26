"""Each visitor has their own Counter: one visitor's clicks never show on another's page.

End to end over HTTP: page GET (cookie mints the visitor), click through the
Cap painted on that visitor's page, GET again. A forged cookie is a new
visitor with a fresh count, never someone else's.
"""
from __future__ import annotations

import asyncio
import re

import pytest
from fastapi import WebSocket
from fastapi.responses import HTMLResponse, StreamingResponse

from tests.security.test_visitor_identity import _boot, _click, _visit
from tests.asgi_http import asgi_get
from tests.visitor_flow import boot, browser_post, visit
from ux_compose.components.counter import Counter
from ux_compose.visitor import COOKIE

_NUM = re.compile(r'class="num"[^>]*>(\d+)<')


def _count(asgi, cookie: str | None) -> int:
    r = asgi_get(asgi, "/", headers={"cookie": cookie} if cookie else None)
    assert r.status_code == 200
    m = _NUM.search(r.text)
    assert m, r.text
    return int(m.group(1))


def test_two_visitors_have_independent_counts():
    asgi = _boot()
    alice, alice_caps, _ = _visit(asgi)
    bob, bob_caps, _ = _visit(asgi)

    for _ in range(3):
        status, body = _click(asgi, alice_caps["counter.inc"], alice)
        assert status == 200 and body["ok"] is True, body
    status, body = _click(asgi, bob_caps["counter.inc"], bob)
    assert status == 200 and body["ok"] is True, body

    assert _count(asgi, alice) == 3
    assert _count(asgi, bob) == 1


def test_forged_cookie_is_a_new_visitor_with_a_fresh_count():
    asgi = _boot()
    alice, alice_caps, _ = _visit(asgi)
    _click(asgi, alice_caps["counter.inc"], alice)
    assert _count(asgi, alice) == 1

    # Alice's visitor id with a made-up signature: not Alice, a new visitor.
    forged = alice.rsplit(".", 1)[0] + ".AAAA"
    assert forged.startswith(f"{COOKIE}=anon:")
    assert _count(asgi, forged) == 0
    assert _count(asgi, None) == 0


@pytest.mark.parametrize("scope_type", ["http", "websocket"])
@pytest.mark.parametrize("page", ["plain", "streamed"])
def test_a_request_without_a_visitor_does_not_read_as_the_one_before_it(page, scope_type):
    """uvicorn can start the next request of a connection inside the task that sends the answer,
    with a copy of its context. A cookieless POST or WebSocket there reads the defaults."""
    app, asgi, inst = boot(Counter)
    cookie, _ = visit(asgi)
    assert browser_post(asgi, cookie, "counter.inc").status_code == 200
    seen, following = [], []

    @asgi.get("/streamed")
    def streamed():
        return StreamingResponse(iter([str(inst.n)]))

    @asgi.get("/plain")
    def plain():
        return HTMLResponse(str(inst.n))

    @asgi.post("/next")
    async def next_post():
        seen.append(inst.n)

    @asgi.websocket("/next")
    async def next_socket(ws: WebSocket):
        seen.append(inst.n)
        await ws.close()

    def request(path, method="GET", kind="http", headers=()):
        messages = [{"type": "http.request"} if kind == "http" else {"type": "websocket.connect"}]

        async def receive():
            if not messages:  # the client stays connected
                await asyncio.Event().wait()
            return messages.pop()

        async def send(message):
            if path == "/next":
                return
            if message["type"] == "http.response.body":
                seen.append(message.get("body", b""))
                if not message.get("more_body"):
                    following.append(asyncio.create_task(request("/next", "POST", scope_type)))

        scope = {
            "type": kind, "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "path": path,
            "scheme": "http" if kind == "http" else "ws", "raw_path": path.encode(), "root_path": "",
            "query_string": b"", "headers": list(headers), "client": ("127.0.0.1", 1), "server": ("app", 80),
            "subprotocols": [],
        }
        return asgi(scope, receive, send)

    async def main():
        await request(f"/{page}", headers=[(b"cookie", cookie.encode())])
        await following[0]

    asyncio.run(main())
    assert b"".join(seen[:-1]) == b"1"  # the visitor's own page
    assert seen[-1] == 0
