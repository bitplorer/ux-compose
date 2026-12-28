"""Drop-in newsletter — labeled email field, Cap on subscribe.

Host seam: constructor slots or a subclass. ``render(slot=...)`` is for that render only.
Accepted: (none — ``shell`` only); ``shell`` (bool; ``False`` renders only the interactive unit, no demo kicker/title/lede card).
Instance attrs win over class consts.
Style: edit the ``class_*`` Tailwind strings. No companion CSS.

MorphState (per visitor): ``email``, ``done``, ``dirty``. Caps: ``list.subscribe``.
Errors: ``subscribe`` raises ``ValidationError``; ``post_form`` paints them.
A11y: label ``for`` ↔ input id.
"""

from __future__ import annotations

from ux_compose.component import Component
from ux_compose.arrange import arrange_slots, wrap_in_card
from ux_compose.arrange import build_heading
from ux_compose import (
    MorphState,
    ValidationError,
    action,
    bind,
    notify,
    update_with,
    button,
    post_form,
    input_,
    label,
)


class Newsletter(Component):
    """Join the winter list. Each visitor has their own email. Subscribe is a Cap."""

    id = "newsletter"
    _SEAMS = {}

    class_card = (
        "[grid-area:card] self-start relative mx-auto flex w-full max-w-xl flex-col gap-4 "
        "rounded-3xl border border-stone-200 bg-white p-6 text-stone-900 shadow-sm"
    )
    class_kicker = "text-xs font-medium uppercase tracking-widest text-stone-400"
    class_title = "m-0 font-serif text-2xl font-semibold tracking-tight"
    class_lede = "m-0 text-sm leading-relaxed text-stone-500"
    class_label = "text-sm font-medium"
    class_form = (
        "flex flex-col gap-2 [&_[role=alert]]:m-0 [&_[role=alert]]:text-xs "
        "[&_[role=alert]]:text-rose-600"
    )
    class_input = (
        "w-full min-h-11 rounded-2xl border border-stone-200 bg-stone-50 px-4 text-sm outline-none "
        "aria-[invalid=true]:border-rose-300"
    )
    class_btn = (
        "min-h-11 w-full cursor-pointer rounded-full border-0 bg-stone-800 px-5 "
        "text-sm font-semibold text-stone-50 hover:bg-stone-700"
    )

    email = MorphState("", validate=lambda e: str(e)[:255])  # raw, unstripped: length 255 iff cut (RFC 5321 max is 254); submit refuses it
    done = MorphState(False)
    dirty = MorphState("idle")

    def on_join(self, email: str) -> str:
        return f"Joined as {email}"

    def render(self, *, shell=None, **slots):
        arrange_slots(self, seams=getattr(self, '_SEAMS', {}), shell=shell, **slots)
        if bool(self.done):
            return wrap_in_card(self,
                id=self.id,
                className=self.class_card,
                data_done="1",
                heading=build_heading("In", "You're on the list", "A letter when the linen lands.", owner=self),
            )
        fid = f"{self.id}-email"
        return wrap_in_card(self,
            post_form(
                label("Email", className=self.class_label, html_for=fid),
                input_(
                    type="email",
                    name="email",
                    id=fid,
                    value=str(self.email or ""),
                    placeholder="you@atelier.test",
                    autocomplete="email",
                    className=self.class_input,
                    **bind(self.set_field, field="email"),
                ),
                button("Join", type="submit", className=self.class_btn, **bind(self.subscribe)),
                className=self.class_form,
            ),
            id=self.id,
            className=self.class_card,
            data_done="0",
            heading=build_heading("Letter", "Winter list", "No spam, ever.", owner=self),
        )

    @action(caps=())
    def set_field(self, field: str = "", value: str = "", email: str = ""):
        # The browser posts the input under its own name (email).
        self.email = str(value or email or "")
        self.dirty = "b" if self.dirty == "a" else "a"
        return update_with(self)

    @action(caps=("list.subscribe",))
    def subscribe(self, email: str = ""):
        if email:
            self.email = email
        addr = str(self.email or "").strip()
        if len(str(self.email or "")) > 254 or "@" not in addr or "." not in addr.split("@")[-1]:
            raise ValidationError("Check the email", fields={"email": "Enter a valid email address."})
        self.done = True
        return update_with(self, extra_ops=[notify(self.on_join(addr))])
