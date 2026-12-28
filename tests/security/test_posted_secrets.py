"""A posted secret is never painted into a page, for any visitor.

A password, an OTP code, and any ``type=password`` input stay out of the
HTML. The other visitor is a second browser (its own cookie) on the same
process.
"""
from __future__ import annotations

from tests import visitor_flow
from tests.security.test_kit_wire_fields import _KITS, _Tree, _controls
from ux_compose import App
from ux_compose.components.login import Login
from ux_compose.components.otp import Otp
from ux_compose.components.passwordfield import PasswordField

_PASSWORD = "pw-SECRET-99"
_CODE = "482916"


def _serve(component):
    """A fresh app and visitor A (``asgi.state.cookie``), who has seen the page."""
    _app, asgi, inst = visitor_flow.boot(component, "Secrets")
    asgi.state.cookie, _html = visitor_flow.visit(asgi)
    return asgi, inst


def _post(asgi, ctrl, form):
    """Visitor A clicks *ctrl* with *form*."""
    return visitor_flow.post(
        asgi,
        asgi.state.cookie,
        {"action": ctrl["action"], "args": ctrl["sealed"], "cap": ctrl["cap"], "form": form},
    )


def _control(asgi, action, **sealed):
    """The *action* control on visitor A's own page (its Cap names A)."""
    _cookie, html = visitor_flow.visit(asgi, asgi.state.cookie)
    for ctrl in _controls(html):
        if ctrl["action"] != action:
            continue
        if all(ctrl["sealed"].get(key) == value for key, value in sealed.items()):
            return ctrl
    raise AssertionError(f"no {action} {sealed}")


def _pages(asgi, _inst):
    """Visitor A's page, then a new visitor B's page."""
    return [visitor_flow.visit(asgi, asgi.state.cookie)[1], visitor_flow.visit(asgi)[1]]

def test_posted_password_is_absent_from_every_visitors_page():
    asgi, inst = _serve(Login)
    ctrl = _control(asgi, "login.set_field", field="password")
    posted = _post(asgi, ctrl, {"email": "ada-a@x.test", "password": _PASSWORD})
    assert posted.status_code == 200, posted.text
    for html in _pages(asgi, inst):
        assert _PASSWORD not in html
        password = _input(html, "login-password")
        assert password.get("value", "") == ""
    reveal = _control(asgi, "login.toggle_password")
    revealed = _post(asgi, reveal, {"email": "ada-a@x.test", "password": _PASSWORD})
    assert revealed.status_code == 200, revealed.text
    for html in _pages(asgi, inst):
        assert _PASSWORD not in html
        assert _input(html, "login-password").get("value", "") == ""


def test_posted_otp_code_is_absent_from_every_visitors_page():
    asgi, inst = _serve(Otp)
    ctrl = _control(asgi, "otp.set_field", field="code")
    posted = _post(asgi, ctrl, {"code": _CODE})
    assert posted.status_code == 200, posted.text
    for html in _pages(asgi, inst):
        assert _CODE not in html
        assert _input(html, "otp-code").get("value", "") == ""


def test_every_password_type_input_renders_empty():
    """Login and PasswordField have ``type=password``. A posted value is not its ``value``."""
    found = []
    for kit, component, prelude in (*_KITS, ("passwordfield", PasswordField, None)):
        app = App.boot(kit, strict_caps=False)
        app.add(component)
        inst = app.behavior.get(component.id)
        if prelude:
            with app.trust():
                app.dispatch(prelude)
        for node in _controls(str(inst.render())):
            for name, typ in node["types"].items():
                if typ == "password":
                    found.append((kit, name, node["form"].get(name, "")))
    assert {kit for kit, _name, _value in found} == {"login", "passwordfield"}
    asgi, inst = _serve(Login)
    ctrl = _control(asgi, "login.set_field", field="password")
    _post(asgi, ctrl, {"password": _PASSWORD})
    for html in _pages(asgi, inst):
        typed = [
            node
            for node in _nodes(html)
            if node.get("type") == "password" or node.get("name") == "password"
        ]
        assert typed, html
        assert all(node.get("value", "") == "" for node in typed)


def _nodes(html):
    return [
        node.attrs
        for node in _tree(html).all
        if node.tag == "input"
    ]


def _input(html, element_id):
    for attrs in _nodes(html):
        if attrs.get("id") == element_id:
            return attrs
    raise AssertionError(f"no input {element_id}")


def _tree(html):
    tree = _Tree()
    tree.feed(html)
    return tree
