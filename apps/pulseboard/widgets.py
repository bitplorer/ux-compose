"""The components of the Pulseboard desk. The class strings that several cards share are in theme.py.

Isolation: this module never imports ux_channel.
"""

from __future__ import annotations

from ux_compose import (
    Component,
    MorphState,
    RefState,
    action,
    article,
    bind,
    button,
    div,
    h2,
    h3,
    input_,
    label,
    li,
    notify,
    p,
    progress,
    span,
    ul,
    update_with,
)

from apps.pulseboard import data
from apps.pulseboard.theme import (
    BTN,
    BTN_GHOST,
    CHIP,
    CHIP_ON,
    KIT_BTN,
    KIT_CARD,
    KIT_KICKER,
    KIT_LEDE,
    KIT_TILE,
    KIT_TITLE,
    NUM,
)


class PulseKpis(Component):
    """Six numbers of the desk, the same for every visitor."""

    id = "desk_kpis"
    items = RefState(data.KPI_ITEMS, shared=True)

    def render(self):
        tiles = []
        for key, name, value in self.items:
            delta = data.KPI_DELTAS.get(key, "")
            tiles.append(
                div(
                    span(name, className=KIT_KICKER),
                    p(value, className=NUM, aria_label=f"{name} {value}"),
                    span(delta, className="text-xs font-medium text-teal-700 dark:text-teal-300") if delta else "",
                    className=KIT_TILE,
                    role="group",
                    aria_label=name,
                )
            )
        return div(
            span("Today", className=KIT_KICKER),
            h2("The desk", className=KIT_TITLE),
            p("Six named numbers. A sale changes them for everybody.", className=KIT_LEDE),
            div(*tiles, className="grid grid-cols-2 gap-3 min-[720px]:grid-cols-3"),
            div(
                button("A sale lands", type="button", className=KIT_BTN, **bind(self.tick_up)),
                button("Restate", type="button", className=BTN_GHOST, **bind(self.refresh)),
                className="flex flex-wrap gap-2",
            ),
            id=self.id,
            className=KIT_CARD,
        )

    @action(caps=())
    def refresh(self):
        self.items = data.KPI_ITEMS
        return update_with(self, extra_ops=[notify("desk restated")])

    @action(caps=())
    def tick_up(self):
        self.items = (
            ("mrr", "MRR", "$186.4k"),
            ("net", "Net new", "$15.0k"),
            ("churn", "Logo churn", "0.7%"),
            ("expand", "Expansion", "$10.1k"),
            ("seats", "Active seats", "1,271"),
            ("nps", "NPS", "64"),
        )
        return update_with(self, extra_ops=[notify("a sale landed")])


class PulseTimeline(Component):
    """What happened, filtered by lane."""

    id = "desk_timeline"
    which = MorphState("all")

    def render(self):
        chips = [
            button(
                name,
                type="button",
                role="radio",
                aria_checked="true" if key == self.which else "false",
                className=f"min-h-9 {CHIP_ON if key == self.which else CHIP}",
                **bind(self.choose, key=key),
            )
            for key, name in data.TIMELINE_LANES
        ]
        rows = [
            li(
                span(name, className="text-xs font-medium uppercase tracking-widest text-stone-400"),
                p(title, className="m-0"),
                className="relative text-sm",
            )
            for lane, title, name in data.TIMELINE_EVENTS
            if self.which in ("all", lane)
        ]
        return div(
            div(*chips, className="flex flex-wrap gap-1", role="radiogroup", aria_label="Lane"),
            ul(
                *rows,
                className="m-0 flex list-none flex-col gap-3 border-l border-slate-200 p-0 pl-4 dark:border-white/10",
                role="list",
            ),
            id=self.id,
            className="flex w-full min-w-0 flex-col gap-4",
            data_which=self.which,
        )

    @action(caps=())
    def choose(self, key: str = ""):
        self.which = key if key in dict(data.TIMELINE_LANES) else "all"
        return update_with(self, extra_ops=[notify(self.which)])


