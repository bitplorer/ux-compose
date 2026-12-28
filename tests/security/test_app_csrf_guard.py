"""``app.csrf_guard`` puts Channel's cross-site check on a route of the app."""
from __future__ import annotations

import pytest
from fastapi import Depends, FastAPI
from starlette.testclient import TestClient

from ux_compose import App


def test_it_raises_without_a_channel_and_attaches_none():
    app = App.boot("Guard")
    with pytest.raises(RuntimeError, match="needs a Channel"):
        app.csrf_guard
    assert app._channel is None


def test_a_route_of_the_app_refuses_another_site():
    app = App.boot("Guard")
    asgi = FastAPI()
    app.use_channel(asgi_app=asgi)

    @asgi.post("/save", dependencies=[Depends(app.csrf_guard)])
    def save():
        return "saved"

    http = TestClient(asgi)
    own, other = {"origin": "http://testserver"}, {"origin": "http://other.example"}
    script = {"x-channel": "1"}
    assert http.post("/save", data={"a": "1"}, headers=own).status_code == 200
    assert http.post("/save", json={}, headers={**own, **script}).status_code == 200
    assert http.post("/save", json={}, headers=own).status_code == 403
    assert http.post("/save", data={"a": "1"}, headers=other).status_code == 403
    assert http.post("/save", json={}, headers={**other, **script}).status_code == 403
