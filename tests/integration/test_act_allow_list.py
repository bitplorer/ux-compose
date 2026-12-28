"""Host /act doors dispatch only public actions; capped names never fall through.

Anonymous POST of a capped action that is not in MINT/REFUSE must be refused
and must not change state, even with a Channel attached.
"""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
from starlette.testclient import TestClient

from tests import visitor_flow
from ux_compose import Component, MorphState, action
from ux_compose.visitor import HOST_COOKIE

# What a browser sends with a form, also an empty one, from a page of the same site.
FORM = {"content-type": "application/x-www-form-urlencoded"}
OWN = {**FORM, "origin": "http://testserver"}
OWN_TLS = {**FORM, "origin": "https://testserver"}


class Vault(Component):
    id = "vault"
    wiped = False
    peeks = 0

    def render(self):
        return '<div id="vault"></div>'

    @action(caps=("vault.wipe",))
    def wipe(self):
        self.wiped = True

    @action(caps=("vault.close",))
    def close_quarter(self):
        self.wiped = True

    @action(caps=("vault.pay",))
    def checkout(self):
        self.wiped = True

    @action(caps=())
    def peek(self):
        self.peeks = int(self.peeks or 0) + 1


class Tally(Component):
    id = "tally"
    n = MorphState(0)

    def render(self):
        return '<div id="tally"></div>'

    who = MorphState("")

    @action(caps=())
    def bump(self):
        self.n = int(self.n or 0) + 1

    @action(caps=())
    def sign(self, name: str = ""):
        self.who = name


def _per_visitor(ux, asgi, path):
    """A public action through the door writes only the posting visitor's state."""
    ux.add(Tally)
    inst = ux.behavior.get("tally")
    counts = {}
    for name, clicks in (("alice", 2), ("bob", 1)):
        # https: the jar sends the Secure __Host- cookie back. The page GET mints it.
        browser = TestClient(asgi, base_url="https://testserver", headers=OWN_TLS)
        assert browser.get("/").status_code == 200
        for _ in range(clicks):
            r = browser.post(f"{path}/tally.bump", data={})
            assert r.status_code == 200, r.text[:300]
        # A posted field called "name" must reach the action, not the door helper.
        r = browser.post(f"{path}/tally.sign", data={"name": name})
        assert r.status_code == 200 and "multiple values" not in r.text, r.text[:300]
        cookie = browser.cookies.get(HOST_COOKIE)
        assert cookie, f"{name} got no visitor cookie"
        with visitor_flow.reading(ux, cookie):
            counts[name] = (inst.n, inst.who)
    assert counts == {"alice": (2, "alice"), "bob": (1, "bob")}


def _check(ux, asgi, path):
    ux.add(Vault)
    c = TestClient(asgi, headers=OWN)
    inst = ux.behavior.get("vault")
    c.post(f"{path}/vault.wipe", data={})
    assert inst.wiped is False, "capped action ran from an anonymous POST"
    c.post(f"{path}/vault.peek", data={})
    assert inst.peeks == 1, "public action must still dispatch"


def test_studio_act_refuses_capped_fall_through():
    from apps.atelier_studio import server

    from apps.atelier_studio.server import _is_public_action  # noqa: F401  (allow-list helper)

    _check(server.UX, server.asgi, "/act")


def test_pulseboard_act_refuses_capped_fall_through():
    from apps.pulseboard.app import main
    from apps.pulseboard.server import _is_public_action, attach_doors  # noqa: F401

    ux, asgi, _ = main()
    asgi = attach_doors(asgi, ux)
    _check(ux, asgi, "/act")


def test_pulse_action_refuses_capped_fall_through():
    from apps.pulse.server import _is_public_action, build  # noqa: F401

    ux, asgi, _ = build()
    _check(ux, asgi, "/action")


def test_pulseboard_close_quarter_suffix_does_not_auto_mint():
    """Only the exact desk_close.close_quarter is host-minted, not *close_quarter."""
    from apps.pulseboard.app import main
    from apps.pulseboard.server import attach_doors

    ux, asgi, _ = main()
    asgi = attach_doors(asgi, ux)
    ux.add(Vault)
    TestClient(asgi, headers=OWN).post("/act/vault.close_quarter", data={})
    assert ux.behavior.get("vault").wiped is False


