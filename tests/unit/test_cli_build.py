"""Unit: product build CLI owns the Tailwind resolver."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pytest

from ux_compose.cli import main
from ux_compose.cli.product_build import _entry, _product_root_hint, find_product_root
from ux_compose.scaffold import create_app


def test_app_ref_with_a_drive_letter_splits_on_the_last_colon():
    """--app C:/apps/shop/app.py:asgi: the drive colon is not the module:attr colon."""
    assert _entry("C:/apps/shop/app.py:asgi") == "app:asgi"
    assert _product_root_hint("C:/apps/shop/app.py:asgi") == Path("C:/apps/shop")
    assert _entry("apps.shop.server:app") == "apps.shop.server:app"  # a dotted module is not a path
    assert _entry("myapp/app:asgi") == "app:asgi"


def test_import_step_reads_the_child_as_utf8(tmp_path, monkeypatch, capsys):
    """A Windows pipe makes the child write cp1252; PYTHONIOENCODING reproduces that on every OS."""
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    (tmp_path / "app.py").write_text("class Café:\n    pass\nasgi = Café()\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    main(["build", "--skip-tailwind"])
    assert "import:app:asgi: Café\n" in capsys.readouterr().out


def test_build_imports_an_app_given_by_file_path(tmp_path, monkeypatch):
    """build --app <path>/app.py:asgi imported the path as a module name and failed."""
    from ux_compose.cli.product_build import run_product_build

    monkeypatch.setenv("UX_CHANNEL_SECRET", "explicit-secret-0123456789abcdef")
    monkeypatch.delenv("DEBUG", raising=False)
    root = create_app(tmp_path / "shop", name="shop")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    ref = f"{root / 'app.py'}:asgi"
    report = run_product_build(cwd=elsewhere, app_ref=ref, skip_tailwind=True)
    step = next(s for s in report.steps if s.name == f"import:{ref}")
    assert step.ok, step.detail


def test_help_lists_build(capsys):
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "uxcompose build" in out
    assert "create-app → serve dev → build → deploy" in out
    assert "CSS minify: uxcompose build" in out
    assert "ux_dom.cli.tailwind" not in out


def test_find_product_root_names_cwd_when_missing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    try:
        find_product_root()
    except FileNotFoundError as exc:
        msg = str(exc)
        assert "app.py" in msg
        assert str(tmp_path.resolve()) in msg
        assert "--app" in msg or "cd" in msg.lower()
    else:
        raise AssertionError("expected FileNotFoundError when cwd has no app.py")


def test_find_product_root_from_app_ref_dirname(tmp_path, monkeypatch):
    """uxcompose build --app path/to/app:asgi finds the create-app root."""
    dest = tmp_path / "shop"
    root = create_app(dest, name="shop")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    found = find_product_root(elsewhere, app_ref=f"{root / 'app'}:asgi")
    assert found == root.resolve()
    found_py = find_product_root(elsewhere, app_ref=f"{root / 'app.py'}:asgi")
    assert found_py == root.resolve()


def test_cli_build_cwd_error_is_clear(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    rc = main(["build", "--skip-tailwind", "--skip-import"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "app.py" in err
    assert str(tmp_path.resolve()) in err


def test_build_without_secret_is_one_clear_line(tmp_path, monkeypatch, capsys):
    """Fresh scaffold, DEBUG and secret unset: rc 1, no traceback."""
    root = create_app(tmp_path / "demo", name="demo")
    for name in ("DEBUG", "UX_CHANNEL_SECRET", "UX_BEHAVIOR_SECRET", "REDIS_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(root)
    rc = main(["build", "--skip-tailwind"])
    out = capsys.readouterr().out
    assert rc == 1
    assert (
        "[FAIL] import:app:asgi: Channel secret refused: attach() requires "
        "UX_CHANNEL_SECRET or UX_BEHAVIOR_SECRET outside dev; the public dev "
        "secret is not accepted — for a local build, set DEBUG=1 or set UX_CHANNEL_SECRET\n"
    ) in out
    assert "Traceback" not in out
    assert "RuntimeError" not in out


@pytest.mark.parametrize(
    "env, reason",
    [
        (
            {"UX_CHANNEL_SECRET": "dev-secret-key-32chars-minimum!!!!"},
            "the public dev secret is not accepted\n",
        ),
        (
            {"DEBUG": "1", "REDIS_URL": "redis://127.0.0.1:1"},
            "attach() requires UX_CHANNEL_SECRET or "
            "UX_BEHAVIOR_SECRET when REDIS_URL is set; a per-process dev secret "
            "is not shared across processes\n",
        ),
    ],
)
def test_build_keeps_ux_behaviors_own_refusal(tmp_path, monkeypatch, capsys, env, reason):
    """A secret that is set but refused, or REDIS_URL with DEBUG=1: ux-behavior's reason."""
    root = create_app(tmp_path / "demo", name="demo")
    for name in ("DEBUG", "UX_CHANNEL_SECRET", "UX_BEHAVIOR_SECRET", "REDIS_URL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(root)
    rc = main(["build", "--skip-tailwind"])
    out = capsys.readouterr().out
    assert rc == 1
    assert f"[FAIL] import:app:asgi: Channel secret refused: {reason}" in out  # no DEBUG=1 advice
    assert "Traceback" not in out
