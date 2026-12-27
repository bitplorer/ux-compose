"""Drop-in slider — value on MorphState (per visitor).

Host seam: constructor slots or a subclass. ``render(slot=...)`` is for that render only.
Accepted: (none — ``shell`` only); ``shell`` (bool; ``False`` renders only the interactive unit, no demo kicker/title/lede card).
Instance attrs win over class consts.
Style: edit the ``class_*`` Tailwind strings. No companion CSS.

MorphState: ``value``, ``dirty``. Caps: none.
A11y (APG Slider): ``role=slider`` ``aria-valuemin/max/now`` labelledby.
Label ``for`` ↔ range id.

The value is this visitor's own input, kept as MorphState(int) under the
session key ``{id}.value``. Channel refuses a bare number in session when
the key has a risky segment (cart, order, price, total, stock, limit,
score, ...: ux-channel ``RISKY_SEGMENTS``), so a subclass ``id`` must avoid them.
"""

from __future__ import annotations

from ux_compose.component import Component
from ux_compose.arrange import arrange_slots, wrap_in_card
from ux_compose import (
    MorphState,
    action,
    bind,
    notify,
    update_with,
    h2,
    input_,
    label,
    p,
    span,
)


class Slider(Component):
    """Named range. The number is per-visitor MorphState."""

    id = "slider"
    _SEAMS = {}

    class_card = (
        "[grid-area:card] self-start relative mx-auto flex w-full max-w-xl flex-col gap-4 "
        "rounded-3xl border border-stone-200 bg-white p-6 text-stone-900 shadow-sm"
    )
    class_kicker = "text-xs font-medium uppercase tracking-widest text-stone-400"
    class_title = "m-0 font-serif text-2xl font-semibold tracking-tight"
    class_lede = "m-0 text-sm leading-relaxed text-stone-500"
    class_label = "text-sm font-medium"
    class_input = "w-full accent-stone-800"

    value = MorphState(40)
    dirty = MorphState("idle")

    def _n(self) -> int:
        try:
            return max(0, min(100, int(self.value or 0)))
        except (TypeError, ValueError):
            return 0

    def render(self, *, shell=None, **slots):
        arrange_slots(self, seams=getattr(self, '_SEAMS', {}), shell=shell, **slots)
        n = self._n()
        fid = f"{self.id}-range"
        lab_id = f"{self.id}-label"
        return wrap_in_card(self,
            h2("How much", id=lab_id, className=self.class_title),
            p(f"{n} of 100", className=self.class_lede),
            label("Amount", className=self.class_label, html_for=fid),
            input_(
                type="range",
                name="value",
                id=fid,
                min="0",
                max="100",
                value=str(n),
                className=self.class_input,
                role="slider",
                aria_valuemin="0",
                aria_valuemax="100",
                aria_valuenow=str(n),
                aria_labelledby=lab_id,
                **bind(self.set_value),
            ),
            id=self.id,
            className=self.class_card,
            data_value=str(n),
            heading=(
                span("Amount", className=self.class_kicker),
            ),
        )

    @action(caps=())
    def set_value(self, value: str = "40"):
        # The browser posts the range input under its own name (value). Unknown keys are refused.
        raw = value if value != "" else "40"
        try:
            self.value = max(0, min(100, int(raw)))
        except (TypeError, ValueError):
            self.value = 40
        self.dirty = "b" if self.dirty == "a" else "a"
        return update_with(self, extra_ops=[notify(str(self.value))])
