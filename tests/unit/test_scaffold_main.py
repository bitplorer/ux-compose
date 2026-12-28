"""`python app.py` in a fresh create-app runs clean on a live (level 2) app."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

SRC = Path(__file__).resolve().parents[2] / "src"


def test_live_scaffold_main_prints_no_dispatch_error(tmp_path):
    from ux_compose.scaffold import create_app

    root = create_app(tmp_path / "app")
    env = {
        **os.environ,
        "UX_CHANNEL_SECRET": "only-for-tests-0123456789-abcdefghijklmnop",
        "PYTHONPATH": os.pathsep.join([str(SRC), os.environ.get("PYTHONPATH", "")]),
    }
    out = subprocess.run(
        [sys.executable, "app.py"], cwd=root, env=env, capture_output=True, text=True, timeout=120
    )
    text = out.stdout + out.stderr
    assert out.returncode == 0, text[-2000:]
    assert "Level: 2" in text or "Level: 3" in text, text[-2000:]  # live channel attached
    # A bare dispatch has no visitor; a live app must not demo one.
    assert "dispatch:" not in text and "per visitor" not in text, text[-2000:]
