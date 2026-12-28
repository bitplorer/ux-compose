"""Every open panel of the kit names the control that closes it, for Escape and a click outside."""
from __future__ import annotations

import re

import pytest

from ux_compose import App
from ux_compose.components.contextmenu import ContextMenu
from ux_compose.components.datepicker import DatePicker
from ux_compose.components.dropdown import Dropdown
from ux_compose.components.fab import Fab
from ux_compose.components.hovercard import HoverCard
from ux_compose.components.menubar import Menubar
from ux_compose.components.multiselect import MultiSelect
from ux_compose.components.navmenu import NavMenu
from ux_compose.components.popover import Popover
from ux_compose.components.select import Select
from ux_compose.components.tooltip import Tooltip
from ux_compose.components.usermenu import UserMenu

# widget: (opens it, its args)
KIT = {
    ContextMenu: ("open_menu", {}),
    DatePicker: ("toggle", {}),
    Dropdown: ("toggle", {}),
    Fab: ("toggle", {}),
    HoverCard: ("toggle", {}),
    Menubar: ("open_menu", {"key": "edit"}),
    MultiSelect: ("toggle_open", {}),
    NavMenu: ("toggle", {}),
    Popover: ("toggle", {}),
    Select: ("toggle", {}),
    Tooltip: ("toggle", {}),
    UserMenu: ("toggle", {}),
}


def _tag(html: str, pattern: str) -> str:
    found = re.findall(rf"<[a-z][a-z0-9]* [^>]*{pattern}[^>]*>", html)
    assert len(found) == 1, (pattern, found)
    return found[0]


def _open_panels(html: str) -> list[str]:
    return [t for t in re.findall(r"<[^>]*data-channel-popover=[^>]*>", html) if " hidden" not in t]


@pytest.mark.parametrize("widget", KIT, ids=lambda widget: widget.__name__)
def test_the_open_panel(widget):
    opens, args = KIT[widget]
    app = App.boot("Shop", strict_caps=False)
    app.add(widget)
    unit = app.behavior.get(widget.id)
    assert _open_panels(str(unit.render())) == []

    app.dispatch(f"{widget.id}.{opens}", **args)
    html = str(unit.render())
    [panel] = _open_panels(html)
    opener_id = re.search('data-channel-popover="([^"]+)"', panel)[1]
    opener = _tag(html, f' id="{opener_id}"')
    # The client takes only an opener that says itself that it has this panel open.
    assert f'aria-controls="{re.search(' id="([^"]+)"', panel)[1]}"' in opener
    assert 'aria-expanded="true"' in opener
    assert "keydown.escape" not in html and "fixed inset-0" not in html

    # What the opener runs now closes it, with and without the script.
    app.dispatch(re.search('data-channel-action="([^"]+)"', opener)[1], **args)
    html = str(unit.render())
    assert _open_panels(html) == []
    assert 'aria-expanded="false"' in _tag(html, f' id="{opener_id}"')