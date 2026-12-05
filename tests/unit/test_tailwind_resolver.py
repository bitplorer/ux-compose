"""Unit: product Tailwind compiler resolution lives on ux-compose."""
from __future__ import annotations

import pytest

import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import ux_compose.tailwind as tw
from ux_compose.scaffold import create_app
from ux_compose.tailwind import (
    argv_with_io,
    discover_css_io,
    resolve_tailwind,
    resolve_tailwind_argv,
    standalone_asset_name,
)
from ux_compose.cli.product_build import run_product_build


def test_env_wins(tmp_path, monkeypatch):
    fake = tmp_path / "tw"
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)
    monkeypatch.setenv("UXCOMPOSE_TAILWIND", str(fake))
    hit = resolve_tailwind(ensure=False)
    assert hit is not None
    assert hit.source == "env"
    assert hit.argv == [str(fake)]


def test_no_uxdom_reads_or_legacy_cache_in_tailwind_source():
    from pathlib import Path

    src = Path(__file__).resolve().parents[2] / "src" / "ux_compose"
    tw = (src / "tailwind.py").read_text(encoding="utf-8")
    assert 'environ.get("UXDOM_' not in tw
    assert "_legacy_cache_dir" not in tw
    assert "UXDOM_" not in (src / "cli/product_build.py").read_text(encoding="utf-8")


def test_download_disabled(monkeypatch):
    monkeypatch.setenv("UXCOMPOSE_TAILWIND_DOWNLOAD", "0")
    with patch("ux_compose.tailwind._from_env", return_value=None), patch(
        "ux_compose.tailwind._from_path", return_value=None
    ), patch("ux_compose.tailwind._from_pytailwindcss", return_value=None), patch(
        "ux_compose.tailwind._from_node_modules", return_value=None
    ), patch(
        "ux_compose.tailwind._cached_binary", return_value=None
    ), patch(
        "ux_compose.tailwind.urllib.request.urlopen"
    ) as urlopen:
        assert resolve_tailwind_argv(ensure=False) is None
        with pytest.raises(FileNotFoundError, match="UXCOMPOSE_TAILWIND_DOWNLOAD=0"):
            resolve_tailwind_argv(ensure=True)
        urlopen.assert_not_called()


def test_argv_with_io_watch_vs_minify():
    cmd = argv_with_io(
        ["tw"],
        input_css=Path("in.css"),
        output_css=Path("out.css"),
        watch=True,
    )
    assert cmd[-1] == "--watch"
    cmd = argv_with_io(
        ["tw"],
        input_css=Path("in.css"),
        output_css=Path("out.css"),
        minify=True,
    )
    assert cmd[-1] == "--minify"
    assert "--watch" not in cmd


def test_discover_css_io_matches_scaffold(tmp_path):
    root = create_app(tmp_path / "shop", name="shop")
    io = discover_css_io(root)
    assert io is not None
    inp, out = io
    assert inp == root / "assets" / "css" / "input.css"
    assert out == root / "assets" / "static" / "file" / "css" / "output.css"
    assert out.parent.is_dir()
    css = inp.read_text(encoding="utf-8")
    assert '@import "tailwindcss"' in css
    assert "@source" in css


def test_discover_css_io_matches_compose_webassets(tmp_path):
    from ux_compose.assets import WebAssets

    root = create_app(tmp_path / "wa", name="wa")
    io = discover_css_io(root)
    assert io is not None
    _, out = io
    wa = WebAssets.from_app_root(root, dry_run=True)
    assert wa.output_css == out


def test_standalone_asset_name():
    name = standalone_asset_name()
    assert name.startswith("tailwindcss-"), name


def test_scaffold_document_links_the_compiled_file(tmp_path):
    root = create_app(tmp_path / "d", name="d")
    settings = (root / "settings.py").read_text(encoding="utf-8")
    document = (root / "document.py").read_text(encoding="utf-8")
    assert 'OUTPUT_CSS = "output.css"' in settings
    assert "/css/{OUTPUT_CSS}" in document
    io = discover_css_io(root)
    assert io is not None
    assert io[1].name == "output.css"


# A Python stand-in (any OS runs it): writes -o, prints UTF-8 the way Tailwind prints its banner.
FAKE_TAILWIND = """\
import sys
from pathlib import Path
args = sys.argv[1:]
out = Path(args[args.index("-o") + 1])
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("/* fake compiled css */", encoding="utf-8")
sys.stdout.buffer.write("\\u2713 compiled\\n".encode("utf-8"))
"""


def _fake_build(tmp_path, monkeypatch):
    root = create_app(tmp_path / "built", name="built")
    fake = tmp_path / "fake_tw.py"
    fake.write_text(FAKE_TAILWIND, encoding="utf-8")
    monkeypatch.setenv("UXCOMPOSE_TAILWIND", f"{sys.executable} -B {fake}")
    monkeypatch.setenv("UXCOMPOSE_TAILWIND_DOWNLOAD", "0")
    monkeypatch.chdir(root)
    return run_product_build(cwd=root, skip_import=True)


