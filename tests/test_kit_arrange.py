"""Kit widgets take their data as slots, and ``shell=False`` leaves the demo card out.

Isolation: this file never imports ux_channel.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose import App, HAS_DOM
from ux_compose.component import Component
from ux_compose.helpers import _serialize_tree
from ux_compose.cli.registry import CATALOG
from ux_compose.cli.copy_component import copy_component
from ux_compose.components.dialog import Dialog
from ux_compose.components.fab import Fab
from ux_compose.components.hovercard import HoverCard
from ux_compose.components.popover import Popover
from ux_compose.components.toast import Toast

# Atelier framing that must vanish at shell=False. Empty = no demo card copy
# on the default render (runtime-only / brand-is-unit kits).
DEMO_FRAMING: dict[str, tuple[str, ...]] = {
    "accordion": ("Guide",),
    "actionsheet": ("Action sheet", "Sheet · swipe down"),
    "alert": ("No alerts",),
    "alertdialog": ("Alert dialog", "Interrupt"),
    "attachment": ("On the board",),
    "avatar": ("Portrait",),
    "badge": ("Stage",),
    "banner": ("Banner hidden", "Notice"),
    "bottomnav": ("The bar is a landmark",),
    "breadcrumb": ("Walking back is public",),
    "calendar": ("Date",),
    "card": ("Piece",),
    "carousel": (),
    "chart": ("Winter cuts",),
    "chat": ("Desk",),
    "colorpicker": ("A named swatch",),
    "combobox": ("Search the catalog",),
    "command": ("Type to filter. Run is public presence.",),
    "contextmenu": ("Hold or click",),
    "countdown": ("Until",),
    "cta": ("Invite",),
    "datepicker": ("Pick a day",),
    "descriptionlist": ("Facts",),
    "dialog": ("Confirm a delete", "Authority"),
    "diff": ("Revise",),
    "dropdown": ("Material",),
    "emptystate": ("Empty",),
    "fab": ("A new thing",),
    "featuregrid": ("How it is made",),
    "feed": ("Activity",),
    "fieldset": ("Finish",),
    "fileupload": ("Attach a note",),
    "filterbar": ("The winter list",),
    "footer": (),
    "formlayout": ("Write it down",),
    "hero": ("Studio",),
    "hovercard": ("Who made this", "Preview"),
    "login": (),
    "logocloud": ("Who we keep",),
    "menubar": ("The bar",),
    "mockup": ("On the table",),
    "multiselect": ("Several names. Select-all is not a row click.",),
    "navbar": (),
    "navmenu": ("Go somewhere",),
    "newsletter": ("Winter list", "No spam, ever."),
    "otp": ("Enter the code",),
    "pagination": ("The shelf",),
    "plans": ("Choose a desk",),
    "popover": ("A quiet note",),
    "pricingsection": ("Desks",),
    "progress": ("Work",),
    "pullrefresh": ("Pull to refresh",),
    "questionnaire": ("A few questions",),
    "rating": ("Keep",),
    "resizable": ("Two desks",),
    "scrollarea": ("The long note",),
    "searchbar": ("Find",),
    "select": ("Grouped options. The value is a name.",),
    "separator": ("A pause", "Above the fold"),
    "sheet": ("Edge",),
    "sidebar": (),
    "skeleton": ("Loading the desk",),
    "slider": (),
    "spinbutton": ("Count",),
    "stats": ("Counts live on RefState",),
    "stepper": ("Flow",),
    "switch": (),
    "table": ("Pieces on the table",),
    "tabs": ("Workspace",),
    "tagsinput": ("Name the piece",),
    "testimonials": ("What they keep",),
    "themeswitch": ("Look",),
    "timeline": ("What happened",),
    "toast": ("Notices", "notify() is the Op"),
    "togglegroup": ("Range",),
    "toolbar": ("The strip",),
    "tooltip": ("What this does",),
    "tree": ("Rooms",),
    "typeahead": ("Typeahead",),
    "usermenu": ("Session",),
}


def _html(inst) -> str:
    if HAS_DOM:
        return inst.__render__(pretty=False)
    return _serialize_tree(inst.render())


def test_fab_render_slots_shell_false_omits_demo_title():
    inst = Fab()
    tree = inst.render(actions=(("a", "A"),), shell=False)
    html = _serialize_tree(tree)
    assert "A new thing" not in html
    assert "Make" not in html
    assert "The round button is the verb" not in html
    assert "A" in html
    assert 'role="menuitem"' in html
    assert 'id="fab"' in html


def test_fab_zero_arg_keeps_atelier_demo():
    inst = Fab()
    html = _html(inst)
    assert "A new thing" in html
    assert "New note" in html
    assert "New cut" in html
    assert inst.ACTIONS == Fab.ACTIONS
    assert issubclass(Fab, Component)
    assert not any(c.__name__ == "Kit" for c in Fab.__mro__)


def test_fab_unknown_slot_fails_closed():
    with pytest.raises(TypeError, match="unexpected slots"):
        Fab().render(nope=1)


def test_fab_behavior_add_zero_arg_still_greens():
    app = App.boot("FabConstruct", strict_caps=False)
    app.add(Fab)
    inst = app.behavior.get("fab")
    html = _html(inst)
    assert "A new thing" in html
    assert "New note" in html
    app.dispatch("fab.toggle")
    html = _html(app.behavior.get("fab"))
    assert "New note" in html


@pytest.mark.skipif(not HAS_DOM, reason="ux-dom")
def test_catalog_zero_arg_still_renders():
    for stem, meta in CATALOG.items():
        if stem in {"overlay"}:
            continue
        mod = __import__(meta["module"], fromlist=[meta["name"]])
        cls = getattr(mod, meta["name"])
        inst = cls()
        tree = inst.render()
        assert tree is not None, stem
        html = _serialize_tree(tree)
        assert f'id="{cls.id}"' in html, stem


@pytest.mark.skipif(not HAS_DOM, reason="ux-dom")
def test_add_fab_unchanged(tmp_path: Path):
    (tmp_path / "app.py").write_text("# app\n", encoding="utf-8")
    (tmp_path / "routes").mkdir()
    written = copy_component("fab", root=tmp_path)
    text = written["py"].read_text(encoding="utf-8")
    ast.parse(text)
    assert written["css"] is None
    assert written["base"] is None
    assert "from ux_compose.components import" not in text
    assert "ux_channel" not in text
    assert not (tmp_path / "components" / "base.py").exists()
    for stem in ("fab.py", "dialog.py"):
        src = (ROOT / "src" / "ux_compose" / "components" / stem).read_text(encoding="utf-8")
        assert "from ux_compose.arrange import" in src


def test_demo_framing_covers_catalog():
    missing = set(CATALOG) - set(DEMO_FRAMING) - {"overlay"}
    assert not missing, f"DEMO_FRAMING missing stems: {sorted(missing)}"


@pytest.mark.skipif(not HAS_DOM, reason="ux-dom")
@pytest.mark.parametrize("stem", sorted(stem for stem in CATALOG if stem != "overlay"))
def test_shell_false_omits_demo_framing(stem: str):
    meta = CATALOG[stem]
    mod = __import__(meta["module"], fromlist=[meta["name"]])
    cls = getattr(mod, meta["name"])
    html = _html(cls(shell=False))
    assert f'id="{cls.id}"' in html, stem
    for phrase in DEMO_FRAMING.get(stem, ()):
        assert phrase not in html, f"{stem}: {phrase!r} leaked at shell=False"


@pytest.mark.skipif(not HAS_DOM, reason="ux-dom")
def test_alert_closed_shell_false_omits_no_alerts():
    from ux_compose.components.alert import Alert

    inst = Alert(shell=False)
    inst.open = False
    html = _html(inst)
    assert "No alerts" not in html
    assert "Show alert" in html


def test_dialog_title_refstate_slot():
    inst = Dialog(title="Scrap this oak?", body="Gone for good.", shell=False)
    inst.open = True
    html = _html(inst)
    assert "Scrap this oak?" in html
    assert "Gone for good." in html
    assert "Confirm a delete" not in html


def test_toast_items_refstate_slot():
    rows = ({"id": "1", "message": "Board waxed"},)
    html = _html(Toast(items=rows, shell=False))
    assert "Board waxed" in html
    assert "Notices" not in html


def test_hovercard_popover_render_copy():
    card = HoverCard(title="Oak", body="Waxed board.", trigger="Open oak", kind="Maker", shell=False)
    assert "Open oak" in _html(card)
    pop = Popover(title="Restock", body="Thursday.", trigger="News", shell=False)
    assert "News" in _html(pop)
    with pytest.raises(TypeError, match="unexpected slots"):
        Popover().render(ghost=True)


def test_kit_modules_never_import_ux_channel():
    forbidden = ("ux_channel", "cek_runtime", "cek_host")
    kit_dir = ROOT / "src" / "ux_compose" / "components"
    for path in [ROOT / "src" / "ux_compose" / "arrange.py", *sorted(kit_dir.glob("*.py"))]:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not any(alias.name.startswith(f) for f in forbidden), path.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not any(node.module.startswith(f) for f in forbidden), path.name
