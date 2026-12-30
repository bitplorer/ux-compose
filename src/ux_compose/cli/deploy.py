"""uxcompose deploy — generate deploy configs for product ASGI apps.

Does not upload secrets/cloud. Prepares Dockerfile / fly / render / railway / vps.
Every target declares ``UX_CHANNEL_SECRET`` as required. No file holds its value.
Default ASGI entry: ``app:asgi`` (uxcompose create-app composition root).
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional

from ux_compose.doctor import DATA_NAMES, KEY_NAMES
from ux_compose.scaffold import GITIGNORE

Provider = Literal["docker", "fly", "render", "railway", "vps", "checklist"]


@dataclass
class DeployResult:
    root: Path
    provider: str
    files_written: list[str] = field(default_factory=list)
    instructions: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": str(self.root),
            "provider": self.provider,
            "files_written": self.files_written,
            "instructions": self.instructions,
            "notes": self.notes,
        }


def _find_app_root(start: Optional[Path] = None) -> Path:
    cur = (start or Path.cwd()).resolve()
    for p in [cur, *cur.parents]:
        if (p / "app.py").is_file():
            return p
        if p == p.parent:
            break
    raise FileNotFoundError(
        "no product app found (expected app.py from uxcompose create-app)."
    )


def _write(path: Path, content: str, *, force: bool) -> bool:
    if path.exists() and not force:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    if not content.endswith("\n"):
        content += "\n"
    path.write_text(content, encoding="utf-8", newline="\n")  # LF: these files run on Linux
    return True


_DOCKERFILE = """\
# ux-compose product ASGI image
# Build stage: python:3.14 has git, which the git-pinned ux-compose line in
# requirements.txt needs. The runtime stage copies the venv; both stages use
# Python 3.14 at /usr/local/bin, so the venv's interpreter path and ABI match.
FROM python:3.14 AS build
RUN python -m venv /opt/venv
COPY requirements.txt .
RUN /opt/venv/bin/pip install --no-cache-dir -U pip \\
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.14-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \\
    PYTHONUNBUFFERED=1 \\
    PORT=8080 \\
    DATA_DIR=/data \\
    PATH=/opt/venv/bin:$PATH

COPY --from=build /opt/venv /opt/venv
COPY . .
# The app runs as this user. /app belongs to root, so the app cannot write there: it keeps
# its files, such as users.db, in DATA_DIR. Mount a volume on it, or they go with the container.
RUN useradd --system app && install -d -o app /data

# CSS: run `uxcompose build` before `docker build` so output.css is in COPY.
# Or compile in the image (uncomment; downloads the pinned, SHA256-verified CLI):
# RUN uxcompose build --skip-import

# Channel needs UX_CHANNEL_SECRET (>=32 chars) at run time. Never bake it in:
#   docker run -e UX_CHANNEL_SECRET ...
USER app
EXPOSE 8080
CMD ["sh", "-c", "uvicorn app:asgi --reset-contextvars --host 0.0.0.0 --port ${PORT:-8080}"]
"""

# The file that each way of uploading reads. Render builds from git.
_IGNORE_FILES = {
    "docker": ".dockerignore",
    "fly": ".dockerignore",
    "vps": ".dockerignore",  # the rsync step reads it
    "railway": ".railwayignore",
    "render": ".gitignore",
}

_FLY = """\
app = "{app_name}"
primary_region = "iad"

[build]

[env]
  # The proxies whose X-Forwarded-For uvicorn believes: Fly's proxy, which connects
  # from 172.16.0.0/16. Add your app's own addresses (`fly ips list`): Fly puts
  # them behind the visitor's. Until then all visitors count as one address.
  FORWARDED_ALLOW_IPS = "172.16.0.0/16"

[http_service]
  internal_port = 8080
  force_https = true
  auto_stop_machines = "stop"
  auto_start_machines = true
  min_machines_running = 0

[[vm]]
  memory = "512mb"
  cpu_kind = "shared"
  cpus = 1