class PulseRating(Component):
    """Stars. Each has a name as its key."""

    id = "desk_rating"
    value = MorphState("four")

    def render(self):
        keys = [key for key, _ in data.RATING_STARS]
        count = keys.index(self.value) + 1
        stars = [
            button(
                "★",
                type="button",
                id=f"{self.id}-opt-{key}",
                role="radio",
                aria_checked="true" if key == self.value else "false",
                aria_label=f"{name} of {len(keys)}",
                tabindex="0" if key == self.value else "-1",
                className="inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center rounded-full "
                f"border-0 bg-transparent text-lg {'text-amber-400' if at <= count else 'text-slate-300'}",
                **bind(self.choose, key=key),
            )
            for at, (key, name) in enumerate(data.RATING_STARS, start=1)
        ]
        return div(
            h2("How it sits", id=f"{self.id}-label", className=KIT_TITLE),
            p(f"{count} of {len(keys)}. The key is a name.", className=KIT_LEDE),
            div(*stars, className="flex gap-1", role="radiogroup", aria_labelledby=f"{self.id}-label"),
            id=self.id,
            className="flex w-full min-w-0 flex-col gap-3",
            data_value=self.value,
        )

    @action(caps=())
    def choose(self, key: str = ""):
        if key in dict(data.RATING_STARS):
            self.value = key
        return update_with(self, extra_ops=[notify(self.value)])


class PulseProgress(Component):
    """How far the quarter is, the same for every visitor."""

    id = "desk_progress"
    value = RefState(68, shared=True)

    def render(self):
        return div(
            h2("On the board", id=f"{self.id}-title", className=KIT_TITLE),
            p(f"{self.value} of 100", className=KIT_LEDE),
            progress(
                value=str(self.value),
                max="100",
                className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100 "
                "dark:bg-[#0c1017] [&::-webkit-progress-bar]:bg-slate-100 "
                "[&::-webkit-progress-value]:bg-teal-500 dark:[&::-webkit-progress-bar]:bg-[#0c1017]",
                role="progressbar",
                aria_valuemin="0",
                aria_valuemax="100",
                aria_valuenow=str(self.value),
                aria_labelledby=f"{self.id}-title",
            ),
            button("Advance", type="button", className=KIT_BTN, **bind(self.advance)),
            id=self.id,
            className="flex w-full min-w-0 flex-col gap-3",
            data_value=str(self.value),
        )

    @action(caps=())
    def advance(self):
        self.value = min(100, self.value + 20)
        return update_with(self)


class PulseSlider(Component):
    """How far the forecast looks ahead, for each visitor."""

    id = "desk_horizon"
    value = MorphState(90)

    def render(self):
        return div(
            h2("How much", id=f"{self.id}-label", className=KIT_TITLE),
            p(f"{self.value} of 100", className=KIT_LEDE),
            label("Amount", className="text-sm font-medium", html_for=f"{self.id}-range"),
            input_(
                type="range",
                name="value",
                id=f"{self.id}-range",
                min="0",
                max="100",
                value=str(self.value),
                className="w-full accent-teal-600",
                role="slider",
                aria_valuemin="0",
                aria_valuemax="100",
                aria_valuenow=str(self.value),
                aria_labelledby=f"{self.id}-label",
                data_channel_on="change",
                **bind(self.set_value),
            ),
            id=self.id,
            className="flex w-full min-w-0 flex-col gap-3",
            data_value=str(self.value),
        )

    @action(caps=())
    def set_value(self, value: int = 90):
        self.value = max(0, min(100, value))
        return update_with(self, extra_ops=[notify(str(self.value))])


class PulseEmpty(Component):
    """The saved views before there is one."""

    id = "desk_empty"
    filled = MorphState(False)

    def render(self):
        if self.filled:
            content = (
                span("Ready", className=KIT_KICKER),
                h2("A piece is here", id=f"{self.id}-title", className=KIT_TITLE),
                p("The empty state morphs away. Clear to see it again.", className=f"{KIT_LEDE} max-w-sm"),
                button("Clear", type="button", className=KIT_BTN, **bind(self.clear)),
            )
        else:
            content = (
                h2("No saved views yet", id=f"{self.id}-title", className=KIT_TITLE),
                p(
                    "Pin a forecast slice. Opening this region is public — Caps stay off this control.",
                    className=f"{KIT_LEDE} max-w-sm",
                    role="status",
                ),
                button("Pin West desk", type="button", className=KIT_BTN, **bind(self.pin)),
            )
        return div(
            *content,
            id=self.id,
            className="flex w-full min-w-0 flex-col items-center gap-3 text-center",
            aria_labelledby=f"{self.id}-title",
            data_filled="1" if self.filled else "0",
        )

    @action(caps=())
    def pin(self):
        self.filled = True
        return update_with(self, extra_ops=[notify("West desk pinned")])

    @action(caps=())
    def clear(self):
        self.filled = False
        return update_with(self)


