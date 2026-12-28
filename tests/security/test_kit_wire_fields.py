"""Every rendered control, posted the way ux-channel.js fireControl does.

``args`` is ``data-channel-args``, ``cap`` is ``data-channel-cap``, and
``form`` is every named field of the enclosing form plus the control's own
name and value. Each field carries a marker. After ``POST /ux-channel/action``
the marker has to be in the component's public state.

Each action names the inputs it accepts. A ``set_field`` stores the one
field its control names, under the input's own name. Login and Otp accept
the password and the code and never store them. ``FilterBar.choose``
accepts ``q`` and does not store it. RefState is per visitor, so state is
read as the posting visitor.
"""
from __future__ import annotations

import json
from html.parser import HTMLParser

from tests import visitor_flow
from ux_compose.components.chat import Chat
from ux_compose.components.colorpicker import ColorPicker
from ux_compose.components.combobox import Combobox
from ux_compose.components.command import Command
from ux_compose.components.filterbar import FilterBar
from ux_compose.components.formlayout import FormLayout
from ux_compose.components.login import Login
from ux_compose.components.newsletter import Newsletter
from ux_compose.components.otp import Otp
from ux_compose.components.searchbar import SearchBar
from ux_compose.components.spinbutton import SpinButton
from ux_compose.components.tagsinput import TagsInput
from ux_compose.components.typeahead import Typeahead

_VOID = {
    "input", "br", "img", "meta", "link", "hr", "area", "base",
    "col", "embed", "source", "track", "wbr",
}
_KITS = (
    ("formlayout", FormLayout, None),
    ("login", Login, None),
    ("newsletter", Newsletter, None),
    ("otp", Otp, None),
    ("combobox", Combobox, None),
    ("command", Command, "command.open_pal"),
    ("chat", Chat, None),
    ("tagsinput", TagsInput, None),
    ("searchbar", SearchBar, None),
    ("filterbar", FilterBar, None),
    ("spinbutton", SpinButton, None),
    ("colorpicker", ColorPicker, None),
    ("typeahead", Typeahead, None),
)
# Form fields an action writes into public state. Anything else is not stored.
_KEEPS = {
    ("login", "toggle_password"): frozenset({"email"}),  # the password is never stored
    ("login", "submit"): frozenset({"email"}),
    ("newsletter", "subscribe"): frozenset({"email"}),
    ("combobox", "type_query"): frozenset({"q"}),
    ("command", "type_query"): frozenset({"q"}),
    ("chat", "send"): frozenset({"text"}),
    ("tagsinput", "add"): frozenset({"tag"}),
    ("searchbar", "search"): frozenset({"q"}),
    ("spinbutton", "set_value"): frozenset({"value"}),
    ("typeahead", "query_hits"): frozenset({"q"}),
    ("formlayout", "submit"): frozenset({"name", "email", "note"}),
}
_NEVER_KEPT = frozenset({"password", "code"})


def _kept(row):
    """What *row*'s action stores. ``set_field`` stores the field its control names."""
    if row["method"] == "set_field":
        return frozenset({row["sealed"].get("field", "")}) - _NEVER_KEPT
    return _KEEPS.get((row["kit"], row["method"]), frozenset())


class _Node:
    def __init__(self, tag, attrs, parent):
        self.tag = tag
        self.attrs = dict(attrs)
        self.parent = parent
        self.kids = []


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = _Node("#root", {}, None)
        self.cur = self.root
        self.all = []

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs, self.cur)
        self.cur.kids.append(node)
        self.all.append(node)
        if tag not in _VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        node = _Node(tag, attrs, self.cur)
        self.cur.kids.append(node)
        self.all.append(node)

    def handle_endtag(self, tag):
        cur = self.cur
        while cur is not self.root and cur.tag != tag:
            cur = cur.parent
        if cur is not self.root:
            self.cur = cur.parent


def _walk(node):
    for kid in node.kids:
        yield kid
        yield from _walk(kid)


def _closest_form(node):
    while node is not None and node.tag != "form":
        node = node.parent
    return node


