"""Coupon — Code is a string MorphState (qualitative). Discount is derived from it.

Ported from the ``commerce_more`` example module (spec §4); this module is canonical and the example imports it.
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

CATALOG = {
    "linen": ("Work shirt", 48),
    "oak": ("Serving board", 72),
    "wool": ("Throw", 96),
    "clay": ("Pourer", 38),
}

class Coupon(Component):
    """Code is a string MorphState (qualitative). Discount is derived from it, never stored.

    Checking a code is public. Redeeming it (changing the payable) is a Cap.
    """

    id = "coupon"
    code = MorphState("", validate=lambda c: str(c)[:64])  # cap per-visitor store
    applied = MorphState(False)
    error = MorphState("")
    dirty = MorphState("idle")
    VALID = {"HOUSE10": 10, "LINEN": 8}

    def _off(self) -> int:
        return self.VALID.get(str(self.code or ""), 0) if self.applied else 0

    def render(self):
        kids = (
            header(
                p("Code is a name · redeem is a Cap", className="kicker"),
                h2("Coupon", className="widget-title"),
            ),
            p("Try HOUSE10 or LINEN. Checking is public. Redeeming spends authority.", className="lede"),
            form(
                field("code", str(self.code or ""), placeholder="Code"),
                button("Check", type="submit", className="btn-secondary", **control("coupon.check")),
                method="post",
                action="/act/coupon.check",
                data_ux="1",
                data_target="#stage",
                className="stack",
            ),

            div(
                act("coupon.check", "Check HOUSE10", kind="ghost", code="HOUSE10"),
                act("coupon.redeem", "Redeem (Cap)", kind="primary"),
                act("coupon.clear", "Clear", kind="text"),
                className="row-actions",
            ),
            p(str(self.error), className="error", role="alert") if self.error else p(""),
            status(f"Held · {self._off()} off." if self.applied else "", kind="ok"),
        )
        return div(*kids, id=self.id, className="widget")

    @action(caps=())
    def check(self, code: str = ""):
        code = (code or str(self.code or "")).strip().upper()
        self.code = code
        self.applied = False
        if code in self.VALID:
            self.error = ""
        else:
            self.error = "Unknown code"
        mark_dirty(self)
        return update_with(self, extra_ops=[notify("checked")])

    @action(caps=())
    def clear(self):
        self.code = ""
        self.applied = False
        self.error = ""
        mark_dirty(self)
        return update_with(self)

    @action(caps=("coupons.redeem",))
    def redeem(self):
        code = str(self.code or "").upper()
        if code not in self.VALID:
            self.error = "Check a valid code first"
            mark_dirty(self)
            return update_with(self, extra_ops=[notify("blocked")])
        self.applied = True
        self.error = ""
        mark_dirty(self)
        return update_with(self, extra_ops=[notify(f"off {self._off()}")])


__all__ = ["Coupon"]
