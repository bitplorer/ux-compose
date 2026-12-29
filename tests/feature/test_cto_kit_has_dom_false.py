"""CTO gate: a kit component's render() is DOM-only.

Isolation: this file never imports ux_channel. No Cap kernel edits.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose.cli.registry import CATALOG

from tests.feature.morph import (
    KERNEL_SSOT_ID,
    SHELL_BRAND,
    SHELL_ROOT_ID,
    first_id,
)


def _load_kit(stem: str):
    return importlib.import_module(f"ux_compose.components.{stem}")


def _cls(mod, stem: str):
    return getattr(mod, CATALOG[stem]["name"])


def _assert_kit_fragment(html: str, *, target_id: str) -> None:
    blob = html or ""
    lower = blob.lower()
    assert first_id(blob) == target_id, blob[:400]
    assert SHELL_ROOT_ID not in blob
    assert SHELL_BRAND not in blob
    assert KERNEL_SSOT_ID not in blob
    assert "<html" not in lower
    assert "<head" not in lower
    assert "<body" not in lower
    assert "<!doctype" not in lower
    assert "stylesheet" not in lower


def _serialize(tree) -> str:
    from ux_compose.helpers import _serialize_tree

    if isinstance(tree, str):
        return tree
    return _serialize_tree(tree)


def test_catalog_has_no_html_fallback():
    for stem, meta in CATALOG.items():
        assert not meta.get("html_fallback"), stem


def test_kits_render_dom_trees_as_fragments():
    for stem in ("login", "toast", "actionsheet", "contextmenu", "typeahead", "pullrefresh", "tabs"):
        mod = _load_kit(stem)
        tree = _cls(mod, stem)().render()
        assert not isinstance(tree, str), stem
        html = _serialize(tree)
        _assert_kit_fragment(html, target_id=stem)
