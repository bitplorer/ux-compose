"""A visitor's own kit data is per-visitor MorphState (the session plane).

Each case: Alice clicks through her own page, then a fresh page GET with
her cookie shows her value, and Bob's page GET does not. Channel runs on
its JSON store (``FileStateStore``, as under ``uxcompose serve dev``), so
tuples come back as lists. List cases click twice, so the second action
reads the stored list back. On RefState these fail: a page GET paints the
seed (ux-behavior docs/reference/STATE.md, "What a page load shows").
"""
from __future__ import annotations

import importlib
import re
from contextlib import suppress
from pathlib import Path

import pytest

from apps.atelier_shop.shop import Cart as ShopCart
from apps.pulse.routes.shop import Shop
from apps.pulseboard.widgets import PulseSlider, PulseWatchlist
from tests import visitor_flow
from ux_compose import App, ValidationError, button, control, div
from ux_compose.components.actionsheet import ActionSheet
from ux_compose.components.attachment import Attachment
from ux_compose.components.autosave import Autosave
from ux_compose.components.avatar import Avatar
from ux_compose.components.chat import Chat
from ux_compose.components.checkoutflow import CheckoutFlow
from ux_compose.components.chips import Chips
from ux_compose.components.choicegroup import ChoiceGroup
from ux_compose.components.colorpicker import ColorPicker
from ux_compose.components.combobox import Combobox
from ux_compose.components.command import Command
from ux_compose.components.comparetray import CompareTray
from ux_compose.components.coupon import Coupon
from ux_compose.components.datatable import DataTable
from ux_compose.components.datefield import DateField
from ux_compose.components.filedrop import FileDrop
from ux_compose.components.filterbar import FilterBar
from ux_compose.components.fileupload import FileUpload
from ux_compose.components.formlayout import FormLayout
from ux_compose.components.inlineedit import InlineEdit
from ux_compose.components.limitednote import LimitedNote
from ux_compose.components.login import Login
from ux_compose.components.multiselect import MultiSelect
from ux_compose.components.newsletter import Newsletter
from ux_compose.components.notifycenter import NotifyCenter
from ux_compose.components.optimisticlist import OptimisticList
from ux_compose.components.palette import Palette
from ux_compose.components.questionnaire import Questionnaire
from ux_compose.components.reorderlist import ReorderList
from ux_compose.components.search import Search
from ux_compose.components.searchbar import SearchBar
from ux_compose.components.shelf import Shelf
from ux_compose.components.shopview import ShopView
from ux_compose.components.shortcuts import Shortcuts
from ux_compose.components.slider import Slider
from ux_compose.components.signupform import SignupForm
from ux_compose.components.sliderfield import SliderField
from ux_compose.components.spinbutton import SpinButton
from ux_compose.components.table import Table
from ux_compose.components.tagsinput import TagsInput
from ux_compose.components.typeahead import Typeahead
from ux_compose.components.undosnack import UndoSnack
from ux_compose.components.wishlist import Wishlist
from ux_compose.components.wizard import Wizard


class Cart(ShopCart):
    """The atelier Cart plus an add control (the shop grid paints it elsewhere). Same name, same actions."""

    def render(self):
        return div(super().render(), button("Add", **control("cart.add", sku="linen-01")))


@pytest.fixture(autouse=True)
def _json_store(tmp_path, monkeypatch):
    """Channel.boot opens FileStateStore on this path (JSON values, as in serve dev)."""
    monkeypatch.setenv("UXCOMPOSE_STATE_STORE", str(tmp_path / "state.sqlite"))
    monkeypatch.delenv("REDIS_URL", raising=False)


def _click(asgi, cookie, action, sealed=None, form=None):
    """Type *form* into this visitor's own page, then fire *action* as the browser does."""
    cookie, html = visitor_flow.visit(asgi, cookie)
    r = visitor_flow.post(asgi, cookie, visitor_flow.browser_intent(html, action, sealed, form))
    stored = r.json()["ok"] or action == "login.submit"  # it stores the text and refuses it
    assert stored, (action, r.text[:300])
    return cookie


