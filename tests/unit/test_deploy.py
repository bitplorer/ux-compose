"""Unit: deploy prepare checklist without writing project tree."""
from __future__ import annotations

import errno
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ux_compose import WebAssets
from ux_compose.cli.deploy import _DOCKERFILE, format_deploy_result, main, prepare_deploy
from ux_compose.doctor import DATA_NAMES, KEY_NAMES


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


@pytest.mark.parametrize(("platform", "prefix"), [("win32", "$env:"), ("linux", "export "), ("darwin", "export ")])
def test_docker_secret_step_fits_the_shell(tmp_path, monkeypatch, platform, prefix):
    """PowerShell has no `export`."""
    _app(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "platform", platform)
    step = prepare_deploy("docker", app_name="demo").instructions[1]
    assert step.startswith(f"{prefix}UX_CHANNEL_SECRET=$(python -c '")


def test_vps_unit_reads_an_environment_file(tmp_path, monkeypatch):
    _app(tmp_path, monkeypatch)
    result = prepare_deploy("vps", app_name="demo")
    unit = (tmp_path / "deploy" / "demo.service").read_text(encoding="utf-8")
    assert "EnvironmentFile=/etc/demo.env\n" in unit
    assert "sudo install -m 600 /dev/null /etc/demo.env" in result.instructions
    assert any(step.endswith("| sudo tee /etc/demo.env >/dev/null") for step in result.instructions)


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_every_provider_leaves_private_files_out(tmp_path, monkeypatch, provider):
    _app(tmp_path, monkeypatch)
    result = prepare_deploy(provider, app_name="demo")
    (name,) = [f for f in result.files_written if f.endswith("ignore")]
    lines = (tmp_path / name).read_text(encoding="utf-8").splitlines()
    assert {f"**/{private}" for private in KEY_NAMES + DATA_NAMES} <= set(lines)


def test_force_keeps_the_gitignore_of_the_app(tmp_path, monkeypatch):
    _app(tmp_path, monkeypatch)
    (tmp_path / ".gitignore").write_text("mine\n", encoding="utf-8")
    prepare_deploy("render", app_name="demo", force=True)
    assert (tmp_path / ".gitignore").read_text(encoding="utf-8") == "mine\n"


def test_the_image_does_not_run_as_root():
    runtime = _DOCKERFILE.split("FROM python:3.14-slim")[1].splitlines()
    assert runtime.index("USER app") < next(i for i, line in enumerate(runtime) if line.startswith("CMD"))
    assert "RUN useradd --system app && install -d -o app /data" in runtime
    assert "    DATA_DIR=/data \\" in runtime
    assert "chmod" not in _DOCKERFILE and "chown" not in _DOCKERFILE  # /app stays root's


@pytest.mark.parametrize("code", [errno.EACCES, errno.EROFS])
def test_an_app_starts_where_it_cannot_make_its_empty_folders(tmp_path, monkeypatch, code):
    # git keeps no empty folder, so an image that is built from git has no assets/static/file/js.
    css = tmp_path / "assets" / "static" / "file" / "css"
    css.mkdir(parents=True)
    (css / "output.css").write_text("p{}", encoding="utf-8")

    def refuse(self, *args, **kwargs):
        raise OSError(code, "not here", str(self))

    monkeypatch.setattr(Path, "mkdir", refuse)
    asgi = WebAssets(tmp_path / "assets", dry_run=False).mount_css(FastAPI())
    assert TestClient(asgi).get("/css/output.css").text == "p{}"

