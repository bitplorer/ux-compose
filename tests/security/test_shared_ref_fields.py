"""World state is ``RefState(shared=True)``: one value for every visitor.

A visitor's own input stays per visitor. Locks which fields are which, and
that a shared write by A is on B's page while A's own input is not.
"""
from __future__ import annotations

from apps.pulseboard.widgets import PulseFeed, PulseKanban, PulsePresence, PulseProgress, PulseSlider, PulseWatchlist
from tests.security.test_visitor_isolation import _CLIENT_A, _CLIENT_B, _boot, _controls, _get, _post
from ux_compose.components.activityfeed import ActivityFeed
from ux_compose.components.chat import Chat
from ux_compose.components.comments import Comments
from ux_compose.components.feed import Feed
from ux_compose.components.kanban import Kanban
from ux_compose.components.kpistrip import KpiStrip
from ux_compose.components.login import Login
from ux_compose.components.notifycenter import NotifyCenter
from ux_compose.components.presence import Presence
from ux_compose.components.shelf import Shelf
from ux_compose.components.stats import Stats
from ux_compose.components.stockbadge import StockBadge

SHARED = {
    StockBadge: ("qty",),
    KpiStrip: ("bag", "held", "placed"),
    Presence: ("peers",),
    NotifyCenter: ("items",),
    ActivityFeed: ("items",),
    Feed: ("items",),
    Comments: ("lines", "_seq"),
    Chat: ("lines",),
    Kanban: ("cut", "make", "keep"),
    Shelf: ("items",),
    Stats: ("items",),
    PulseProgress: ("value",),
    PulseFeed: ("items",),
    PulseKanban: ("qualify", "negotiate", "close"),
    PulsePresence: ("peers",),
}
PER_VISITOR = {
    Login: ("email", "name", "err_form"),
    Chat: ("draft",),
    NotifyCenter: ("unread",),
    PulseSlider: ("value",),
    PulseWatchlist: ("ids",),
}


def _field(cls, name):
    return next(vars(klass)[name] for klass in cls.mro() if name in vars(klass))


def test_world_state_fields_are_shared():
    wrong = [f"{cls.__name__}.{name}" for cls, names in SHARED.items() for name in names if not _field(cls, name).shared]
    assert wrong == []


def test_a_visitors_own_fields_are_not_shared():
    wrong = [f"{cls.__name__}.{name}" for cls, names in PER_VISITOR.items() for name in names if _field(cls, name).shared]
    assert wrong == []


def test_chat_room_is_shared_and_the_draft_is_not():
    """A's sent line is on B's page. A's unsent draft is not on B's repaint."""
    _app, asgi, inst = _boot(Chat, None)
    send = next(c for c in _controls(_get(asgi, _CLIENT_A).text) if c["action"] == "chat.send")
    sent = _post(asgi, send, {"text": "zzshared-hello"}, _CLIENT_A)
    assert sent.status_code == 200, sent.text
    assert "zzshared-hello" in _get(asgi, _CLIENT_B).text
    assert "zzshared-hello" in repr(vars(inst))  # app-wide, in the instance

    draft = next(c for c in _controls(_get(asgi, _CLIENT_A).text) if c["action"] == "chat.set_field")
    typed = _post(asgi, draft, {"text": "zzdraft-a"}, _CLIENT_A)
    assert typed.status_code == 200, typed.text
    b_draft = next(c for c in _controls(_get(asgi, _CLIENT_B).text) if c["action"] == "chat.set_field")
    b_typed = _post(asgi, b_draft, {"text": "zzdraft-b"}, _CLIENT_B)
    assert b_typed.status_code == 200, b_typed.text
    assert "zzdraft-a" not in b_typed.text
    assert "zzdraft-a" not in repr(vars(inst))


def test_kanban_move_is_seen_by_every_visitor():
    _app, asgi, _inst = _boot(Kanban, None)
    before = _get(asgi, _CLIENT_B).text
    move = next(c for c in _controls(_get(asgi, _CLIENT_A).text) if c["action"] == "kanban.move")
    moved = _post(asgi, move, {}, _CLIENT_A)
    assert moved.status_code == 200, moved.text
    assert _get(asgi, _CLIENT_B).text != before