def _seq(*ids):
    """True when the ids appear in this order on the page."""
    pattern = re.compile(".*".join(re.escape(f'id="{i}"') for i in ids), re.S)
    return lambda html: bool(pattern.search(html))


def _on(button_class, key, value):
    """True when the control sealed with ``key=value`` carries *button_class*."""
    pattern = re.compile(rf'{re.escape(button_class)}[^>]*&quot;{key}&quot;:&quot;{re.escape(value)}&quot;')
    return lambda html: bool(pattern.search(html))


def _gone(needle):
    """True when *needle* is no longer on the page."""
    return lambda html: needle not in html


# component, clicks (action, sealed, form), what Alice's page shows afterwards and Bob's does not
CASES = [
    (Chat, [("chat.set_field", {}, {"text": "zzdraft"})], 'value="zzdraft"'),
    (Autosave, [("autosave.type", {}, {"text": "zzautosave"})], "zzautosave"),
    (ActionSheet, [("actionsheet.open_sheet", {}, {}), ("actionsheet.pick", {"key": "pin"}, {})], "Last pick · pin"),
    (TagsInput, [("tagsinput.add", {}, {"tag": "zza"}), ("tagsinput.add", {}, {"tag": "zzb"})], ("Remove zza", "Remove zzb")),
    (TagsInput, [("tagsinput.set_field", {}, {"tag": "zzdraft"})], 'value="zzdraft"'),
    (Wishlist, [("wishlist.toggle", {"sku": "oak"}, {}), ("wishlist.toggle", {"sku": "wool"}, {})], "3 saved."),
    (CompareTray, [("compare.toggle", {"sku": "wool"}, {}), ("compare.toggle", {"sku": "linen"}, {})], 'is-on" id="cmp-wool"'),
    (Chips, [("chips.add", {"tag": "oak"}, {}), ("chips.add", {"tag": "wool"}, {})], ('id="chip-oak"', 'id="chip-wool"')),
    (ChoiceGroup, [("choices.toggle_extra", {"key": "box"}, {}), ("choices.toggle_extra", {"key": "note"}, {})],
     _on("btn-secondary", "key", "note")),
    (MultiSelect, [("multiselect.toggle_open", {}, {}), ("multiselect.toggle", {"key": "oak"}, {}),
                   ("multiselect.toggle", {"key": "wool"}, {})], _on('aria-selected="true"', "key", "wool")),
    (DataTable, [("table.toggle_row", {"sku": "oak-02"}, {}), ("table.toggle_row", {"sku": "wool-03"}, {})], "2 selected"),
    (Table, [("table.toggle_row", {"sku": "oak-02"}, {}), ("table.archive", {}, {})],
     lambda html: 'id="row-oak-02"' not in html and 'id="row-wool-03"' in html),  # the rows left after archive
    (ColorPicker, [("colorpicker.set_field", {}, {"hex": "#123abc"})], "#123abc"),
    (DateField, [("datefield.set_window", {"key": "week"}, {})], "2026-08-27"),
    (InlineEdit, [("inline.edit", {}, {}), ("inline.save", {}, {"text": "Zzshirt"})], "Zzshirt"),
    (LimitedNote, [("limited.type", {}, {"text": "zznote"})], "zznote"),
    (ReorderList, [("reorder.down", {"sku": "linen"}, {}), ("reorder.down", {"sku": "linen"}, {})],
     _seq("ord-oak", "ord-wool", "ord-linen", "ord-clay")),
    (FormLayout, [("formlayout.set_field", {"field": "name"}, {"name": "Zzname"})], 'value="Zzname"'),
    (Questionnaire, [("questionnaire.choose", {"question": "fit", "key": "close"}, {}),
                     ("questionnaire.choose", {"question": "when", "key": "later"}, {})],
     _on('aria-checked="true"', "key", "later")),
    (Wizard, [("wizard.next", {}, {"name": "Zzada"})], "Hello Zzada"),
    (Wizard, [("wizard.next", {}, {"name": "Zzada"}), ("wizard.choose", {"piece": "wool"}, {})], "Zzada · wool"),
    (CheckoutFlow, [("checkout.next", {}, {"name": "Zzada"})], "Hello Zzada"),
    (Login, [("login.submit", {}, {"email": "zz@x.test"})], 'value="zz@x.test"'),
    (Login, [("login.set_mode", {"mode": "signup"}, {}),
             ("login.submit", {}, {"name": "Zzname"})], 'value="Zzname"'),
    (SearchBar, [("searchbar.set_field", {}, {"q": "zzq"})], 'value="zzq"'),
    (FilterBar, [("filterbar.set_field", {}, {"q": "zzq"})], 'value="zzq"'),
    (Newsletter, [("newsletter.set_field", {}, {"email": "zz@x.test"})], 'value="zz@x.test"'),
    (Attachment, [("attachment.remove", {"name": "board.pdf"}, {}), ("attachment.add", {"name": "sketch.png"}, {})],
     ("Remove sketch.png", _gone("Remove board.pdf"))),
    (FileDrop, [("filedrop.add", {"name": "linen.jpg"}, {}), ("filedrop.add", {"name": "oak.pdf"}, {})], 'id="file-1"'),
    (FileUpload, [("fileupload.add", {"name": "sketch.png"}, {}), ("fileupload.remove", {"name": "moodboard.pdf"}, {})],
     ("<span>sketch.png", _gone("<span>moodboard.pdf"))),
    (UndoSnack, [("undo.remove", {"sku": "oak"}, {})], "Removed oak."),
    (UndoSnack, [("undo.remove", {"sku": "oak"}, {}), ("undo.restore", {}, {})], _seq("undo-linen", "undo-wool", "undo-oak")),
    (NotifyCenter, [("inbox.mark_read", {}, {})], 'data-unread="0"'),
    (SpinButton, [("spinbutton.inc", {}, {}), ("spinbutton.inc", {}, {})], 'aria-valuenow="4"'),
    (Slider, [("slider.set_value", {}, {"value": "73"})], 'aria-valuenow="73"'),
    (SliderField, [("slider.set", {"n": "75"}, {})], ">75%<"),
    (PulseSlider, [("desk_horizon.set_value", {}, {"value": "55"})], 'aria-valuenow="55"'),
    (PulseWatchlist, [("desk_watch.toggle", {"sku": "oslo"}, {}), ("desk_watch.toggle", {"sku": "harbor"}, {})],
     _on("bg-teal-700", "sku", "oslo")),
    (Coupon, [("coupon.check", {"code": "HOUSE10"}, {}), ("coupon.redeem", {}, {})], "Held · 10 off."),
    (Combobox, [("combobox.type_query", {}, {"q": "zzq"})], 'value="zzq"'),
    (Command, [("command.open_pal", {}, {}), ("command.type_query", {}, {"q": "zzq"})], 'value="zzq"'),
    (Typeahead, [("typeahead.query_hits", {}, {"q": "zzq"})], 'value="zzq"'),
    (Avatar, [("avatar.rename", {}, {})], "Oak Atelier"),
    (ShopView, [("shopview.show_detail", {"sku": "oak"}, {})], "Quarter-sawn oak"),
    (OptimisticList, [("optcart.add_optimistic", {}, {}), ("optcart.add_optimistic", {}, {})],
     lambda html: html.count("tee…") == 2),
    (Cart, [("cart.add", {}, {}), ("cart.add", {}, {})], 'data-count="2"'),
    (Shop, [("shop.add", {"sku": "oak-tray"}, {}), ("shop.add", {"sku": "oak-tray"}, {})], "2 items"),
]


