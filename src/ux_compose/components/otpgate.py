"""OtpGate — Identity check. Verify is Cap-protected and checks the posted digits; they are never stored.

Ported from the ``fields`` example module (spec §4); this module is canonical and the example imports it.
"""
from __future__ import annotations

from ux_compose import (
    Component,
    MorphState,
    action,
    notify,
    update_with,
    div,
    h2,
    p,
    header,
    form,
    button,
    control,
)

from ux_compose.author import act, field, mark_dirty, status

class OtpGate(Component):
    """Identity check. Verify is Cap-protected and reads the posted code only.

    The digits are never stored. Crossing the gate spends authority.
    """

    id = "otpgate"
    error = MorphState("")
    ok = MorphState(False)
    dirty = MorphState("idle")
    EXPECT = "2468"

    def render(self):
        kids = (
            header(
                p("Digits never stored · verify is a Cap", className="kicker"),
                h2("OTP gate", className="widget-title"),
            ),
            p("Stand-in code for the studio: 2468. Live Host would SMS it.", className="lede"),
            form(
                field("code", "", placeholder="4 digits", kind="text"),
                button("Verify (Cap)", type="submit", className="btn-primary", **control("otpgate.verify")),
                method="post",
                action="/act/otpgate.verify",
                data_ux="1",
                data_target="#stage",
                className="stack",
            ),

            div(
                act("otpgate.verify", "Verify 2468", kind="ghost", code="2468"),
                act("otpgate.reset", "Clear", kind="text"),
                className="row-actions",
            ),
            p(str(self.error), className="error", role="alert") if self.error else p(""),
            status("Gate open.", kind="ok") if self.ok else p(""),
        )
        return div(*kids, id=self.id, className="widget")

    @action(caps=())
    def reset(self):
        self.error = ""
        self.ok = False
        mark_dirty(self)
        return update_with(self)

    @action(caps=("auth.verify",))
    def verify(self, code: str = ""):
        digits = "".join(ch for ch in str(code or "") if ch.isdigit())[:4]  # this request only
        if digits != self.EXPECT:
            self.error = "Code does not match"
            self.ok = False
            mark_dirty(self)
            return update_with(self, extra_ops=[notify("mismatch")])
        self.ok = True
        self.error = ""
        mark_dirty(self)
        return update_with(self, extra_ops=[notify("verified")])


__all__ = ["OtpGate"]