def test_the_vps_unit_gives_the_app_a_data_folder(tmp_path, monkeypatch):
    _app(tmp_path, monkeypatch)
    prepare_deploy("vps", app_name="demo")
    unit = (tmp_path / "deploy" / "demo.service").read_text(encoding="utf-8")
    assert "\nStateDirectory=uxcompose/demo\nStateDirectoryMode=0700\nEnvironment=DATA_DIR=/var/lib/uxcompose/demo\n" in unit


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_deploy_says_what_a_kept_ignore_file_lacks(tmp_path, monkeypatch, provider):
    _app(tmp_path, monkeypatch)
    (name,) = [f for f in prepare_deploy(provider, app_name="demo").files_written if f.endswith("ignore")]
    (kept,) = [n for n in prepare_deploy(provider, app_name="demo").notes if n.startswith("Kept")]
    assert kept == f"Kept your {name}: nothing was added to it."
    (tmp_path / name).write_text("**/.env\n# **/*.pem\n", encoding="utf-8")
    told = format_deploy_result(prepare_deploy(provider, app_name="demo"))
    assert f"Kept your {name}" in told and "**/*.db " in told and "**/*.pem " in told and "**/.env " not in told
    (tmp_path / name).write_text("*.db\n", encoding="utf-8")
    told = format_deploy_result(prepare_deploy(provider, app_name="demo"))
    assert ("**/*.db " in told) == (name == ".dockerignore")  # there it means the top folder only


def test_the_vps_unit_listens_on_this_machine_only(tmp_path, monkeypatch):
    _app(tmp_path, monkeypatch)
    prepare_deploy("vps", app_name="demo")
    unit = (tmp_path / "deploy" / "demo.service").read_text(encoding="utf-8")
    assert "--host 127.0.0.1 " in unit and "0.0.0.0" not in unit


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_deploy_says_where_visitors_share_one_rate_limit(tmp_path, monkeypatch, provider):
    _app(tmp_path, monkeypatch)
    told = format_deploy_result(prepare_deploy(provider, app_name="demo"))
    assert ("share one rate limit" in told) == (provider in ("render", "railway"))


def test_checklist_names_the_secret(tmp_path, monkeypatch):
    _app(tmp_path, monkeypatch)
    result = prepare_deploy("checklist")
    assert any(
        "Set UX_CHANNEL_SECRET (≥32 chars, never commit it)" in step
        for step in result.instructions
    )


HOSTILE = "x\nExecStart=/bin/sh -c 'id' # $(id); `id` \" & ../y"


@pytest.mark.parametrize("name", [HOSTILE, "x;id", "$(id)", "a b", "../x", "-rf", "x\n", "", "Shop", "a..b", "a.-b", "a___b"])
@pytest.mark.parametrize("provider", _PROVIDERS)
def test_an_unsafe_name_is_refused_and_writes_nothing(tmp_path, monkeypatch, capsys, provider, name):
    _app(tmp_path, monkeypatch)
    assert main(["-p", provider, f"--name={name}"]) == 1
    assert "must be lowercase letters and digits" in capsys.readouterr().err
    assert [p.name for p in tmp_path.iterdir()] == ["app.py"]


@pytest.mark.parametrize("name", ["a.b", "a_b", "a__b", "a--b", "a-b.c2"])
def test_a_docker_name_is_taken_as_it_is(tmp_path, monkeypatch, name):
    _app(tmp_path, monkeypatch)
    assert f"docker build -t {name} ." in prepare_deploy("docker", app_name=name).instructions


@pytest.mark.parametrize(
    ("folder", "name"), [("My App", "my-app"), ("x; $(id) & 'y'", "x-id-y"), ("shop_1", "shop-1"), ("$()", "app")]
)
@pytest.mark.parametrize("provider", _PROVIDERS)
def test_the_folder_name_becomes_a_safe_name(tmp_path, monkeypatch, provider, folder, name):
    root = tmp_path / folder
    root.mkdir()
    _app(root, monkeypatch)
    result = prepare_deploy(provider)
    written = "".join((root / rel).read_text(encoding="utf-8") for rel in result.files_written)
    assert folder.lower() not in (written + "".join(result.instructions)).lower()
    if provider == "docker":
        assert result.instructions[0] == f"docker build -t {name} ."
    if provider == "render":
        assert f'    name: "{name}"\n' in written
