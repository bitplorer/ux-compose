"""Every dialog of the kit is a <dialog> that Channel can show and close."""
from __future__ import annotations

import re

import pytest

from ux_compose import App
from ux_compose.components.actionsheet import ActionSheet
from ux_compose.components.alertdialog import AlertDialog
from ux_compose.components.command import Command
from ux_compose.components.confirm import Confirm
from ux_compose.components.confirmmodal import ConfirmModal
from ux_compose.components.dialog import Dialog
from ux_compose.components.sheet import Sheet

# widget: (opens it, runs when the visitor closes it, the backdrop closes it)
KIT = {
    Dialog: ("ask", "cancel", True),
    Sheet: ("open_sheet", "close", True),
    ActionSheet: ("open_sheet", "close", True),
    Command: ("open_pal", "close", True),
    AlertDialog: ("ask", "cancel", False),
    Confirm: ("ask", "cancel", False),
    ConfirmModal: ("open_modal", "close", False),
}


def _tag(html: str, pattern: str) -> str:
    found = re.findall(rf"<[a-z][a-z0-9]* [^>]*{pattern}[^>]*>", html)
    assert len(found) == 1, (pattern, found)
    return found[0]


@pytest.mark.parametrize("widget", KIT, ids=lambda widget: widget.__name__)
def test_the_open_dialog(widget):
    opens, closes, backdrop = KIT[widget]
    app = App.boot("Shop", strict_caps=False)
    app.add(widget)
    unit = app.behavior.get(widget.id)
    opener = f'id="{widget.id}-open"'
    assert "<dialog" not in str(unit.render())
    assert opener in str(unit.render())

    app.dispatch(f"{widget.id}.{opens}")
    html = str(unit.render())
    assert opener in html  # the focus goes back to it
    tag = re.search(r"<dialog [^>]*>", html)[0]
    assert ' open="open"' in tag
    assert ('closedby="any"' in tag) is backdrop
    assert "keydown.escape" not in html and "-scrim" not in html
    _tag(html, f'id="{re.search('aria-labelledby="([^"]+)"', tag)[1]}"')
    dismiss = _tag(html, f'id="{re.search('data-channel-modal="([^"]+)"', tag)[1]}"')
    assert f'data-channel-action="{widget.id}.{closes}"' in dismiss

    app.dispatch(f"{widget.id}.{closes}")
    assert "<dialog" not in str(unit.render())


def test_the_plan_moves_only_what_is_there():
    assert "scrim" not in str(Dialog()._chrome().open_plan())
