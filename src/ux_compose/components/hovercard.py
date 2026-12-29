"""Drop-in hover card — richer tooltip, non-modal dialog.

Host seam: constructor slots or a subclass. ``render(slot=...)`` is for that render only.
Accepted: ``title``, ``body``, ``trigger``, ``kind`` (str — panel/trigger copy);
``shell`` (bool; ``False`` renders only the interactive unit, no demo kicker/title/lede card).
Instance attrs win over class consts.
Style: edit the ``class_*`` Tailwind strings. No companion CSS.

MorphState: ``open``. Caps: none. A11y: trigger ``aria-expanded``
``aria-haspopup=dialog``; panel ``role=dialog`` without aria-modal.
Escape or a click outside closes it. Sibling of Popover with denser body.
"""

from __future__ import annotations

from ux_compose.component import Component
from ux_compose.arrange import arrange_slots, wrap_in_card
from ux_compose.arrange import build_heading
from ux_compose import (
    MorphState,
    action,
    bind,
    update_with,
    button,
    div,
    h2,
    p,
    span,
)


class HoverCard(Component):
    """Preview a person or piece without leaving the row."""

    id = "hovercard"
    _SEAMS = {"title": "TITLE", "body": "BODY", "trigger": "TRIGGER", "kind": "KIND"}

    class_card = (
        "[grid-area:card] self-start relative mx-auto flex w-full max-w-xl flex-col gap-4 "
        "rounded-3xl border border-stone-200 bg-white p-6 text-stone-900 shadow-sm"
    )
    class_kicker = "text-xs font-medium uppercase tracking-widest text-stone-400"
    class_title = "m-0 font-serif text-2xl font-semibold tracking-tight"
    class_lede = "m-0 text-sm leading-relaxed text-stone-500"
    class_wrap = "relative z-20 inline-flex"
    class_btn = (
        "inline-flex min-h-11 cursor-pointer items-center rounded-full border-0 "
        "bg-transparent px-1 text-sm font-medium underline underline-offset-2"
    )
    class_panel = (
        "absolute left-0 top-[calc(100%+0.4rem)] z-30 w-64 rounded-2xl border "
        "border-stone-200 bg-white p-4 shadow-lg"
    )
    class_sr = "sr-only"

    KIND = "Maker"
    TITLE = "Ada Lovelace"
    BODY = "Notes, a winter catalog, nothing due tonight."
    TRIGGER = "Ada Lovelace"

    open = MorphState(False)

    def content(self):
        """Host seam. A component or tags to stand here instead of ``body``: docs/guides/UI.md."""
        return None

    def render(self, *, shell=None, **slots):
        arrange_slots(self, seams=getattr(self, '_SEAMS', {}), shell=shell, **slots)
        is_open = bool(self.open)
        title_id = f"{self.id}-title"
        content = self.content() if is_open else None
        panel = (
            div(
                span(self.KIND, className=self.class_kicker),
                h2(self.TITLE, id=title_id, className="m-0 text-base font-semibold"),
                p(self.BODY, className=self.class_lede + " mt-1") if content is None else content,
                id=f"{self.id}-panel",
                data_channel_popover=f"{self.id}-trigger",
                className=self.class_panel,
                role="dialog",
                aria_labelledby=title_id,
            )
            if is_open else span("", className=self.class_sr)
        )
        return wrap_in_card(self,
            div(
                button(
                    self.TRIGGER,
                    type="button",
                    id=f"{self.id}-trigger",
                    className=self.class_btn,
                    aria_expanded="true" if is_open else "false",
                    aria_haspopup="dialog",
                    aria_controls=f"{self.id}-panel",
                    **bind(self.toggle),
                ),
                panel,
                className=self.class_wrap,
            ),
            id=self.id,
            className=self.class_card,
            data_open="1" if is_open else "0",
            heading=build_heading("Preview", "Who made this", "Richer than a tooltip. Still not a modal.", owner=self),
        )

    @action(caps=())
    def toggle(self):
        self.open = not bool(self.open)
        return update_with(self)
