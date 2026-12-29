"""PasswordField — The secret is never stored or painted.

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
    post_form,
    button,
    control,
    input_,
)

from ux_compose.author import mark_dirty

class PasswordField(Component):
    """Hold reads the secret once. It is never stored or painted."""

    id = "password"
    has_secret = MorphState(False)  # per visitor; the secret itself is never stored
    dirty = MorphState("idle")

    def render(self):
        # Fixed mask: it says a secret was held, never its length.
        face = "••••••••" if self.has_secret else "empty"
        kids = (
            header(
                p("Secret silent", className="kicker"),
                h2("Password", className="widget-title"),
            ),
            p(face, className="lede"),
            post_form(
                input_(
                    type="password",
                    name="secret",
                    id="password-secret",
                    value="",
                    placeholder="Passphrase",
                    className="field",
                    autocomplete="new-password",
                ),
                button("Hold", type="submit", className="btn-secondary", **control("password.set")),
                button(
                    "Reveal",
                    type="button",
                    aria_label="Reveal passphrase",
                    aria_pressed="false",
                    data_channel_reveal="password-secret",
                    className="btn-ghost",
                ),
                className="stack",
            ),
        )
        return div(*kids, id=self.id, className="widget")

    @action(caps=())
    def set(self, secret: str = ""):
        self.has_secret = bool(secret)
        mark_dirty(self)
        return update_with(self)


__all__ = ["PasswordField"]
