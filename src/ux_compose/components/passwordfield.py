"""PasswordField — Reveal is boolean MorphState. The secret is never stored or painted.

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
    form,
    button,
    control,
    input_,
)

from ux_compose.author import act, mark_dirty

class PasswordField(Component):
    """Reveal is boolean MorphState. The secret is never stored or painted."""

    id = "password"
    shown = MorphState(False)
    has_secret = MorphState(False)  # per visitor; the secret itself is never stored
    dirty = MorphState("idle")

    def render(self):
        shown = bool(self.shown)
        # Fixed mask: it says a secret was held, never its length.
        face = "••••••••" if self.has_secret else "empty"
        kids = (
            header(
                p("Bool reveal · secret silent", className="kicker"),
                h2("Password", className="widget-title"),
            ),
            p(face, className="lede"),
            form(
                input_(
                    type="text",
                    name="secret",
                    value="",
                    placeholder="Passphrase",
                    className="field",
                    autocomplete="off",
                ),
                button("Hold", type="submit", className="btn-secondary", **control("password.set")),
                method="post",
                action="/act/password.set",
                data_ux="1",
                data_target="#stage",
                className="stack",
            ),

            div(
                act("password.toggle", "Hide" if shown else "Reveal", kind="ghost"),
                className="row-actions",
            ),
        )
        return div(*kids, id=self.id, className="widget")

    @action(caps=())
    def set(self, secret: str = ""):
        self.has_secret = bool(secret)
        mark_dirty(self)
        return update_with(self)

    @action(caps=())
    def toggle(self):
        self.shown = not bool(self.shown)
        return update_with(self)


__all__ = ["PasswordField"]
