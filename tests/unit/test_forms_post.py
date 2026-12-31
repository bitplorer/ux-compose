"""Every form we ship says ``method="post"``.

A form with no ``method`` is a GET form: when the browser sends it itself,
every field goes into the address, the history and the access log.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from ux_compose import bind, button, post_form

_ROOT = Path(__file__).resolve().parents[2]


def _calls(node: ast.AST, name: str) -> list[ast.Call]:
    return [n for n in ast.walk(node) if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == name]


def _constant(call: ast.Call, name: str):
    return next((k.value.value for k in call.keywords if k.arg == name and isinstance(k.value, ast.Constant)), None)


def _forms():
    for folder in ("src/ux_compose", "apps", "examples"):
        for path in sorted((_ROOT / folder).rglob("*.py")):
            for call in _calls(ast.parse(path.read_text(encoding="utf-8")), "form"):
                if not (call.args or call.keywords):  # await request.form()
                    continue
                name = path.relative_to(_ROOT).as_posix()
                yield pytest.param(name, call, id=f"{name}:{call.lineno}")


@pytest.mark.parametrize("path,call", _forms())
def test_every_form_posts_and_has_a_submit_button(path, call):
    """Read from the source, so a form that shows only in some state counts too."""
    if any(k.arg is None for k in call.keywords):
        assert path == "src/ux_compose/author.py", "write method=\"post\" in the call, so this test can see it"
        assert 'method="post"' in str(post_form(button("Go", type="submit", **bind("a.b"))))
        return
    assert _constant(call, "method") == "post", 'write method="post"'
    assert "submit" in [_constant(b, "type") for b in _calls(call, "button")], 'the main button needs type="submit"'
