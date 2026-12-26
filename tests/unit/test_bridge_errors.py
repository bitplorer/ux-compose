"""An ``@action`` that Channel cannot serve fails at startup, not at the first click."""
from __future__ import annotations

import pytest
from fastapi import FastAPI

from ux_compose import App, Component, action


class Box(Component):
    id = "my-box"  # fine in HTML, not in a Channel action name

    def render(self):
        return '<div id="my-box"></div>'

    @action(caps=())
    def save(self):
        return []


def test_add_before_use_channel():
    app = App.boot("Shop", strict_caps=True)
    app.add(Box)
    with pytest.raises(ValueError, match="'my-box.save' cannot be served.*my_box"):
        app.use_channel(asgi_app=FastAPI())


def test_add_after_use_channel():
    app = App.boot("Shop", strict_caps=True)
    app.use_channel()
    with pytest.raises(ValueError, match="'my-box.save' cannot be served.*my_box"):
        app.add(Box)
