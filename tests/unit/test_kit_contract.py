"""What the kit promises: its Caps, its removed names, and what its modules import."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from ux_behavior import AuthorityError
from ux_compose import App
from ux_compose.helpers import _serialize_tree

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "ux_compose"
DOCS = ROOT / "docs"
COMP = SRC / "components"


def _caps(stem: str, fn: str) -> tuple[str, ...]:
    tree = ast.parse((COMP / f"{stem}.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == fn:
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call):
                    for kw in dec.keywords:
                        if kw.arg == "caps":
                            return tuple(ast.literal_eval(kw.value))
    raise AssertionError(f"{stem}.{fn} not found")


def _runtime_caps(stem: str, fn: str) -> tuple[str, ...]:
    import importlib
    import inspect

    from ux_compose import Component

    mod = importlib.import_module(f"ux_compose.components.{stem}")
    for _, cls in inspect.getmembers(mod, inspect.isclass):
        if cls.__module__ == mod.__name__ and issubclass(cls, Component) and fn in vars(cls):
            return tuple(getattr(vars(cls)[fn], "_ux_behavior_caps", ()) or ())
    raise AssertionError(f"{stem}.{fn} not found")


def test_liveorder_place_needs_its_cap():
    from examples.live_caps import LiveOrder

    app = App.boot("ExampleCaps")
    app.add(LiveOrder)
    with pytest.raises(AuthorityError):
        app.dispatch("liveorder.place")
    assert _caps("liveorder", "place") == ("orders.place",)


def test_login_logout_is_capped_like_other_sign_outs():
    assert _caps("login", "logout") == _caps("usermenu", "sign_out") == ("auth.logout",)


@pytest.mark.parametrize(
    "stem,fn,cap",
    [
        ("stockbadge", "sell", "stock.adjust"),
        ("stockbadge", "restock", "stock.adjust"),
        ("signupform", "submit", "account.create"),
        ("comments", "post", "comments.post"),
        ("chat", "send", "chat.send"),
        ("chat", "peer_done", "chat.peer"),  # writes the shared room
    ],
)
def test_server_state_and_user_content_actions_are_gated(stem, fn, cap):
    assert _runtime_caps(stem, fn) == (cap,)


def test_optimisticlist_rollback_stays_local():
    # rollback only drops this instance's pending "…" lines; no server write.
    assert _runtime_caps("optimisticlist", "rollback") == ()


def test_stepper_finish_cap_is_stepper_finish():
    from ux_compose.components.stepper import Stepper

    caps = tuple(getattr(Stepper.finish, "_ux_behavior_caps", ()) or getattr(Stepper.finish, "_ux_caps", ()) or ())
    assert caps == ("stepper.finish",)
    assert "flow.finish" not in caps


def test_kit_render_slots_backcompat():  # GUARD
    from ux_compose.components import Badge

    assert "Alpha" in _serialize_tree(Badge().render(items=(("a", "Alpha"),), shell=False))


def test_every_catalog_pattern_renders_without_placeholder():  # GUARD
    from examples.catalog import all_components

    for cls in all_components():
        assert "data-ux-placeholder" not in cls().__render__(), cls.__name__


def test_kit_synonyms_are_gone():
    import ux_compose.components as components
    import ux_compose.components.sheet as sheet
    from ux_compose.cli import registry
    from ux_compose.components.overlay import KIND_EDGE

    assert not hasattr(components, "Drawer") and "Drawer" not in components.__all__
    assert not hasattr(sheet, "Drawer")
    assert not (SRC / "components" / "drawer.py").exists()
    assert "drawer" not in registry.CATALOG and "drawer" not in KIND_EDGE
    assert not hasattr(registry, "ALIASES")
    with pytest.raises(KeyError):
        registry.resolve("treeview")


def test_command_does_not_import_overlay_chrome():
    src = (COMP / "command.py").read_text(encoding="utf-8")
    assert "from ux_compose.components.overlay" not in src
    assert "overlay_chrome" not in src
    assert "def _chrome" not in src
    overlay = (COMP / "overlay.py").read_text(encoding="utf-8")
    doc = overlay.split('"""', 2)[1]
    assert "Command take ids" not in doc
    assert "does not import this" in doc
    arch = (DOCS / "ARCHITECTURE.md").read_text(encoding="utf-8")
    assert "`components/command.py` owns local" in arch
    assert "must not import" in arch