def _ids(case):
    return f"{case[0].__name__}-{case[1][-1][0]}"


def _shown(check, html):
    return check(html) if callable(check) else check in html


@pytest.mark.parametrize("case", CASES, ids=_ids)
def test_alice_sees_her_value_on_page_load_and_bob_does_not(case):
    component, clicks, shows = case
    app, asgi, _inst = visitor_flow.boot(component, "UserData")
    assert type(app._channel.state).__name__ == "FileStateStore"
    alice, _seed = visitor_flow.visit(asgi)
    for action, sealed, form in clicks:
        alice = _click(asgi, alice, action, sealed, form)
    _, alice_page = visitor_flow.visit(asgi, alice)
    _, bob_page = visitor_flow.visit(asgi)
    for check in shows if isinstance(shows, tuple) else (shows,):
        assert _shown(check, alice_page), check
        assert not _shown(check, bob_page), check


_LONG = "z" * 10_000
# component, opener, action, sealed (picks the control), typed into the form (as the browser posts it)
QUERY_CASES = [
    (Combobox, None, "combobox.type_query", {}, {"q": _LONG}),
    (Combobox, None, "combobox.set_field", {}, {"q": _LONG}),
    (Command, "command.open_pal", "command.type_query", {}, {"q": _LONG}),
    (Command, "command.open_pal", "command.set_field", {}, {"q": _LONG}),
    (Typeahead, None, "typeahead.query_hits", {}, {"q": _LONG}),
    (SearchBar, None, "searchbar.set_field", {}, {"q": _LONG}),
    (FilterBar, None, "filterbar.set_field", {}, {"q": _LONG}),
    (Search, None, "search.type", {}, {"q": _LONG}),
]


