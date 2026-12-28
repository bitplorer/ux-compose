"""Drop-in form layout — labeled fields with error wiring.

Host seam: constructor slots or a subclass. ``render(slot=...)`` is for that render only.
Accepted: ``fields`` (same type as the matching class const / attr); ``shell`` (bool; ``False`` renders only the interactive unit, no demo kicker/title/lede card).
Instance attrs win over class consts.
The browser posts the whole form under the inputs' own names, and
``set_field`` / ``submit`` name the default ``FIELDS`` (name, email, note).
A host that overrides ``fields`` must override ``set_field`` and ``submit``
with its own names; otherwise every post is refused with a ValidationError
(unknown argument), never silently dropped.
Style: edit the ``class_*`` Tailwind strings. No companion CSS.

MorphState: ``values`` (per visitor), ``dirty``. Caps: ``form.submit``.
Errors: ``submit`` raises ``ValidationError``; ``post_form`` paints them.
A11y: label ``html_for`` ↔ control ``id``. Group is a ``form``.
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
    div,
    post_form,
    input_,
    label,
)


class FormLayout(Component):
    """Stacked labeled fields. Values attach before the morph."""

    id = "formlayout"
    _SEAMS = {'fields': 'FIELDS'}

    class_card = (
        "[grid-area:card] self-start relative mx-auto flex w-full max-w-xl flex-col gap-4 "
        "rounded-3xl border border-stone-200 bg-white p-6 text-stone-900 shadow-sm"
    )
    class_kicker = "text-xs font-medium uppercase tracking-widest text-stone-400"
    class_title = "m-0 font-serif text-2xl font-semibold tracking-tight"
    class_lede = "m-0 text-sm leading-relaxed text-stone-500"
    class_form = (
        "flex flex-col gap-4 [&_[role=alert]]:m-0 [&_[role=alert]]:text-xs "
        "[&_[role=alert]]:text-rose-600"
    )
    class_field = "flex flex-col gap-1.5"
    class_label = "text-sm font-medium"
    class_input = (
        "w-full min-h-11 rounded-2xl border border-stone-200 bg-stone-50 px-4 py-3 "
        "text-sm outline-none focus:border-stone-400 focus:bg-white "
        "aria-[invalid=true]:border-rose-300"
    )
    class_submit = (
        "mt-1 min-h-11 cursor-pointer rounded-full border-0 bg-stone-800 px-5 "
        "text-sm font-semibold text-stone-50 hover:bg-stone-700"
    )

    FIELDS = (
        ("name", "Full name", "text", "Ada Lovelace"),
        ("email", "Email", "email", "ada@atelier.test"),
        ("note", "Note", "text", "For the winter catalog"),
    )

    values = MorphState(())
    dirty = MorphState("idle")

    def on_submit(self, values: dict[str, str]) -> str:
        return "Saved"

    def _fields(self):
        return tuple(self.FIELDS)

    def _map(self, raw) -> dict[str, str]:
        if isinstance(raw, dict):
            return {str(k): str(v) for k, v in raw.items()}
        out = {}
        for row in raw or ():
            if isinstance(row, (tuple, list)) and len(row) == 2:
                out[str(row[0])] = str(row[1])
        return out

    def _mark(self):
        self.dirty = "b" if self.dirty == "a" else "a"

    def render(self, *, shell=None, **slots):
        arrange_slots(self, seams=getattr(self, '_SEAMS', {}), shell=shell, **slots)
        vals = self._map(self.values)
        fields = []
        for name, caption, kind, ph in self._fields():
            fid = f"{self.id}-{name}"
            fields.append(
                div(
                    label(caption, className=self.class_label, html_for=fid),
                    input_(
                        type=kind,
                        name=name,
                        id=fid,
                        value=vals.get(name, ""),
                        placeholder=ph,
                        className=self.class_input,
                        **bind(self.set_field, field=name),
                    ),
                    className=self.class_field,
                )
            )
        return wrap_in_card(self,
            post_form(
                *fields,
                button("Save", type="submit", className=self.class_submit, **bind(self.submit)),
                className=self.class_form,
            ),
            id=self.id,
            className=self.class_card,
            heading=build_heading("Form", "Write it down", "Each label points at its control. Errors describe the field.", owner=self),
        )

    @action(caps=())
    def set_field(self, field: str = "", value: str = "", name: str = "", email: str = "", note: str = ""):
        posted = {"name": name, "email": email, "note": note}
        vals = self._map(self.values)
        vals[field] = str(value or posted.get(field, "") or "")[:500]  # cap per-visitor store
        self.values = tuple(vals.items())
        self._mark()
        return update_with(self)

    @action(caps=("form.submit",))
    def submit(self, name: str = "", email: str = "", note: str = ""):
        posted = {"name": name, "email": email, "note": note}
        vals = self._map(self.values)
        for key, _caption, _k, _ph in self._fields():
            if posted.get(key):
                vals[key] = str(posted[key])[:500]  # cap per-visitor store
        self.values = tuple(vals.items())
        self._mark()
        errs = {}
        if len(vals.get("name", "").strip()) < 2:
            errs["name"] = "Enter a name."
        if "@" not in vals.get("email", ""):
            errs["email"] = "Enter a valid email."
        if errs:
            raise ValidationError("Check the highlighted fields", fields=errs)
        return update_with(self, extra_ops=[notify(self.on_submit(vals))])
