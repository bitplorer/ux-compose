"""ActivityFeed — Infinite-ish feed. Items are one shared RefState log; the opaque cursor and has_more derive from it.

Ported from the ``feeds`` example module (spec §4); this module is canonical and the example imports it.
"""
from __future__ import annotations

from ux_compose import (
    Component,
    MorphState,
    RefState,
    action,
    notify,
    update_with,
    div,
    h2,
    p,
    header,
    ul,
    li,
)

from ux_compose.author import act, mark_dirty

class ActivityFeed(Component):
    """Infinite-ish feed. Items are one shared RefState log; the opaque cursor and has_more derive from it."""

    id = "actfeed"
    SEED = ("Reserved the throw.", "Oiled the oak board.")
    items = RefState(SEED, shared=True)  # the house log: one list for every reader
    dirty = MorphState("idle")
    REST = ("Minted a Cap for checkout.", "Marked the work shirt.", "Folded the linen.")
    MAX_ROWS = 100

    # Derived from the shared list, so every reader agrees on where the log ends.
    @property
    def has_more(self) -> bool:
        have = tuple(self.items or ())
        return any(x not in have for x in self.REST)

    @property
    def cursor(self) -> str:
        if not self.has_more:
            return "end"
        return "p2" if len(tuple(self.items or ())) > len(self.SEED) else "p1"

    def render(self):
        rows = list(self.items or ())
        lis = [li(x, className="hit", id=f"act-{i}") for i, x in enumerate(rows)]
        more = (
            act("actfeed.more", "Load earlier", kind="primary")
            if self.has_more
            else p("Beginning of the house.", className="muted")
        )
        kids = (
            header(
                p("Opaque cursor · items silent", className="kicker"),
                h2("Activity", className="widget-title"),
            ),
            ul(*lis, className="hit-list"),
            more,
        )
        return div(*kids, id=self.id, className="widget")

    @action(caps=())
    def more(self):
        have = list(self.items or ())
        rest = [x for x in self.REST if x not in have]
        take, rest = rest[:2], rest[2:]
        self.items = tuple(have + take)[-self.MAX_ROWS:]
        mark_dirty(self)
        return update_with(self, extra_ops=[notify("more")])


__all__ = ["ActivityFeed"]
