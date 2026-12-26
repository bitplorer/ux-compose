"""``build(live="auto")`` never starts an app without the Channel it could not attach (#192)."""
from __future__ import annotations

import pytest

from ux_compose import App
from ux_compose.build import build


@pytest.fixture
def shop(tmp_path):
    routes = tmp_path / "live_auto_shop" / "routes"
    routes.mkdir(parents=True)
    (routes / "index.py").write_text("class Index:\n    def render(self):\n        return '<p>shop</p>'\n", encoding="utf-8")
    return routes.parent


@pytest.mark.parametrize("door", ["use_channel", "use_cek", "use_motion"])
@pytest.mark.parametrize("host", ["asgi", "fastapi"])
def test_an_attach_error_stops_the_build(shop, host, door, monkeypatch):
    def refuse(self, **config):
        raise RuntimeError("attach refused")

    monkeypatch.setattr(App, door, refuse)
    with pytest.raises(RuntimeError, match="attach refused"):
        build(shop, name="shop", host=host, live="auto")


@pytest.mark.parametrize("host", ["asgi", "fastapi"])
def test_cek_off_is_refused_with_a_channel(shop, host):
    with pytest.raises(RuntimeError, match="cannot leave Cap Host live"):
        build(shop, name="shop", host=host, live="auto", cek="off")


def test_an_unknown_cek_value_is_refused_without_a_channel(shop):
    with pytest.raises(ValueError, match="off, adapt, or require"):
        build(shop, name="shop", host="fastapi", live="null", cek="offf")


def test_live_null_starts_without_channel(shop):
    app, _asgi, _bundle = build(shop, name="shop", host="fastapi", live="null")
    assert app._channel is None


def test_an_unknown_live_value_is_refused(shop):
    with pytest.raises(ValueError, match="unknown live 'chanel': use auto.channel.null"):
        build(shop, name="shop", host="fastapi", live="chanel")
