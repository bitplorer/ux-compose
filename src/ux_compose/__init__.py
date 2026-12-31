"""
ux-compose — pure-Python composition root for ux-dom + ux-behavior + ux-motion + ux-channel.

Cold import never pulls the wire. Isolation Law enforced.

Public author surface is this package root. See docs/ARCHITECTURE.md.
"""

from __future__ import annotations

__version__ = "0.2.0"

from typing import TYPE_CHECKING, Any

from ux_compose.component import Component, Content, MorphState, RefState, ValidationError, action
from ux_compose.helpers import bind, control, focus, notify, update_with, morph_play
from ux_compose.app import App
from ux_compose.surfaces import (
    Surface,
    SurfaceBundle,
    SurfaceError,
    mount_surfaces,
    scan_surfaces,
    validate_surfaces,
)
from ux_compose.progressive import Level
from ux_compose.doctor import doctor, DoctorResult
from ux_compose.build import build
from ux_compose.assets import WebAssets
from ux_compose.routing import DirectoryASGI, DirectoryRoutes, RouterHooks
from ux_compose.author import (
    act,
    field,
    mark_dirty,
    optional_fade,
    optional_plan,
    optional_slide,
    post_form,
    status,
)
from ux_compose.attach_notes import AttachNote, attach_notes
from ux_compose.visitor import current_user, sign_in, sign_out, sign_out_everywhere
from ux_compose.theme import current_theme, set_theme

from ux_motion import scene, fade, rise, slide  # type: ignore

from ux_compose.dom import (  # noqa: E402
    HAS_DOM,
    a,
    article,
    aside,
    blockquote,
    body,
    button,
    circle,
    div,
    dl,
    dt,
    dd,
    footer,
    form,
    h1,
    h2,
    h3,
    head,
    header,
    html,
    input_,
    kbd,
    label,
    li,
    link,
    main,
    meta,
    nav,
    ol,
    option,
    p,
    path,
    raw,
    rect,
    script,
    section,
    select,
    span,
    style,
    svg,
    title,
    table,
    tbody,
    td,
    textarea,
    th,
    thead,
    tr,
    ul,
    dialog,
    fieldset,
    figcaption,
    figure,
    legend,
    hr,
    img,
    progress,
)

if TYPE_CHECKING:
    from ux_compose.uploads import UploadFile, Uploads


def __getattr__(name: str) -> Any:
    if name not in ("UploadFile", "Uploads"):
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import ux_compose.uploads as files  # they load ux-channel

    return getattr(files, name)


__all__ = [
    "App",
    "build",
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
    "Component",
    "Content",
    "MorphState",
    "RefState",
    "ValidationError",
    "UploadFile",
    "Uploads",
    "action",
    "bind",
    "control",
    "current_user",
    "sign_in",
    "sign_out",
    "sign_out_everywhere",
    "current_theme",
    "set_theme",
    "notify",
    "focus",
    "update_with",
    "morph_play",
    "act",
    "mark_dirty",
    "field",
    "status",
    "optional_plan",
    "optional_fade",
    "optional_slide",
    "post_form",
    "AttachNote",
    "attach_notes",
    "Level",
    "doctor",
    "DoctorResult",
    "scene",
    "fade",
    "rise",
    "slide",
    "HAS_DOM",
    "raw",
    "html",
    "head",
    "body",
    "title",
    "style",
    "meta",
    "link",
    "script",
    "div",
    "span",
    "h1",
    "h2",
    "h3",
    "p",
    "a",
    "button",
    "form",
    "input_",
    "ul",
    "ol",
    "blockquote",
    "figure",
    "figcaption",
    "kbd",
    "li",
    "header",
    "footer",
    "aside",
    "section",
    "select",
    "article",
    "nav",
    "option",
    "main",
    "label",
    "svg",
    "path",
    "rect",
    "circle",
    "dl",
    "dt",
    "dd",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "textarea",
    "dialog",
    "fieldset",
    "legend",
    "hr",
    "img",
    "progress",
    "__version__",
]