"""

_RENDER = """\
services:
  - type: web
    name: "{app_name}"
    runtime: python
    plan: free
    buildCommand: pip install -r requirements.txt
    # Render sets FORWARDED_ALLOW_IPS=*, which would make uvicorn believe any sender.
    startCommand: uvicorn app:asgi --reset-contextvars --host 0.0.0.0 --port $PORT --no-proxy-headers
    envVars:
      - key: UX_CHANNEL_SECRET
        generateValue: true
"""

_RAILWAY = """\
{
  "$schema": "https://railway.app/railway.schema.json",
  "build": { "builder": "NIXPACKS" },
  "deploy": {
    "startCommand": "uvicorn app:asgi --reset-contextvars --host 0.0.0.0 --port $PORT --no-proxy-headers",
    "restartPolicyType": "ON_FAILURE"
  }
}
"""

_SYSTEMD = """\
[Unit]
Description=ux-compose {app_name}
After=network.target

[Service]
User=www-data
WorkingDirectory=/var/www/{app_name}
Environment=PORT=8080
# The only folder for the app's own files. systemd makes it for the user above, and only that user may read it.
StateDirectory=uxcompose/{app_name}
StateDirectoryMode=0700
Environment=DATA_DIR=/var/lib/uxcompose/{app_name}
EnvironmentFile=/etc/{app_name}.env
ExecStart=/var/www/{app_name}/.venv/bin/uvicorn app:asgi --reset-contextvars --host 127.0.0.1 --port 8080
Restart=always

