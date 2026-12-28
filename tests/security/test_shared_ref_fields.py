"""World state is ``RefState(shared=True)``: one value for every visitor.

A visitor's own input stays per visitor. Locks which fields are which, and
that a shared write by A is on B's page while A's own input is not.
"""
from __future__ import annotations

from apps.pulseboard.widgets import PulseFeed, PulseKanban, PulsePresence, PulseProgress, PulseSlider, PulseWatchlist
import pytest
from ux_behavior import AuthorityError

from tests.security.test_visitor_isolation import _CLIENT_A, _CLIENT_B, _as, _boot, _controls, _get, _html, _post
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
from ux_compose.visitor import current_subject

SHARED = {
    StockBadge: ("qty",),
    KpiStrip: ("bag", "held", "placed"),
    Presence: ("peers",),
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
    NotifyCenter: ("seen", "items"),  # one user's notifications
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
    b_page = _get(asgi, _CLIENT_B).text
    assert "Guest: zzshared-hello" in b_page  # neutral author, never "You"
    assert "You:" not in b_page
    assert "Guest: zzshared-hello" in inst.lines  # app-wide, readable with no visitor
    assert "zzshared-hello" not in repr(vars(inst))  # in the store, so every worker has it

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


def _click(asgi, client, action, form=None, **sealed):
    ctrl = next(
        c for c in _controls(_get(asgi, client).text)
        if c["action"] == action and all(c["sealed"].get(k) == v for k, v in sealed.items())
    )
    r = _post(asgi, ctrl, form or {}, client)
    assert r.status_code == 200, (action, r.text)
    return _html(r)


def test_stock_band_matches_the_shared_qty_for_every_visitor():
    """A sells out. B's page and B's repaint show 0 with the ``out`` band, not a stale ``low``."""
    _app, asgi, _inst = _boot(StockBadge, None)
    for _ in range(3):
        a_repaint = _click(asgi, _CLIENT_A, "stock.sell")
    assert 'data-band="out"' in a_repaint
    assert 'data-band="out"' in _get(asgi, _CLIENT_B).text
    b_repaint = _click(asgi, _CLIENT_B, "stock.restock")
    assert 'data-band="ok"' in b_repaint  # 5 in stock
    assert 'data-band="ok"' in _get(asgi, _CLIENT_A).text


def test_activity_feed_end_is_the_same_for_every_reader():
    """Once A has loaded the whole shared log, B's page says so too and has no dead "Load earlier"."""
    _app, asgi, inst = _boot(ActivityFeed, None)
    _click(asgi, _CLIENT_A, "actfeed.more")
    a_repaint = _click(asgi, _CLIENT_A, "actfeed.more")
    assert "Beginning of the house." in a_repaint
    b_page = _get(asgi, _CLIENT_B).text
    assert "Beginning of the house." in b_page
    assert "actfeed.more" not in b_page
    assert inst.has_more is False and inst.cursor == "end"


def test_comments_moderation_is_off_unless_the_host_allows_it():
    """By default no page paints "Hide last" and moderate refuses; the shared thread keeps its rows."""
    _app, asgi, inst = _boot(Comments, None)
    assert "comments.moderate" not in _get(asgi, _CLIENT_A).text

    class Moderated(Comments):
        id = "comments"
        allow = True

        def can_moderate(self):
            return type(self).allow

    _app, asgi, inst = _boot(Moderated, None)
    before = tuple(inst.lines)
    ctrl = next(c for c in _controls(_get(asgi, _CLIENT_B).text) if c["action"] == "comments.moderate")
    Moderated.allow = False  # the Cap was painted, but this visitor is no moderator
    refused = _post(asgi, ctrl, {}, _CLIENT_B)
    assert refused.status_code == 200, refused.text
    assert "Only a moderator" in refused.text
    assert tuple(inst.lines) == before
    Moderated.allow = True
    _click(asgi, _CLIENT_B, "comments.moderate")
    assert tuple(inst.lines) == before[:-1]


def test_a_paint_reads_the_store_once_for_all_shared_fields(monkeypatch):
    app, asgi, _inst = _boot(Kanban, None)
    shared = app._behavior._shared
    reads = []
    read = shared.read
    monkeypatch.setattr(shared, "read", lambda cid: reads.append(cid) or read(cid))
    assert _get(asgi, _CLIENT_A).status_code == 200
    assert reads == ["kanban"]


def test_shared_rows_are_clipped_and_bounded():
    """One visitor cannot grow every page: text is clipped and only the last rows stay."""
    _app, asgi, chat = _boot(Chat, None)
    _click(asgi, _CLIENT_A, "chat.send", {"text": "x" * 5000})
    assert max(len(line) for line in chat.lines) <= len("Guest: ") + Chat.MAX_TEXT
    for i in range(Chat.MAX_ROWS + 5):
        chat.lines = [*chat.lines, f"row {i}"]  # shared: writable with no visitor
    _click(asgi, _CLIENT_A, "chat.send", {"text": "zzlast"})
    assert len(chat.lines) == Chat.MAX_ROWS
    assert chat.lines[-1] == "Guest: zzlast"

    _app, asgi, comments = _boot(Comments, None)
    _click(asgi, _CLIENT_A, "comments.post", {"text": "y" * 5000})
    assert comments.lines[-1]["who"] == "Guest"
    assert len(comments.lines[-1]["text"]) == Comments.MAX_TEXT
    comments.lines = tuple({"id": f"z{i}", "who": "Guest", "text": "t"} for i in range(Comments.MAX_ROWS))
    _click(asgi, _CLIENT_A, "comments.post", {"text": "zzlast"})
    assert len(comments.lines) == Comments.MAX_ROWS
    assert comments.lines[-1]["text"] == "zzlast"

    _app, asgi, feed = _boot(Feed, None)
    feed.items = tuple(f"n{i}" for i in range(Feed.MAX_ROWS))
    _click(asgi, _CLIENT_A, "feed.append")
    assert len(feed.items) == Feed.MAX_ROWS

    _app, asgi, log = _boot(ActivityFeed, None)
    log.items = tuple(f"a{i}" for i in range(ActivityFeed.MAX_ROWS))
    _click(asgi, _CLIENT_A, "actfeed.more")
    assert len(log.items) == ActivityFeed.MAX_ROWS
    assert log.items[-1] in ActivityFeed.REST


def test_a_comment_reply_is_clipped_with_its_prefix():
    """The ``↳ `` reply prefix counts toward ``MAX_TEXT``."""
    _app, asgi, comments = _boot(Comments, None)
    _click(asgi, _CLIENT_A, "comments.reply", key="c1")
    _click(asgi, _CLIENT_A, "comments.post", {"text": "r" * 5000})
    assert comments.lines[-1]["text"].startswith("↳ ")
    assert len(comments.lines[-1]["text"]) == Comments.MAX_TEXT


def test_can_moderate_documents_the_page_get():
    """The hook's docstring tells a host what it can read on the page GET, and to fail closed."""
    doc = " ".join((Comments.can_moderate.__doc__ or "").split())
    for needed in ("page GET", "current_subject()", "logged-in identity", "anon:", "False"):
        assert needed in doc, needed


def test_can_moderate_can_decide_from_the_visitor_on_page_get_and_action():
    """``current_subject()`` is bound on the page GET and in ``moderate``, so a host check sees the same visitor.

    The test compares an anonymous visitor id only to prove the binding; a host compares a logged-in identity.
    """

    class ByVisitor(Comments):
        id = "comments"
        moderator = None
        seen: list = []

        def can_moderate(self):
            sub = current_subject()
            type(self).seen.append(sub)
            return sub is not None and sub == type(self).moderator

    _app, asgi, inst = _boot(ByVisitor, None)
    assert "comments.moderate" not in _get(asgi, _CLIENT_A).text  # fail-closed
    ByVisitor.moderator = ByVisitor.seen[-1]
    assert ByVisitor.moderator is not None
    assert "comments.moderate" in _get(asgi, _CLIENT_A).text
    assert "comments.moderate" not in _get(asgi, _CLIENT_B).text
    before = tuple(inst.lines)
    _click(asgi, _CLIENT_A, "comments.moderate")
    assert tuple(inst.lines) == before[:-1]


def test_a_visitor_cannot_post_the_house_reply_into_the_shared_room():
    """``peer_done`` writes the shared room, so it needs ``chat.peer``: a visitor cannot run it."""
    app, asgi, chat = _boot(Chat, None)
    before = tuple(chat.lines)
    with _as(app, _CLIENT_A), pytest.raises(AuthorityError):
        app.dispatch("chat.peer_done")  # as the visitor, no Cap: public on main, refused with chat.peer
    assert tuple(chat.lines) == before
    page = _get(asgi, _CLIENT_A).text
    assert "chat.peer_done" not in page
    send = next(c for c in _controls(page) if c["action"] == "chat.send")
    before = tuple(chat.lines)
    for cap in ("", send["cap"]):
        r = _post(asgi, {"action": "chat.peer_done", "sealed": {}, "cap": cap}, {}, _CLIENT_A)
        assert r.status_code == 401, r.text
    assert tuple(chat.lines) == before