@pytest.mark.parametrize("case", QUERY_CASES, ids=lambda c: f"{c[0].__name__}-{c[2]}")
def test_a_10kb_query_is_stored_and_painted_capped(case, tmp_path):
    """Per-visitor query MorphState is capped at 200 chars, not Channel's 256 KB request limit."""
    component, opener, action, sealed, typed = case
    _app, asgi, _inst = visitor_flow.boot(component, "QueryCap")
    alice, _ = visitor_flow.visit(asgi)
    if opener:
        assert visitor_flow.browser_post(asgi, alice, opener).status_code == 200
    r = visitor_flow.browser_post(asgi, alice, action, sealed, typed)
    assert r.status_code == 200 and r.json()["ok"] is True, r.text[:300]
    page = visitor_flow.visit(asgi, alice)[1]
    assert "z" * 200 in page and "z" * 201 not in page
    store = b"".join(p.read_bytes() for p in tmp_path.glob("state.sqlite*"))
    assert b"z" * 200 in store and b"z" * 201 not in store


# component, openers (action, sealed), action, sealed, typed field, cap
TYPED_CASES = [
    (Chat, (), "chat.set_field", {}, "text", 500),
    (TagsInput, (), "tagsinput.set_field", {}, "tag", 64),
    (TagsInput, (), "tagsinput.add", {}, "tag", 64),
    (FormLayout, (), "formlayout.set_field", {"field": "note"}, "note", 500),
    (FormLayout, (), "formlayout.submit", {}, "note", 500),
    (Newsletter, (), "newsletter.set_field", {}, "email", 255),
    (SignupForm, (), "signup.submit", {}, "email", 255),
    (Coupon, (), "coupon.check", {}, "code", 64),
    (Wizard, (), "wizard.next", {}, "name", 200),
    (CheckoutFlow, (), "checkout.next", {}, "name", 200),
    (Login, (), "login.submit", {}, "email", 255),
    (Login, (("login.set_mode", {"mode": "signup"}),), "login.submit", {}, "name", 200),
    (LimitedNote, (), "limited.type", {}, "text", 500),
    (Autosave, (), "autosave.type", {}, "text", 2000),
    (InlineEdit, (("inline.edit", {}),), "inline.save", {}, "text", 200),
    (ColorPicker, (), "colorpicker.set_field", {}, "hex", 32),
]


