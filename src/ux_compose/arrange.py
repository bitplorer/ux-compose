"""Arrange a widget's data and chrome: fill slots, build its heading, wrap it in a card.

Verb-named helpers shared by every ownable widget (spec §5b).
Isolation Law: this module never pulls the wire.
"""

from __future__ import annotations

from typing import Any, Mapping

from ux_behavior.fields import MISSING, Field

from ux_compose.dom import div, h2, p, span

HEADING_KICKER = "text-xs font-medium uppercase tracking-widest text-stone-400"
HEADING_TITLE = "m-0 font-serif text-2xl font-semibold tracking-tight"
HEADING_LEDE = "m-0 text-sm leading-relaxed text-stone-500"


def build_heading(kicker: Any, title: Any, lede: Any, *, owner: Any = None) -> tuple[Any, ...]:
    """Build the kicker / title / lede nodes; ``owner.class_*`` overrides the tokens."""
    return (
        span(kicker, className=getattr(owner, "class_kicker", HEADING_KICKER)),
        h2(title, className=getattr(owner, "class_title", HEADING_TITLE)),
        p(lede, className=getattr(owner, "class_lede", HEADING_LEDE)),
    )


class _RenderSlots:
    """A render copy's behavior: these state fields read from the copy, not from the visitor."""

    def __init__(self, behavior: Any, fields: set[str]) -> None:
        self._real = behavior
        self._fields = fields

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)

    def ref_get(self, inst: Any, fld: Field) -> Any:
        return MISSING if fld.name in self._fields else self._real.ref_get(inst, fld)

    def plane_get(self, plane: str, inst: Any, fld: Field) -> Any:
        return MISSING if fld.name in self._fields else self._real.plane_get(plane, inst, fld)


def arrange_slots(
    inst: Any,
    *,
    seams: Mapping[str, str] | None = None,
    shell: bool | None = None,
    **slots: Any,
) -> bool:
    """Write documented render slots onto ``inst``. Return effective ``shell``.

    Call it from ``render``: ``inst`` is then this render's copy, so the slots
    end with the render, and a slot backed by a state field writes no state. In an
    action ``inst`` is shared: such a slot goes to the visitor's state, any other
    slot to every visitor. For
    slots that later morphs keep, use ``app.add(Fab(actions=...))`` or a subclass.

    ``seams`` maps slot name → attribute (``actions`` → ``ACTIONS``).
    ``shell=None`` leaves ``self.shell`` as-is (default True).
    """
    if shell is not None:
        inst.shell = bool(shell)
    allowed = dict(seams if seams is not None else getattr(type(inst), "_SEAMS", {}))
    unknown = sorted(k for k in slots if k not in allowed)
    if unknown:
        raise TypeError(
            f"{type(inst).__name__}.render() got unexpected slots: {', '.join(unknown)}"
        )
    fields = {allowed[k] for k in slots if isinstance(getattr(type(inst), allowed[k], None), Field)}
    behavior = getattr(inst, "_behavior", None)
    # Only on a render's copy. In an action inst is shared, so the visitor's state must take it.
    bypass = fields and behavior is not None and inst.__dict__.get("_ux_in_render")
    if bypass:
        inst._behavior = None  # unbound, a state field is a plain attribute of inst
    for key, value in slots.items():
        setattr(inst, allowed[key], value)
    if bypass:
        inst._behavior = _RenderSlots(behavior, fields)
    return bool(getattr(inst, "shell", True))


def wrap_in_card(
    inst: Any,
    *unit: Any,
    heading: tuple[Any, ...] | list[Any] = (),
    preface: tuple[Any, ...] | list[Any] = (),
    **attrs: Any,
):
    """When ``shell`` is on, the card is the preface nodes and then the unit.
    When ``shell`` is off, the preface is omitted and only the unit is returned.
    """
    if getattr(inst, "shell", True):
        return div(*heading, *preface, *unit, **attrs)
    attrs = dict(attrs)
    attrs.pop("className", None)
    unit_class = getattr(inst, "class_unit", "")
    if unit_class:
        attrs["className"] = unit_class
    return div(*unit, **attrs)


__all__ = [
    "HEADING_KICKER",
    "HEADING_LEDE",
    "HEADING_TITLE",
    "arrange_slots",
    "build_heading",
    "wrap_in_card",
]
