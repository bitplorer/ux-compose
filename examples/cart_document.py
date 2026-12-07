"""
Cart + Document SSoT end-to-end (full stack, Python ≥3.14).

Demonstrates the elevated authoring surface in one file:
- Exactly one Document owns the HTML shell
- Unified Component with MorphState + Cap-protected checkout
- update_with for Morph-then-Play (rise enter)
- Progressive levels (attach on complete install): Behavior → Channel → Motion
- Isolation: no product import of ux_channel

Run:
  /tmp/ux314venv/bin/python examples/cart_document.py
"""
from __future__ import annotations

from ux_compose import (
    App,
    Component,
    MorphState,
    RefState,
    action,
    notify,
    update_with,
    doctor,
    scene,
    rise,
)
from ux_compose.htmx import Htmx
from ux_dom import Csp, Document, XElement
from ux_dom.dom import div, h1, p


class Cart(Component):
    id = "cart"
    # One sku per piece, per visitor. Session holds references, never a
    # number: Channel refuses `cart.count = 3` ("cart" is a risky key).
    lines = MorphState(())
    last_sku = RefState("")
    MAX_ITEMS = 99

    def render(self):
        return div(
            h1(f"Cart ({len(self.lines)})"),
            p(f"Last: {self.last_sku or '—'}"),
            id=self.id,
            className="cart",
        )

    @action(caps=())
    def add(self, sku: str = "item"):
        if len(self.lines) < self.MAX_ITEMS:
            self.lines = (*self.lines, sku)
        self.last_sku = sku
        plan = scene("cart-pop").enter(f"#{self.id}", rise.enter(ms=140))
        return update_with(self, plan, extra_ops=[notify(f"Added {sku}")])

    @action(caps=("orders.place",))
    def checkout(self):
        return [notify("Order placed")]


if __name__ == "__main__":
    document = Document(head=[], body=[], ensure_csrf_token=False).use(
        XElement(),
        Htmx(),
        Csp.auto(),
    )

    app = App.boot("Shop")
    app.use_dom(document)
    app.use_behavior().use_channel().use_motion()
    app.add(Cart)

    print("Level:", int(app.level), f"({app.level.label})")
    print("Document SSoT:", app._document is document)

    ops = app.dispatch("cart.add", sku="tee")
    print("add →")
    for op in ops:
        print(" ", op)

    # Cap Law offline under strict
    strict = App.boot("Shop", strict_caps=True)
    strict.use_dom(document)
    strict.use_behavior()
    strict.add(Cart)
    try:
        strict.dispatch("cart.checkout")
        print("UNEXPECTED checkout success")
    except Exception as e:
        print("Cap Law:", type(e).__name__, "— checkout refused offline under strict_caps")

    inst = Cart()
    inst.lines = ("tee",)
    inst.last_sku = "tee"
    body = inst.render()
    page = document(body)
    html = str(page)
    print("HTML head snippet:", html[:120].replace("\n", " "))
    print("HTML contains cart:", 'id="cart"' in html or "cart" in html)

    report = doctor([], fail=False)
    print("Doctor ok:", report.ok)
    print("Capabilities:", report.capabilities)
    print("Progressive L" + str(report.level_available))
