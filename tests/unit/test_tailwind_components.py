"""An app that imports ux-components gets its CSS (#269): Tailwind also reads the installed package."""
from __future__ import annotations

import subprocess
import sys
from importlib import import_module
from pathlib import Path

import pytest

from ux_compose.cli import main
from ux_compose.scaffold import create_app
from ux_compose.tailwind import start_tailwind_watch

CSS = "assets/static/file/css/output.css"

# Reads what the real CLI reads: imports first, then each @source from the folder of the file
# that names it, literal up to the first ``*``. Writes the ``kit-...`` and ``app-...`` classes.
FAKE_TAILWIND = r"""
import re, sys
from pathlib import Path
args = sys.argv[1:]
src, out = Path(args[args.index("-i") + 1]), Path(args[args.index("-o") + 1])
found = set()
def read(css):
    text = css.read_text(encoding="utf-8")
    for name in re.findall(r'@import "([^"]+)"', text):
        if name != "tailwindcss":
            read(css.parent / name)
    for pattern in re.findall(r'@source "([^"]+)"', text):
        literal, files = pattern.split("/**/")
        for path in (css.parent / literal).rglob(files.replace("{py,html,js}", "py")):
            found.update(re.findall(r"(?:kit|app)-[\w]+", path.read_text(encoding="utf-8")))
read(src)
out.write_text(" ".join(sorted(found)), encoding="utf-8")
"""


def _install_kit(monkeypatch, site: Path) -> None:
    """An installed ux_components, outside the app, that must not be run."""
    folder = site / "ux_components"
    folder.mkdir(parents=True)
    (folder / "__init__.py").write_text("raise RuntimeError('imported')\n", encoding="utf-8")
    (folder / "badge.py").write_text('CLASSES = "kit-badge"\n', encoding="utf-8")
    monkeypatch.delitem(sys.modules, "ux_components", raising=False)
    monkeypatch.syspath_prepend(str(site))


@pytest.fixture
def app(tmp_path, monkeypatch):
    fake = tmp_path / "fake_tailwind.py"
    fake.write_text(FAKE_TAILWIND, encoding="utf-8")
    monkeypatch.setenv("UXCOMPOSE_TAILWIND", f"{sys.executable} -B {fake}")
    monkeypatch.setenv("UX_CHANNEL_SECRET", "explicit-secret-0123456789abcdef")
    root = create_app(tmp_path / "demo {1}!", name="demo")
    (root / "own.py").write_text('OWN = "app-own"\n', encoding="utf-8")
    monkeypatch.chdir(root)
    return root


def _import_kit(app: Path, line: str = "from ux_components.badge import CLASSES") -> None:
    # In a function: nothing runs it, and the package refuses to be run.
    (app / "page.py").write_text(f"def page():\n    {line}\n", encoding="utf-8")


@pytest.mark.parametrize("package", [False, True])
def test_build_has_the_classes_of_imported_components(app, monkeypatch, package):
    _install_kit(monkeypatch, app.parent / "site [1]")
    _import_kit(app)
    out = app.parent / "out"
    bundle = ["--package", "--name", "demo", "--out", str(out)] if package else []
    assert main(["build", "--skip-import", *bundle]) == 0
    assert (app / CSS).read_text(encoding="utf-8") == "app-own kit-badge"
    assert main(["build", "--check"]) == 0
    # The package's path is this machine's: it may stand in no file of the app or the bundle.
    for folder in (app, out):
        for path in folder.rglob("*"):
            assert not path.is_file() or b"site [1]" not in path.read_bytes(), path


def test_build_has_the_colors_of_the_package(app, monkeypatch):
    _install_kit(monkeypatch, app.parent / "site")
    _import_kit(app)
    # The stand-in for Tailwind reads what a file imports. The real one reads @theme there.
    (app.parent / "site/ux_components/theme.css").write_text('@source "./**/*.css";\n/* kit-ink */', encoding="utf-8")
    assert main(["build", "--skip-import"]) == 0
    assert (app / CSS).read_text(encoding="utf-8") == "app-own kit-badge kit-ink"


@pytest.mark.parametrize(
    "line, counts",
    [
        ("import os, ux_components", True),
        ("import ux_components.badge as badge", True),
        ("from ux_components import badge", True),
        ("import ux_components_extra", False),
        ("from .ux_components import badge", False),
        ("pass  # import ux_components", False),
    ],
)
def test_every_form_of_an_import_counts(tmp_path, line, counts):
    _import_kit(tmp_path, line)
    assert import_module("ux_compose.doctor").imports_components(tmp_path) is counts


def test_installed_but_not_imported_gives_the_same_css(app, monkeypatch):
    """``uxcompose add`` needs the package; the CSS must not depend on it."""
    assert main(["build", "--skip-import"]) == 0
    before = (app / CSS).read_bytes()
    _install_kit(monkeypatch, app.parent / "site")
    assert main(["build", "--check"]) == 0
    assert main(["build", "--skip-import"]) == 0
    assert (app / CSS).read_bytes() == before == b"app-own"


def test_imported_but_not_installed_fails(app, monkeypatch, capsys):
    monkeypatch.setattr(import_module("ux_compose.doctor"), "find_spec", lambda name: None)
    _import_kit(app)
    assert main(["build", "--skip-import"]) == 1
    assert "imports ux_components, and it is not installed" in capsys.readouterr().out


@pytest.mark.parametrize("known", ["", "1"])
def test_the_first_import_during_serve_dev_asks_for_a_restart(app, monkeypatch, capsys, known):
    from ux_compose import hmr
    from ux_compose.cli import serve_dev

    monkeypatch.setenv(serve_dev.NO_COMPONENTS_CSS_ENV, known)
    monkeypatch.setattr(hmr, "asgi_factory", lambda: None)
    monkeypatch.setattr(serve_dev, "_with_identity", lambda inner: inner)
    serve_dev.ui_worker()
    assert "Stop serve dev" not in capsys.readouterr().err
    _import_kit(app)
    serve_dev.ui_worker()
    assert ("Stop serve dev" in capsys.readouterr().err) is bool(known)


def test_serve_dev_has_the_same_classes_as_build(app, monkeypatch):
    _install_kit(monkeypatch, app.parent / "site")
    _import_kit(app)
    seen = []
    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "Popen", lambda cmd, **kw: seen.append((cmd, kw)))
        start_tailwind_watch(cwd=str(app))
    [(cmd, kw)] = seen
    assert "--watch=always" in cmd
    subprocess.run(cmd, cwd=kw["cwd"], check=True)
    assert (app / CSS).read_text(encoding="utf-8") == "app-own kit-badge"


def test_a_path_that_tailwind_reads_as_a_pattern_is_refused(app, monkeypatch, capsys):
    """Tailwind would find nothing there and say nothing."""
    _install_kit(monkeypatch, app.parent / "site {a,b}")
    _import_kit(app)
    for args in (["build", "--skip-import"], ["build", "--check"]):
        (app / CSS).parent.mkdir(parents=True, exist_ok=True)
        (app / CSS).touch()
        assert main(args) == 1
        assert "cannot read a path with { } in it" in capsys.readouterr().out
    assert start_tailwind_watch(cwd=str(app)) is None
    assert "cannot read a path with { } in it" in capsys.readouterr().err


def test_without_an_import_input_css_is_compiled_as_it_is(app, monkeypatch):
    seen = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: seen.append(cmd))
    start_tailwind_watch(cwd=str(app))
    assert Path(seen[0][seen[0].index("-i") + 1]) == app / "assets/css/input.css"