def test_pulse_checkout_suffix_does_not_auto_mint():
    """Only the exact shop.checkout is host-minted, not *checkout."""
    from apps.pulse.server import build

    ux, asgi, _ = build()
    ux.add(Vault)
    TestClient(asgi, headers=OWN).post("/action/vault.checkout", data={})
    assert ux.behavior.get("vault").wiped is False


def test_shop_act_refuses_capped_fall_through():
    from apps.atelier_shop import server

    _check(server.UX, server.asgi, "/act")


def test_studio_act_runs_public_action_as_its_visitor():
    from apps.atelier_studio import server

    _per_visitor(server.UX, server.asgi, "/act")


def test_shop_act_runs_public_action_as_its_visitor():
    from apps.atelier_shop import server

    _per_visitor(server.UX, server.asgi, "/act")


def test_pulseboard_act_runs_public_action_as_its_visitor():
    from apps.pulseboard.app import main
    from apps.pulseboard.server import attach_doors

    ux, asgi, _ = main()
    _per_visitor(ux, attach_doors(asgi, ux), "/act")


def test_pulse_action_runs_public_action_as_its_visitor():
    from apps.pulse.server import build

    ux, asgi, _ = build()
    _per_visitor(ux, asgi, "/action")


def _doors():
    from apps.atelier_shop import server as shop
    from apps.atelier_studio import server as studio
    from apps.pulse import server as pulse
    from apps.pulseboard import server as board

    return {
        "shop": (shop.UX, shop.asgi, "/act"),
        "studio": (studio.UX, studio.asgi, "/act"),
        "pulse": (pulse.UX, pulse.asgi, "/action"),
        "pulseboard act": (board.UX, board.app, "/act"),
        "pulseboard action": (board.UX, board.app, "/action"),
    }


@pytest.mark.parametrize("door", ["shop", "studio", "pulse", "pulseboard act", "pulseboard action"])
def test_a_door_refuses_another_site(door):
    """The visitor's cookie is there, the page that posts is not ours: nothing runs."""
    ux, asgi, path = _doors()[door]
    ux.add(Vault)
    inst = ux.behavior.get("vault")
    inst.peeks = 0
    browser = TestClient(asgi, base_url="https://testserver")
    assert browser.get("/").status_code == 200
    for other in (
        {**FORM, "origin": "https://other.example"},
        {**FORM, "origin": "https://shop.testserver"},
        {**FORM, "origin": "https://testserver:8443", "sec-fetch-site": "same-site"},
        {**FORM, "origin": "null"},
        FORM,
    ):
        assert browser.post(f"{path}/vault.peek", content="", headers=other).status_code == 403, other
    assert inst.peeks == 0
    assert browser.post(f"{path}/vault.peek", content="", headers=OWN_TLS).status_code == 200
    assert inst.peeks == 1


def test_cookieless_post_mints_no_visitor_and_writes_nothing():
    """A POST without a cookie must not plant an anonymous session (CSRF swap)."""
    from apps.atelier_studio import server

    server.UX.add(Tally)
    browser = TestClient(server.asgi, base_url="https://testserver", headers=OWN_TLS)
    r = browser.post("/act/tally.sign", data={"name": "attacker"})
    assert "set-cookie" not in r.headers, r.headers
    assert not browser.cookies
    # No subject: Channel refuses the per-visitor write (the door still repaints).
    assert server.UX.behavior.get("tally").who == ""


def test_studio_act_refuses_the_house_chat_reply():
    """``chat.peer_done`` writes the shared room, so a visitor's /act POST must not run it."""
    from apps.atelier_studio import server

    chat = server.UX.behavior.get("chat")
    before = tuple(chat.lines)
    browser = TestClient(server.asgi, base_url="https://testserver", headers=OWN_TLS)
    assert browser.get("/").status_code == 200
    for _ in range(3):
        browser.post("/act/chat.peer_done", data={})
    assert tuple(chat.lines) == before


def test_shop_has_no_mint_anything_intent_door():
    """A JSON door that minted a Cap for any posted name ran capped actions anonymously."""
    from apps.atelier_shop import server

    server.UX.add(Vault)
    r = TestClient(server.asgi).post("/intent/vault.wipe", json={"mint": True})
    assert r.status_code in (404, 405), r.text[:300]
    assert server.UX.behavior.get("vault").wiped is False