class PulseSkeleton(Component):
    """Bars while the desk loads."""

    id = "desk_skeleton"
    loading = MorphState(True)

    def render(self):
        bars = [
            div("", className=f"h-3 animate-pulse rounded-full bg-slate-200 dark:bg-white/10 {width}")
            for width in ("w-2/3", "w-full", "w-5/6")
        ]
        return div(
            div(*bars, className="flex flex-col gap-3", aria_hidden="true")
            if self.loading
            else p("The catalog arrived. Bars were never content.", className=KIT_LEDE),
            button(
                "Show content" if self.loading else "Load again",
                type="button",
                className=BTN_GHOST,
                **bind(self.toggle),
            ),
            id=self.id,
            className="flex w-full min-w-0 flex-col gap-4",
            aria_busy="true" if self.loading else "false",
            data_loading="1" if self.loading else "0",
        )

    @action(caps=())
    def toggle(self):
        self.loading = not self.loading
        return update_with(self)


class PulseTheme(Component):
    """Ink, paper or as the room."""

    id = "desk_theme"
    value = MorphState("dark")
    THEMES = (
        ("dark", "Ink", "Command night"),
        ("light", "Paper", "Gallery day"),
        ("system", "House", "Follow the room"),
    )

    def render(self):
        name, hint = {key: said for key, *said in self.THEMES}[self.value]
        choices = [
            button(
                span(shown, className="text-xs font-medium"),
                span(about, className="sr-only"),
                type="button",
                id=f"{self.id}-opt-{key}",
                role="radio",
                aria_checked="true" if key == self.value else "false",
                tabindex="0" if key == self.value else "-1",
                className="inline-flex min-h-9 cursor-pointer items-center rounded-full px-3 text-xs font-medium "
                + (
                    "border-0 bg-slate-900 text-white dark:bg-teal-400 dark:text-slate-950"
                    if key == self.value
                    else "border border-slate-200 bg-white text-slate-600 "
                    "dark:border-white/10 dark:bg-transparent dark:text-slate-300"
                ),
                **bind(self.choose, key=key),
            )
            for key, shown, about in self.THEMES
        ]
        return div(
            h2("Theme", id=f"{self.id}-label", className="sr-only"),
            p(f"{name} · {hint}. Choosing is public.", className="sr-only"),
            div(*choices, className="flex flex-wrap gap-1", role="radiogroup", aria_labelledby=f"{self.id}-label"),
            id=self.id,
            className="flex min-w-0 flex-col gap-1",
            data_theme=self.value,
            data_value=self.value,
        )

    @action(caps=())
    def choose(self, key: str = ""):
        if key in {known for known, _, _ in self.THEMES}:
            self.value = key
        return update_with(self, extra_ops=[notify(self.value)])


class PulseBadge(Component):
    """The region that a visitor looks at."""

    id = "desk_chips"
    value = MorphState("all")

    def render(self):
        chips = [
            button(
                name,
                type="button",
                className=f"min-h-8 {CHIP_ON if key == self.value else CHIP}",
                aria_pressed="true" if key == self.value else "false",
                **bind(self.choose, key=key),
            )
            for key, name in data.REGIONS
        ]
        return div(
            div(*chips, className="flex flex-wrap gap-2"),
            id=self.id,
            className="flex w-full min-w-0 flex-col gap-3",
            data_value=self.value,
        )

    @action(caps=())
    def choose(self, key: str = ""):
        if key in dict(data.REGIONS):
            self.value = key
        return update_with(self, extra_ops=[notify(self.value)])


