"""uxcompose add: copies a component of the installed ux_components into the app.

The kit here is a tiny one, so ux-compose is tested without the real package.
"""
from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path

import pytest

from ux_compose.cli import main
from ux_compose.cli.copy_component import KitCopyError, copy_component, find_app_root

KIT = {
    "__init__.py": "",
    "catalog.py": '''
def _row(name, stem, description):
    return {"name": name, "stem": stem, "module": f"ux_components.{stem}", "description": description, "css": False, "page": False}

CATALOG = {"card": _row("Card", "card", "A card"), "panel": _row("Panel", "panel", "A panel")}
PORTS = {"counter": _row("Counter", "counter", "A counter")}
list_components = lambda: list(CATALOG.values())
resolve = {**CATALOG, **PORTS}.__getitem__
''',
    "card.py": '''"""A card."""
from ux_compose import Component, div
from ux_compose.arrange import wrap_in_card


class Card(Component):
    id = "card"

    def render(self):
        return wrap_in_card(self, div("in the card"), id=self.id)
''',
    "panel.py": '"""A panel."""\nfrom ux_components.edge import EDGE\nfrom ux_compose import Component\n\n\nclass Panel(Component):\n    id = "panel"\n    edge = EDGE\n',
    "edge.py": '"""Shared by panels."""\nfrom ux_components.base import BASE\n\nEDGE = BASE + 1\n',
    "base.py": '"""Shared by edges."""\nBASE = 1\n',
    "counter.py": '"""A counter."""\n',
}


def _forget(*packages):
    for name in [n for n in sys.modules if n.partition(".")[0] in packages]:
        del sys.modules[name]


@pytest.fixture
def no_kit(monkeypatch):
    _forget("ux_components")
    monkeypatch.setattr(sys, "path", [p for p in sys.path if not Path(p, "ux_components").exists()])


@pytest.fixture
def kit(tmp_path, monkeypatch):
    folder = tmp_path / "site" / "ux_components"
    folder.mkdir(parents=True)
    for name, text in KIT.items():
        (folder / name).write_text(text, encoding="utf-8")
    _forget("ux_components")
    monkeypatch.syspath_prepend(str(folder.parent))
    yield folder
    _forget("ux_components")


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "shop"
    (root / "routes").mkdir(parents=True)
    (root / "app.py").write_text("# app\n", encoding="utf-8")
    return root


def test_without_the_kit_it_says_where_to_get_it(no_kit, root, capsys):
    for argv in (["add", "card", "--root", str(root)], ["add", "--list"]):
        assert main(argv) == 1
        err = capsys.readouterr().err
        assert "ux-components, and it is not installed" in err
        assert "https://github.com/bitplorer/ux-components" in err
    assert not (root / "components").exists()


def test_a_kit_that_is_broken_is_not_called_missing(kit, root):
    (kit / "catalog.py").write_text("import a_module_that_is_not_there\n", encoding="utf-8")
    with pytest.raises(ModuleNotFoundError, match="a_module_that_is_not_there"):
        copy_component("card", root=root)


def test_a_copy_is_the_apps_own_and_keeps_the_library_imports(kit, root):
    written = copy_component("card", root=root)
    text = written["py"].read_text(encoding="utf-8")
    assert text.startswith('"""Ownable copy of ux_components.card')
    assert "from ux_compose.arrange import wrap_in_card" in text
    assert "A card." in text
    assert written["page"] is None and (root / "components" / "__init__.py").is_file()
    ast.parse(text)


def test_what_a_component_imports_from_the_kit_comes_along(kit, root):
    written = copy_component("panel", root=root)
    assert "from .edge import EDGE" in written["py"].read_text(encoding="utf-8")
    assert "from .base import BASE" in written["edge"].read_text(encoding="utf-8")
    assert "uxcompose add panel" in written["base"].read_text(encoding="utf-8")
    assert not (root / "components" / "card.py").exists()


def test_a_changed_copy_stays_until_force(kit, root):
    copy_component("panel", root=root)
    mine = {name: root / "components" / f"{name}.py" for name in ("panel", "edge")}
    for path in mine.values():
        path.write_text("# mine\n", encoding="utf-8")
    with pytest.raises(KitCopyError, match="use --force"):
        copy_component("panel", root=root)
    mine["panel"].unlink()
    copy_component("panel", root=root)
    assert mine["edge"].read_text(encoding="utf-8") == "# mine\n"
    copy_component("panel", root=root, force=True)
    assert all("# mine" not in path.read_text(encoding="utf-8") for path in mine.values())


@pytest.fixture
def input_css(kit, root):
    (kit / "theme.css").write_text("@theme default {\n  --color-ink: black;\n}\n", encoding="utf-8")
    path = root / "assets" / "css" / "input.css"
    path.parent.mkdir(parents=True)
    path.write_text('@import "tailwindcss";\n@import "./own.css";\n@source "../../**/*.py";\n', encoding="utf-8")
    return path


