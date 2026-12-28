"""Drop-in chat — live log, labeled composer, public send.

Host seam: constructor slots or a subclass. ``render(slot=...)`` is for that render only.
Accepted: (none — ``shell`` only); ``shell`` (bool; ``False`` renders only the interactive unit, no demo kicker/title/lede card).
Instance attrs win over class consts.
Style: edit the ``class_*`` Tailwind strings. No companion CSS.

MorphState: ``draft`` (per visitor), ``typing``, ``dirty``. RefState (shared): ``lines``.
Caps: ``chat.send``; ``chat.peer`` for ``peer_done`` (the house's reply, no visitor control). A11y: transcript ``role=log``
``aria-live=polite``; label ``for`` ↔ composer id ``{id}-draft``.
Typing is qualitative MorphState. Lines are one shared RefState room.
"""

from __future__ import annotations

from ux_compose.component import Component
from ux_compose.arrange import arrange_slots, wrap_in_card
from ux_compose import (
    MorphState,
    RefState,
    action,
    bind,
    notify,
    update_with,
    button,
    form,
    h2,
    input_,
    label,
    li,
    p,
    span,
    ul,
)


class Chat(Component):
    """A short desk thread. The log is one shared RefState room; typing is MorphState.

    Sent lines carry a neutral author (``AUTHOR``), are clipped to
    ``MAX_TEXT`` characters, and the room keeps the last ``MAX_ROWS`` lines.
    """

    id = "chat"
    AUTHOR = "Guest"
    MAX_TEXT = 500
    MAX_ROWS = 100
    _SEAMS = {}

    class_card = (
        "[grid-area:card] self-start relative mx-auto flex w-full max-w-xl flex-col gap-4 "
        "rounded-3xl border border-stone-200 bg-white p-6 text-stone-900 shadow-sm"
    )
    class_kicker = "text-xs font-medium uppercase tracking-widest text-stone-400"
    class_title = "m-0 font-serif text-2xl font-semibold tracking-tight"
    class_lede = "m-0 text-sm leading-relaxed text-stone-500"
    class_log = "m-0 flex max-h-56 list-none flex-col gap-1 overflow-y-auto p-0"
    class_line = "rounded-xl bg-stone-50 px-3 py-2 text-sm"
    class_label = "text-sm font-medium"
    class_input = (
        "min-h-11 w-full rounded-2xl border border-stone-200 bg-stone-50 px-4 "
        "text-sm outline-none focus:border-stone-400"
    )
    class_btn = (
        "inline-flex min-h-11 cursor-pointer items-center justify-center rounded-full "
        "border-0 bg-stone-800 px-5 text-sm font-medium text-stone-50"
    )

    lines = RefState(("Atelier: the table is set.",), shared=True)
    draft = MorphState("", validate=lambda d: str(d)[:500])  # cap per-visitor store (MAX_TEXT)
    typing = MorphState(False)
    dirty = MorphState("idle")

    def on_send(self, text: str) -> str:
        return "sent"

    def _mark(self):
        self.dirty = "b" if self.dirty == "a" else "a"

    def _append(self, line: str) -> None:
        # The room is shared: bound it so one visitor cannot grow every page.
        self.lines = (tuple(self.lines or ()) + (line,))[-self.MAX_ROWS:]

    def render(self, *, shell=None, **slots):
        arrange_slots(self, seams=getattr(self, '_SEAMS', {}), shell=shell, **slots)
        lines = tuple(self.lines or ())
        draft = str(self.draft or "")
        typing = bool(self.typing)
        fid = f"{self.id}-draft"
        log_id = f"{self.id}-log"
        rows = [li(x, className=self.class_line) for x in lines]
        status = (
            p("Atelier is typing…", className=self.class_lede, role="status")
            if typing
            else p(f"{len(lines)} line" + ("" if len(lines) == 1 else "s") + ".", className=self.class_lede)
        )
        return wrap_in_card(self,
            status,
            ul(
                *rows,
                id=log_id,
                className=self.class_log,
                role="log",
                aria_live="polite",
                aria_relevant="additions",
                aria_label="Thread",
            ),
            form(
                label("Write a line", className=self.class_label, html_for=fid),
                input_(
                    type="text",
                    name="text",
                    id=fid,
                    value=draft,
                    placeholder="Write a line",
                    autocomplete="off",
                    className=self.class_input,
                    **bind(self.set_field, field="text"),
                ),
                button("Send", type="submit", className=self.class_btn, **bind(self.send)),
                method="post",
                className="flex flex-col gap-2",
            ),
            id=self.id,
            className=self.class_card,
            data_typing="1" if typing else "0",
            heading=(
                span("Desk", className=self.class_kicker),
                h2("Chat", className=self.class_title),
            ),
        )

    @action(caps=())
    def set_field(self, field: str = "", value: str = "", text: str = ""):
        # The browser posts the input under its own name (text).
        self.draft = str(value or text or "")
        self._mark()
        return update_with(self)

    @action(caps=("chat.send",))
    def send(self, text: str = ""):
        line = (text or str(self.draft or "")).strip()[: self.MAX_TEXT] or "…"
        self._append(f"{self.AUTHOR}: {line}")
        self.draft = ""
        self.typing = False
        self._mark()
        return update_with(self, extra_ops=[notify(self.on_send(line))])

    @action(caps=())
    def peer_type(self):
        self.typing = True
        return update_with(self)

    # The house's reply lands in the shared room, so it takes a Cap a visitor is never painted.
    @action(caps=("chat.peer",))
    def peer_done(self):
        self.typing = False
        self._append("Atelier: held until you place.")
        self._mark()
        return update_with(self)
