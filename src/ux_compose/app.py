"""App — progressive composition root and boot façade.

Owns glue only: levels, attach order, Component registration, offline dispatch.
Missing specialists on ``use_behavior`` / ``use_channel`` / ``use_motion``
fail loud (hard dependencies). Isolation: product never imports ``ux_channel``.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Type

from ux_compose.component import Component
from ux_compose.attach_notes import AttachNotes, note, using
from ux_compose.progressive import Level


class App:
    """Progressive composition root."""

    def __init__(self, name: str = "App", *, strict_caps: bool = True):
        self.name = name
        self.strict_caps = strict_caps
        self._components: Dict[str, Type[Component]] = {}
        self._instances: Dict[str, Component] = {}
        self._level = Level.L0
        self._behavior = None
        self._channel = None
        self._channel_asgi = None
        self._document = None
        self._author_document = None
        self._motion = False
        self._cek = None
        self._host = "auto"
        self._notes = AttachNotes()

    def _note(self, door: str, wanted: str, reason: Any, *, level_kept: int | None = None):
        kept = int(self._level) if level_kept is None else level_kept
        with using(self._notes):
            return note(door, wanted, reason, level_kept=kept)

    @property
    def attach_notes(self):
        """This App's attach step-downs. Process-wide list is attach_notes()."""
        return self._notes.snapshot()

    @classmethod
    def boot(cls, name: str = "App", *, strict_caps: bool = True, level: int | str = "auto") -> "App":
        app = cls(name, strict_caps=strict_caps)
        auto = isinstance(level, str) and str(level).lower() == "auto"
        if auto:
            app.use_behavior()
            return app
        lv = max(0, min(3, int(level)))
        if lv >= 1:
            app.use_behavior()
        if lv >= 2:
            app.use_channel()
        if lv >= 3:
            app.use_motion()
        return app

    def use_host(self, host: str = "fastapi") -> "App":
        self._host = (host or "auto").lower().strip()
        return self

    def use_dom(self, document: Any = None, *, author: bool = True) -> "App":
        self._document = document
        if author:
            self._author_document = document
        return self

    def use_behavior(self) -> "App":
        if self._behavior is not None:
            return self
        try:
            from ux_behavior import Behavior
        except ImportError as exc:
            self._note("use_behavior", "ux-behavior", exc, level_kept=1)
            raise ImportError(
                "ux-behavior is required (Python ≥3.14). "
                "ux-compose hard-depends on the pinned specialist stack."
            ) from exc
        self._behavior = Behavior.boot(self.name, strict_caps=self.strict_caps)
        self._level = max(self._level, Level.L1)
        try:
            import ux_motion  # noqa: F401
            self._register_motion_stamp()
        except ImportError as exc:
            self._note("use_behavior.motion_stamp", "L3", exc)
            raise ImportError(
                "ux-motion is required (Python ≥3.14). "
                "ux-compose hard-depends on the pinned specialist stack."
            ) from exc
        return self

    def use_channel(self, **config) -> "App":
        asgi = config.get("asgi_app")
        if self._channel is not None and asgi is None:
            from ux_compose.wire.caps import register_live_channel

            register_live_channel(self._channel)
            return self
        if self._channel is not None and asgi is not None:
            if getattr(self, "_channel_asgi", None) is asgi:
                from ux_compose.wire.caps import register_live_channel

                register_live_channel(self._channel)
                return self
            behavior = self._behavior
            if behavior is not None and getattr(behavior, "_wire", None) is not None:
                behavior._wire = None
            self._channel = None
            from ux_compose.wire.caps import register_live_channel

            register_live_channel(None)
        self.use_behavior()
        try:
            from ux_compose.wire.boot import attach_channel
            from ux_compose.wire.caps import register_live_channel

            ch = attach_channel(self, **config)
            if ch is None:
                raise RuntimeError(
                    "Channel attach returned no channel; refusing to continue without Caps"
                )
            if self._cek is not None:
                from ux_compose.wire.cek import check_cek

                check_cek(ch, self._cek)
            self._channel = ch
            self._channel_asgi = asgi
            self._level = max(self._level, Level.L2)
            register_live_channel(ch)
        except ImportError as exc:
            self._note("use_channel", "L2", exc)
            raise ImportError(
                "ux-channel is required (Python ≥3.14). "
                "ux-compose hard-depends on the pinned specialist stack. "
                "Isolation: attach only through App.use_channel (wire/)."
            ) from exc
        return self

    def use_motion(self) -> "App":
        try:
            from ux_compose.wire.boot import attach_motion
            Motion, MotionChannel = attach_motion()
            self._motion = True
            self._level = max(self._level, Level.L3)
            if self._document is not None and hasattr(self._document, "use"):
                self._document.use(Motion, MotionChannel)
            self._register_motion_stamp()
        except ImportError as exc:
            self._note("use_motion", "L3", exc)
            raise ImportError(
                "ux-motion is required (Python ≥3.14). "
                "ux-compose hard-depends on the pinned specialist stack."
            ) from exc
        return self

    def use_cek(self, *, mode: str = "require") -> "App":
        """Say which Cap service the App runs on. Raises when the Channel has another.

        The Channel picks its service at boot (``ChannelConfig(cek=...)``);
        this does not change it. A Channel attached later is checked too.
        Cap Host ≠ HTTP Product host (Clock A / ADR 0002).

        mode:
          require — product Cap Host (cek-runtime via Channel). Default.
                    Boots a Channel when there is none.
          off     — Channel's classic CapService. Does not boot a Channel.
          other   — ValueError
        """
        from ux_compose.wire.cek import check_cek, resolve_cek_mode

        resolved = resolve_cek_mode(mode)
        if self._channel is not None:
            check_cek(self._channel, resolved)
        self._cek = resolved
        if self._channel is None and resolved == "require":
            self.use_channel()  # checks the new Channel against _cek
        return self

    def mint_cap(self, action: str, /, args: Optional[dict] = None, **kwargs) -> str:
        if self._channel is None:
            self.use_channel()
        from ux_compose.wire.caps import mint_cap
        payload = dict(args or {})
        if "action" in kwargs:
            posted = kwargs.pop("action")
            if "action" in payload and payload["action"] != posted:
                raise ValueError(
                    "mint_cap action conflicts with args['action']"
                )
            payload["action"] = posted
        return mint_cap(self._channel, action, payload, **kwargs)

    def submit_intent(self, action: str, *, cap: Optional[str] = None, mint: bool = False, args: Optional[dict] = None, **kwargs):
        if self._channel is None:
            self.use_channel()
        from ux_compose.wire.caps import submit_intent
        return submit_intent(self._channel, action, cap=cap, mint=mint, args=args, **kwargs)

    async def submit_intent_async(self, action: str, *, cap: Optional[str] = None, mint: bool = False, args: Optional[dict] = None, **kwargs):
        if self._channel is None:
            self.use_channel()
        from ux_compose.wire.caps import async_submit_intent
        return await async_submit_intent(self._channel, action, cap=cap, mint=mint, args=args, **kwargs)

    def _register_motion_stamp(self) -> None:
        behavior = self._behavior
        if behavior is None or not hasattr(behavior, "domain"):
            return
        try:
            behavior.domain("motion", "1", pairs=(("transition", "play"), ("transition", "cancel"), ("transition", "rewind")))
        except Exception as exc:
            self._note("motion_stamp", "transition.play", exc)

    def add(self, *components: Type[Component]) -> "App":
        self.use_behavior()
        for c in components:
            key = getattr(c, "id", None) or c.__name__.lower()
            self._components[key] = c
            if self._behavior is not None and hasattr(self._behavior, "add"):
                self._behavior.add(c)
        if self._channel is not None and self._behavior is not None:
            from ux_compose.wire.caps import bridge_actions
            bridge_actions(self._behavior, self._channel)
        return self

    def mount(self, package_dir, *, asgi_app=None, base: str = "routes", base_directory: str | None = None, fail_closed: bool = True, bind_pages: bool = True, on_surface=None, package_name=None, host: str | None = None):
        from ux_compose.surfaces import mount_surfaces
        self.use_behavior()
        return mount_surfaces(package_dir=package_dir, base_directory=base_directory or base, compose_app=self, asgi_app=asgi_app, fail_closed=fail_closed, bind_pages=bind_pages, on_surface=on_surface, package_name=package_name, host=host or getattr(self, "_host", "auto"))

    def trust(self):
        """Trust dispatches in this context only.

        Developer-authored server code: demos, tests, and admin tools.
        A Cap-verified wire call does not use this door. ``bridge_actions``
        calls ``dispatch_verified(name, payload)`` after Channel accepts
        the Cap. That grants trust for the one call. A task started
        during that call does not keep it.

        The trust is per task. A task started inside the block keeps it
        after the block ends, so do not start a long-lived worker, queue
        consumer, or background task here.
        """
        self.use_behavior()
        return self._behavior.trust()

    def dispatch(self, action: str, /, **kwargs) -> List[Any]:
        self.use_behavior()
        kwargs = _unpack_action_kwargs(kwargs)
        return self._behavior.dispatch(action, **kwargs) or []

    def control(self, action: str, /, **args) -> dict:
        self.use_behavior()
        if self._channel is not None:
            from ux_compose.wire.caps import control_attrs

            # Product verb (hello.inc), not Behavior.control's ux_behavior.dispatch remap.
            return control_attrs(self._channel, action, **args)
        # Behavior.control names its action parameter. A payload key of the
        # same name is caller data and is rendered through the offline attrs.
        if "action" not in args and self._behavior is not None and hasattr(self._behavior, "control"):
            return self._behavior.control(action, **args)
        if "action" not in args:
            from ux_compose.helpers import control
            return control(action, **args)
        from ux_compose.helpers import _action_attrs
        return _action_attrs(action, args)

    @property
    def level(self) -> Level:
        return self._level

    @property
    def behavior(self):
        self.use_behavior()
        return self._behavior

    def doctor(self, paths=None, *, fail: bool = False):
        from ux_compose.doctor import doctor
        return doctor(paths, fail=fail, app=self)


def _unpack_action_kwargs(kwargs: Dict[str, Any]) -> Dict[str, Any]:
    packed = kwargs.get("args")
    if not isinstance(packed, dict):
        return dict(kwargs)
    out = dict(packed)
    for key, value in kwargs.items():
        if key == "args":
            continue
        out[key] = value
    return out


__all__ = ["App"]