def _marker(name, typ, kit, nth):
    kind = (typ or "").lower()
    key = (name or "").lower()
    if key == "email" or kind == "email":
        return f"ada.{kit}.{nth}@x.test"
    if key in {"code", "otp"}:
        return f"{100000 + (nth % 900000):06d}"
    if kind == "number" or key == "value":
        return "6"
    if key in {"hex", "color"} or kind == "color":
        return "#a1b2c3"
    return f"marker-{kit}-{key}-{nth}"


def _public_state(inst):
    out = {}
    for cls in type(inst).mro():
        for name, attr in vars(cls).items():
            if name.startswith("_"):
                continue
            if type(attr).__name__ in {"RefState", "MorphState", "Field"}:  # Field: ux-behavior's descriptor
                out[name] = getattr(inst, name)
    for name, val in vars(inst).items():
        if name.startswith("_") or callable(val):
            continue
        if isinstance(val, (str, int, float, bool, dict, list, tuple)) or val is None:
            out[name] = val
    return out


def _holds(state, marker):
    if _has(state, marker):
        return True
    if isinstance(marker, str) and marker.isdigit():
        return _has(state, int(marker))
    return False


def _has(node, needle):
    if node == needle:
        return True
    if isinstance(needle, str) and isinstance(node, str):
        return needle in node
    if isinstance(node, dict):
        return any(_has(val, needle) for val in node.values())
    if isinstance(node, (list, tuple)):
        return any(_has(val, needle) for val in node)
    return False


def _controls(html):
    tree = _Tree()
    tree.feed(html)
    found = []
    for node in tree.all:
        action = node.attrs.get("data-channel-action")
        if not action:
            continue
        form = {}
        types = {}
        host = _closest_form(node)
        if host is not None:
            for kid in _walk(host):
                if kid.tag not in {"input", "textarea", "select"}:
                    continue
                name = kid.attrs.get("name")
                if not name or name.startswith("_ux_") or kid.attrs.get("type") in {"button", "submit"}:
                    continue
                form[name] = kid.attrs.get("value", "")
                types[name] = kid.attrs.get("type", "")
        if node.tag in {"input", "textarea", "select"} and node.attrs.get("name"):
            form.setdefault(node.attrs["name"], node.attrs.get("value", ""))
            types.setdefault(node.attrs["name"], node.attrs.get("type", ""))
        found.append(
            {
                "action": action,
                "sealed": json.loads(node.attrs.get("data-channel-args") or "{}"),
                "cap": node.attrs.get("data-channel-cap"),
                "form": form,
                "types": types,
            }
        )
    return found


def _boot(component, prelude):
    """A fresh app and one visitor, with *prelude* clicked as that visitor."""
    app, asgi, inst = visitor_flow.boot(component, "WireFields")
    cookie, html = visitor_flow.visit(asgi)
    if prelude:
        ctrl = next(c for c in _controls(html) if c["action"] == prelude)
        r = visitor_flow.post(
            asgi, cookie, {"action": prelude, "args": ctrl["sealed"], "cap": ctrl["cap"]}
        )
        assert r.status_code == 200, r.text[:240]
        cookie, html = visitor_flow.visit(asgi, cookie)
    return app, asgi, inst, cookie, html


def _post_row(kit, component, prelude):
    # One instance per control. A later click must not inherit an earlier marker.
    *_listing, listed_html = _boot(component, prelude)
    controls = _controls(listed_html)
    rows = []
    for nth, _listed in enumerate(controls):
        app, asgi, inst, cookie, html = _boot(component, prelude)
        ctrl = _controls(html)[nth]
        markers = {
            name: _marker(name, ctrl["types"].get(name, ""), kit, nth)
            for name in ctrl["form"]
        }
        response = visitor_flow.post(
            asgi,
            cookie,
            {
                "action": ctrl["action"],
                "args": ctrl["sealed"],
                "cap": ctrl["cap"],
                "form": markers,
            },
        )
        with visitor_flow.reading(app, cookie):
            row = _row(kit, inst, ctrl, markers, response)
        rows.append(row)
    return rows


