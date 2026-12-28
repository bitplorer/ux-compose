"""Kit ``set_field`` posted exactly as the browser posts it.

ux-channel.js ``fireControl`` sends ``args`` = ``data-channel-args`` and
``form`` = the enclosing form plus the control's own name, each value
under the input's own name (``text``, ``email``, ``q``), never ``value``.
Each action names those inputs in its signature, so ux-behavior binds them
and still refuses an unknown key. On main the typed value was dropped.
"""
from __future__ import annotations

import pytest

from tests import visitor_flow
from tests.security.test_kit_wire_fields import _public_state
from tests.security.test_visitor_isolation import _html, _stored
from ux_compose.components.chat import Chat
from ux_compose.components.colorpicker import ColorPicker
from ux_compose.components.combobox import Combobox
from ux_compose.components.command import Command
from ux_compose.components.filterbar import FilterBar
from ux_compose.components.formlayout import FormLayout as KitFormLayout
from ux_compose.components.login import Login
from ux_compose.components.newsletter import Newsletter
from ux_compose.components.otp import Otp
from ux_compose.components.searchbar import SearchBar
from ux_compose.components.slider import Slider
from ux_compose.components.spinbutton import SpinButton
from ux_compose.components.tagsinput import TagsInput


@pytest.fixture(autouse=True)
def _json_store(tmp_path, monkeypatch):
    """Channel.boot opens FileStateStore on this path (JSON values, as in serve dev)."""
    monkeypatch.setenv("UXCOMPOSE_STATE_STORE", str(tmp_path / "state.sqlite"))
    monkeypatch.delenv("REDIS_URL", raising=False)


def _errors(response) -> list:
    """Validation error morphs (``#{action}.{field}-error``) in an action's response."""
    return [op for op in response.json().get("ops", []) if str(op.get("target", "")).endswith("-error")]


def _typed(component, opener, action, sealed, typed):
    """A fresh app; one visitor clicks *opener*, types *typed* and fires *action*."""
    app, asgi, inst = visitor_flow.boot(component, "SetField")
    cookie, _ = visitor_flow.visit(asgi)
    if opener:
        assert visitor_flow.browser_post(asgi, cookie, opener).status_code == 200
    response = visitor_flow.browser_post(asgi, cookie, action, sealed, typed)
    assert response.status_code == 200 and response.json()["ok"] is True, response.text[:300]
    return app, asgi, inst, cookie, response


# component, opener, action, sealed, typed: the morph paints the typed value back
STORED = [
    (Chat, None, "chat.set_field", {}, {"text": "zzdraft"}),
    (ColorPicker, None, "colorpicker.set_field", {}, {"hex": "#123abc"}),
    (Combobox, None, "combobox.set_field", {}, {"q": "zzquery"}),
    (Command, "command.open_pal", "command.set_field", {}, {"q": "zzquery"}),
    (FilterBar, None, "filterbar.set_field", {}, {"q": "zzquery"}),
    (KitFormLayout, None, "formlayout.set_field", {"field": "email"}, {"email": "zz@x.test"}),
    (KitFormLayout, None, "formlayout.submit", {}, {"name": "Zzada", "email": "zz@x.test", "note": "zznote"}),
    (Login, None, "login.set_field", {"field": "email"}, {"email": "zz@x.test"}),
    (Newsletter, None, "newsletter.set_field", {}, {"email": "zz@x.test"}),
    (SearchBar, None, "searchbar.set_field", {}, {"q": "zzquery"}),
    (TagsInput, None, "tagsinput.set_field", {}, {"tag": "zzdraft"}),
]


@pytest.mark.parametrize("component,opener,action,sealed,typed", STORED, ids=[c[2] for c in STORED])
def test_browser_set_field_keeps_what_the_visitor_typed(component, opener, action, sealed, typed):
    *_, response = _typed(component, opener, action, sealed, typed)
    assert _errors(response) == [], response.text[:300]
    painted = _html(response)
    for value in typed.values():
        assert f'value="{value}"' in painted or f">{value}<" in painted, (value, painted[:400])


def test_browser_otp_set_field_is_accepted():
    """Otp names ``code`` too: the post binds (no error) and the code is discarded."""
    *_, response = _typed(Otp, None, "otp.set_field", {"field": "code"}, {"code": "918273"})
    assert _errors(response) == [], response.text[:300]


class FormLayout(KitFormLayout):
    """A host's own fields, without its own set_field/submit. Same name, same actions."""

    FIELDS = (("city", "City", "text", "Oslo"),)


@pytest.mark.parametrize("action,sealed", [("formlayout.set_field", {"field": "city"}), ("formlayout.submit", {})])
def test_formlayout_with_own_fields_is_refused_loudly(action, sealed):
    """Unknown names are a ValidationError the visitor sees, never a silent drop."""
    app, asgi, inst, cookie, response = _typed(FormLayout, None, action, sealed, {"city": "zzcity"})
    errors = _errors(response)
    assert errors and "unexpected keyword argument 'city'" in errors[0]["html"].replace("&#39;", "'"), response.text
    with visitor_flow.reading(app, cookie):
        assert "zzcity" not in repr(inst.values)


@pytest.mark.parametrize(
    "component,action,sealed,typed,secret",
    [
        (Login, "login.set_field", {"field": "password"}, {"email": "zz@x.test", "password": "zz-pw-5150"}, "zz-pw-5150"),
        (Login, "login.set_field", {"field": "email"}, {"email": "zz@x.test", "password": "zz-pw-5150"}, "zz-pw-5150"),
        (Otp, "otp.set_field", {"field": "code"}, {"code": "918273"}, "918273"),
    ],
    ids=["login-password", "login-email", "otp-code"],
)
def test_typed_secret_is_discarded(component, action, sealed, typed, secret, tmp_path):
    """The password and the code reach set_field and are kept nowhere."""
    app, asgi, inst, cookie, response = _typed(component, None, action, sealed, typed)
    assert not visitor_flow.sightings(response.text, secret)
    with visitor_flow.reading(app, cookie):
        assert secret not in repr(inst.__dict__)
        assert secret not in repr(_public_state(inst))  # MorphState and RefState, as this visitor
    assert secret not in _stored(app, inst)  # __dict__ and every RefState bag
    store = b"".join(p.read_bytes() for p in tmp_path.glob("state.sqlite*"))
    assert secret.encode() not in store  # MorphState (FileStateStore)
    assert not visitor_flow.sightings(visitor_flow.visit(asgi, cookie)[1], secret)


@pytest.mark.parametrize("component,action", [(Slider, "slider.set_value"), (SpinButton, "spinbutton.set_value")])
def test_set_value_refuses_an_unknown_posted_key(component, action):
    """``value`` is named, so an extra key (here ``is_admin``) is refused, not dropped."""
    app, asgi, inst = visitor_flow.boot(component, "SetValue")
    cookie, html = visitor_flow.visit(asgi)
    intent = visitor_flow.browser_intent(html, action, typed={"value": "3"})
    intent["form"]["is_admin"] = "1"
    response = visitor_flow.post(asgi, cookie, intent)
    errors = _errors(response)
    assert errors and "is_admin" in errors[0]["html"], response.text[:300]
