"""Unit: CLI help and unknown command."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose.cli import main


def test_help_exits_zero():
    assert main(["--help"]) == 0


def test_help_survives_a_pipe_that_cannot_encode_it():
    """A piped Windows console is cp1252: "—" raised UnicodeEncodeError."""
    import os
    import subprocess

    env = {**os.environ, "PYTHONIOENCODING": "ascii", "PYTHONPATH": str(ROOT / "src")}
    proc = subprocess.run([sys.executable, "-m", "ux_compose.cli", "--help"], capture_output=True, env=env, check=False)
    assert proc.returncode == 0, proc.stderr.decode(errors="replace")
    assert b"\\u2014" in proc.stdout


def test_create_app_hints_are_one_command_per_line(tmp_path, monkeypatch, capsys):
    """`&&` is not a PowerShell 5 operator: every printed command stands alone."""
    monkeypatch.chdir(tmp_path)
    assert main(["create-app", "shop"]) == 0
    out = capsys.readouterr().out
    assert "&&" not in out
    for cmd in ("uxcompose serve dev", "uxcompose build", "uxcompose deploy --provider docker"):
        assert any(line.endswith(f" {cmd}") for line in out.splitlines()), cmd


def test_help_lists_serve_modes():
    src = (ROOT / "src" / "ux_compose" / "cli" / "__init__.py").read_text(encoding="utf-8")
    assert "uxcompose serve dev" in src
    assert "uxcompose serve prod" in src
    assert "uxcompose serve restart-channel" in src
    assert "--reload-channel" not in src
    assert "--no-css-watch" not in src
    assert "--no-hmr" not in src
    assert "def start_tailwind_watch" not in src
    tw = (ROOT / "src" / "ux_compose" / "tailwind.py").read_text(encoding="utf-8")
    serve = (ROOT / "src" / "ux_compose" / "cli" / "serve_dev.py").read_text(encoding="utf-8")
    command = (ROOT / "src" / "ux_compose" / "cli" / "serve.py").read_text(encoding="utf-8")
    assert "def start_tailwind_watch" in tw
    assert "start_tailwind_watch" not in src
    assert "start_tailwind_watch" in serve
    assert "start_css_watcher" not in src
    assert "start_css_watcher" not in serve
    assert "run_serve_dev" in command
    assert "--one-process" not in src
    assert "def _missing_serve_dev_extras" in command


def test_serve_dev_rejects_one_process(capsys):
    assert main(["serve", "dev", "--one-process"]) == 2
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert "does not accept" in text


def test_serve_without_mode_exits_2(capsys):
    assert main(["serve"]) == 2
    err = capsys.readouterr()
    text = err.out + err.err
    assert "serve dev" in text
    assert "serve prod" in text
    assert "restart-channel" in text


def test_serve_prod_rejects_clock_flags(capsys):
    assert main(["serve", "prod", "--hmr"]) == 2
    assert main(["serve", "prod", "--reload"]) == 2
    assert main(["serve", "prod", "--css-watch"]) == 2
    assert main(["serve", "prod", "--tunnel", "ngrok"]) == 2


def test_unknown_command():
    assert main(["not-a-real-cmd"]) == 2


def test_create_argv_is_unknown(capsys):
    """Leftover alias. Frozen verb is create-app."""
    assert main(["create", "myapp"]) == 2
    src = (ROOT / "src" / "ux_compose" / "cli" / "__init__.py").read_text(encoding="utf-8")
    assert 'cmd in ("create-app", "create")' not in src
    assert 'cmd == "create-app"' in src


def test_serve_mode_synonyms_fail_closed(capsys):
    """Frozen modes are dev / prod / restart-channel; nothing else is a mode."""
    assert main(["serve", "development"]) == 2
    assert main(["serve", "production"]) == 2
    assert main(["serve", "restart_channel"]) == 2
    src = (ROOT / "src" / "ux_compose" / "cli" / "__init__.py").read_text(encoding="utf-8")
    assert '"development": "dev"' not in src
    assert '"production": "prod"' not in src
    assert '"restart_channel": "restart-channel"' not in src


def test_restart_channel_without_pidfile_fails_closed(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code = main(["serve", "restart-channel"])
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert code == 1
    assert "no running serve dev" in text
    assert "--reload-channel" not in text


def test_restart_channel_rejects_flags(capsys):
    assert main(["serve", "restart-channel", "--reload-channel"]) == 2
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert "does not accept" in text
