"""Drop-in tabs — one MorphState key, public select.

Host seam: constructor slots or a subclass. ``render(slot=...)`` is for that render only.
Accepted: ``items`` (same type as the matching class const / attr); ``shell`` (bool; ``False`` renders only the interactive unit, no demo kicker/title/lede card).
Instance attrs win over class consts.
Style: edit the ``class_*`` Tailwind strings. No companion CSS.

MorphState: ``tab``. Caps: none. A11y (APG Tabs): ``role=tablist`` / ``tab`` /
``tabpanel``. Ids are ``{id}-tab-{k}`` / ``{id}-p-{k}``. Selected tab
``tabindex=0`` others ``-1``. ``aria-controls`` points at the panel id;
panel ``aria-labelledby`` the tab. Inactive panels stay in the tree with
``hidden`` (honest APG — not omitted). Arrow keys are Channel when
``keydown`` is live; select stays a public Morph action.
"""

from __future__ import annotations

from ux_compose.component import Component
from ux_compose.arrange import arrange_slots, wrap_in_card
from ux_compose import (
    MorphState,
    action,
    bind,
    notify,
    update_with,
    h2,
    p,
    button,
    nav,
    section,
    span,
)


class Tabs(Component):
    """Segmented tabs. The active key is MorphState.

    ``ITEMS`` is ``(key, label, title, body)``. Override on the copy.
    """

    id = "tabs"
    _SEAMS = {'items': 'ITEMS'}

    class_card = (
        "[grid-area:card] self-start relative mx-auto flex w-full min-w-0 max-w-xl flex-col gap-4 overflow-x-hidden "
        "rounded-3xl border border-stone-200 bg-white p-6 text-stone-900 shadow-sm"
    )
    class_kicker = "text-xs font-medium uppercase tracking-widest text-stone-400"
    class_title = "m-0 font-serif text-2xl font-semibold tracking-tight"
    class_lede = "m-0 text-sm leading-relaxed text-stone-500"
    class_tablist = (
        "flex min-w-0 gap-1 overflow-x-auto rounded-full bg-stone-100 p-1"
    )
    class_tab = (
        "min-h-11 flex-1 cursor-pointer whitespace-nowrap rounded-full border-0 "
        "bg-transparent px-4 text-sm font-medium text-stone-500 "
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-900/15"
    )
    class_tab_on = (
        "min-h-11 flex-1 cursor-pointer whitespace-nowrap rounded-full border-0 "
        "bg-white px-4 text-sm font-medium text-stone-900 shadow-sm "
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-900/15"
    )
    class_panel = "flex flex-col gap-2 rounded-2xl bg-stone-50 px-5 py-5"

    ITEMS = (
        (
            "overview",
            "Overview",
            "A quiet desk",
            "One region morphs. The page does not remount. Work stays on this Component.",
        ),
        (
            "work",
            "Work",
            "What is open",
            "Three notes, a winter catalog, and nothing due tonight. Actions stay here.",
        ),
        (
            "billing",
            "Billing",
            "Nothing to pay",
            "Opening a tab is not an authority event. Caps stay off this control.",
        ),
    )

    tab = MorphState("overview")

    def _items(self):
        return tuple(self.ITEMS)

    def _current(self):
        items = self._items()
        keys = {row[0] for row in items}
        cur = str(self.tab or "")
        if cur not in keys:
            return items[0]
        for row in items:
            if row[0] == cur:
                return row
        return items[0]

    def render(self, *, shell=None, **slots):
        arrange_slots(self, seams=getattr(self, '_SEAMS', {}), shell=shell, **slots)
        key, _label, _title, _body = self._current()
        segs = []
        panels = []
        for k, lab, title, body in self._items():
            on = k == key
            tab_id = f"{self.id}-tab-{k}"
            panel_id = f"{self.id}-p-{k}"
            segs.append(
                button(
                    lab,
                    type="button",
                    id=tab_id,
                    role="tab",
                    aria_selected="true" if on else "false",
                    aria_controls=panel_id,
                    tabindex="0" if on else "-1",
                    className=self.class_tab_on if on else self.class_tab,
                    **bind(self.select, tab=k),
                )
            )
            panel_attrs = {
                "id": panel_id,
                "className": self.class_panel,
                "role": "tabpanel",
                "aria_labelledby": tab_id,
                "tabindex": "0" if on else "-1",
            }
            if not on:
                panel_attrs["hidden"] = True
            panels.append(
                section(
                    span(f"Panel · {lab}", className=self.class_kicker),
                    h2(title, className=self.class_title),
                    p(body, className=self.class_lede),
                    **panel_attrs,
                )
            )
        return wrap_in_card(self,
            nav(*segs, className=self.class_tablist, role="tablist", aria_label="Tabs"),
            *panels,
            id=self.id,
            className=self.class_card,
            data_tab=key,
            heading=(
                span("Workspace", className=self.class_kicker),
            ),
        )

    @action(caps=())
    def select(self, tab: str = ""):
        keys = {row[0] for row in self._items()}
        self.tab = tab if tab in keys else self._items()[0][0]
        return update_with(self, extra_ops=[notify(str(self.tab))])
