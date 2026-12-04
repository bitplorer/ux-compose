"""Each visitor has their own Counter: one visitor's clicks never show on another's page.

End to end over HTTP: page GET (cookie mints the visitor), click through the
Cap painted on that visitor's page, GET again. A forged cookie is a new
visitor with a fresh count, never someone else's.
"""
from __future__ import annotations

import re

from tests.security.test_visitor_identity import _boot, _click, _visit
from tests.asgi_http import asgi_get
from ux_compose.visitor import HOST_COOKIE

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
    assert forged.startswith(f"{HOST_COOKIE}=anon:")
    assert _count(asgi, forged) == 0
    assert _count(asgi, None) == 0
