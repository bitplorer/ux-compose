"""Hold an import of another thread until a build waits for it."""
from __future__ import annotations

import importlib


def end_import_once_build_saw_it(monkeypatch, gate) -> None:
    """Set ``gate.OUT`` when a build starts to wait for the other thread's import.

    An import that ends before that is idle, and the build rightly serves its
    own folder: a fixed sleep loses this race on a busy machine.
    """
    core = importlib.import_module("ux_compose.routing.core")
    wait = core._wait_for_import_or_name_lock

    def seen(*args):
        gate.OUT.set()
        return wait(*args)

    monkeypatch.setattr(core, "_wait_for_import_or_name_lock", seen)
