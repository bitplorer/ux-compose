"""An imported ux-components component gets its CSS (#269): Tailwind also reads the installed package."""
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

# Reads what the real CLI reads: imports first, then each @source from the folder of the
# file that names it. Writes the ``kit-…`` and ``app-…`` classes it finds.
FAKE_TAILWIND = r"""
import glob, re, sys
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
        for name in glob.glob(str(css.parent / pattern.replace("{py,html,js}", "py")), recursive=True):
            found.update(re.findall(r"(?:kit|app)-[\w]+", Path(name).read_text(encoding="utf-8")))
read(src)
out.write_text(" ".join(sorted(found)), encoding="utf-8")
"""


@pytest.fixture
def kit(tmp_path, monkeypatch):
    """An installed ux_components, outside the app, that must not be run."""
    folder = tmp_path / "site packages" / "ux_components"
    folder.mkdir(parents=True)
    (folder / "__init__.py").write_text("raise RuntimeError('imported')\n", encoding="utf-8")
    (folder / "badge.py").write_text('CLASSES = "kit-badge"\n', encoding="utf-8")
    monkeypatch.delitem(sys.modules, "ux_components", raising=False)
    monkeypatch.syspath_prepend(str(folder.parent))
    return folder


@pytest.fixture
def app(tmp_path, monkeypatch):
    fake = tmp_path / "fake_tailwind.py"
    fake.write_text(FAKE_TAILWIND, encoding="utf-8")
    monkeypatch.setenv("UXCOMPOSE_TAILWIND", f"{sys.executable} -B {fake}")
    monkeypatch.setenv("UX_CHANNEL_SECRET", "explicit-secret-0123456789abcdef")
    root = create_app(tmp_path / "demo", name="demo")
    monkeypatch.chdir(root)
    return root


def _import_kit(app: Path) -> None:
    # In a function: the page is not opened here, and the package refuses to be run.
    (app / "own.py").write_text(
        'OWN = "app-own"\n\n\ndef page():\n    import os, ux_components.badge as badge\n    return badge.CLASSES\n',
        encoding="utf-8",
    )


@pytest.mark.parametrize("package", [False, True])
def test_build_has_the_classes_of_an_imported_component(app, kit, package):
    _import_kit(app)
    out = app.parent / "out"
    assert main(["build", "--skip-import", *(["--package", "--out", str(out)] if package else [])]) == 0
    assert (app / CSS).read_text(encoding="utf-8") == "app-own kit-badge"
    assert main(["build", "--check"]) == 0
    # The package's path is this machine's: it may stand in no file of the app or the bundle.
    for folder in (app, out):
        for path in folder.rglob("*"):
            assert not path.is_file() or b"site packages" not in path.read_bytes(), path


def test_an_app_that_only_copied_components_builds_the_same_without_the_package(app, kit):
    (app / "own.py").write_text('OWN = "app-own"  # copied from ux_components.badge\n', encoding="utf-8")
    assert main(["build", "--skip-import"]) == 0
    assert (app / CSS).read_text(encoding="utf-8") == "app-own"


def test_serve_dev_watches_the_package_before_the_first_import(app, kit, monkeypatch):
    """The first import of a component needs no restart."""
    (app / "own.py").write_text('OWN = "app-own"\n', encoding="utf-8")
    seen = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: seen.append((cmd, kw)))
    start_tailwind_watch(cwd=str(app))
    monkeypatch.undo()
    [(cmd, kw)] = seen
    assert "--watch=always" in cmd
    subprocess.run(cmd, cwd=kw["cwd"], check=True)
    assert (app / CSS).read_text(encoding="utf-8") == "app-own kit-badge"


def test_without_the_package_input_css_is_compiled_as_it_is(app, monkeypatch):
    monkeypatch.setattr(import_module("ux_compose.doctor"), "find_spec", lambda name: None)
    seen = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: seen.append(cmd))
    start_tailwind_watch(cwd=str(app))
    assert Path(seen[0][seen[0].index("-i") + 1]) == app / "assets/css/input.css"
