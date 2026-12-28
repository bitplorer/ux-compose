"""SignupForm — SignupForm

Ported from the ``forms`` example module (spec §4); this module is canonical and the example imports it.
"""
from __future__ import annotations

from ux_compose import (
    Component,
    MorphState,
    RefState,
    ValidationError,
    action,
    notify,
    update_with,
    div,
    h2,
    p,
    header,
    post_form,
    button,
    control,
)

from ux_compose.author import act, field

class SignupForm(Component):
    id = "signup"
    email = MorphState("", validate=lambda e: str(e)[:255])  # raw, unstripped: length 255 iff cut (RFC 5321 max is 254); submit refuses it
    ok = MorphState(False)
    attempts = RefState(0)

    def render(self):
        kids = (
            header(
                p("An error lasts one paint", className="kicker"),
                h2("Sign up", className="widget-title"),
            ),
            p("Validate publicly. Create the account under a Cap.", className="lede"),
            post_form(
                field("email", str(self.email or ""), placeholder="you@atelier.test"),
                button(
                    "Submit",
                    type="submit",
                    className="btn-primary",
                    **control("signup.submit"),
                ),
                className="stack",
            ),

            p("Welcome. The host would mint account.create here.", className="status status-ok")
            if self.ok
            else p(""),
            act("signup.create_account", "Create account (Cap)", kind="ghost"),
        )
        return div(*kids, id=self.id, className="widget")

    @action(caps=("account.create",))
    def submit(self, email: str = ""):
        self.attempts = int(self.attempts or 0) + 1
        if email:
            self.email = email
        addr = str(self.email or "").strip()
        self.ok = False
        if len(str(self.email or "")) > 254 or "@" not in addr or "." not in addr.split("@")[-1]:
            raise ValidationError("Check the email", fields={"email": "Enter a valid email"})
        self.ok = True
        return update_with(self, extra_ops=[notify(f"ok {addr}")])

    @action(caps=("account.create",))
    def create_account(self):
        if not self.ok:
            raise ValidationError("Submit a valid email first")
        return update_with(self, extra_ops=[notify("account created")])


__all__ = ["SignupForm"]
