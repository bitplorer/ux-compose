"""SliderField — Value in MorphState (per visitor). Named band is derived.

The value is this visitor's own input, kept as MorphState(int) under the
session key ``{id}.value``. Channel refuses a bare number in session when
the key has a risky segment (cart, order, price, total, stock, limit,
score, ...: ux-channel ``RISKY_SEGMENTS``), so a subclass ``id`` must avoid them.

Ported from the ``fields`` example module (spec §4); this module is canonical and the example imports it.
"""
from __future__ import annotations

from ux_compose import (
    Component,
    MorphState,
    action,
    update_with,
    div,
    h2,
    p,
    header,
    span,
)

from ux_compose.author import act, mark_dirty

class SliderField(Component):
    """Value in MorphState (per visitor). Named band is derived."""

    id = "slider"
    value = MorphState(40)
    dirty = MorphState("idle")
    STEPS = (0, 25, 50, 75, 100)

    def render(self):
        v = int(self.value or 0)
        band = "empty" if v == 0 else "low" if v < 50 else "mid" if v < 100 else "full"
        segs = [
            act(
                "slider.set",
                str(n),
                kind="primary" if n == v else "ghost",
                n=str(n),
            )
            for n in self.STEPS
        ]
        kids = (
            header(
                p("Your value · named band derived", className="kicker"),
                h2("Slider", className="widget-title"),
            ),
            p(
                span(f"{v}%", className="num"),
                span(band, className="chip"),
                className="counter-face",
            ),
            div(className=f"bar bar-{band}"),
            div(*segs, className="seg"),
        )
        return div(*kids, id=self.id, className="widget")

    @action(caps=())
    def set(self, n: str = "40"):
        try:
            v = int(n)
        except ValueError:
            v = 40
        self.value = max(0, min(100, v))
        mark_dirty(self)
        return update_with(self)


__all__ = ["SliderField"]
