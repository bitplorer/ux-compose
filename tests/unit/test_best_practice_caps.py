"""Best-practice Cap defaults: fail closed unless the author opts out."""
from __future__ import annotations

import pytest

from ux_behavior import AuthorityError
from ux_compose import App, Component, action

class _Vault(Component):
    id = "vault"

    def render(self):
        return '<div id="vault"></div>'

    @action(caps=("vault.wipe",))
    def wipe(self):
        return []


def test_app_default_is_strict():
    assert App().strict_caps is True
    assert App.boot("X").strict_caps is True


def test_default_app_refuses_capped_action_without_authority():
    app = App.boot("Strict")
    app.add(_Vault)
    with pytest.raises(AuthorityError):
        app.dispatch("vault.wipe")


def test_unchecked_mode_is_explicit_opt_out():
    app = App.boot("Open", strict_caps=False)
    app.add(_Vault)
    app.dispatch("vault.wipe")


def test_build_product_app_is_strict(tmp_path, monkeypatch):
    import sys

    from ux_compose.scaffold import create_app

    dest = tmp_path / "web"
    create_app(dest)
    monkeypatch.syspath_prepend(str(dest))
    for mod in ("document", "settings"):
        sys.modules.pop(mod, None)
    from document import document
    from ux_compose.build import build

    app, _asgi, _bundle = build(dest, host="auto", live="null", document=document)
    assert app.strict_caps is True
    app.add(_Vault)
    with pytest.raises(AuthorityError):
        app.dispatch("vault.wipe")


def test_scaffold_caps_are_namespace_verb(tmp_path):
    import importlib.util
    import re

    from ux_compose.scaffold import create_app

    dest = tmp_path / "web"
    create_app(dest)
    spec = importlib.util.spec_from_file_location("scaffold_hello", dest / "routes" / "hello.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    shape = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
    caps = [c for fn in vars(mod.Hello).values() for c in getattr(fn, "_ux_behavior_caps", ()) or ()]
    assert caps == ["pulse.refresh"], caps
    assert all(shape.match(c) for c in caps)


def test_build_accepts_strict_caps_opt_out(tmp_path, monkeypatch):
    import sys

    from ux_compose.scaffold import create_app

    dest = tmp_path / "web"
    create_app(dest)
    monkeypatch.syspath_prepend(str(dest))
    for mod in ("document", "settings"):
        sys.modules.pop(mod, None)
    from document import document
    from ux_compose.build import build

    app, _a, _b = build(dest, host="auto", live="null", document=document, strict_caps=False)
    assert app.strict_caps is False
