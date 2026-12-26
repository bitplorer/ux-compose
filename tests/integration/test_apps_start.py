"""Every demo app under apps/ starts and serves its first page."""
from __future__ import annotations

import importlib
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from starlette.testclient import TestClient

APPS = Path(__file__).resolve().parents[2] / "apps"


@pytest.mark.parametrize("name", sorted(p.parent.name for p in APPS.glob("*/server.py")))
def test_the_app_starts(name):
    module = "app" if (APPS / name / "app.py").exists() else "server"
    asgi = importlib.import_module(f"apps.{name}.{module}").asgi
    assert TestClient(asgi, base_url="https://testserver").get("/").status_code == 200
