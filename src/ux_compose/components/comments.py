"""Comments — Thread. Lines in RefState. Reply-to is a named MorphState.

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
    span,
    form,
    button,
    control,
)

from ux_compose.author import act, field, mark_dirty

class Comments(Component):
    """Thread. Lines in RefState. Reply-to is a named MorphState.

    The thread is one shared list for every visitor. Posting takes a Cap; a
    post is clipped to ``MAX_TEXT`` characters and the thread keeps the last
    ``MAX_ROWS`` rows. Rows carry a neutral author (``AUTHOR``).
    Hide (moderate) is Cap-protected and also needs ``can_moderate()``,
    which is False by default: override it with the host's moderator check.
    """

    AUTHOR = "Guest"
    MAX_TEXT = 500
    MAX_ROWS = 100

    def can_moderate(self) -> bool:
        """Host seam. True lets this visitor hide comments for everyone.

        It runs twice: on the page GET (to paint Hide) and in ``moderate``.
        A page GET has no verified Cap subject, so per-visitor state reads
        its seed there. Decide from ``ux_compose.visitor.current_subject()``
        (bound on both) or the host's own session: compare the logged-in
        identity against your moderators, never an ``anon:`` visitor id
        (anyone can get a fresh one), and return False when there is no
        logged-in subject. The default is False (fail-closed).
        """
        return False

    id = "comments"
    lines = RefState(
        (
            {"id": "c1", "who": "Noor", "text": "Hold the oil finish."},
            {"id": "c2", "who": "Atelier", "text": "Noted — batch on Friday."},
        ),
        shared=True,
    )
    reply_to = MorphState("")
    dirty = MorphState("idle")
    _seq = RefState(2, shared=True)

    def render(self):
        rows = list(self.lines or ())
        lis = [
            li(
                span(row["who"], className="bag-line-name"),
                span(row["text"], className="muted"),
                act("comments.reply", "Reply", kind="text", key=row["id"]),
                id=f"cmt-{row['id']}",
                className="bag-line",
            )
            for row in rows
        ] or [li("No notes yet.", className="muted")]
        hint = f"Replying to {self.reply_to}." if self.reply_to else "New note on this piece."
        kids = (
            header(
                p("History silent · reply-to named", className="kicker"),
                h2("Comments", className="widget-title"),
            ),
            ul(*lis, className="bag-lines"),
            p(hint, className="muted"),
            form(
                field("text", "", placeholder="Write a note"),
                button("Post", type="submit", className="btn-primary", **control("comments.post")),
                method="post",
                action="/act/comments.post",
                data_ux="1",
                data_target="#stage",
                className="stack",
            ),

            div(
                act("comments.post", "Post a stand-in", kind="ghost", text="Ship to the house."),
                act("comments.moderate", "Hide last (Cap)", kind="text") if self.can_moderate() else "",
                className="row-actions",
            ),
        )
        return div(*kids, id=self.id, className="widget")

    @action(caps=())
    def reply(self, key: str = ""):
        self.reply_to = key
        return update_with(self)

    @action(caps=("comments.post",))
    def post(self, text: str = ""):
        text = (text or "").strip() or "…"
        if self.reply_to:
            text = f"↳ {text}"
        text = text[: self.MAX_TEXT]  # after the prefix, so a reply is no longer than MAX_TEXT
        self._seq = int(self._seq or 0) + 1
        row = {"id": f"c{self._seq}", "who": self.AUTHOR, "text": text}
        self.lines = (tuple(self.lines or ()) + (row,))[-self.MAX_ROWS:]
        self.reply_to = ""
        mark_dirty(self)
        return update_with(self, extra_ops=[notify("posted")])

    @action(caps=("comments.moderate",))
    def moderate(self):
        if not self.can_moderate():
            # The thread is shared: hiding a row hides it for every visitor.
            return update_with(self, extra_ops=[notify("Only a moderator can hide comments")])
        rows = list(self.lines or ())
        if rows:
            rows = rows[:-1]
        self.lines = tuple(rows)
        mark_dirty(self)
        return update_with(self, extra_ops=[notify("hidden")])


__all__ = ["Comments"]
