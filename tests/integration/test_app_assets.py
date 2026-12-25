"""Every same-origin asset an example app's pages reference answers 200 (#139),
and its production CSP allows the cross-origin ones."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

MAKE = shutil.which("make") or shutil.which("mingw32-make")
needs_make = pytest.mark.skipif(MAKE is None, reason="no make on this machine")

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

# Stands in for $(PY314): runs each recipe line, but GETs the pages instead of serving them.
FAKE_PYTHON = """\
import os, runpy, sys
sys.path[:1] = [os.getcwd(), os.environ["REPO"]]
module, *args = sys.argv[2:]
if module == "uvicorn":
    sys.argv = ["crawl", args[0].split(":")[0]]
    runpy.run_path("crawl.py")
else:
    sys.argv = [module, *args]
    runpy.run_module(module, run_name="__main__")
"""


def _make(tmp_path: Path, app: str, **shell: str) -> subprocess.CompletedProcess[str]:
    """``make <app>`` on a clean checkout. The shell has no secret and no DEBUG but ``shell``."""
    shutil.copytree(
        ROOT / "apps",
        tmp_path / "apps",
        ignore=lambda src, names: ["static"] if Path(src) == ROOT / "apps/nook/assets" else [],
    )
    shutil.copy(ROOT / "Makefile", tmp_path)
    (tmp_path / "fake_tailwind.py").write_text(FAKE_TAILWIND, encoding="utf-8")
    (tmp_path / "fake_python.py").write_text(FAKE_PYTHON, encoding="utf-8")
    (tmp_path / "crawl.py").write_text(CRAWL, encoding="utf-8")
    python = Path(sys.executable).as_posix()
    unset = {"DEBUG", "UX_CHANNEL_SECRET", "UX_BEHAVIOR_SECRET"}
    env = {
        **{k: v for k, v in os.environ.items() if k not in unset},
        "REPO": str(ROOT),
        "PYTHONUTF8": "1",
        "UXCOMPOSE_TAILWIND": f"{python} -B {(tmp_path / 'fake_tailwind.py').as_posix()}",
        **shell,
    }
    return subprocess.run(
        [MAKE, app, f"PY314={python} fake_python.py"],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8",
    )


@needs_make
@pytest.mark.parametrize("app", ["nook", "pulseboard"])
def test_every_asset_the_pages_reference_is_served(app, tmp_path):
    proc = _make(tmp_path, app)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "BROKEN []" in proc.stdout


@needs_make
@pytest.mark.parametrize("app", ["shop", "studio", "pulse", "nook", "pulseboard"])
def test_make_serves_in_dev_mode_and_only_on_this_machine(app, tmp_path):
    show = tmp_path / "show.py"
    show.write_text("import os, sys\nprint(os.environ.get('DEBUG'), *sys.argv[1:])\n", encoding="utf-8")
    proc = subprocess.run(
        [MAKE, "-s", "-f", str(ROOT / "Makefile"), app, f"PY314={Path(sys.executable).as_posix()} show.py"],
        cwd=tmp_path, env={k: v for k, v in os.environ.items() if k != "DEBUG"},
        capture_output=True, text=True, encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    served = proc.stdout.splitlines()[-1]
    assert served.startswith("1 -m uvicorn apps.") and "--host 127.0.0.1 " in served


@needs_make
def test_make_in_production_mode_still_needs_a_secret(tmp_path):
    proc = _make(tmp_path, "nook", DEBUG="0")
    assert proc.returncode != 0
    assert "attach() requires UX_CHANNEL_SECRET" in proc.stderr


CSP_CRAWL = """\
import importlib, re, sys
from urllib.parse import urlsplit
from tests.asgi_http import asgi_get
server = importlib.import_module(sys.argv[1])
seen, blocked = set(), set()
for page in [r["path"] for r in server.BUNDLE.route_table]:
    response = asgi_get(server.app, page)
    policy = dict(d.strip().split(" ", 1) for d in response.headers["content-security-policy"].split(";") if " " in d.strip())
    for name, rest in re.findall(r"<(link|script|img)\\b([^>]*)>", response.text):
        attrs = dict(re.findall(r'\\b(rel|href|src|crossorigin|nonce)="([^"]*)"', rest))
        url = urlsplit(attrs.get("src") or attrs.get("href", ""))
        # Browsers fetch fonts with CORS, so a crossorigin preconnect names the font host.
        directive = {
            "script": "script-src",
            "img": "img-src",
            "stylesheet": "style-src",
            "preconnect": "crossorigin" in attrs and "font-src",
        }.get(attrs.get("rel", name))
        if url.netloc and directive:
            use = (directive, f"{url.scheme}://{url.netloc}")
            seen.add(use)
            # 'strict-dynamic' ignores hosts: a script passes by its nonce.
            source = f"'nonce-{attrs.get('nonce')}'" if name == "script" else use[1]
            if source not in policy[directive].split():
                blocked.add(use)
assert {d for d, _ in seen} >= {"style-src", "font-src"}, seen
print("BLOCKED", sorted(blocked))
"""


@pytest.mark.parametrize("app", ["nook", "pulseboard"])
def test_production_csp_allows_every_cross_origin_asset(app):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "src")]), "DEBUG": "0"}
    proc = subprocess.run(
        [sys.executable, "-c", CSP_CRAWL, f"apps.{app}.server"],
        cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "BLOCKED []" in proc.stdout
