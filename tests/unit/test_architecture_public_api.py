"""Capability baseline: required names stay; nomen-cut helpers replace maybe_*/tick."""
from __future__ import annotations

import ux_compose as ux


REQUIRED = {
    "App",
    "Component",
    "MorphState",
    "RefState",
    "action",
    "bind",
    "post_form",
    "UploadFile",
    "Uploads",
    "notify",
    "focus",
    "update_with",
    "morph_play",
    "build",
    "doctor",
    "Level",
}


ADDED = {
    "AttachNote",
    "attach_notes",
}


HOST = {
    "WebAssets",
    "DirectoryRoutes",
    "DirectoryASGI",
    "RouterHooks",
    "Surface",
    "SurfaceBundle",
    "SurfaceError",
    "mount_surfaces",
    "scan_surfaces",
    "validate_surfaces",
    "DoctorResult",
    "scene",
    "fade",
    "rise",
    "slide",
}


def test_required_public_names_still_exported():
    missing = REQUIRED - set(ux.__all__)
    assert not missing, missing
    for name in REQUIRED:
        assert getattr(ux, name) is not None


def test_author_helpers_are_public():
    missing = ADDED - set(ux.__all__)
    assert not missing, missing


def test_host_surface_motion_names_still_exported():
    missing = HOST - set(ux.__all__)
    assert not missing, missing
    for name in HOST:
        assert getattr(ux, name) is not None


def test_nomen_cut_drops_maybe_and_tick_names():
    leftover = {"tick", "maybe_plan", "maybe_fade", "maybe_slide"} & set(ux.__all__)
    assert not leftover, leftover


def test_every_tag_comes_from_ux_compose_itself():
    from ux_compose import dom

    missing = set(dom.__all__) - {"require_dom"} - set(ux.__all__)
    assert not missing
    for name in ("ol", "blockquote", "figure", "figcaption", "kbd"):
        assert "".join(dom.html_text(getattr(ux, name)("x"), sink="test").split()) == f"<{name}>x</{name}>"


def test_the_older_ways_to_write_a_component_stay_gone():
    """``bind`` connects a button, and the parameters of ``render`` are the inputs (#295). No second way."""
    import importlib.util

    import ux_compose.author
    import ux_compose.helpers

    assert importlib.util.find_spec("ux_compose.arrange") is None
    for name in ("control", "act", "field", "status", "mark_dirty", "optional_plan", "optional_fade", "optional_slide"):
        for place in (ux, ux.App, ux.Component, ux_compose.author, ux_compose.helpers):
            assert not hasattr(place, name), (place, name)

    class Old(ux.Component):
        id = "old"
        _SEAMS = {"items": "ITEMS"}
        ITEMS = ()

        def render(self, items=("One",)):
            return ux.div(*items)

    old = Old(items=("Two",))
    assert old.items == ("Two",) and old.ITEMS == (), "a class with _SEAMS is like any other"