def test_product_build_runs_fake_compiler(tmp_path, monkeypatch):
    """End-to-end: create-app layout + resolver + compile writes output.css."""
    report = _fake_build(tmp_path, monkeypatch)
    assert report.ok, report.steps
    assert report.output_css is not None
    assert report.output_css.is_file()
    assert "fake compiled css" in report.output_css.read_text(encoding="utf-8")


def test_compiler_output_is_read_as_utf8(tmp_path, monkeypatch):
    """Windows decoded it as cp1252: the check mark came back as mojibake."""
    report = _fake_build(tmp_path, monkeypatch)
    step = next(s for s in report.steps if s.name == "tailwind")
    assert "\u2713 compiled" in step.detail, step.detail


def test_node_modules_bin_runs_on_this_os(tmp_path):
    """npm writes .bin/tailwindcss (a sh shim) and, on Windows, tailwindcss.cmd: the one that runs here wins."""
    bin_ = tmp_path / "node_modules" / ".bin"
    bin_.mkdir(parents=True)
    shim = bin_ / "tailwindcss"
    shim.write_text("#!/bin/sh\necho shim-ran\n", encoding="utf-8", newline="\n")
    shim.chmod(0o755)
    (bin_ / "tailwindcss.cmd").write_text("@echo shim-ran\r\n", encoding="utf-8", newline="")
    hit = tw._from_node_modules(tmp_path)
    assert hit is not None and hit.source == "node"
    proc = subprocess.run(hit.argv, capture_output=True, text=True, check=False)
    assert proc.returncode == 0 and "shim-ran" in proc.stdout, (hit.argv, proc.stderr)


def test_node_modules_bin_never_picks_a_binary_from_the_cwd(tmp_path, monkeypatch):
    """Windows searches the cwd before a path= list: a planted tailwindcss.bat there must not win."""
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    project = tmp_path / "project"
    bin_ = project / "node_modules" / ".bin"
    bin_.mkdir(parents=True)
    shim = bin_ / "tailwindcss"
    shim.write_text("#!/bin/sh\necho shim-ran\n", encoding="utf-8", newline="\n")
    shim.chmod(0o755)
    (bin_ / "tailwindcss.cmd").write_text("@echo shim-ran\r\n", encoding="utf-8", newline="")
    planted = tmp_path / "cwd"
    planted.mkdir()
    for name in ("tailwindcss", "tailwindcss.bat", "tailwindcss.exe", "tailwindcss.cmd"):
        (planted / name).write_text("planted", encoding="utf-8")
        (planted / name).chmod(0o755)
    monkeypatch.chdir(planted)
    hit = tw._from_node_modules(project)
    assert hit is not None and Path(hit.argv[0]).parent == bin_, hit.argv


def test_css_check_reads_compiler_output_as_utf8(tmp_path, monkeypatch):
    """--check decoded a failing compiler's output as cp1252 on Windows."""
    from ux_compose.cli.product_build import _css_check
    from ux_compose.tailwind import discover_css_io

    root = create_app(tmp_path / "built", name="built")
    fake = tmp_path / "fake_tw.py"
    fake.write_text('import sys\nsys.stdout.buffer.write("\\u2713 failed\\n".encode("utf-8"))\nsys.exit(1)\n', encoding="utf-8")
    monkeypatch.setenv("UXCOMPOSE_TAILWIND", f"{sys.executable} -B {fake}")
    inp, out = discover_css_io(root)
    out.write_text("/* old */", encoding="utf-8")
    step = _css_check(root, inp, out, minify=True)
    assert not step.ok and "✓ failed" in step.detail, step.detail


def test_env_path_with_spaces_is_one_argv_item(tmp_path, monkeypatch):
    """C:\\Program Files\\... or macOS Application Support: a file path is not split on spaces."""
    fake = tmp_path / "Program Files" / "tailwindcss"
    fake.parent.mkdir()
    fake.write_text("x", encoding="utf-8")
    monkeypatch.setenv("UXCOMPOSE_TAILWIND", str(fake))
    assert tw._from_env() == tw.TailwindResolution([str(fake)], "env")


@pytest.mark.parametrize("machine", ["AMD64", "ARM64"])
def test_windows_arm64_gets_the_x64_asset(monkeypatch, machine):
    """Tailwind ships no windows-arm64 build; Windows on ARM runs the x64 one."""
    monkeypatch.setattr(tw.platform, "system", lambda: "Windows")
    monkeypatch.setattr(tw.platform, "machine", lambda: machine)
    assert tw.standalone_asset_name() == "tailwindcss-windows-x64.exe"
