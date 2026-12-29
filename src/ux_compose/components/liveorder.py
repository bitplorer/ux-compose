"""LiveOrder — LiveOrder

Ported from the ``live_caps`` example module (spec §4); this module is canonical and the example imports it.
"""
from __future__ import annotations

from ux_compose import (
    Component,
    MorphState,
    RefState,
    action,
    notify,
    update_with,
    div,
    h2,
    p,
    header,
    span,
)

from ux_compose.author import act, mark_dirty

class LiveOrder(Component):
    id = "liveorder"
    status = MorphState("idle")  # idle | ready | placed
    note = RefState("Nothing ordered yet.")

    def render(self):
        st = str(self.status or "idle")
        kids = (
            header(
                p("Authority Clock", className="kicker"),
                h2("Live Cap checkout", className="widget-title"),
            ),
            p(span(st, className="chip"), className="chip-row"),
            p(str(self.note or ""), className="lede"),
            p(
                "The page signed a Cap into the button. A request without one is refused.",
                className="muted",
            ),
            div(
                act("liveorder.prepare", "Prepare order", kind="secondary"),
                act("liveorder.place", "Place order", kind="primary"),
                className="row-actions",
            ),
        )
        return div(*kids, id=self.id, className="widget", data_status=st)

    @action(caps=())
    def prepare(self):
        self.status = "ready"
        self.note = "Ready to place."
        return update_with(self)

    @action(caps=("orders.place",), once=True)
    def place(self):
        self.status = "placed"
        self.note = "Cap accepted. Order is on the table."
        mark_dirty(self)
        return update_with(self, extra_ops=[notify("placed")])


__all__ = ["LiveOrder"]
