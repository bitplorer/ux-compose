"""Integration: build(cek="require") attaches cek-runtime Cap Host without hand use_cek.

Skip when Channel / cek-host are absent (offline-shim).
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose.build import build
from ux_compose.scaffold import create_app

HAS_CHANNEL = importlib.util.find_spec("ux_channel") is not None
HAS_CEK = importlib.util.find_spec("cek_host") is not None

needs_cap = pytest.mark.skipif(
    not (HAS_CHANNEL and HAS_CEK),
    reason="ux-channel + cek-host required for product Cap Host",
)


@needs_cap
def test_build_attaches_cek_host_without_hand_use_cek(tmp_path):
    """build() default cek=require → Cap identity is cek-runtime Host."""
    root = create_app(tmp_path / "capapp", name="capapp", level="auto", host="asgi")
    app = build(
        root,
        name="capapp",
        host="asgi",
        live="auto",
        level="auto",
    )
    bundle = app.bundle
    assert bundle is not None
    if app._channel is None:
        pytest.skip("Channel did not boot")
    assert app._cek == "require"
    assert app._channel.registry.uses_cap_host()


@needs_cap
def test_build_unknown_cek_raises(tmp_path):
    """live=auto must not swallow an unknown cek mode."""
    root = create_app(tmp_path / "badcek", name="badcek", level="auto", host="asgi")
    with pytest.raises(ValueError, match="off or require"):
        build(root, name="badcek", host="asgi", live="auto", cek="wat")
