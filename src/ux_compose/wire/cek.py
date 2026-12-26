"""Which Cap service an App runs on: ``off`` or ``require``.

``Channel.boot`` picks the service from ``ChannelConfig(cek=...)``. This
module only compares that service with the mode the author asked for, so the
two cannot disagree. ``require`` is the **Cap Host** (cek-runtime via the
Channel façade). That noun is not the HTTP Product host (Clock A / compose
ADR 0002).

Authors reach this only through App.use_cek().
"""

from __future__ import annotations

from typing import Any

_OFF_ALIASES = ("off", "0", "false", "no")
_OFF_REFUSE = (
    'use_cek(off) cannot leave Cap Host live (CekHostCapService / '
    'kernel_ssot="cek-runtime"). Boot ChannelConfig(cek="off") instead, '
    'or build(live="null") without a Channel.'
)


def _cap_host_is_live(channel: Any) -> bool:
    caps = getattr(getattr(channel, "registry", None), "_caps", None)
    if type(caps).__name__ == "CekHostCapService":
        return True
    return getattr(caps, "kernel_ssot", None) == "cek-runtime"


def resolve_cek_mode(mode: str | None) -> str:
    """Return ``off`` or ``require``. Unknown values raise ValueError.

    Call this before ``App.use_channel`` so a bad mode does not boot a Channel.
    """
    resolved = "require" if mode is None else str(mode).strip().lower()
    if resolved in _OFF_ALIASES:
        return "off"
    if resolved == "require":
        return resolved
    raise ValueError(
        f"use_cek mode must be off or require, got {mode!r}. "
        "Unknown modes do not become require."
    )


def check_cek(channel: Any, mode: str) -> None:
    """Raise when *channel* does not run on the Cap service that *mode* names."""
    live = _cap_host_is_live(channel)
    if mode == "off" and live:
        raise RuntimeError(_OFF_REFUSE)
    if mode == "require" and not live:
        raise RuntimeError(
            "use_cek(require) needs the Cap Host, and this Channel was booted without it "
            f"(cek={getattr(getattr(channel, 'config', None), 'cek', None)!r}). "
            'Boot ChannelConfig(cek="require"), the default.'
        )
