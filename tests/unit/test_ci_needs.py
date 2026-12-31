"""``ci/needs.py`` takes only the five ux libraries, each at a full commit of its own repository."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "ci" / "needs.py"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
DOM = f"ux-dom @ git+https://github.com/bitplorer/ux-dom.git@{COMMIT}"
CHANNEL = f"ux-channel[asgi] @ git+https://github.com/bitplorer/ux-channel.git@{COMMIT}#subdirectory=python"


def _run(tmp_path, text):
    (tmp_path / "needs.txt").write_text(text, encoding="utf-8")
    env = tmp_path / "env"
    done = subprocess.run(
        [sys.executable, str(SCRIPT)], cwd=tmp_path, env={**os.environ, "GITHUB_ENV": str(env)},
        capture_output=True, text=True,
    )
    return done, env.read_text(encoding="utf-8") if env.exists() else ""


def test_uv_gets_the_file(tmp_path):
    done, env = _run(tmp_path, f"{DOM}\n{CHANNEL}\n")
    assert done.returncode == 0, done.stderr
    assert env == f"UV_OVERRIDE={(tmp_path / 'needs.txt').resolve()}\n"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "ux-dom==1.0",
        "ux-dom @ https://example.org/ux_dom-1.0-py3-none-any.whl",
        DOM.replace("bitplorer", "someone"),
        DOM.replace("ux-dom.git", "ux-motion.git"),
        DOM.replace(COMMIT, "main"),
        DOM.replace(COMMIT, COMMIT[:7]),
        DOM.replace("ux-dom", "requests"),
        CHANNEL.replace("[asgi]", ""),
        f"{DOM}\n--index-url https://example.org/simple",
        f"{DOM}\n-r other.txt",
    ],
)
def test_anything_else_stops_the_job(tmp_path, text):
    done, env = _run(tmp_path, text)
    assert done.returncode == 1 and "::error::needs.txt" in done.stderr
    assert env == ""
