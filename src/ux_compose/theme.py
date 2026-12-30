"""The visitor's theme: ``data-theme`` on ``<html>``, kept in a cookie.

The server writes it into the first HTML, so a page never shows the wrong theme first,
and it works without a script. ``visitor.py`` reads and sends the cookie.
"""

from __future__ import annotations

import logging
import re
from copy import copy
from typing import Any

from ux_compose.visitor import THEME_COOKIE, THEME_NAME, current_visit, visit_with_cookies

logger = logging.getLogger(__name__)

_YEAR_S = 365 * 24 * 3600
_told = False


def set_theme(name: str) -> Any:
    """Keep the visitor's theme for a year, in an action: ``update_with(self, extra_ops=[set_theme("dark")])``.

    The open page gets ``<html data-theme="dark">`` at once, every later page from the server.
    ``set_theme("")`` forgets the choice, so your CSS can follow the device. A name has lowercase
    letters, digits and hyphens.
    """
    from ux_behavior.ops import Op

    if name and not re.fullmatch(THEME_NAME, name):
        raise ValueError(
            f"set_theme({name!r}): a theme's name starts with a lowercase letter, then has at most "
            "31 lowercase letters, digits and hyphens"
        )
    visit = visit_with_cookies("set_theme")
    visit.theme = name
    visit.cookies[THEME_COOKIE] = (name, _YEAR_S if name else 0)
    return Op("ui", "theme", {"name": name})


def current_theme() -> str:
    """The visitor's theme, or "" when nothing is chosen. In a page and in an action."""
    visit = current_visit()
    if visit is None:
        return ""
    visit.theme_asked = True
    return visit.theme


def with_theme(page: Any) -> Any:
    """*page* with the visitor's theme on its ``<html>``. A Document makes a new page for each request."""
    from ux_compose.dom import html

    global _told
    theme = current_theme()
    if theme and isinstance(page, html):
        # The app may give every visitor the same tag, so it stays as it is.
        page = copy(page)
        page.attributes = {**page.attributes, "data-theme": theme}
    elif theme and isinstance(root := getattr(page, "html", None), html):
        root["data-theme"] = theme
    elif theme and not _told:
        from ux_behavior.wire import debug_requests_dev

        if debug_requests_dev():
            _told = True
            logger.warning(
                "The visitor chose the theme %r, but wrap= returned %s, so the page has no data-theme until a click. "
                "Return a Document or an html(...) tag, or write data-theme=current_theme() yourself.",
                theme, type(page).__name__,
            )
    return page


__all__ = ["current_theme", "set_theme", "with_theme"]
