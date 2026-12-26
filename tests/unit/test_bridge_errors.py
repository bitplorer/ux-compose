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


@pytest.mark.parametrize(
    ("bad_id", "why"),
    [
        ("my-box", "'-' is not allowed. Use ASCII letters, digits and _ (my_box, not my-box)"),
        ("3d_box", "the component id must not start with a digit (box_3d, not 3d_box)"),
        ("b" * 200, "action name too long (max 128)"),
    ],
)
def test_the_error_says_what_is_wrong_with_the_name(bad_id, why):
    app = App.boot("Shop", strict_caps=True)
    app.add(type("Other", (Box,), {"id": bad_id}))
    with pytest.raises(ValueError) as caught:
        app.use_channel(asgi_app=FastAPI())
    assert str(caught.value) == f"@action '{bad_id}.save' cannot be served: {why}"


@pytest.mark.parametrize(("level", "door"), [(2, "use_channel"), (3, "use_motion")])
def test_boot_raises_an_attach_error(monkeypatch, level, door):
    def refuse(self):
        raise RuntimeError("attach refused")

    monkeypatch.setattr(App, door, refuse)
    with pytest.raises(RuntimeError, match="attach refused"):
        App.boot("Shop", level=level)
