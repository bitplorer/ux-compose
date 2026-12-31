"""Pulseboard: ``uxcompose serve dev apps.pulseboard.server:app``.

Isolation Law: this module never imports ux_channel.
"""
from __future__ import annotations

from pathlib import Path

from starlette.staticfiles import StaticFiles

from ux_compose import build

from apps.pulseboard.document import document
from apps.pulseboard.registry import bind as bind_registry
from apps.pulseboard.surround import document_wrap
from apps.pulseboard.widgets import BOARD_CLASSES

def _register_board(app, bundle):
    behavior = getattr(app, "_behavior", None) or getattr(app, "behavior", None)
    existing: set[str] = set()
    if behavior is not None and hasattr(behavior, "components"):
        try:
            existing = set(dict(behavior.components()).keys())
        except Exception:
            existing = set()
    missing = [
        cls
        for cls in BOARD_CLASSES
        if str(getattr(cls, "id", "") or cls.__name__.lower()) not in existing
    ]
    if missing:
        app.add(*missing)
    registry = dict(getattr(bundle, "unit_registry", {}) or {}) if bundle is not None else {}
    if behavior is not None and hasattr(behavior, "components"):
        try:
            registry.update(dict(behavior.components()))
        except Exception:
            pass
    for cls in BOARD_CLASSES:
        sid = str(getattr(cls, "id", "") or cls.__name__.lower())
        if sid in registry:
            continue
        try:
            registry[sid] = cls()
        except Exception:
            continue
    if bundle is not None:
        bundle.unit_registry = registry
    bind_registry(registry)
    return registry


app = build(__file__, name="Pulseboard", fail_closed=False, document=document, wrap=document_wrap(document))
_register_board(app, app.bundle)
app.asgi.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
