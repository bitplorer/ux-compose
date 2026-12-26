"""Unit: deploy prepare checklist without writing project tree."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pytest

from ux_compose.cli.deploy import _DOCKERFILE, format_deploy_result, prepare_deploy


def test_checklist_needs_app_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(FileNotFoundError):
        prepare_deploy("checklist")


def test_checklist_with_app_py(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.py").write_text("# app\n", encoding="utf-8")
    result = prepare_deploy("checklist")
    assert result.provider == "checklist"
    assert result.instructions
    text = format_deploy_result(result)
    assert "uxcompose deploy" in text or "provider" in text


def test_dockerfile_relies_on_honest_requirements_txt():
    """Image install is pip -r only — no bare PyPI ux-* names."""
    assert "ux-compose ux-dom ux-behavior" not in _DOCKERFILE
    assert "apt-get" not in _DOCKERFILE
    froms = [ln for ln in _DOCKERFILE.splitlines() if ln.startswith("FROM ")]
    assert froms == ["FROM python:3.14 AS build", "FROM python:3.14-slim"]
    build, runtime = _DOCKERFILE.split("FROM python:3.14-slim")
    assert "/opt/venv/bin/pip install --no-cache-dir -r requirements.txt" in build
    assert "pip install" not in runtime
    assert "COPY --from=build /opt/venv /opt/venv" in runtime
    assert "PATH=/opt/venv/bin:$PATH" in runtime
    assert "COPY . ." in runtime


def test_every_uvicorn_command_we_hand_out_resets_the_context():
    """Without the flag a request can start with the ContextVars of the one before it."""
    files = [ROOT / "Makefile", ROOT / "README.md"]
    for folder in ("src", "docs", "apps"):
        files += [p for p in (ROOT / folder).rglob("*") if p.suffix in (".py", ".md")]
    commands = [
        (path.relative_to(ROOT).as_posix(), line.strip())
        for path in files
        for line in path.read_text(encoding="utf-8").splitlines()
        if re.search(r"^\s*uvicorn \S+:\w+|uvicorn (\S+:\w+|\{entry\}) --|-m uvicorn \S+:\w+", line)
    ]
    assert len(commands) >= 14, commands  # deploy 6, run.sh, Makefile 5, two docs
    assert [c for c in commands if "--reset-contextvars" not in c[1]] == []


_PROVIDERS = ("docker", "fly", "render", "railway", "vps")


def _app(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.py").write_text("# app\n", encoding="utf-8")


def test_render_generates_the_secret_on_render(tmp_path, monkeypatch):
    _app(tmp_path, monkeypatch)
    prepare_deploy("render", app_name="demo")
    text = (tmp_path / "render.yaml").read_text(encoding="utf-8")
    assert "      - key: UX_CHANNEL_SECRET\n        generateValue: true\n" in text
    assert "DEBUG" not in text


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_every_provider_declares_the_secret_without_a_value(tmp_path, monkeypatch, provider):
    _app(tmp_path, monkeypatch)
    secret = "never-in-a-file-0123456789"
    monkeypatch.setenv("UX_CHANNEL_SECRET", secret)
    result = prepare_deploy(provider, app_name="demo")
    told = format_deploy_result(result)
    written = "".join(
        (tmp_path / name).read_text(encoding="utf-8") for name in result.files_written
    )
    assert "UX_CHANNEL_SECRET" in told + written
    assert secret not in told + written
    assert not any(
        line.split("UX_CHANNEL_SECRET=", 1)[1][:1].isalnum()
        for line in (told + written).splitlines()
        if "UX_CHANNEL_SECRET=" in line
    ), "a literal secret value was written"


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_written_files_are_lf_and_hints_one_command_per_line(tmp_path, monkeypatch, provider):
    """The files run on Linux hosts (CRLF breaks sh and systemd); `&&` is not a PowerShell 5 operator."""
    _app(tmp_path, monkeypatch)
    result = prepare_deploy(provider, app_name="demo")
    for name in result.files_written:
        assert b"\r" not in (tmp_path / name).read_bytes(), name
    assert not [step for step in result.instructions if "&&" in step]


def test_vps_unit_reads_an_environment_file(tmp_path, monkeypatch):
    _app(tmp_path, monkeypatch)
    result = prepare_deploy("vps", app_name="demo")
    unit = (tmp_path / "deploy" / "demo.service").read_text(encoding="utf-8")
    assert "EnvironmentFile=/etc/demo.env\n" in unit
    assert "sudo install -m 600 /dev/null /etc/demo.env" in result.instructions
    assert any(step.endswith("| sudo tee /etc/demo.env >/dev/null") for step in result.instructions)


def test_checklist_names_the_secret(tmp_path, monkeypatch):
    _app(tmp_path, monkeypatch)
    result = prepare_deploy("checklist")
    assert any(
        "Set UX_CHANNEL_SECRET (≥16 chars, never commit it)" in step
        for step in result.instructions
    )