class PulseFeed(Component):
    """What the house did, the same for every visitor."""

    id = "desk_feed"
    MAX_ROWS = 100
    items = RefState(data.FEED_SEED, shared=True)

    def render(self):
        posts = [
            article(
                h3(title, id=f"{self.id}-h-{at}", className="m-0 text-sm font-medium"),
                className="rounded-2xl bg-slate-50 px-4 py-3 dark:bg-[#0c1017]",
                role="article",
                aria_labelledby=f"{self.id}-h-{at}",
            )
            for at, title in enumerate(self.items)
        ]
        return div(
            p(f"{len(posts)} notes.", className=KIT_LEDE),
            div(*posts, className="flex flex-col gap-2", role="feed", aria_label="Feed"),
            button("Load more", type="button", className=BTN_GHOST, **bind(self.append)),
            id=self.id,
            className="flex w-full min-w-0 flex-col gap-3",
        )

    @action(caps=())
    def append(self):
        more = data.FEED_MORE[len(self.items) % len(data.FEED_MORE)]
        self.items = (*self.items, more)[-self.MAX_ROWS :]
        return update_with(self, extra_ops=[notify("more")])


class PulseAvatar(Component):
    """Who is at the desk."""

    id = "desk_avatar"

    def render(self):
        return div(
            p("Noor Vale", className="sr-only"),
            span(
                "NV",
                className="flex h-10 w-10 items-center justify-center rounded-full bg-teal-700 "
                "text-sm font-semibold text-white dark:bg-teal-400 dark:text-slate-950",
                role="img",
                aria_label="Noor Vale",
            ),
            id=self.id,
            className="flex items-center gap-3",
        )


class PulseKanban(Component):
    """Three columns of deals, the same for every visitor."""

    id = "desk_kanban"
    qualify = RefState(data.DEALS_QUALIFY, shared=True)
    negotiate = RefState(data.DEALS_NEGOTIATE, shared=True)
    close = RefState(data.DEALS_CLOSE, shared=True)
    COLS = ("qualify", "negotiate", "close")
    LABELS = {"qualify": "Qualify", "negotiate": "Negotiate", "close": "Close"}

    def _col(self, name: str) -> list[str]:
        return list(getattr(self, name) or ())

    def render(self):
        cols = []
        for col in self.COLS:
            cards = []
            for sku in self._col(col):
                title, meta, region = data.KANBAN_META.get(sku, (sku, "", ""))
                nxt = self.COLS[(self.COLS.index(col) + 1) % 3]
                cards.append(
                    li(
                        span(title, className="m-0 text-sm font-medium"),
                        span(meta, className="text-xs text-slate-500 dark:text-slate-400"),
                        span(region, className=KIT_KICKER),
                        button(
                            f"To {self.LABELS[nxt]}",
                            type="button",
                            className=BTN_GHOST + " mt-2 min-h-9 text-xs",
                            **bind(self.move, sku=sku, to=nxt),
                        ),
                        id=f"deal-{sku}",
                        className=(
                            "flex flex-col gap-1 rounded-xl border border-slate-200 "
                            "bg-white px-3 py-3 dark:border-white/10 dark:bg-[#0c1017]"
                        ),
                    )
                )
            cols.append(
                div(
                    div(
                        h2(self.LABELS[col], className="m-0 text-sm font-semibold"),
                        span(str(len(self._col(col))), className=KIT_KICKER),
                        className="flex items-center justify-between px-0.5",
                    ),
                    ul(*cards, className="m-0 flex list-none flex-col gap-2 p-0"),
                    className="min-w-0 flex-1",
                )
            )
        return div(
            span("Pipeline", className=KIT_KICKER),
            h2("This week's paper", className=KIT_TITLE),
            p("Named columns. Cards keep id=deal-{sku} so presence survives the morph.", className=KIT_LEDE),
            div(*cols, className="grid gap-3 min-[860px]:grid-cols-3"),
            id=self.id,
            className=KIT_CARD,
        )

    @action(caps=())
    def move(self, sku: str = "", to: str = "negotiate"):
        if to not in self.COLS:
            return update_with(self)
        for col in self.COLS:
            setattr(self, col, tuple(x for x in self._col(col) if x != sku))
        setattr(self, to, tuple(self._col(to) + [sku]))
        return update_with(self, extra_ops=[notify(f"{sku} → {to}")])


