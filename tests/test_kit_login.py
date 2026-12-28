"""Drop-in login card: attach-on-morph, Caps, isolation."""
from __future__ import annotations

import html as _htmlmod
import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose import App, HAS_DOM, ValidationError
from ux_compose.components import Login


def _boot(**kwargs):
    app = App.boot("KitLogin", **kwargs)
    app.add(Login)
    return app


def _html(app) -> str:
    inst = app.behavior.get("login")
    if HAS_DOM:
        return inst.__render__(pretty=False)
    return str(inst.render())


def test_toggle_morphs_without_keeping_the_password():
    app = _boot(strict_caps=False)
    ops = app.dispatch(
        "login.toggle_password",
        email="you@atelier.test",
        password="password12",
    )
    assert isinstance(ops, list)
    html = _html(app)
    assert 'id="login"' in html
    assert "password12" not in html
    assert "password12" not in repr(vars(app.behavior.get("login")))  # never stored
    assert 'type="text"' in html
    assert "Hide" in html


def test_toggle_hide_paints_no_value():
    app = _boot(strict_caps=False)
    app.dispatch("login.toggle_password", password="password12", email="a@b.co")
    app.dispatch("login.toggle_password", password="password12", email="a@b.co")
    html = _html(app)
    assert "password12" not in html
    assert "password12" not in repr(vars(app.behavior.get("login")))  # never stored
    assert 'type="password"' in html
    assert "Show" in html


def test_set_mode_keeps_typed_values():
    app = _boot(strict_caps=False)
    html = _html(app)
    assert 'id="login-tab-login"' in html
    assert 'aria-controls="login-p-login"' in html
    assert 'id="login-p-login"' in html
    assert 'role="tabpanel"' in html
    assert 'id="login-tab-signup"' in html
    assert 'aria-controls="login-p-signup"' in html
    assert 'id="login-p-signup"' in html
    app.dispatch(
        "login.set_mode",
        mode="signup",
        email="you@atelier.test",
        password="password12",
        name="Ada",
    )
    html = _html(app)
    assert "Create account" in html
    assert "you@atelier.test" in html
    assert "password12" not in html
    assert "password12" not in repr(vars(app.behavior.get("login")))  # never stored
    assert 'name="name"' in html
    assert 'aria-selected="true"' in html
    assert 'id="login-p-signup"' in html


def _refused(app, **typed) -> ValidationError:
    with pytest.raises(ValidationError) as refused:
        app.dispatch("login.submit", **typed)
    return refused.value


def test_submit_validates():
    app = _boot(strict_caps=False)
    assert set(_refused(app, email="bad", password="short").fields) == {"email", "password"}
    inst = app.behavior.get("login")
    assert not bool(inst.authed)


def _authenticate_saw(password: str) -> list[str]:
    app = _boot(strict_caps=False)
    inst = app.behavior.get("login")
    seen: list[str] = []
    real = inst.authenticate

    def spy(*, email: str, password: str, name: str, signup: bool):
        seen.append(password)
        return real(email=email, password=password, name=name, signup=signup)

    inst.authenticate = spy
    try:
        app.dispatch("login.submit", email="you@atelier.test", password=password)
    except ValidationError:
        assert seen == []
    return seen


def test_empty_password_asks_for_a_password():
    """Only a missing password says ``Enter your password.``

    The intended message for ``""`` is ``Enter your password.`` A password
    of spaces is not missing.
    """
    app = _boot(strict_caps=False)
    refused = _refused(app, email="you@atelier.test", password="")
    inst = app.behavior.get("login")
    assert not bool(inst.authed)
    assert refused.fields == {"password": "Enter your password."}
    assert not hasattr(inst, "password")


def test_short_whitespace_password_gets_the_length_error():
    """Three spaces are a short password, not a missing one.

    The intended message is ``Password must be at least 8 characters.``
    """
    app = _boot(strict_caps=False)
    refused = _refused(app, email="you@atelier.test", password="   ")
    inst = app.behavior.get("login")
    assert not bool(inst.authed)
    assert refused.fields == {"password": "Password must be at least 8 characters."}
    assert _authenticate_saw("   ") == []


def _password_characters():
    """Every character ``str.strip`` treats as space, plus ZWSP and U+FEFF.

    ``str.isspace`` is that class: tab, LF, VT, FF, CR, the C1 separators,
    space, NEL, NBSP, Ogham space, the U+2000–U+200A spaces, line and
    paragraph separators, narrow NBSP, medium mathematical space, and
    ideographic space. ZWSP and U+FEFF are not in it, and they are not trimmed.
    """
    chars = [chr(i) for i in range(0x110000) if chr(i).isspace()]
    for extra in ("\u200b", "\ufeff"):
        if extra not in chars:
            chars.append(extra)
    return chars


def test_blank_passwords_reach_authenticate_byte_for_byte():
    """Eight of each whitespace character reaches ``authenticate`` unchanged.

    A run of CR, LF, or CRLF is a password, not a missing one.
    """
    secrets = [char * 8 for char in _password_characters()]
    secrets.append("\r\n" * 4)
    for secret in secrets:
        assert _authenticate_saw(secret) == [secret], repr(secret)


def test_password_with_edge_spaces_is_not_trimmed():
    """A whitespace, ZWSP, or U+FEFF on either edge stays on the password."""
    secrets = []
    for char in _password_characters():
        secrets.append(char + "password12")
        secrets.append("password12" + char)
    secrets.extend(("  password12  ", "password12\r\n"))
    for secret in secrets:
        assert _authenticate_saw(secret) == [secret], repr(secret)


def test_blocked_account_fail_closed():
    app = _boot(strict_caps=False)
    refused = _refused(app, email="you@blocked.test", password="password12")
    assert "not allowed" in refused.message
    assert not bool(app.behavior.get("login").authed)


def test_submit_accepts_and_clears_secret():
    app = _boot(strict_caps=False)
    app.dispatch(
        "login.submit",
        email="you@atelier.test",
        password="password12",
    )
    inst = app.behavior.get("login")
    assert bool(inst.authed)
    assert not hasattr(inst, "password")
    html = _html(app)
    assert "You're in" in _htmlmod.unescape(html)  # ux-dom 0.2: &#39;


def test_subclass_authenticate_seam():
    class Gate(Login):
        id = "login"

        def authenticate(self, *, email, password, name, signup):
            if password != "let-ada-in":
                return self.Reject("Unknown")
            return self.Accept("Welcome Ada")

    app = App.boot("Gate", strict_caps=False)
    app.add(Gate)
    assert _refused(app, email="ada@atelier.test", password="password12").message == "Unknown"
    inst = app.behavior.get("login")
    assert not bool(inst.authed)
    app.dispatch("login.submit", email="ada@atelier.test", password="let-ada-in")
    inst = app.behavior.get("login")
    assert bool(inst.authed)


def test_submit_fail_closed_when_strict_caps():
    app = _boot(strict_caps=True)
    with pytest.raises(Exception):
        app.dispatch("login.submit", email="you@atelier.test", password="password12")


def test_kit_never_imports_channel():
    root = ROOT / "src" / "ux_compose" / "kit"
    forbidden = {"ux_channel", "cek", "cek_host"}
    violations = []
    for p in root.rglob("*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.split(".")[0] in forbidden:
                        violations.append(f"{p}: import {a.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod.split(".")[0] in forbidden:
                    violations.append(f"{p}: from {mod}")
    assert violations == [], violations
