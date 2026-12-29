"""Shared overlay edge: ids, edge, swipe-on-dismiss, open plan.

Dialog / Sheet / ActionSheet / AlertDialog take ids, dismiss grammar, and the
open plan from this primitive. Markup and Tailwind stay on the widget. The
defect this exists to stop is copy-pasted panel/dismiss ids plus a root swipe
token that swallows row clicks.

Command is a different family (popover-like). It does not import this
module.

The panel is a ``<dialog open>`` with ``modal_attrs()``. Channel makes it a
modal one: Escape, Tab, the page behind and the focus are the browser's work,
and when the visitor closes it, Channel clicks the dismiss control once.
Without the script it is still open and can be read. Focus goes back to the
opener by its id, so give every opener one.

Isolation Law: this module never imports ux_channel or CEK.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


KIND_EDGE = {
    "modal": "center",
    "dialog": "center",
    "sheet": "right",
    "action": "bottom",
    "actionsheet": "bottom",
}

EDGE_SWIPE = {
    "center": "click swipe.down",
    "right": "click swipe.right",
    "left": "click swipe.left",
    "bottom": "click swipe.down",
    "top": "click swipe.up",
}

# Handle (ActionSheet) adds vertical so row clicks survive. Dismiss does not.
HANDLE_SWIPE = {
    "bottom": "click swipe.down swipe.vertical threshold:48",
    "top": "click swipe.up swipe.vertical threshold:48",
}

# Shipped enter distances. Right sheet x=28; bottom actionsheet y=32.
EDGE_SLIDE = {
    "right": {"x": 28.0},
    "left": {"x": -28.0},
    "bottom": {"y": 32.0},
    "top": {"y": -32.0},
}


def _edge_for(kind: str, root_id: str) -> str:
    key = (kind or root_id or "modal").lower().strip()
    return KIND_EDGE.get(key, "center")


@dataclass(frozen=True)
class OverlayEdge:
    """Stable overlay ids + dismiss grammar. Not a widget.

    ``open_plan()`` is selectors-only (no ``html=``). Close stays morph-only:
    after apply the panel is gone, so an exit recipe in the same Result has
    nothing to play.
    """

    root_id: str
    kind: str = "modal"
    edge: str = "center"

    @property
    def panel_id(self) -> str:
        return f"{self.root_id}-panel"

    @property
    def dismiss_id(self) -> str:
        return f"{self.root_id}-dismiss"

    def swipe_on_dismiss(self) -> str:
        """Channel grammar for the dismiss control — never the root.

        Root ``swipe.*`` swallows row clicks (ActionSheet / Sheet defect).
        Dismiss keeps ``click`` so a tap still works without a finger swipe.
        """
        return EDGE_SWIPE.get(self.edge, "click swipe.down")

    def swipe_on_handle(self) -> str:
        """Handle grammar. Bottom sheets add vertical so row clicks survive."""
        return HANDLE_SWIPE.get(self.edge, self.swipe_on_dismiss())

    def open_plan(self, *, enter_ms: int = 180) -> Any:
        """Motion enter plan, or None when ux-motion is absent."""
        try:
            from ux_motion import scene, rise, slide  # type: ignore
        except Exception:
            return None
        if scene is None:
            return None
        try:
            plan = scene(f"{self.root_id}-open")
            if self.edge == "center" and rise is not None:
                return plan.enter(f"#{self.panel_id}", rise.enter(ms=enter_ms))
            if slide is not None:
                delta = EDGE_SLIDE.get(self.edge) or {}
                x = float(delta.get("x", 0.0))
                y = float(delta.get("y", 0.0))
                if y:
                    return plan.enter(
                        f"#{self.panel_id}", slide.enter(x=x, y=y, ms=enter_ms)
                    )
                return plan.enter(f"#{self.panel_id}", slide.enter(x=x, ms=enter_ms))
            if rise is not None:
                return plan.enter(f"#{self.panel_id}", rise.enter(ms=enter_ms))
            return plan
        except Exception:
            return None

    def modal_attrs(self, *, backdrop_closes: bool = True) -> dict[str, Any]:
        """Attrs of the ``<dialog>``. A question that must be answered keeps the backdrop shut."""
        attrs = {"open": True, "id": self.panel_id, "data_channel_modal": self.dismiss_id}
        return {**attrs, "closedby": "any"} if backdrop_closes else attrs


def overlay(root_id: str, *, kind: Optional[str] = None, edge: Optional[str] = None) -> OverlayEdge:
    """Factory. ``kind`` picks the default edge when ``edge`` is omitted."""
    resolved_kind = (kind or root_id or "modal").lower().strip()
    resolved_edge = edge or _edge_for(resolved_kind, root_id)
    return OverlayEdge(root_id=root_id, kind=resolved_kind, edge=resolved_edge)


__all__ = ["OverlayEdge", "overlay"]
