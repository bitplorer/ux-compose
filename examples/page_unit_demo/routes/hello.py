"""Page unit — module stem matches class name (hello.py → Hello).

Used by DirectoryRoutes + App.mount (page-unit scan step). Product path is build().
"""
from __future__ import annotations

from ux_compose import Component, MorphState, action, button, control, div, span


class Hello(Component):
    id = "hello"
    n = MorphState(0)

    def render(self):
        return div(
            span(str(self.n)),
            button("+1", **control("hello.inc")),
            id=self.id,
        )

    @action(caps=())
    def inc(self):
        self.n = int(self.n) + 1
