"""Uvicorn target — Pulseboard live desk.

Serve:
  PYTHONPATH=src:. uxcompose serve dev apps.pulseboard.server:app --host 127.0.0.1 --port 8080
  make pulseboard
"""
from __future__ import annotations

from ux_behavior.wire import debug_requests_dev
from ux_compose import doctor

from apps.pulseboard.app import app as UX

app = UX.asgi
BUNDLE = UX.bundle


def attach_doors(asgi, ux=UX):
    if asgi is None or not hasattr(asgi, "get"):
        return asgi

    @asgi.get("/api/health")
    def health():
        return {
            "app": "Pulseboard",
            "ok": True,
            "level": int(ux.level),
            "label": getattr(ux.level, "label", ""),
            "surfaces": sorted((BUNDLE.unit_registry or {}).keys()),
            "board": sorted(
                k for k in (BUNDLE.unit_registry or {}) if str(k).startswith("desk_")
            ),
        }

    if debug_requests_dev():

        @asgi.get("/api/doctor")
        def api_doctor():
            report = doctor([], fail=False, bundle=BUNDLE, app=ux)
            return {
                "ok": report.ok,
                "level": report.level_available,
                "capabilities": report.capabilities,
                "surfaces": report.surfaces,
                "routes": report.routes,
                "diagnostics": report.diagnostics,
            }

    return asgi


attach_doors(app)


if __name__ == "__main__":
    print("Pulseboard · Atelier Pulse")
    print("  Level:", int(UX.level), getattr(UX.level, "label", ""))
    print("  Board:", sorted(k for k in (BUNDLE.unit_registry or {}) if str(k).startswith("desk_")))
    print("  Serve: PYTHONPATH=src:. uxcompose serve dev apps.pulseboard.server:app --host 127.0.0.1 --port 8080")
