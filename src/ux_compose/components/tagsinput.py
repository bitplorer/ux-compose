"""Drop-in tags input — named chips, MorphState list, labeled field.

Host seam: constructor slots or a subclass. ``render(slot=...)`` is for that render only.
Accepted: (none — ``shell`` only); ``shell`` (bool; ``False`` renders only the interactive unit, no demo kicker/title/lede card).
Instance attrs win over class consts.
Style: edit the ``class_*`` Tailwind strings. No companion CSS.

MorphState: ``tags``, ``draft`` (per visitor), ``dirty``. Caps: none.
A11y: label ``for`` ↔ input id; chips are buttons with ``aria-label`` remove.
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
    form,
    input_,
    label,
    p,
    span,
)


class TagsInput(Component):
    """A set of names per visitor. The chip count is derived."""

    id = "tagsinput"
    _SEAMS = {}

    class_card = (
        "[grid-area:card] self-start relative mx-auto flex w-full max-w-xl flex-col gap-4 "
        "rounded-3xl border border-stone-200 bg-white p-6 text-stone-900 shadow-sm"
    )
    class_kicker = "text-xs font-medium uppercase tracking-widest text-stone-400"
    class_title = "m-0 font-serif text-2xl font-semibold tracking-tight"
    class_lede = "m-0 text-sm leading-relaxed text-stone-500"
    class_label = "text-sm font-medium"
    class_row = "flex flex-wrap gap-2"
    class_chip = (
        "inline-flex min-h-8 items-center gap-1 rounded-full bg-stone-100 px-3 text-xs font-medium"
    )
    class_x = "min-h-0 cursor-pointer border-0 bg-transparent p-0 text-stone-500"
    class_input = (
        "min-h-11 w-full rounded-2xl border border-stone-200 bg-stone-50 px-4 text-sm outline-none"
    )
    class_btn = (
        "inline-flex min-h-11 cursor-pointer items-center justify-center rounded-full "
        "border-0 bg-stone-800 px-5 text-sm font-medium text-stone-50"
    )

    MAX_TAGS = 20
    tags = MorphState(("linen", "oak"))  # per visitor; capped at MAX_TAGS
    draft = MorphState("", validate=lambda d: str(d)[:64])  # cap per-visitor store
    dirty = MorphState("idle")

    def _mark(self):
        self.dirty = "b" if self.dirty == "a" else "a"

    def render(self, *, shell=None, **slots):
        arrange_slots(self, seams=getattr(self, '_SEAMS', {}), shell=shell, **slots)
        tags = tuple(self.tags or ())
        draft = str(self.draft or "")
        fid = f"{self.id}-draft"
        chips = [
            span(
                t,
                button("×", type="button", className=self.class_x, aria_label=f"Remove {t}", **bind(self.remove, tag=t)),
                className=self.class_chip,
            )
            for t in tags
        ]
        return wrap_in_card(self,
            div(*chips, className=self.class_row) if chips else p("No tags yet.", className=self.class_lede),
            form(
                label("Add a tag", className=self.class_label, html_for=fid),
                input_(
                    type="text",
                    name="tag",
                    id=fid,
                    value=draft,
                    placeholder="wool",
                    className=self.class_input,
                    **bind(self.set_field, field="tag"),
                ),
                button("Add", type="submit", className=self.class_btn, **bind(self.add)),
                method="post",
                className="flex flex-col gap-2",
            ),
            id=self.id,
            className=self.class_card,
            heading=build_heading("Tags", "Name the piece", "Chips are names. The field is labeled.", owner=self),
        )

    @action(caps=())
    def set_field(self, field: str = "", value: str = "", tag: str = ""):
        # The browser posts the input under its own name (tag).
        self.draft = str(value or tag or "")
        self._mark()
        return update_with(self)

    @action(caps=())
    def add(self, tag: str = ""):
        name = (tag or str(self.draft or "")).strip().lower()[:64]  # cap per-visitor store
        cur = tuple(self.tags or ())
        if name and name not in cur and len(cur) < self.MAX_TAGS:
            self.tags = cur + (name,)
        self.draft = ""
        self._mark()
        return update_with(self, extra_ops=[notify(name or "empty")])

    @action(caps=())
    def remove(self, tag: str = ""):
        self.tags = tuple(t for t in (self.tags or ()) if t != tag)
        self._mark()
        return update_with(self)
