"""Smoke: every catalog Component adds, renders, and a public verb dispatches."""
from __future__ import annotations

import pytest

from ux_compose import App, HAS_DOM


def test_catalog_loads():
    from examples.catalog import PATTERNS, all_components, GROUPS

    assert len(PATTERNS) >= 60
    assert "Foundation" in GROUPS
    comps = all_components()
    ids = [getattr(c, "id", "") for c in comps]
    assert len(ids) == len(set(ids)), f"duplicate Component.id: {ids}"
    slugs = [p["slug"] for p in PATTERNS]
    assert len(slugs) == len(set(slugs)), f"duplicate slug: {slugs}"


def test_each_pattern_renders_and_public_dispatch():
    from examples.catalog import PATTERNS

    app = App.boot("Ex", strict_caps=False)
    classes = []
    for row in PATTERNS:
        classes.append(row["component"])
        classes.extend(row.get("companions") or ())
    app.add(*classes)

    for row in PATTERNS:
        inst = None
        b = app.behavior
        get = getattr(b, "get", None)
        cid = getattr(row["component"], "id", "")
        if callable(get):
            try:
                inst = get(cid)
            except Exception:
                inst = None
        if inst is None:
            inst = row["component"]()
        if HAS_DOM:
            tree = inst.render()
            assert tree is not None
            html = inst.__render__(pretty=False)
            assert cid in html

    # A handful of public verbs — must return a list of Ops.
    for action, kwargs in (
        ("counter.inc", {"sku": "tick"}),
        ("toggle.flip", {}),
        ("tabs.select", {"tab": "make"}),
        ("shelf.set_query", {"q": "oak"}),
        ("search.type", {"q": "wool"}),
        ("stepper.next", {}),
        ("motionbox.hop", {}),
        ("appshell.go", {"key": "bag"}),
        ("choices.set_finish", {"key": "wax"}),
        ("carousel.next", {}),
        ("wishlist.toggle", {"sku": "oak"}),
        ("progress.bump", {}),
        ("calendar.pick", {"day": "2026-08-21"}),
    ):
        ops = app.dispatch(action, **kwargs)
        assert isinstance(ops, list)


def test_catalog_does_not_teach_stored_secrets():
    """OTP digits and the password secret are never stored; the catalog must not say otherwise."""
    from examples.catalog import PATTERNS

    rows = {p["slug"]: p for p in PATTERNS}
    for slug in ("otp", "password"):
        text = " ".join(str(rows[slug][k]) for k in ("kicker", "summary", "detail"))
        for stale in ("digits RefState", "secret is RefState", "holds the draft", "Typing is public"):
            assert stale not in text, (slug, stale)
        assert "never stored" in text, slug


def test_protected_actions_fail_closed_offline():
    from examples.foundation import Counter
    from examples.live_caps import LiveOrder

    app = App.boot("Ex", strict_caps=True)
    app.add(Counter, LiveOrder)
    with pytest.raises(Exception):
        app.dispatch("counter.reset")
    with pytest.raises(Exception):
        app.dispatch("liveorder.place")

    from examples.fields import OtpGate
    from examples.commerce_more import Coupon
    from examples.systems import Stepper

    app.add(OtpGate, Coupon, Stepper)
    with pytest.raises(Exception):
        app.dispatch("otpgate.verify")
    with pytest.raises(Exception):
        app.dispatch("coupon.redeem")
    # Stepper is the canonical components/ wizard; finish spends a Cap.
    with pytest.raises(Exception):
        app.dispatch("stepper.finish")
    # The verb exists: with caps off it dispatches, so the raise above is the Cap.
    loose = App.boot("Ex", strict_caps=False)
    loose.add(Stepper)
    assert isinstance(loose.dispatch("stepper.finish"), list)


def test_the_motion_example_paints_first_and_plays_then():
    from examples.motion_xor import MotionBox
    from ux_compose.wire.caps import ops_to_wire

    app = App.boot("Ex", strict_caps=False).use_behavior().use_motion()
    app.add(MotionBox)
    names = [op["op"] for op in ops_to_wire(app.dispatch("motionbox.hop"))]
    assert names.index("morph") < names.index("transition.play")