class PulsePresence(Component):
    """Self named · peers silent."""

    id = "desk_presence"
    self_state = MorphState("here")
    peers = RefState(data.PEERS, shared=True)

    def render(self):
        me = str(self.self_state or "here")
        chips = [
            li(
                x,
                className=(
                    "inline-flex min-h-8 items-center rounded-full border "
                    "border-slate-200 bg-slate-50 px-3 text-xs "
                    "dark:border-white/10 dark:bg-[#0c1017] dark:text-slate-300"
                ),
            )
            for x in (self.peers or ())
        ]
        return div(
            span("Floor", className=KIT_KICKER),
            div(
                span("You", className="text-sm font-medium"),
                span(
                    me,
                    className=(
                        "inline-flex min-h-7 items-center rounded-full px-2.5 text-xs font-medium "
                        + (
                            "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                            if me == "here"
                            else "bg-slate-200 text-slate-600 dark:bg-white/10 dark:text-slate-300"
                        )
                    ),
                ),
                className="flex items-center gap-2",
            ),
            ul(*chips, className="m-0 flex list-none flex-wrap gap-1.5 p-0", role="list"),
            div(
                button(
                    "Here",
                    type="button",
                    className=KIT_BTN if me == "here" else BTN_GHOST,
                    **bind(self.set, key="here"),
                ),
                button(
                    "Away",
                    type="button",
                    className=KIT_BTN if me == "away" else BTN_GHOST,
                    **bind(self.set, key="away"),
                ),
                className="flex flex-wrap gap-2",
            ),
            id=self.id,
            className=KIT_CARD,
        )

    @action(caps=())
    def set(self, key: str = "here"):
        self.self_state = key if key in {"here", "away"} else "here"
        return update_with(self, extra_ops=[notify(str(self.self_state))])


class PulseWatchlist(Component):
    """Wishlist encoding — ids per visitor in MorphState; heart is public."""

    id = "desk_watch"
    ids = MorphState(("harbor", "kepler"))

    def render(self):
        held = set(self.ids or ())
        rows = []
        for sku, title in data.WATCHLIST:
            on = sku in held
            rows.append(
                li(
                    span(title, className="text-sm"),
                    button(
                        "Saved" if on else "Watch",
                        type="button",
                        className=KIT_BTN if on else BTN_GHOST,
                        **bind(self.toggle, sku=sku),
                    ),
                    id=f"watch-{sku}",
                    className="flex items-center justify-between gap-3",
                )
            )
        return div(
            span("Watchlist", className=KIT_KICKER),
            h2("Pinned paper", className=KIT_TITLE),
            p("Membership is yours. The heart is public.", className=KIT_LEDE),
            ul(*rows, className="m-0 flex list-none flex-col gap-3 p-0"),
            id=self.id,
            className=KIT_CARD,
        )

    @action(caps=())
    def toggle(self, sku: str = ""):
        cur = list(self.ids or ())
        if sku in cur:
            cur = [x for x in cur if x != sku]
        elif sku:
            cur.append(sku)
        self.ids = tuple(cur)
        return update_with(self, extra_ops=[notify(sku)])


class PulseClose(Component):
    """Close and wipe each spend a Cap of the page."""

    id = "desk_close"
    closed = MorphState(False)

    def render(self):
        closed = bool(self.closed)
        status = "Quarter sealed." if closed else "Close spends quarter.close, wipe spends admin.reset."
        return div(
            span("Authority", className=KIT_KICKER),
            h2("Close the quarter", className=KIT_TITLE),
            p(status, className=KIT_LEDE, role="status"),
            div(
                button(
                    "Close quarter",
                    type="button",
                    className=BTN,
                    **bind(self.close_quarter),
                ),
                button(
                    "Wipe board",
                    type="button",
                    className=BTN_GHOST,
                    **bind(self.wipe),
                ),
                className="flex flex-wrap gap-2",
            ),
            id=self.id,
            className=KIT_CARD,
            data_closed="1" if closed else "0",
        )

    @action(caps=("quarter.close",))
    def close_quarter(self):
        self.closed = True
        return update_with(self, extra_ops=[notify("quarter sealed")])

    @action(caps=("admin.reset",))
    def wipe(self):
        self.closed = False
        return update_with(self, extra_ops=[notify("board wiped")])


BOARD_CLASSES: tuple[type, ...] = (
    PulseKpis,
    PulseTimeline,
    PulseRating,
    PulseProgress,
    PulseSlider,
    PulseEmpty,
    PulseSkeleton,
    PulseTheme,
    PulseBadge,
    PulseFeed,
    PulseAvatar,
    PulseKanban,
    PulsePresence,
    PulseWatchlist,
    PulseClose,
)
