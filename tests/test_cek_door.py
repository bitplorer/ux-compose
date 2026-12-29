"""CEK door — product default is require (cek-runtime Host via Channel).

Offline-shim does not run this module.
"""
from __future__ import annotations

import importlib.util
import inspect
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

HAS_CHANNEL = importlib.util.find_spec("ux_channel") is not None
HAS_CEK = importlib.util.find_spec("cek_host") is not None

needs_channel = pytest.mark.skipif(not HAS_CHANNEL, reason="ux-channel required")


def _cap_host(app) -> bool:
    return app._channel.registry.uses_cap_host()


def _assert_off_is_honest(app) -> None:
    """Forbidden: _cek=='off' while the Cap Host checks the Caps."""
    if app._cek == "off" and app._channel is not None:
        assert not _cap_host(app)


def test_use_cek_default_mode_is_require():
    from ux_compose.app import App

    assert inspect.signature(App.use_cek).parameters["mode"].default == "require"


@needs_channel
def test_use_cek_off_refuses_after_live_cap_host():
    """Post-boot off must refuse (or not lie): never _cek=='off' with a live Cap Host."""
    from ux_compose import App

    app = App.boot("T", strict_caps=False).use_channel()
    if app._channel is None:
        pytest.skip("Channel did not boot")
    live = _cap_host(app)
    if not live and HAS_CEK:
        app.use_cek()
        live = True
    if live:
        with pytest.raises(RuntimeError, match=r'ChannelConfig\(cek="off"\)'):
            app.use_cek(mode="off")
        assert app._cek != "off"
        assert _cap_host(app)
        _assert_off_is_honest(app)
    else:
        app.use_cek(mode="off")
        assert app._cek == "off"
        _assert_off_is_honest(app)


@needs_channel
def test_use_cek_off_does_not_autoboot_then_label_off():
    """off must not auto use_channel() into default require then label off."""
    from ux_compose import App

    app = App.boot("T", strict_caps=False)
    assert app._channel is None
    app.use_cek(mode="off")
    assert app._channel is None
    assert app._cek == "off"
    _assert_off_is_honest(app)


@needs_channel
def test_use_cek_off_ok_when_channel_booted_off():
    """Honest off: ChannelConfig(cek='off') at boot, then use_cek(off)."""
    from ux_compose import App
    from ux_channel import ChannelConfig

    app = App.boot("T", strict_caps=False)
    app.use_channel(config=ChannelConfig.development(cek="off"))
    if app._channel is None:
        pytest.skip("Channel did not boot")
    app.use_cek(mode="off")
    assert app._cek == "off"
    _assert_off_is_honest(app)
    assert not _cap_host(app)


def _channel(host, booted):
    """An App whose Channel booted with ``ChannelConfig(cek=booted)``."""
    from fastapi import FastAPI
    from ux_channel import Channel, ChannelConfig
    from ux_compose import App

    app = App.boot("T", strict_caps=False)
    config = ChannelConfig.development(cek=booted)
    if host == "headless":
        return app.use_channel(config=config)
    app._channel = Channel.boot(FastAPI(), config=config)
    return app


@needs_channel
@pytest.mark.parametrize("host", ["headless", "fastapi"])
@pytest.mark.parametrize("mode", ["require", " REQUIRE ", None, "off", "0", "false", "no"])
@pytest.mark.parametrize("booted", ["require", "off", "adapt"])
def test_every_mode_matches_the_service_that_runs_or_raises(host, booted, mode):
    app = _channel(host, booted)
    assert _cap_host(app) is (booted == "require")
    wanted = "require" if mode is None or "require" in mode.lower() else "off"
    if (wanted == "require") is (booted == "require"):
        app.use_cek(mode=mode)
        assert app._cek == wanted
    else:
        with pytest.raises(RuntimeError, match="ChannelConfig"):
            app.use_cek(mode=mode)
        assert app._cek is None
    assert _cap_host(app) is (booted == "require")
    assert app._channel.config.cek == booted


@needs_channel
@pytest.mark.parametrize("asgi", [False, True])
def test_a_channel_attached_after_off_is_checked(monkeypatch, asgi):
    from fastapi import FastAPI
    from ux_compose import App

    monkeypatch.setenv("DEBUG", "1")
    app = App.boot("T", strict_caps=False).use_cek(mode="off")
    with pytest.raises(RuntimeError, match="cannot leave Cap Host live"):
        app.use_channel(**({"asgi_app": FastAPI()} if asgi else {}))
    assert app._channel is None


@needs_channel
def test_the_last_mode_named_before_the_channel_counts():
    from ux_compose import App

    app = App.boot("T", strict_caps=False).use_cek(mode="off").use_cek(mode="require")
    assert app._cek == "require"
    assert _cap_host(app)


@needs_channel
def test_use_channel_boot_is_cek_runtime_not_classic_capservice():
    """Channel.boot (same machine as from_config) applies the adapter.

    Compose must not assume classic CapService when cek=require. A later
    use_cek does not make a second machine.
    """
    from ux_compose import App

    app = App.boot("T", strict_caps=False).use_channel()
    if app._channel is None:
        pytest.skip("Channel did not boot")
    if not HAS_CEK:
        pytest.skip("cek-host required for product Cap Host")
    assert _cap_host(app)
    channel = app._channel
    app.use_cek()
    assert app._cek == "require"
    assert app._channel is channel and _cap_host(app)


@needs_channel
def test_use_cek_default_is_require_product_cap():
    from ux_compose import App

    app = App.boot("T", strict_caps=False).use_channel()
    if HAS_CEK:
        app.use_cek()
        assert app._cek == "require"
        assert _cap_host(app)
    else:
        with pytest.raises(ImportError):
            app.use_cek()


@needs_channel
def test_cek_require_raises_or_attaches():
    from ux_compose import App

    app = App.boot("T", strict_caps=False).use_channel()
    if HAS_CEK:
        app.use_cek(mode="require")
        assert app._cek == "require"
        assert _cap_host(app)
    else:
        with pytest.raises(ImportError):
            app.use_cek(mode="require")


@needs_channel
def test_unknown_cek_mode_is_refused():
    from ux_compose import App

    app = App.boot("T", strict_caps=False).use_channel()
    for mode in ("wat", "", "adapt"):
        with pytest.raises(ValueError, match="off or require"):
            app.use_cek(mode=mode)


def test_cek_module_is_only_in_wire():
    from ux_compose.doctor import scan_isolation

    root = Path(__file__).resolve().parents[1] / "src" / "ux_compose"
    files = [p for p in root.rglob("*.py") if "wire" not in p.parts]
    diags = scan_isolation(files)
    assert diags == [], diags
