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


def _git(folder, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", *who, *args], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def github(tmp_path, monkeypatch):
    """ux-dom.git and ux-channel.git in a folder that git takes for github.com/bitplorer/. Returns their commits:
    an old one of the branch, its head, and the one of a PR from a fork."""
    commits = {}
    for name in ("ux-dom", "ux-channel"):
        repo = tmp_path / "github" / f"{name}.git"
        repo.mkdir(parents=True)
        _git(repo, "init", "-q", "-b", "fix/one")
        for which in ("old", "head", "fork"):
            _git(repo, "commit", "-q", "--allow-empty", "-m", f"{name} {which}")
            commits[name, which] = _git(repo, "rev-parse", "HEAD")
        _git(repo, "update-ref", "refs/pull/7/head", "HEAD")
        _git(repo, "reset", "-q", "--hard", "HEAD~1")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", f"url.{(tmp_path / 'github').as_uri()}/.insteadOf")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "https://github.com/bitplorer/")
    return commits


def _run(tmp_path, text):
    (tmp_path / "needs.txt").write_text(text, encoding="utf-8")
    env = tmp_path / "env"
    done = subprocess.run(
        [sys.executable, str(SCRIPT)], cwd=tmp_path, env={**os.environ, "GITHUB_ENV": str(env)},
        capture_output=True, text=True,
    )
    return done, env.read_text(encoding="utf-8") if env.exists() else ""


def test_uv_gets_the_file(tmp_path, github):
    dom, channel = (github[name, "head"] for name in ("ux-dom", "ux-channel"))
    done, env = _run(tmp_path, f"{DOM.replace(COMMIT, dom)}\n{CHANNEL.replace(COMMIT, channel)}\n")
    assert done.returncode == 0, done.stderr
    assert env == f"UV_OVERRIDE={(tmp_path / 'needs.txt').resolve()}\n"


@pytest.mark.parametrize("which", ["fork", "old"])
def test_only_the_head_of_a_branch_is_taken(tmp_path, github, which):
    line = CHANNEL.replace(COMMIT, github["ux-channel", which])
    done, env = _run(tmp_path, f"{DOM.replace(COMMIT, github['ux-dom', 'head'])}\n{line}\n")
    assert done.returncode == 1 and line in done.stderr and "ux-dom" not in done.stderr
    assert env == ""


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
