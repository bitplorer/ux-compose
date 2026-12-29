"""ConfirmModal — ConfirmModal

Ported from the ``modal`` example module (spec §4); this module is canonical and the example imports it.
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

class ConfirmModal(Component):
    """A modal ``<dialog>``. Escape means Cancel; the backdrop does not close it."""

    id = "demomodal"
    open = MorphState(False)
    title = RefState("Confirm")
    body = RefState("")

    def render(self):
        kids = [
            header(
                p("Presence flag + Cap confirm", className="kicker"),
                h2("Modal", className="widget-title"),
            ),
            p("The unit keeps its id in the tree.", className="lede"),
            post_form(
                button(
                    "Open dialog",
                    type="submit",
                    id=f"{self.id}-open",
                    className="btn-primary",
                    **control(
                        "demomodal.open_modal",
                        title="Delete this piece?",
                        body="This cannot be undone.",
                    ),
                ),
                className="inline",
            ),
        ]
        if self.open:
            kids.append(
                dialog(
                    header(h2(str(self.title), id=f"{self.id}-title")),
                    p(str(self.body), className="lede"),
                    div(
                        post_form(
                            button(
                                "Cancel",
                                type="submit",
                                id=f"{self.id}-dismiss",
                                className="btn-ghost",
                                autofocus=True,
                                **control("demomodal.close"),
                            ),
                            className="inline",
                        ),
                        act("demomodal.confirm", "Confirm", kind="primary"),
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
    def open_modal(self, title: str = "Confirm", body: str = ""):
        self.open = True
        self.title = title or "Delete this piece?"
        self.body = body or "This cannot be undone."
        return update_with(
            self,
            optional_plan("modal-open", f"#{self.id}-panel", ms=140),
            extra_ops=[notify(f"Opened: {self.title}")],
        )

    @action(caps=())
    def close(self):
        self.open = False
        return update_with(self)

    @action(caps=("orders.confirm",))
    def confirm(self):
        self.open = False
        return update_with(self, extra_ops=[notify("Confirmed")])


__all__ = ["ConfirmModal"]
