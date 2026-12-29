"""Security / pen-style: Isolation Law + input cleaning patterns."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def test_cold_import_does_not_require_channel():
    # Importing package must not force ux_channel
    import importlib

    mod = importlib.import_module("ux_compose")
    assert hasattr(mod, "App")


def test_hmr_path_not_open_redirect():
    from ux_compose.hmr import HMR_PATH

    assert HMR_PATH.startswith("/")
    assert "://" not in HMR_PATH
