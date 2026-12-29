"""Every kit form shows what its action refused one time, with the script and without."""
from __future__ import annotations

from html import unescape

import pytest
from starlette.testclient import TestClient

from tests import visitor_flow
from tests.integration.test_form_door import ORIGIN, Forms
from ux_compose.components.coupon import Coupon
from ux_compose.components.formlayout import FormLayout
from ux_compose.components.login import Login
from ux_compose.components.newsletter import Newsletter
from ux_compose.components.otp import Otp
from ux_compose.components.otpgate import OtpGate
from ux_compose.components.signupform import SignupForm

# component, action, what the visitor types, {field: error}, what no answer may hold
KITS = [
    (Login, "login.submit", {"email": "zz-typed", "password": "zz-pw-51"}, {"email": "Enter a valid email address."}, "zz-pw-51"),
    (Login, "login.submit", {"email": "you@blocked.test", "password": "zz-pw-5150"}, {}, "zz-pw-5150"),
    (FormLayout, "formlayout.submit", {"name": "Z", "email": "zz-typed"}, {"name": "Enter a name.", "email": "Enter a valid email."}, None),
    (Otp, "otp.verify", {"code": "91827"}, {"code": "Enter all six digits."}, "91827"),
    (OtpGate, "otpgate.verify", {"code": "91827"}, {"code": "Code does not match"}, "91827"),
    (Newsletter, "newsletter.subscribe", {"email": "zz-typed"}, {"email": "Enter a valid email address."}, None),
    (SignupForm, "signup.submit", {"email": "zz-typed"}, {"email": "Enter a valid email"}, None),
    (Coupon, "coupon.check", {"code": "zz-typed"}, {"code": "Unknown code"}, None),
]


@pytest.mark.parametrize("script", [True, False], ids=["script", "no-script"])
@pytest.mark.parametrize("component, name, typed, fields, secret", KITS, ids=lambda v: v if isinstance(v, str) else None)
def test_the_form_shows_the_errors_one_time(component, name, typed, fields, secret, script):
    _app, asgi, _inst = visitor_flow.boot(component, "Refused")
    client = TestClient(asgi, follow_redirects=False, headers={"accept": "text/html", **ORIGIN})
    page = client.get("/").text
    assert 'role="alert"' not in page
    if script:
        intent = visitor_flow.browser_intent(page, name, typed=typed)
        r = visitor_flow.post(asgi, "; ".join(f"{k}={v}" for k, v in client.cookies.items()), intent)
        body = r.json()
        assert (body["ok"], body["error"]["code"]) == (False, "validation")
        assert (body["error"].get("fields") or {}) == {field: [text] for field, text in fields.items()}
        (paint,) = body["ops"]
        assert paint["target"] == f"#{component.id}"
        html = paint["html"]
    else:
        form = Forms(page).of(name)
        r = client.post(form["to"], data={**form["fields"], **typed})
        html = r.text
    assert r.status_code == 422
    assert secret is None or not visitor_flow.sightings(r.text, secret)
    for field, text in fields.items():
        assert f'id="{name}-{field}-refused"' in html and text in unescape(html)
    assert html.count('role="alert"') == 1 + len(fields)
    assert html.count('aria-invalid="true"') == len(fields)
    if "zz-typed" in typed.values():
        assert 'value="zz-typed"' in html
    assert 'role="alert"' not in client.get("/").text, "the next page read has no error"
