"""Product app asset layout — this package owns it.

Disk convention (locked with create-app / build / ``/css`` mount)::

    assets/css/input.css                 # author source
    assets/static/file/css/output.css    # compiler output
    URL: /css/output.css

Does **not** mkdir database / upload / cache / templates — those are not
the CSS/JS product tree. Does **not** emit ``<link>`` tags (Document does).
Does **not** serve library JS (``/ux-dom/static/x_element.js`` stays on ux-dom).

``WebAssets.static.css`` keeps the historical nested folder so existing
trees and the compiler write the same place. Flatten later as one cut,
not a second SSoT.
"""
from __future__ import annotations

import errno
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Union

__all__ = [
    "CSS_URL_PREFIX",
    "OUTPUT_CSS_NAME",
    "WebAssets",
]

CSS_URL_PREFIX = "/css"
OUTPUT_CSS_NAME = "output.css"
_INPUT_REL = Path("css") / "input.css"
_STATIC_CSS_REL = Path("static") / "file" / "css"
_STATIC_JS_REL = Path("static") / "file" / "js"


@dataclass(frozen=True)
class _Static:
    css: Path
    js: Path


class WebAssets:
    """App-local CSS/JS folders. Author API matches the old constructor.

    ::

        from ux_compose import WebAssets
        webassets = WebAssets(base_dir=ASSETS_DIR, dry_run=False)
        webassets.static.css   # assets/static/file/css
        webassets.output_css   # .../output.css
        webassets.css_href     # /css/output.css
    """

    def __init__(
        self,
        base_dir: Union[str, Path],
        sub_dir: Union[str, Path] = "",
        *,
        dry_run: bool = True,
    ) -> None:
        base = Path(base_dir)
        if base.is_file():
            base = base.parent
        if sub_dir:
            base = base / Path(sub_dir)
        self.dir = base.resolve()
        self.static = _Static(
            css=self.dir / _STATIC_CSS_REL,
            js=self.dir / _STATIC_JS_REL,
        )
        self.input_css = self.dir / _INPUT_REL
        self.output_css = self.static.css / OUTPUT_CSS_NAME
        self.css_href = f"{CSS_URL_PREFIX}/{OUTPUT_CSS_NAME}"
        if not dry_run:
            self.ensure()

    def ensure(self) -> "WebAssets":
        for folder in (self.static.css, self.static.js, self.input_css.parent):
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                # On a server the app may not write here. Only a build needs the folders.
                if exc.errno not in (errno.EACCES, errno.EPERM, errno.EROFS):
                    raise
        return self

    def mount_css(self, asgi: Any, *, url: str = CSS_URL_PREFIX) -> Any:
        """Attach compiler output at ``/css``.

        Both hosts (``asgi.mount``): mutates in place, returns ``asgi``.
        Any other ASGI callable: returns a wrapper that serves the
        directory then falls through. ``asgi is None`` raises — silent skip
        was the leftover that 404'd stylesheets.
        """
        if asgi is None:
            raise TypeError(
                "WebAssets.mount_css requires an ASGI app. "
                "host=asgi builds DirectoryASGI; host=fastapi builds FastAPI."
            )
        if not callable(asgi):
            raise TypeError(
                f"WebAssets.mount_css: {type(asgi).__name__} is not a "
                "FastAPI app and not a callable ASGI app"
            )
        from starlette.applications import Starlette
        from starlette.staticfiles import StaticFiles

        class CssFiles(StaticFiles):
            async def check_config(self) -> None:
                """No CSS is built yet: a 404, not Starlette's error for a folder that is not there."""
            def lookup_path(self, path: str) -> Any:
                if os.name == "nt" and ":" in path:  # a drive; Starlette before 1.11 asks it
                    return "", None
                try:
                    return super().lookup_path(path)
                except OSError as e:
                    # Windows ERROR_INVALID_NAME: a name like "?" cannot exist. Starlette would answer 500.
                    if getattr(e, "winerror", None) != 123:
                        raise
                    return "", None

        files = CssFiles(directory=str(self.static.css), check_dir=False)
        if hasattr(asgi, "mount"):
            asgi.mount(url, files, name="css")
            return asgi
        css = Starlette()
        css.mount(url, files)

        async def with_css(scope: Any, receive: Any, send: Any) -> None:
            mine = scope["type"] == "http" and scope["path"].startswith(url.rstrip("/") + "/")
            await (css if mine else asgi)(scope, receive, send)

        return with_css

    @classmethod
    def from_app_root(
        cls, root: Union[str, Path], *, dry_run: bool = True
    ) -> "WebAssets":
        """Layout under ``<root>/assets`` (create-app tree)."""
        return cls(base_dir=Path(root) / "assets", dry_run=dry_run)
