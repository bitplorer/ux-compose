"""The checkout dialog of the demo shop opens and closes through the /act door."""
from __future__ import annotations

import importlib

import pytest

pytest.importorskip("fastapi")
from starlette.testclient import TestClient


@pytest.mark.parametrize("app", ["atelier_shop", "atelier_studio"])
def test_the_checkout_dialog_opens_and_closes(app):
    asgi = importlib.import_module(f"apps.{app}.server").asgi
    headers = {"origin": "https://testserver", "content-type": "application/x-www-form-urlencoded"}  # a form of the page
    browser = TestClient(asgi, base_url="https://testserver", headers=headers)  # https: keeps the __Host- visitor cookie
    assert browser.get("/").status_code == 200
    browser.post("/act/cart.add", data={"sku": "linen-01"})
    opened = browser.post("/act/cart.open_checkout", data={}).text
    assert "Place this order" in opened and "Keep looking" in opened
    closed = browser.post("/act/confirm_modal.close", data={}).text
    assert "Keep looking" not in closed
