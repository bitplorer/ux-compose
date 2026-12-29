"""A field that an app makes once and shows to every visitor keeps nothing of any of them."""
from __future__ import annotations

import pytest

from tests.visitor_flow import boot, browser_post, visit
from ux_compose import (
    Component,
    ValidationError,
    action,
    bind,
    button,
    div,
    input_,
    option,
    post_form,
    select,
    textarea,
)

ONE = option("One", value="one")
TWO = option("Two", value="two")
FIELDS = div(
    input_(name="who", value="start"),
    textarea("start", name="note"),
    input_(name="news", type="checkbox", value="yes"),
    select(ONE, TWO, name="size"),
)


class Ask(Component):
    id = "ask"

    def render(self):
        return div(post_form(FIELDS, button("Send", type="submit", **bind(self.send))), id=self.id)

    @action(caps=())
    def send(self, who: str = "", note: str = "", news: str = "", size: str = ""):
        raise ValidationError("Not sent", fields={"who": "Not this one."})


def _fields(page):
    return page.split("<form")[1].split('<input name="_ux_')[0].split("<button")[0]


def test_what_one_visitor_typed_is_not_on_the_page_of_the_next():
    _app, asgi, _inst = boot(Ask)
    ann, before = visit(asgi)
    typed = {"who": "ann-private", "note": "ann-secret", "news": "yes", "size": "two"}
    refused = browser_post(asgi, ann, "ask.send", typed=typed).text
    for hers in ("ann-private", "ann-secret", "Not this one.", "checked", "selected"):
        assert hers in refused
    assert _fields(visit(asgi)[1]) == _fields(before)


class AskInABlock(Ask):
    id = "ask"

    def render(self):
        with div(id=self.id) as box:
            post_form(FIELDS, button("Send", type="submit", **bind(self.send)))
        return box


class AskAdded(Ask):
    id = "ask"

    def render(self):
        with div(id=self.id) as box:
            box.add(post_form(FIELDS, button("Send", type="submit", **bind(self.send))))
        return box


@pytest.mark.parametrize("cls", [AskInABlock, AskAdded])
def test_a_refused_form_in_a_with_block_is_complete_and_there_once(cls):
    _app, asgi, _inst = boot(cls)
    ann, before = visit(asgi)
    refused = browser_post(asgi, ann, "ask.send", typed={"who": "ann-private"}).text
    assert refused.count("<form") == 1
    for part in ("ann-private", "Not this one.", "_ux_action", "_ux_cap", "action="):
        assert part in refused
    assert _fields(visit(asgi)[1]) == _fields(before)