def _row(kit, inst, ctrl, markers, response):
    """What one click left in *inst*. Call while reading as the visitor."""
    state = _public_state(inst)
    missing = [name for name, marker in markers.items() if not _holds(state, marker)]
    chip = ""
    if ctrl["action"] == "filterbar.choose":
        key = str(ctrl["sealed"].get("key", ""))
        if str(inst.which) != key:
            chip = key
    return {
        "kit": kit,
        "method": ctrl["action"].split(".", 1)[1],
        "action": ctrl["action"],
        "sealed": ctrl["sealed"],
        "status": response.status_code,
        "missing": missing,
        "chip": chip,
        "body": response.text[:240],
        "fields": sorted(markers),
        "email": str(getattr(inst, "email", "") or ""),
        "authed": bool(getattr(inst, "authed", False)),
    }


def _all_rows():
    out = []
    for kit, component, prelude in _KITS:
        out.extend(_post_row(kit, component, prelude))
    return out


def _line(row):
    lost = ",".join(row["missing"]) or "-"
    chip = f" chip={row['chip']}" if row["chip"] else ""
    return f"{row['action']} {row['sealed']} lost={lost}{chip} status={row['status']}"


def test_posted_fields_are_stored_only_where_expected():
    """Every control binds (200, no error) and stores exactly its expected names."""
    bad = []
    for row in _all_rows():
        kept = _kept(row)
        fields = set(row["fields"])
        missing = set(row["missing"])
        extra = sorted(name for name in fields if name not in kept and name not in missing)
        absent = sorted(name for name in kept if name in fields and name in missing)
        if row["status"] != 200 or "unexpected keyword" in row["body"] or extra or absent or row["chip"]:
            bad.append(
                f"{_line(row)} extra={extra} absent={absent}"
            )
    assert bad == [], "\n".join(bad)


def test_login_set_mode_does_not_inherit_another_controls_email():
    """Each control is a fresh instance. A shared one would keep a prior email."""
    rows = [row for row in _post_row("login", Login, None) if row["method"] == "set_mode"]
    assert rows
    assert all(row["email"] == "" for row in rows), rows


def test_used_otp_code_is_cleared():
    """Verify spends the code. The marker is gone, as Login.submit clears the password."""
    rows = [row for row in _post_row("otp", Otp, None) if row["method"] == "verify"]
    assert len(rows) == 1
    assert rows[0]["status"] == 200, rows[0]["body"]
    assert "code" in rows[0]["missing"], rows[0]


def _kit_row(kit, method, **sealed):
    component = next(component for name, component, _prelude in _KITS if name == kit)
    prelude = next(prelude for name, _component, prelude in _KITS if name == kit)
    rows = [
        row
        for row in _post_row(kit, component, prelude)
        if row["method"] == method
        and all(row["sealed"].get(key) == value for key, value in sealed.items())
    ]
    assert len(rows) == 1, rows
    return rows[0]


def test_login_set_field_keeps_the_email_never_the_password():
    for field, lost in (("email", ["password"]), ("password", ["email", "password"])):
        row = _kit_row("login", "set_field", field=field)
        assert row["status"] == 200, row["body"]
        assert sorted(row["missing"]) == lost, row
        assert row["authed"] is False


def test_login_submit_keeps_email_and_clears_password():
    row = _kit_row("login", "submit")
    assert row["status"] == 200, row["body"]
    assert "email" not in row["missing"]
    assert "password" in row["missing"]
    assert row["authed"] is True


def test_formlayout_stores_the_default_fields():
    """set_field stores its own field; submit stores the whole form."""
    for field in ("name", "email", "note"):
        row = _kit_row("formlayout", "set_field", field=field)
        assert row["status"] == 200, row["body"]
        assert field not in row["missing"], row
    submit = _kit_row("formlayout", "submit")
    assert submit["status"] == 200, submit["body"]
    assert submit["missing"] == [], submit