@pytest.mark.parametrize("case", TYPED_CASES, ids=lambda c: f"{c[0].__name__}-{c[2]}-{c[4]}")
def test_a_10kb_typed_field_is_stored_capped(case, tmp_path):
    """Every typed per-visitor MorphState string is capped, not held at Channel's 256 KB request limit."""
    component, openers, action, sealed, field, cap = case
    _app, asgi, _inst = visitor_flow.boot(component, "TypedCap")
    alice, _ = visitor_flow.visit(asgi)
    for opener, opener_sealed in openers:
        assert visitor_flow.browser_post(asgi, alice, opener, opener_sealed).status_code == 200
    r = visitor_flow.browser_post(asgi, alice, action, sealed, {field: _LONG})
    assert r.status_code in (200, 422), r.text[:300]  # 422: the action stores the text and refuses it
    store = b"".join(p.read_bytes() for p in tmp_path.glob("state.sqlite*")).lower()  # coupon codes are upper-cased
    assert b"z" * cap in store and b"z" * (cap + 1) not in store


def test_tags_are_bounded_in_count():
    """Each typed tag is a new chip: the set stops at ``MAX_TAGS``."""
    app = App.boot("TagCount")
    app.add(TagsInput)
    inst = app.behavior.get(TagsInput.id)
    for i in range(TagsInput.MAX_TAGS + 1):
        app.dispatch("tagsinput.add", tag=f"t{i}")
    assert len(inst.tags) == TagsInput.MAX_TAGS == 20


class _Gate(Login):
    """Only an address the form accepts gets as far as ``authenticate``."""

    id = "login"
    asked = False

    def authenticate(self, **_given):
        self.asked = True
        return self.Reject("no")


@pytest.mark.parametrize(
    "component,stage,action,extra,accepted",
    [(Newsletter, ("newsletter.set_field", {}), "newsletter.subscribe", {}, "done"),
     (SignupForm, ("signup.submit", {}), "signup.submit", {}, "ok"),
     (_Gate, ("login.submit", {}), "login.submit", {"password": "password12"}, "asked")],
    ids=["newsletter", "signup", "login"],
)
@pytest.mark.parametrize(
    "email,ok",
    [("ada@atelier.test", True), ("ada@atelier.test" + "m" * 1000, False),
     (" ada@atelier.test" + "m" * 1000, False),  # a stripped space must not make room for the 255th char
     ("ada@atelier.test" + "m" * 238 + " " + "m" * 1000, False),  # space is the 255th char: cut, then stripped
     ("ada@atelier.test" + "m" * 238 + " " + "m" * 1000, False)],
    ids=["valid", "1016-chars", "leading-space", "space-at-255", "nbsp-at-255"],
)
@pytest.mark.parametrize("posted", [True, False], ids=["posted", "stored"])
def test_an_over_long_email_is_refused_not_cut_down(component, stage, action, extra, accepted, email, ok, posted):
    """A longer address than 254 is refused, never accepted as its first 254.

    ``stored``: the address is typed first, then submit posts no email and reads the store.
    """
    app = App.boot("EmailCap", strict_caps=False)
    app.add(component)
    inst = app.behavior.get(component.id)
    if not posted:
        with suppress(ValidationError):  # SignupForm and Login store and refuse in one action
            app.dispatch(stage[0], email=email, **stage[1])
    with suppress(ValidationError) if ok else pytest.raises(ValidationError):  # _Gate refuses a good one too
        app.dispatch(action, **({"email": email} if posted else {}), **extra)
    assert bool(getattr(inst, accepted)) is ok


