"""App — progressive composition root and boot façade.

Owns glue only: levels, attach order, Component registration, offline dispatch.
Missing specialists on ``use_behavior`` / ``use_channel`` / ``use_motion``
fail loud (hard dependencies). Isolation: product never imports ``ux_channel``.
"""
from __future__ import annotations

import sys
from dataclasses import replace
from typing import Any, Dict, List, Optional, Type

from ux_compose.component import Component, painting_for
from ux_compose.attach_notes import AttachNotes, note, using
from ux_compose.progressive import Level


def _caller() -> str:
    """``file:line`` of the code outside ux_compose that called in."""
    frame = sys._getframe(1)
    while frame.f_back and frame.f_globals.get("__name__", "").partition(".")[0] == "ux_compose":
        frame = frame.f_back
    return f"{frame.f_code.co_filename}:{frame.f_lineno}"


def _differences(channel: Any, given: dict) -> list[str]:
    """Names of what *given* asks for and *channel* does not have. Never a value."""
    found = []
    if "channel" in given and given["channel"] is not channel:
        found.append("channel")
    if "secret" in given and given["secret"] != channel.config.secret:
        found.append("secret")
    if "config" in given and given["config"] != channel.config:
        fields = getattr(channel.config, "__dataclass_fields__", {})
        found += ["config." + n for n in fields
                  if getattr(given["config"], n, None) != getattr(channel.config, n)] or ["config"]
    for name, value in given.get("channel_settings", {}).items():
        if replace(channel.config, **{name: value}) != channel.config:  # ChannelConfig may respell a value
            found.append(f"channel_settings[{name}]")
    return found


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
        self._channel_given: dict = {}
        self._channel_place = "an earlier call"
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
        self._behavior.domain("focus", "1", pairs=(("ui", "focus"),))
        self._behavior.domain("theme", "1", pairs=(("ui", "theme"),))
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

    def use_channel(
        self, *, asgi_app: Any = None, config: Any = None, secret: str | None = None, channel: Any = None,
        channel_settings: dict[str, Any] | None = None,
    ) -> "App":
        """Attach the Channel. Every argument is used, or the call raises.

        asgi_app: the FastAPI app that carries the Channel. None is headless.
        secret:   instead of ``UX_CHANNEL_SECRET``
        config:   a whole ``ChannelConfig``. Headless only
        channel:  a Channel that is already booted. Headless only

        Give at most one of the last three.

        channel_settings: ``ChannelConfig`` fields of the Channel made here, such as
        ``{"rate_limit_per_minute": 600, "max_cap_age": 1800}``. Not with config or channel.

        A later call may repeat all of them or leave them out. A headless Channel moves to the first ``asgi_app``.
        """
        asgi = asgi_app
        given = {k: v for k, v in (("config", config), ("secret", secret), ("channel", channel)) if v is not None}
        if len(given) > 1:
            raise ValueError(f"use_channel() takes only one of {', '.join(given)}")
        if secret == "":
            raise ValueError("use_channel(secret=) is empty: leave it out to use UX_CHANNEL_SECRET")
        if channel_settings is not None:
            if not isinstance(channel_settings, dict):
                raise TypeError(
                    f"channel_settings= needs a dict of ChannelConfig fields, got {type(channel_settings).__name__}"
                )
            for name in ("config", "channel"):
                if name in given:
                    raise ValueError(f"channel_settings= cannot change {name}=, which has its own settings")
            given["channel_settings"] = dict(channel_settings)
        place = _caller()
        if self._channel is not None:
            moves = asgi is not None and asgi is not self._channel_asgi
            other = _differences(self._channel, given) if self._channel_given or not moves else []
            if moves and self._channel_asgi is not None:
                other.append("asgi_app")
            if other:
                raise RuntimeError(
                    f"this App already has a Channel, from {self._channel_place}. "
                    f"use_channel() at {place} asks for another one ({', '.join(other)})"
                )
            given = self._channel_given or given
            if not moves:
                from ux_compose.wire.caps import register_live_channel

                register_live_channel(self._channel)
                return self
        if asgi is not None:
            for name in ("config", "channel"):
                if name in given:
                    origin = "" if config is not None or channel is not None else f" from {self._channel_place}"
                    raise ValueError(
                        f"use_channel(asgi_app=...) cannot use {name}={origin}: there the Channel is configured by "
                        "secret=, channel_settings=, UX_CHANNEL_SECRET, REDIS_URL, UX_CHANNEL_ENV and DEBUG"
                    )
            carried = getattr(getattr(asgi, "state", None), "ux_compose_channel", None)
            if carried is not None:
                raise RuntimeError(
                    f"this asgi_app already carries a Channel, from {carried}. "
                    f"use_channel() at {place} would add a second one that gets no request"
                )
        kept = self._channel
        if kept is not None:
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

            ch = attach_channel(self, asgi_app=asgi, **given)
            if ch is None:
                raise RuntimeError(
                    "Channel attach returned no channel; refusing to continue without Caps"
                )
            if self._cek is not None:
                from ux_compose.wire.cek import check_cek

                check_cek(ch, self._cek)
            self._channel = ch
            self._channel_asgi = asgi
            self._channel_given = given
            self._channel_place = place
            if asgi is not None:
                asgi.state.ux_compose_channel = place
            self._level = max(self._level, Level.L2)
            register_live_channel(ch)
        except ImportError as exc:
            self._note("use_channel", "L2", exc)
            raise ImportError(
                "ux-channel is required (Python ≥3.14). "
                "ux-compose hard-depends on the pinned specialist stack. "
                "Isolation: attach only through App.use_channel (wire/)."
            ) from exc
        finally:
            if self._channel is None and kept is not None:  # a refused call changes nothing
                self._channel = self._behavior._wire = kept
                register_live_channel(kept)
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
            if self._behavior is not None and hasattr(self._behavior, "add"):
                self._behavior.add(c)  # raises for a component that it refuses
            self._components[key] = c
        if self._channel is not None and self._behavior is not None:
            from ux_compose.wire.caps import bridge_actions
            bridge_actions(self._behavior, self._channel)
        return self

    def mount(self, package_dir, *, asgi_app=None, base: str = "routes", fail_closed: bool = True, bind_pages: bool = True, on_surface=None, host: str | None = None):
        from ux_compose.surfaces import mount_surfaces
        self.use_behavior()
        return mount_surfaces(package_dir=package_dir, base_directory=base, compose_app=self, asgi_app=asgi_app, fail_closed=fail_closed, bind_pages=bind_pages, on_surface=on_surface, host=host or self._host)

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
        with painting_for(self._behavior):
            return self._behavior.dispatch(action, **kwargs) or []

    def control(self, action: str, /, **args) -> dict:
        from ux_compose.helpers import _require_control_arg_names

        _require_control_arg_names(args)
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
    def channel(self):
        """The Channel of ``use_channel()``, to hand to an add-on: ``ux_rtc.attach(asgi, app.channel)``.

        Raises without a Channel, and attaches none.
        """
        if self._channel is None:
            raise RuntimeError(
                "this App has no Channel: build() with live=\"null\" or level=1 attaches none, "
                "and without build() call use_channel(asgi_app=...) first"
            )
        return self._channel

    @property
    def csrf_guard(self):
        """Channel's cross-site check, for a POST route of your own.

        ``@asgi.post("/save", dependencies=[Depends(app.csrf_guard)])`` answers
        403 to a request that another site may have sent. It is no login.
        Raises without a Channel, and attaches none.
        """
        if self._channel is None:
            raise RuntimeError("csrf_guard needs a Channel: call use_channel(asgi_app=...) before the route is made")
        return self._channel.csrf_guard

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
