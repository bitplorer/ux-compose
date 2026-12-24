"""Every same-origin asset an example app's pages reference answers 200 (#139),
and its production CSP allows the cross-origin ones."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

FAKE_TAILWIND = """\
import sys
from pathlib import Path
Path(sys.argv[sys.argv.index("-o") + 1]).write_text("/* built */")
"""

CRAWL = """\
import importlib, re, sys
from pathlib import Path
from tests.asgi_http import asgi_get
server = importlib.import_module(sys.argv[1])
assert Path(server.__file__).is_relative_to(Path.cwd()), server.__file__
pages = [r["path"] for r in server.BUNDLE.route_table]
assert "/" in pages, pages
assets = set()
for page in pages:
    response = asgi_get(server.app, page)
    assert response.status_code == 200, page
    for tag in re.findall(r"<(?:link|script|img)\\b[^>]*>", response.text):
        assets.update(re.findall(r'\\b(?:href|src)="(/[^"/][^"]*)"', tag))
assert "/css/output.css" in assets, assets
print("BROKEN", [(a, s) for a in sorted(assets) if (s := asgi_get(server.app, a).status_code) != 200])
"""


@pytest.mark.parametrize("app", ["nook", "pulseboard"])
def test_every_asset_the_pages_reference_is_served(app, tmp_path):
    """The app starts as ``make <app>`` starts it: from a clean checkout, its build steps run first."""
    shutil.copytree(
        ROOT / "apps",
        tmp_path / "apps",
        ignore=lambda src, names: ["static"] if Path(src) == ROOT / "apps/nook/assets" else [],
    )
    fake = tmp_path / "fake_tailwind.py"
    fake.write_text(FAKE_TAILWIND, encoding="utf-8")
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT / "src"), str(ROOT)]),
        "PYTHONUTF8": "1",
        "UXCOMPOSE_TAILWIND": f"{sys.executable} -B {fake}",
    }

    def run(*args: str) -> str:
        proc = subprocess.run(
            [sys.executable, *args], cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8"
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return proc.stdout

    recipe = re.search(rf"^{app}:\n((?:\t.*\n)+)", (ROOT / "Makefile").read_text(encoding="utf-8"), re.M)[1]
    for args in re.findall(r"\$\(PY314\) (-m ux_compose\.cli .*)", recipe):
        run(*args.split())
    assert "BROKEN []" in run("-c", CRAWL, f"apps.{app}.server")


CSP_CRAWL = """\
import importlib, re, sys
from urllib.parse import urlsplit
from tests.asgi_http import asgi_get
server = importlib.import_module(sys.argv[1])
seen, blocked = set(), set()
for page in [r["path"] for r in server.BUNDLE.route_table]:
    response = asgi_get(server.app, page)
    policy = dict(d.strip().split(" ", 1) for d in response.headers["content-security-policy"].split(";") if " " in d.strip())
    for tag in re.findall(r"<link\\b[^>]*>", response.text):
        attrs = dict(re.findall(r'\\b(rel|href|crossorigin)="([^"]*)"', tag))
        url = urlsplit(attrs["href"])
        # Browsers fetch fonts with CORS, so a crossorigin preconnect names the font host.
        directive = {"stylesheet": "style-src", "preconnect": "crossorigin" in attrs and "font-src"}.get(attrs["rel"])
        if url.netloc and directive:
            use = (directive, f"{url.scheme}://{url.netloc}")
            seen.add(use)
            if use[1] not in policy[directive].split():
                blocked.add(use)
assert {d for d, _ in seen} == {"style-src", "font-src"}, seen
print("BLOCKED", sorted(blocked))
"""


@pytest.mark.parametrize("app", ["nook", "pulseboard"])
def test_production_csp_allows_every_cross_origin_style_and_font(app):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "src")]), "DEBUG": "0"}
    proc = subprocess.run(
        [sys.executable, "-c", CSP_CRAWL, f"apps.{app}.server"],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "BLOCKED []" in proc.stdout
