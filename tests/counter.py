"""One small component for tests about the visitor: a count that an action raises."""
from __future__ import annotations

from ux_compose import Component, MorphState, action, bind, button, div, span, update_with


class Counter(Component):
    id = "counter"
    n = MorphState(0)

    def render(self):
        return div(
            span(str(self.n), className="num"),
            button("Increase", **bind(self.inc, sku="tick")),
            id=self.id,
        )

    @action(caps=())
    def inc(self, sku: str = ""):
        self.n += 1
        return update_with(self)
