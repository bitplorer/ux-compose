"""Confirm — Ask, then Cap-protected confirm. Target id is silent RefState.

Ported from the ``overlays`` example module (spec §4); this module is canonical and the example imports it.
"""
from __future__ import annotations

from ux_compose import (
    Component,
    MorphState,
    RefState,
    action,
    button,
    control,
    notify,
    update_with,
    dialog,
    div,
    h2,
    p,
    header,
)

from ux_compose.author import act, optional_plan, post_form

class Confirm(Component):
    """Ask, then Cap-protected confirm. Target id is silent RefState.

    The question is a modal ``<dialog>``. Escape means Keep it; the backdrop
    does not close it.
    """

    id = "confirm"
    open = MorphState(False)
    target = RefState("")

    def render(self):
        kids = [
            header(
                p("Public ask · protected confirm", className="kicker"),
                h2("Confirm", className="widget-title"),
            ),
            p("Destroying a row is an authority event.", className="lede"),
            post_form(
                button(
                    "Delete the oak board…",
                    type="submit",
                    id=f"{self.id}-open",
                    className="btn-secondary",
                    **control("confirm.ask", id="oak-02"),
                ),
                className="inline",
            ),
        ]
        if self.open:
            kids.append(
                dialog(
                    header(h2("Delete this piece?", id=f"{self.id}-title")),
                    p(f"Target {self.target or 'row'}. This cannot be undone.", className="lede"),
                    div(
                        post_form(
                            button(
                                "Keep it",
                                type="submit",
                                id=f"{self.id}-dismiss",
                                className="btn-ghost",
                                autofocus=True,
                                **control("confirm.cancel"),
                            ),
                            className="inline",
                        ),
                        act("confirm.confirm", "Delete", kind="primary"),
                        className="row-actions",
                    ),
                    id=f"{self.id}-panel",
                    className="widget dialog m-auto",  # Tailwind resets the margin that centres a dialog
                    open=True,
                    data_channel_modal=f"{self.id}-dismiss",
                    aria_labelledby=f"{self.id}-title",
                )
            )
        return div(*kids, id=self.id, className="widget", data_open="1" if self.open else "0")

    @action(caps=())
    def ask(self, id: str = ""):
        self.target = id
        self.open = True
        return update_with(self, optional_plan("confirm-open", f"#{self.id}-panel", ms=140))

    @action(caps=())
    def cancel(self):
        self.open = False
        self.target = ""
        return update_with(self)

    @action(caps=("items.delete",))
    def confirm(self):
        gone = self.target
        self.open = False
        self.target = ""
        return update_with(self, extra_ops=[notify(f"deleted {gone}")])


__all__ = ["Confirm"]
