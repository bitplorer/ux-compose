"""Page unit — module stem matches class name (index.py → Index → GET /).

Clock A GET is the product host pipeline. Isolation: no ux_channel import.
"""
from __future__ import annotations

from ux_compose import (
    Component,
    MorphState,
    action,
    notify,
    update_with,
    bind,
    div,
    h1,
    span,
    button,
    scene,
    rise,
)


class Index(Component):
    id = "livecounter"
    n = MorphState(0)

    def render(self):
        return div(
            h1(f"Count: {self.n}"),
            span("+ via Channel Intent when live"),
            button("+1", **bind(self.inc)),
            id=self.id,
            className="counter",
        )

    @action(caps=())
    def inc(self):
        self.n += 1
        plan = scene("inc").enter(f"#{self.id}", rise.enter(ms=100))
        return update_with(self, plan, extra_ops=[notify(f"n={self.n}")])
