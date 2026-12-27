"""Drop-in scroll area — labelled overflow region, named jump.

Host seam: constructor slots or a subclass. ``render(slot=...)`` is for that render only.
Accepted: ``marks``, ``body`` (same type as the matching class const / attr); ``shell`` (bool; ``False`` renders only the interactive unit, no demo kicker/title/lede card).
Instance attrs win over class consts.
Style: edit the ``class_*`` Tailwind strings. No companion CSS.

MorphState: ``which`` (top / mid / end). Caps: none.
A11y: region ``tabindex=0`` ``aria-label``; jump radiogroup.
Not a raw overflow atom — this is a composite card.
"""

from __future__ import annotations

from ux_compose.component import Component
from ux_compose.arrange import arrange_slots, wrap_in_card
from ux_compose.arrange import build_heading
from ux_compose import (
    MorphState,
    action,
    bind,
    notify,
    update_with,
    button,
    div,
    p,
)


class ScrollArea(Component):
    """A tall note in a short window. The jump is a name."""

    id = "scrollarea"
    _SEAMS = {'marks': 'MARKS', 'body': 'BODY'}

    class_card = (
        "[grid-area:card] self-start relative mx-auto flex w-full max-w-xl flex-col gap-4 "
        "rounded-3xl border border-stone-200 bg-white p-6 text-stone-900 shadow-sm"
    )
    class_kicker = "text-xs font-medium uppercase tracking-widest text-stone-400"
    class_title = "m-0 font-serif text-2xl font-semibold tracking-tight"
    class_lede = "m-0 text-sm leading-relaxed text-stone-500"
    class_port = "max-h-32 overflow-y-auto rounded-2xl border border-stone-200 bg-stone-50 p-4 text-sm leading-relaxed"

    MARKS = (("top", "Top"), ("mid", "Middle"), ("end", "End"))
    BODY = (
        "The linen is cut to the shoulder. The oak is oiled, then rested. "
        "The wool is folded on the winter list. Nothing is due tonight. "
        "Caps stay off this control. A named jump is not a quantity."
    )
    which = MorphState("top")

    def render(self, *, shell=None, **slots):
        arrange_slots(self, seams=getattr(self, '_SEAMS', {}), shell=shell, **slots)
        which = str(self.which or "top")
        chips = [
            button(
                lab,
                type="button",
                role="radio",
                aria_checked="true" if key == which else "false",
                className="rounded-full px-3 py-2 text-xs " + ("bg-stone-900 text-stone-50" if key == which else "bg-stone-100"),
                **bind(self.jump, key=key),
            )
            for key, lab in self.MARKS
        ]
        return wrap_in_card(self,
            div(*chips, className="flex gap-2", role="radiogroup", aria_label="Jump"),
            div(
                p(self.BODY, id=f"{self.id}-p-{which}"),
                className=self.class_port,
                tabindex="0",
                aria_label="Note",
            ),
            id=self.id,
            className=self.class_card,
            data_which=which,
            heading=build_heading("Read", "The long note", "A named jump. The pane is labelled.", owner=self),
        )

    @action(caps=())
    def jump(self, key: str = ""):
        keys = {k for k, _ in self.MARKS}
        self.which = key if key in keys else "top"
        return update_with(self, extra_ops=[notify(str(self.which))])
