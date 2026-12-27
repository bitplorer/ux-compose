"""Act as one browser visitor against a live app (ux-channel session state is per visitor).

Session-plane MorphState belongs to the verified Cap subject. A test that
writes it has to act like a browser: GET the page (the cookie mints the
visitor and the page Caps carry ``sub=``), POST with the cookie, and read
state back as that visitor.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from tests.asgi_http import asgi_get, asgi_post_json
from ux_compose import App
from ux_compose.visitor import verify
from ux_compose.wire.boot import visitor_key

CHANNEL = "application/ux-channel+json"


def boot(component: Any, name: str = "Visitor") -> tuple[Any, Any, Any]:
    """``(app, asgi, inst)`` with ``GET /`` painting *component* for the visitor."""
    app = App.boot(name, strict_caps=True)
    app.add(component)
    asgi = FastAPI()
    app.use_channel(asgi_app=asgi)
    inst = app.behavior.get(component.id)

    @asgi.get("/")
    def page():
        return HTMLResponse(str(inst.render()))

    return app, asgi, inst


def visit(asgi: Any, cookie: str | None = None) -> tuple[str, str]:
    """GET ``/``. Returns ``(cookie for the next request, page HTML)``."""
    r = asgi_get(asgi, "/", headers={"cookie": cookie} if cookie else None)
    assert r.status_code == 200, r.text[:240]
    set_cookie = r.headers.get("set-cookie")
    if set_cookie:
        cookie = set_cookie.split(";", 1)[0]
    assert cookie, "no visitor cookie"
    return cookie, r.text


def post(asgi: Any, cookie: str, body: dict) -> Any:
    """POST an Intent the way ux-channel.js does, as this visitor."""
    headers = {"content-type": CHANNEL, "accept": CHANNEL, "cookie": cookie}
    return asgi_post_json(asgi, "/ux-channel/action", {"v": "1", **body}, headers=headers)


def browser_intent(html: str, action: str, sealed: dict | None = None, typed: dict | None = None) -> dict:
    """The Intent ux-channel.js ``fireControl`` sends for *action*'s control on *html*.

    ``args`` is the control's ``data-channel-args``. ``form`` is every named
    field of its enclosing form (``collectForm``) plus the control's own
    name and value, each under the input's own name. *typed* is what the
    visitor typed into those inputs first. *sealed* picks the control.
    """
    from tests.security.test_kit_wire_fields import _controls

    ctrl = next(
        c for c in _controls(html)
        if c["action"] == action and all(c["sealed"].get(k) == v for k, v in (sealed or {}).items())
    )
    form = dict(ctrl["form"])
    for name, value in (typed or {}).items():
        assert name in form, f"{action}: no input named {name!r} in its form {sorted(form)}"
        form[name] = value
    return {"action": action, "args": ctrl["sealed"], "cap": ctrl["cap"], "form": form}


def browser_post(asgi: Any, cookie: str, action: str, sealed: dict | None = None, typed: dict | None = None) -> Any:
    """GET this visitor's page, then fire *action*'s control exactly as the browser does."""
    cookie, html = visit(asgi, cookie)
    return post(asgi, cookie, browser_intent(html, action, sealed, typed))


@contextmanager
def reading(app: Any, cookie: str) -> Iterator[str]:
    """Read state as the visitor *cookie* names (outside a request).

    Session MorphState reads through ``reading_as``. RefState is keyed by the
    verified Cap subject, so this also binds a verified Cap for *subject*,
    as Channel does around an action.
    """
    from ux_channel.host.context import ClientOps, VerifiedContext, _client_ops, _verified
    from ux_channel.host.ssr_state import reading_as

    value = cookie.split("=", 1)[-1]  # "name=value" or the bare value; a value has no "="
    subject = verify(visitor_key(app._channel), value)
    assert subject, f"cookie does not verify: {cookie!r}"
    # A Cap counts only inside the dispatch that verified it.
    dispatch = ClientOps()
    ops_token = _client_ops.set(dispatch)
    token = _verified.set((dispatch, VerifiedContext.from_claims({"action": "test.read", "sub": subject})))
    try:
        with reading_as(subject):
            yield subject
    finally:
        _verified.reset(token)
        _client_ops.reset(ops_token)
