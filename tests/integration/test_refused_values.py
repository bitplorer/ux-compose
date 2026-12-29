"""An action refuses values with ``ValidationError``: one paint of the error, with the script and without.

With the script the region is in the failed Result. Without it Channel answers with the page.
"""
from __future__ import annotations

import re

from tests import visitor_flow
from tests.visitor_flow import page_controls
from ux_compose import Component, ValidationError, action, bind, button, div, input_, option, p, post_form, select, textarea
from ux_compose.author import act
from ux_compose.wire.caps import live_channel, submit_intent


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
    intent = visitor_flow.browser_intent(page, "one.buy", typed={"qty": "31415926535897"})
    assert visitor_flow.post(asgi, cookie, intent).status_code == 422
    (record,) = registry.audit_log.list()
    assert (record.action, record.detail["status"]) == ("one.buy", "failed")
    assert "31415926535897" not in repr(record)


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
    for nth, ctrl in enumerate(c for c in page_controls(page) if c["action"] == "two.buy"):
        intent = {"action": "two.buy", "args": ctrl["sealed"], "cap": ctrl["cap"], "form": {"gift": "yes"} if nth else {}}
        html = visitor_flow.post(asgi, cookie, intent).json()["ops"][0]["html"]
        before, after = html.split("Sold out")  # one time
        assert before.count("<form") == nth + 1
        assert ("checked" in after) == bool(nth), "what the visitor chose stays"


class Described(Component):
    id = "described"

    def render(self):
        return div(
            post_form(
                input_(name="city", aria_describedby="city-hint"),
                p("Where you live", id="city-hint"),
                textarea(name="note"),
                select(option("Oak", value="oak"), option("Wool", value="wool"), name="kind"),
                button("Go", type="submit", **bind(self.go)),
            ),
            id=self.id,
        )

    @action(caps=())
    def go(self, city: str = "", note: str = "", kind: str = ""):
        raise ValidationError("No", fields={"city": "Unknown.", "note": "Too short."})


def test_an_error_at_a_field_keeps_the_hint_of_that_field():
    client = visitor_flow.without_script(Described)
    page = client.get("/").text
    html = visitor_flow.send_form(client, page, "described.go", city="zz", note="a <b>", kind="wool").text
    assert 'aria-describedby="city-hint described.go-city-refused"' in html
    assert 'aria-describedby="described.go-note-refused"' in html
    assert "a &lt;b&gt;</textarea>" in html
    assert re.findall(r'<option[^>]*selected[^>]*>(\w+)<', html) == ["Wool"]