@pytest.mark.parametrize(
    "component,action", [(Palette, "palette.type"), (Shelf, "shelf.set_query"), (Shortcuts, "shortcuts.type")]
)
def test_a_sealed_query_is_capped_when_dispatched(component, action):
    """No input: ``q`` is sealed in the control's args, so only server code can pass a long one."""
    app = App.boot("QueryCapDispatch")
    app.add(component)
    inst = app.behavior.get(component.id)
    app.dispatch(action, q=_LONG)
    assert inst.query == "z" * 200


def test_a_rewritten_sealed_query_is_refused_on_the_wire():
    """The browser cannot carry a long query to Shelf: rewritten sealed args are a 401."""
    _app, asgi, _inst = visitor_flow.boot(Shelf, "QueryCapSealed")
    alice, html = visitor_flow.visit(asgi)
    intent = visitor_flow.browser_intent(html, "shelf.set_query", {"q": "oak"})
    intent["args"] = {**intent["args"], "q": _LONG}
    r = visitor_flow.post(asgi, alice, intent)
    assert r.status_code == 401 and "sealed-args mismatch" in r.text


@pytest.mark.parametrize("component,add", [(ShopCart, "cart.add"), (Shop, "shop.add")], ids=["atelier", "pulse"])
def test_a_cart_holds_skus_only_and_is_bounded(component, add):
    """One sku per piece (a count is derived, never stored), capped at ``MAX_ITEMS``."""
    app = App.boot("CartBound")
    app.add(component)
    inst = app.behavior.get(component.id)
    app.dispatch(add, sku="oak-tray")
    app.dispatch(add, sku="oak-tray")
    assert list(inst.lines) == ["oak-tray", "oak-tray"]
    inst.lines = ("oak-tray",) * component.MAX_ITEMS
    app.dispatch(add, sku="oak-tray")
    assert len(inst.lines) == component.MAX_ITEMS == 99

def _ui_md_cart():
    """The Cart taught in docs/guides/UI.md, exactly as written there."""
    text = (Path(__file__).resolve().parents[2] / "docs" / "guides" / "UI.md").read_text(encoding="utf-8")
    block = text.split("\n## Cart\n", 1)[1].split("```python\n", 1)[1].split("```", 1)[0]
    ns: dict = {"__name__": "ui_md_cart"}
    exec(compile(block, "docs/guides/UI.md", "exec"), ns)
    return ns["Cart"]


@pytest.mark.parametrize(
    "load", [lambda: importlib.import_module("examples.cart").Cart, _ui_md_cart], ids=["examples-cart", "ui-md-cart"]
)
def test_the_taught_cart_runs_live_on_channel(load):
    """The cart examples run on Channel unchanged, each visitor with an own cart."""
    cart = load()
    app, asgi, _inst = visitor_flow.boot(cart, "LiveCart")
    alice, _ = visitor_flow.visit(asgi)
    for _ in range(2):
        alice = _click(asgi, alice, "cart.add", {"sku": "tee"})
    assert "Items: 2" in visitor_flow.visit(asgi, alice)[1]
    assert "Items: 0" in visitor_flow.visit(asgi)[1]

def test_table_archive_stores_skus_not_rows(tmp_path):
    """Archive keeps the archived skus only: no row copy and no price in the session store."""
    app, asgi, _inst = visitor_flow.boot(Table, "TableStore")
    alice, _ = visitor_flow.visit(asgi)
    alice = _click(asgi, alice, "table.toggle_row", {"sku": "oak-02"})
    alice = _click(asgi, alice, "table.archive")
    page = visitor_flow.visit(asgi, alice)[1]
    assert 'id="row-oak-02"' not in page and "$96" in page  # rows still painted from ROWS
    store = b"".join(p.read_bytes() for p in tmp_path.glob("state.sqlite*"))
    assert b"oak-02" in store  # the archive is in the store ...
    assert b"price" not in store  # ... but no row copy
    for _sku, cols in Table.ROWS:
        assert f'"{cols["price"]}"'.encode() not in store, cols["price"]
