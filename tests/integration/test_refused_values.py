"""An action refuses values with ``ValidationError``: one paint of the error, with the script and without.

With the script the region is in the failed Result. Without it Channel answers with the page.
"""
from __future__ import annotations

from html import unescape

import pytest
from starlette.testclient import TestClient

from tests import visitor_flow
from tests.integration.test_form_door import ORIGIN, Forms
from tests.security.test_kit_wire_fields import _controls
from ux_compose import Component, ValidationError, action, bind, button, div, input_, post_form
from ux_compose.author import act
from ux_compose.components.coupon import Coupon
from ux_compose.components.formlayout import FormLayout
from ux_compose.components.login import Login
from ux_compose.components.newsletter import Newsletter
from ux_compose.components.otp import Otp
from ux_compose.components.otpgate import OtpGate
from ux_compose.components.signupform import SignupForm
from ux_compose.wire.caps import live_channel, submit_intent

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
    assert secret is None or secret not in r.text
    for field, text in fields.items():
        assert f'id="{name}-{field}-refused"' in html and text in unescape(html)
    assert html.count('role="alert"') == 1 + len(fields)
    assert html.count('aria-invalid="true"') == len(fields)
    if "zz-typed" in typed.values():
        assert 'value="zz-typed"' in html
    assert 'role="alert"' not in client.get("/").text, "the next page read has no error"


class Once(Component):
    id = "one"

    def render(self):
        return div(post_form(input_(name="qty"), button("Buy", type="submit", **bind(self.buy))), id=self.id)

    @action(caps=(), once=True)
    def buy(self, qty: int = 0):
        if qty > 3:
            raise ValidationError("Too many", fields={"qty": "3 at most."})


def test_a_once_cap_is_spent_when_the_action_ran():
    _app, asgi, _inst = visitor_flow.boot(Once, "Once")
    cookie, page = visitor_flow.visit(asgi)
    intent = visitor_flow.browser_intent(page, "one.buy")

    def send(cap, **form):
        return visitor_flow.post(asgi, cookie, {**intent, "cap": cap, "form": form}).json()

    # The action did not run: the same Cap goes with the corrected form.
    for refused in ({"qty": "many"}, {"qty": "2", "other": "x"}):
        assert send(intent["cap"], **refused)["error"]["code"] == "validation"
    assert send(intent["cap"], qty="2")["ok"] is True

    # The action ran and refused: its Cap is spent, the painted form has a new one.
    cap = visitor_flow.browser_intent(visitor_flow.visit(asgi, cookie)[1], "one.buy")["cap"]
    refused = send(cap, qty="9")
    assert refused["error"]["fields"] == {"qty": ["3 at most."]}
    again = send(cap, qty="2")
    assert again["ok"] is False and again["error"]["code"] != "validation"
    fresh = visitor_flow.browser_intent(refused["ops"][0]["html"], "one.buy")["cap"]
    assert send(fresh, qty="2")["ok"] is True


def test_the_audit_log_names_the_failure_and_no_typed_value():
    from ux_channel.devtools.enterprise import ActionPolicy

    app, asgi, _inst = visitor_flow.boot(Once, "Audit")
    registry = app._channel.registry
    registry.policies.set("one.buy", ActionPolicy(audit=True, once=True))
    cookie, page = visitor_flow.visit(asgi)
    intent = visitor_flow.browser_intent(page, "one.buy", typed={"qty": "987654"})
    assert visitor_flow.post(asgi, cookie, intent).status_code == 422
    (record,) = registry.audit_log.list()
    assert (record.action, record.detail["status"]) == ("one.buy", "failed")
    assert "987654" not in repr(record)


class Nested(Component):
    id = "nested"

    def render(self):
        return div(post_form(input_(name="note"), button("Go", type="submit", **bind(self.go))), id=self.id)

    @action(caps=())
    def ping(self):
        return None

    @action(caps=())
    def go(self, note: str = ""):
        submit_intent(live_channel(), "nested.ping", mint=True)
        raise ValidationError("No", fields={"note": "Too short."})


def test_an_action_that_sends_another_one_still_shows_its_own_form():
    _app, asgi, _inst = visitor_flow.boot(Nested, "Nested")
    cookie, page = visitor_flow.visit(asgi)
    refused = visitor_flow.post(asgi, cookie, visitor_flow.browser_intent(page, "nested.go", typed={"note": "zz-typed"})).json()
    html = refused["ops"][0]["html"]
    assert "Too short." in html and 'value="zz-typed"' in html


class Two(Component):
    id = "two"

    def render(self):
        return div(
            act("two.buy", "Buy oak", sku="oak"),
            post_form(input_(type="checkbox", name="gift", value="yes"), button("Buy", type="submit", **bind(self.buy))),
            id=self.id,
        )

    @action(caps=())
    def buy(self, sku: str = "", gift: bool = False):
        raise ValidationError("Sold out")


def test_only_the_form_that_was_sent_shows_the_error():
    _app, asgi, _inst = visitor_flow.boot(Two, "TwoForms")
    cookie, page = visitor_flow.visit(asgi)
    for nth, ctrl in enumerate(c for c in _controls(page) if c["action"] == "two.buy"):
        intent = {"action": "two.buy", "args": ctrl["sealed"], "cap": ctrl["cap"], "form": {"gift": "yes"} if nth else {}}
        html = visitor_flow.post(asgi, cookie, intent).json()["ops"][0]["html"]
        before, after = html.split("Sold out")  # one time
        assert before.count("<form") == nth + 1
        assert ("checked" in after) == bool(nth), "what the visitor chose stays"
