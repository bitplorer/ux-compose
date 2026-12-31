"""Integration / live: Pulse app build + health surface.

Requires fastapi for full HTTP; otherwise skips.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

pytest.importorskip("fastapi")


def test_pulse_build_health():
    from apps.pulse.server import build
    from tests.asgi_http import asgi_get

    ux = build()
    asgi, bundle = ux.asgi, ux.bundle
    assert ux is not None
    assert bundle is not None
    if asgi is None:
        pytest.skip("FastAPI ASGI not built")

    r = asgi_get(asgi, "/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data.get("app") == "Pulse"
    assert "surfaces" in data

    r2 = asgi_get(asgi, "/")
    assert r2.status_code == 200
    assert "text/html" in r2.headers.get("content-type", "")


def test_pulse_doctor_api(monkeypatch):
    monkeypatch.setenv("UX_CHANNEL_ENV", "development")
    from apps.pulse.server import build
    from tests.asgi_http import asgi_get

    asgi = build().asgi
    if asgi is None:
        pytest.skip("no asgi")
    r = asgi_get(asgi, "/api/doctor")
    assert r.status_code == 200
    body = r.json()
    assert "ok" in body
    assert "capabilities" in body


DOCTOR = """
from apps.atelier_shop import server as atelier_shop
from apps.pulse import server as pulse
from apps.pulseboard import server as pulseboard
from tests.asgi_http import asgi_get
for site, path in ((pulse, "/api/doctor"), (pulseboard, "/api/doctor"), (atelier_shop, "/doctor")):
    print(asgi_get(site.app, path).status_code)
"""


@pytest.mark.parametrize("env, status", [("production", "404"), ("development", "200")])
def test_the_demos_show_the_doctor_report_in_development_only(env, status):
    ran = subprocess.run(
        [sys.executable, "-c", DOCTOR],
        cwd=ROOT,
        env={**os.environ, "UX_CHANNEL_ENV": env, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT)])},
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert ran.stdout.split() == [status] * 3, ran.stderr