def test_the_first_copy_brings_the_colors(root, input_css):
    theme = copy_component("card", root=root)["css"]
    assert theme == input_css.with_name("theme.css")
    # Without "default" the app's file also wins over the one of the installed package.
    assert theme.read_text(encoding="utf-8").startswith("@theme {")
    assert input_css.read_text(encoding="utf-8").splitlines()[:3] == [
        '@import "tailwindcss";', '@import "./theme.css";', '@import "./own.css";',
    ]


def test_the_colors_belong_to_the_app(root, input_css):
    copy_component("card", root=root)
    theme = input_css.with_name("theme.css")
    theme.write_text("/* mine */", encoding="utf-8")
    before = input_css.read_text(encoding="utf-8")
    assert copy_component("card", root=root, force=True)["css"] is None
    assert copy_component("panel", root=root)["css"] is None
    assert theme.read_text(encoding="utf-8") == "/* mine */"
    assert input_css.read_text(encoding="utf-8") == before


def test_the_theme_of_tailwind_is_not_the_apps(root, input_css):
    input_css.write_text('@import "tailwindcss/theme.css";\n', encoding="utf-8")
    copy_component("card", root=root)
    assert '@import "./theme.css";' in input_css.read_text(encoding="utf-8")


def test_the_file_of_the_app_stays_as_it_was_written(root, input_css):
    old = b'\xef\xbb\xbf/* @import "./theme.css";\r\n@import "tailwindcss"; */\r\n@import "tailwindcss";\r\n.a { color: red }\r\n'
    input_css.write_bytes(old)
    copy_component("card", root=root)
    # The mark is gone: Tailwind stops at an @import that comes before one.
    assert input_css.read_bytes() == old[3:].replace(b".a {", b'@import "./theme.css";\r\n.a {')


def test_a_comment_after_the_import_of_tailwind_stays_whole(root, input_css):
    input_css.write_text('@import "tailwindcss"; /* one\ntwo */\n', encoding="utf-8")
    copy_component("card", root=root)
    assert input_css.read_text(encoding="utf-8") == '@import "tailwindcss";\n@import "./theme.css"; /* one\ntwo */\n'


def test_add_names_the_colors_that_the_apps_own_file_lacks(root, input_css, capsys):
    theme = input_css.with_name("theme.css")
    theme.write_text("/* --color-ink: red; */\n", encoding="utf-8")
    assert main(["add", "card", "--root", str(root)]) == 0
    assert "no effect: --color-ink\n" in capsys.readouterr().out
    theme.write_text("@theme { --color-ink: red; }\n", encoding="utf-8")
    assert main(["add", "panel", "--root", str(root)]) == 0
    assert "no effect" not in capsys.readouterr().out


@pytest.mark.parametrize("name", ["input.css", "theme.css"])
def test_a_css_file_in_another_encoding_is_named_and_nothing_is_copied(root, input_css, capsys, name):
    file = input_css.with_name(name)
    file.write_bytes('@import "tailwindcss"; /* caf\u00e9 */\n'.encode("cp1252"))
    before = input_css.read_bytes()
    assert main(["add", "card", "--root", str(root)]) == 1
    assert f"{file} is not UTF-8" in capsys.readouterr().err
    assert input_css.read_bytes() == before and not (root / "components").exists()


def test_without_an_input_css_nothing_is_copied(root, input_css):
    input_css.unlink()
    with pytest.raises(KitCopyError, match="no assets/css/input.css"):
        copy_component("card", root=root)
    assert not (root / "components").exists()


def test_the_page_shows_the_copy(kit, root, monkeypatch):
    copy_component("card", root=root, as_page=True)
    monkeypatch.syspath_prepend(str(root))
    _forget("components", "routes")
    try:
        page = importlib.import_module("routes.card")
        assert "in the card" in str(page.Card().render())
        assert page.Card.__mro__[1].__module__ == "components.card"
    finally:
        _forget("components", "routes")


def test_force_leaves_the_apps_own_page_alone(kit, root):
    page = root / "routes" / "card.py"
    page.write_text("# mine\n", encoding="utf-8")
    copy_component("card", root=root, force=True)
    assert page.read_text(encoding="utf-8") == "# mine\n"


def test_without_ux_dom_nothing_is_copied(kit, root, monkeypatch):
    monkeypatch.setattr("ux_compose.cli.copy_component.HAS_DOM", False)
    with pytest.raises(KitCopyError, match="requires ux-dom"):
        copy_component("card", root=root)
    assert not (root / "components").exists()


def test_the_app_is_found_from_a_folder_in_it(root):
    assert find_app_root(root / "routes") == root.resolve()


def test_the_command_lists_and_copies(kit, root, capsys):
    assert main(["add", "--list"]) == 0
    out = capsys.readouterr().out
    assert all(text in out for text in ("A card", "A panel", "A counter"))
    assert main(["add", "panel", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "wrote py:" in out and "wrote edge:" in out
    assert main(["add", "nope", "--root", str(root)]) == 1
    assert "unknown kit component 'nope'; choose from card, counter, panel" in capsys.readouterr().err


def test_help_mentions_add(capsys):
    assert main(["--help"]) == 0
    assert "uxcompose add" in capsys.readouterr().out