[Install]
WantedBy=multi-user.target
"""


_SECRET_STEP = "Set UX_CHANNEL_SECRET (≥32 chars, never commit it)"
_MAKE_SECRET = "$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"


def prepare_deploy(
    provider: Provider = "docker",
    *,
    cwd: Optional[Path] = None,
    force: bool = False,
    app_name: Optional[str] = None,
) -> DeployResult:
    root = _find_app_root(cwd)
    # The name goes into shell commands, YAML, TOML and a systemd unit: only a docker-tag-shaped one may.
    name = re.sub("[^a-z0-9]+", "-", root.name.lower()).strip("-") or "app" if app_name is None else app_name
    if not re.fullmatch(r"[a-z0-9]+((\.|__?|-+)[a-z0-9]+)*", name):
        raise ValueError(f"--name {name!r} must be lowercase letters and digits, with one of . _ __ or dashes between them")
    result = DeployResult(root=root, provider=provider)

    result.notes.append("uxcompose deploy prepares config only — does not upload.")
    host = "127.0.0.1" if provider == "vps" else "0.0.0.0"
    result.notes.append(f"ASGI entry: uvicorn app:asgi --reset-contextvars --host {host} --port $PORT")
    result.notes.append("Compile CSS first: uxcompose build  (output.css on disk before the image).")

    if provider == "checklist":
        result.instructions = [
            "1. uxcompose build",
            "2. uxcompose doctor .",
            f"3. {_SECRET_STEP}",
            "4. uvicorn app:asgi --reset-contextvars --host 0.0.0.0 --port 8080",
            "5. TLS reverse proxy in front; name it in FORWARDED_ALLOW_IPS unless it runs on the same host",
        ]
        return result

    if ignore := _IGNORE_FILES.get(provider):
        if _write(root / ignore, GITIGNORE, force=force and ignore != ".gitignore"):
            result.files_written.append(ignore)
        else:
            there = [line.strip() for line in (root / ignore).read_text(encoding="utf-8-sig", errors="replace").splitlines()]
            if ignore != ".dockerignore":  # git and Railway look in every folder without `**/` too
                there += [f"**/{line}" for line in there]
            missing = [line for name in KEY_NAMES + DATA_NAMES if (line := f"**/{name}") not in there]
            note = f"Kept your {ignore}: nothing was added to it."
            if missing:
                note += f" These lines for keys and databases are not in it: {' '.join(missing)}"
            result.notes.append(note)
    if provider in ("render", "railway"):
        result.notes.append(
            f"{provider.capitalize()} names no address of its proxy, so all visitors who are not signed in "
            "share one rate limit: one busy visitor can use it up for the others."
        )

    if provider == "docker":
        if _write(root / "Dockerfile", _DOCKERFILE, force=force):
            result.files_written.append("Dockerfile")
        result.instructions = [
            f"docker build -t {name} .",
            # The one step typed into the developer's own shell: PowerShell has no `export`.
            f"{'$env:' if sys.platform == 'win32' else 'export '}UX_CHANNEL_SECRET={_MAKE_SECRET}",
            f"docker run --rm -p 8080:8080 -v {name}-data:/data -e UX_CHANNEL_SECRET {name}",
        ]
    elif provider == "fly":
        if not (root / "Dockerfile").exists():
            _write(root / "Dockerfile", _DOCKERFILE, force=True)
            result.files_written.append("Dockerfile")
        if _write(root / "fly.toml", _FLY.format(app_name=name), force=force):
            result.files_written.append("fly.toml")
        result.instructions = [
            "fly auth login",
            f"fly apps create {name}",
            f"fly secrets set UX_CHANNEL_SECRET={_MAKE_SECRET}",
            "fly deploy",
            "fly ips list",
            "Add those addresses to FORWARDED_ALLOW_IPS in fly.toml, then: fly deploy",
        ]
    elif provider == "render":
        if _write(root / "render.yaml", _RENDER.format(app_name=name), force=force):
            result.files_written.append("render.yaml")
        result.instructions = [
            "Push repo → Render Blueprint with render.yaml "
            "(Render generates UX_CHANNEL_SECRET)",
        ]
    elif provider == "railway":
        if _write(root / "railway.json", _RAILWAY, force=force):
            result.files_written.append("railway.json")
        result.instructions = [
            "railway login",
            "railway init",
            f'railway variables --set "UX_CHANNEL_SECRET={_MAKE_SECRET}"',
            "railway up",
        ]
    elif provider == "vps":
        unit = f"deploy/{name}.service"
        if _write(root / unit, _SYSTEMD.format(app_name=name), force=force):
            result.files_written.append(unit)
        result.instructions = [
            f"rsync -a --exclude-from=.dockerignore ./ user@host:/var/www/{name}/",
            "python -m venv .venv",
            ".venv/bin/pip install -r requirements.txt",
            f"sudo install -m 600 /dev/null /etc/{name}.env",
            f"echo \"UX_CHANNEL_SECRET={_MAKE_SECRET}\" "
            f"| sudo tee /etc/{name}.env >/dev/null",
            f"sudo cp {unit} /etc/systemd/system/",
            f"sudo systemctl enable --now {name}",
            "nginx or Caddy on this server: TLS, and pass on to 127.0.0.1:8080, the only address the app listens on",
        ]
    else:
        raise ValueError(f"unknown provider {provider!r}")

    return result


def format_deploy_result(result: DeployResult) -> str:
    lines = [
        "uxcompose deploy prepare",
        f"provider: {result.provider}",
        f"root: {result.root}",
        "=" * 40,
    ]
    if result.files_written:
        lines.append("wrote:")
        for f in result.files_written:
            lines.append(f"  + {f}")
    else:
        lines.append("wrote: (no new files)")
    for n in result.notes:
        lines.append(f"  · {n}")
    lines.append("next:")
    for i in result.instructions:
        lines.append(f"  $ {i}")
    lines.append("=" * 40)
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    import argparse

    p = argparse.ArgumentParser(prog="uxcompose deploy")
    p.add_argument(
        "--provider",
        "-p",
        default="docker",
        choices=("docker", "fly", "render", "railway", "vps", "checklist"),
    )
    p.add_argument("--force", action="store_true")
    p.add_argument("--name", default=None)
    args = p.parse_args(argv)
    try:
        result = prepare_deploy(args.provider, force=args.force, app_name=args.name)
    except (FileNotFoundError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(format_deploy_result(result))
    return 0
