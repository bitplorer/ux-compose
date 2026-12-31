"""Hard-deps floor: pins, extras, fail-loud doors. Isolation: no ux_channel."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

SPECIALISTS = {
    "ux-dom": '"ux-dom @ git+https://github.com/bitplorer/ux-dom.git@{}"',
    "ux-channel": '"ux-channel[asgi] @ git+https://github.com/bitplorer/ux-channel.git@{}#subdirectory=python"',
    "ux-behavior": '"ux-behavior @ git+https://github.com/bitplorer/ux-behavior.git@{}"',
    "ux-motion": '"ux-motion @ git+https://github.com/bitplorer/ux-motion.git@{}"',
}


def _pins(pyproject: str) -> dict[str, str]:
    """name -> commit. Each specialist has one line, from its own repository, with a full commit."""
    pins = {}
    for name, line in SPECIALISTS.items():
        found = re.findall(re.escape(line).replace(r"\{\}", "([0-9a-f]{40})"), pyproject)
        assert len(found) == 1 == pyproject.count(f"/{name}.git"), name
        pins[name] = found[0]
    return pins


def test_pyproject_requires_314_and_pins_specialists():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'requires-python = ">=3.14"' in text
    assert _pins(text)
    assert "cek-host>=0.2.0" in text
    assert "cek-surface>=0.2.0" in text


def test_the_pins_stand_in_pyproject_only():
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    scaffold = (ROOT / "src" / "ux_compose" / "scaffold.py").read_text(encoding="utf-8")
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    docs = [ROOT / "README.md", ROOT / "AGENTS.md", ROOT / "CONTRIBUTING.md", *(ROOT / "docs").rglob("*.md")]
    texts = [makefile, scaffold, ci, *(doc.read_text(encoding="utf-8") for doc in docs if doc.parent.name != "plans")]
    for commit in _pins((ROOT / "pyproject.toml").read_text(encoding="utf-8")).values():
        assert not [text for text in texts if commit[:7] in text], commit
    assert "cek-host>=0.2.0" in scaffold
    assert "cek-surface>=0.2.0" in scaffold
    assert 'COMPOSE_GIT = "https://github.com/bitplorer/ux-compose.git"' in scaffold
    assert not list((ROOT / "apps").glob("*/requirements.txt"))
    assert '-e ".[dev]"' in makefile
    assert 'python-version: "3.14"' in ci
    assert "3.12" not in ci
    assert 'uv pip install --python "$venv" --exclude-newer "$UV_EXCLUDE_NEWER"' in ci
    assert '-e ".[dev]"' in ci
    assert "$(PY314) -m uvicorn apps.pulse.server:app --reset-contextvars" in makefile


def test_a_new_app_gets_the_pins_of_this_checkout(tmp_path):
    """Its requirements.txt names a ux-compose commit, and that one has the same pins."""
    from ux_compose.scaffold import create_app

    req = (create_app(tmp_path / "app") / "requirements.txt").read_text(encoding="utf-8")
    compose = [ln for ln in req.splitlines() if ln.startswith("ux-compose")]
    assert len(compose) == 1, req
    pinned = re.fullmatch(
        r"ux-compose\[serve\] @ git\+https://github\.com/bitplorer/ux-compose\.git@([0-9a-f]{40})",
        compose[0],
    )
    assert pinned, compose
    theirs = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{pinned.group(1)}:pyproject.toml"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert _pins(theirs) == _pins((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

def test_probe_exposes_incomplete_stack_messages():
    from ux_compose.dx.probe import ProbeResult

    assert hasattr(ProbeResult, "incomplete_stack_messages")
    assert not hasattr(ProbeResult, "unlock_messages")


def test_has_dom_is_constant_true():
    from ux_compose import HAS_DOM
    from ux_compose.dom import require_dom

    assert HAS_DOM is True
    require_dom()


def test_helpers_use_specialist_facades_not_parallel_shims():
    import ux_compose.helpers as helpers
    import inspect

    src = inspect.getsource(helpers)
    assert "html_escape" not in src
    assert "html_attrs" not in src
    assert "_HAS_BEHAVIOR" not in src
    # Serialize is ux-dom's, behind the one HTML sink contract (dom.html_text).
    assert "from ux_compose.dom import TrustedHtml, html_text" in src
    assert "to_html_bytes" in inspect.getsource(inspect.getmodule(helpers.html_text))
    from ux_compose.author import optional_plan

    plan = optional_plan("x", "#y", ms=10)
    assert plan is not None
    assert type(plan).__name__ in {"Scene", "Plan"} or hasattr(plan, "enter") or hasattr(plan, "ops")


def test_brand_is_document_path_not_string_shell():
    """Brand bar is Document-path brand_wrap. wrap_get_chrome stays gone."""
    import ux_compose.brand as brand_mod
    from ux_compose.brand import brand_wrap

    assert callable(brand_wrap)
    assert not hasattr(brand_mod, "wrap_get_chrome")
    src = (ROOT / "src" / "ux_compose" / "brand.py").read_text(encoding="utf-8")
    assert "wrap_get_chrome" not in src
    assert "<!DOCTYPE html>" not in src
    assert "HAS_DOM" not in src
    with pytest.raises(TypeError, match="callable Document"):
        brand_wrap(None)


def test_use_channel_fail_loud(monkeypatch):
    from ux_compose.app import App
    import ux_compose.wire.boot as boot

    def boom(*_a, **_k):
        raise ImportError("missing ux-channel")

    monkeypatch.setattr(boot, "attach_channel", boom)
    with pytest.raises(ImportError, match="ux-channel is required"):
        App.boot("T").use_channel()


def test_use_motion_fail_loud(monkeypatch):
    from ux_compose.app import App
    import ux_compose.wire.boot as boot

    def boom():
        raise ImportError("missing ux-motion")

    monkeypatch.setattr(boot, "attach_motion", boom)
    with pytest.raises(ImportError, match="ux-motion is required"):
        App.boot("T").use_motion()


def test_use_behavior_fail_loud(monkeypatch):
    from ux_compose.app import App

    import builtins

    real_import = builtins.__import__

    def fake(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "ux_behavior":
            raise ImportError("missing ux-behavior")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake)
    with pytest.raises(ImportError, match="ux-behavior is required"):
        App("T").use_behavior()


def test_attach_document_fail_loud(monkeypatch):
    from ux_compose.build import _attach_document

    import builtins

    real_import = builtins.__import__

    def fake(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "ux_dom" or name.startswith("ux_dom."):
            raise ImportError("missing ux-dom")
        return real_import(name, globals, locals, fromlist, level)

    class _App:
        def use_dom(self, document, *, author=True):
            self.document = document

    monkeypatch.setattr(builtins, "__import__", fake)
    with pytest.raises(ImportError, match="ux-dom is required"):
        _attach_document(_App(), None, use_htmx=False)
