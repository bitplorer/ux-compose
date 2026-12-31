"""
Unified Component — inevitable author surface.

Satisfies the ux-behavior Component protocol (MorphState / RefState / @action)
and produces renderable trees for ux-dom. Composition is internal; authors
never see dual inheritance.

render() returns a ux-dom tag tree (div, h1, …). ux-dom is a hard
dependency (Python ≥3.14).

This class does **not** subclass ux-dom Component. Freeze on that class is
fragile (skip __init__, republish _entry). The MRO is not: add/remove/get/clear
are reserved tree verbs today, and more will land. Sharing that MRO with
@action names collides now or later. Tags are the return type of render().
"""
from __future__ import annotations

import copy
import difflib
import functools
import inspect
import logging
import operator
import weakref
from collections.abc import Mapping, MutableMapping, MutableSequence, MutableSet
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import fields, is_dataclass
from types import MethodType
from typing import TYPE_CHECKING, Any, AsyncIterator, Iterator

from ux_behavior import (  # type: ignore
    AuthorityError,
    Component as _BehaviorComponent,
    MorphState,
    RefState,
    ValidationError,
    action,
)
from ux_behavior.action import ActionMethod
from ux_behavior.fields import Field
from ux_behavior.guard import acting, is_guarded, may_write, read_only, to_store

from ux_dom.dom import Component as _DomComponent, dom_tag as _dom_tag  # type: ignore

from ux_compose.visitor import current_user, is_local

_DOM_TREE_NAMES = frozenset({"Component", "Tags", "dom_tag", "ReactiveComponent", "Fragment"})


# The Behavior whose page or action runs here.
_app: ContextVar[Any] = ContextVar("ux_compose_app", default=None)
# In a paint: the component that paints, the id of each one in the tree with the one it is in, and the guarded one around.
_painted: ContextVar[tuple[str, dict[str, str], str] | None] = ContextVar("ux_compose_painted", default=None)


@contextmanager
def painting_for(behavior: Any) -> Iterator[None]:
    """``Tasks()`` in here means the component that this Behavior registered."""
    token = _app.set(behavior)
    try:
        yield
    finally:
        _app.reset(token)


class SignInNeeded(AuthorityError):
    """An action of a component with ``signed_in=`` ran for a visitor who is not. ``to``: where to sign in."""

    def __init__(self, inst: Any, to: str) -> None:
        super().__init__(f"{type(inst).__name__} is for signed-in users only")
        self.to = to


def sign_in_at(inst: Any) -> str | None:
    """Where this visitor has to sign in before they get anything of the component. None: they may have it."""
    to = getattr(type(inst), "_ux_signed_in", None)
    return to if to and current_user() is None else None


def closed_here() -> dict[str, Any]:
    """The components of this app that this visitor has to sign in for, by id."""
    behavior = _app.get()
    parts = {} if behavior is None else behavior.components()
    return {id: part for id, part in parts.items() if sign_in_at(part) is not None}


def closed_tag(inst: Any) -> Any:
    """Instead of the component, for a visitor who is not signed in: an empty tag, where a later update finds its place."""
    if sign_in_at(inst) is None:
        return None
    from ux_compose.dom import div

    cls = type(inst)
    if "_ux_said_closed" not in cls.__dict__:  # once: guests on a page with it are normal
        cls._ux_said_closed = True
        logging.getLogger("ux_compose").warning(
            "%s was shown to a visitor who is not signed in. They get an empty tag, as it has signed_in=%r",
            cls.__name__, cls._ux_signed_in,
        )
    return div(id=inst.id, hidden=True)


class _AsChild:
    """``__iter__`` of an instance only: ux-dom takes an iterable as a child, and skips a class that is one."""

    def __get__(self, inst: Any, owner: type) -> Any:
        if inst is None:
            raise AttributeError("__iter__")
        from ux_compose.dom import html_child

        return lambda: iter((html_child(inst.render(), sink=f"{owner.__name__}.render()"),))


class _ComponentMeta(type(_BehaviorComponent)):  # type: ignore[misc]
    if not TYPE_CHECKING:

        def __call__(cls, *args: Any, **kwargs: Any) -> Any:
            """`Cart()` in a page or an action is the app's cart. What an action writes on another one would be gone."""
            inst = super().__call__(*args, **kwargs)
            return inst if _app.get() is None else _registered(inst)

        @property
        def __signature__(cls) -> inspect.Signature:  # help() and editors would show the one of __call__
            return inspect.signature(MethodType(cls.__init__, cls))


class Component(_BehaviorComponent, metaclass=_ComponentMeta):
    """
    Unified Component.

    - id: stable target for morph + motion (default ClassName.lower(); override with id=)
    - MorphState fields: dirty → morph unit
    - RefState fields: silent memory
    - The parameters of render() are the inputs: ``Badge(items=...)`` is painted with them each time.
      An action or a method reads them as ``self.items``, with the default if the app gave none.
      A state is no parameter. ``Badge(value="two")`` gives each visitor's start value.
    - render() → ux-dom tree. Prefer tags::

          return div(h1(self.count))

      The outer tag gets ``id=self.id`` if the author gave it no id.
      Return a new tag each time, not one that is kept.

    - @action(caps=...) methods return None | list[Op] | Result
    - control() via helpers for progressive attrs
    - __render__(pretty=False) re-runs render() — never a construct snapshot
    - __async_render__ yields that HTML for StreamingResponse / page-route plane

    Return semantics (hard contract from the mental model):
    1. return None or notify(...) → the component is painted; not if the action changed only RefStates
    2. return list[Op] → exact Ops (auto suppressed)
    3. transition.play / scene targeting a dirty id suppresses that auto-morph
    4. enter(..., html=...) suppresses morph for that target (XOR)
    5. Prefer update_with(self, scene(...)) for morph + motion

    ``class Desk(Component, signed_in="/login")``: only for signed-in users, as a page, in another
    component, in an update and in every action. A class made from it is too. A component in it that is shown
    elsewhere too needs its own. ``signed_in=False``: this one is for everybody, on purpose.
    """

    _ux_signed_in: str | bool | None = None

    def __init_subclass__(cls, *, signed_in: str | bool | None = None, **kwargs):
        super().__init_subclass__(**kwargs)
        if "render" in cls.__dict__ and not hasattr(cls.__dict__["render"], "__ux_render__"):
            cls.render = _bind_render(cls.__dict__["render"])
        cls._ux_never_awaits = _never_awaits(cls)
        guarded = next((base for base in cls.__mro__[1:] if vars(base).get("_ux_signed_in")), None)
        if signed_in is None and guarded:
            signed_in = guarded._ux_signed_in  # also if an earlier base has signed_in=False
        if signed_in is False and guarded:
            raise TypeError(f"{cls.__name__} has signed_in=False, but {guarded.__name__} is for signed-in users only")
        if signed_in is not None:
            if signed_in is not False and not (isinstance(signed_in, str) and is_local(signed_in)):
                raise TypeError(f"{cls.__name__}: signed_in= is the address of your login page, such as \"/login\"")
            cls._ux_signed_in = signed_in
        if cls._ux_signed_in:
            _refuse_unguarded(cls)
        _set_inputs(cls)
        # Classes whose render takes params get the binding __init__ (spec §2);
        # zero-param classes keep the behavior base __init__ (no extra frame).
        # An __init__ that an author wrote, here or in a parent, stays.
        ours = cls.__init__ is Component.__init__ or hasattr(cls.__init__, "__ux_inputs__")
        if ours and getattr(cls.render, "__ux_meta__", None) is not None:
            cls.__init__ = _init_of(cls)
        if "__init__" not in cls.__dict__ and not hasattr(cls.__init__, "__ux_inputs__"):  # _set_inputs did those
            _refuse_shadowed_input(cls)
        # Auto-id when class body omitted id= (behavior base also does this)
        if "id" not in cls.__dict__ and not getattr(cls, "id", ""):
            cls.id = cls.__name__.lower()
        # State or actions: its updates come from the instance that the app registered.
        cls._ux_live = any(
            isinstance(inspect.getattr_static(cls, name, None), (Field, ActionMethod)) for name in dir(cls)
        )
        for base in cls.__mro__:
            if base is cls or base is Component or base is _BehaviorComponent or base is object:
                continue
            mod = getattr(base, "__module__", "") or ""
            if base is _DomComponent or base is _dom_tag:
                raise TypeError(_mro_collision_msg(cls, base))
            if mod.startswith("ux_dom.dom") and base.__name__ in _DOM_TREE_NAMES:
                raise TypeError(_mro_collision_msg(cls, base))

    if TYPE_CHECKING:  # no type can say "the parameters of render", so a checker takes any argument and any input
        def __init__(self, *args: Any, **kwargs: Any) -> None: ...
        def __getattr__(self, name: str) -> Any: ...
    else:
        def __init__(self, *, id: str = "") -> None:
            """``id=``: for a second one of its kind. The class has one already."""
            super().__init__()
            if id:
                self.id = id

    def __new__(cls, *args: Any, **kwargs: Any):
        inst = super().__new__(cls)
        if args or kwargs:
            inst._ux_given = True
        return inst

    def bind_behavior(self, behavior: Any) -> None:
        for name, value in vars(self).items():
            if not (name.startswith("_") or _copied_for_each(inspect.getattr_static(type(self), name, None))):
                _refuse_changeable(self, name, value)
        for name in dir(type(self)):
            if isinstance(known := inspect.getattr_static(type(self), name), _Input):
                given = vars(self).get("_ux_kwargs", {}).get(name, known.default)
                _refuse_changeable(self, name, given, is_input=True)
                with acting():
                    if (ours := _read_only_in_named(given, self, name)) is not given:
                        self._ux_named = {**vars(self).get("_ux_named", {}), name: ours}
        super().bind_behavior(behavior)
        type(self)._ux_app = weakref.ref(behavior)

    def paints_after_action(self) -> bool:
        """Asked by ux-behavior after an action that returned nothing and changed no state."""
        return super().paints_after_action() and not from_address(self)

    def _before_action(self) -> None:
        super()._before_action()
        if (to := sign_in_at(self)) is not None:
            raise SignInNeeded(self, to)

    if not TYPE_CHECKING:

        def __setattr__(self, name: str, value: Any) -> None:
            if _shared_in_page(self) and not may_write(self, name):
                raise AttributeError(_not_in_a_page(self, name))
            if vars(self).get("_behavior") is not None and not (
                name.startswith("_") or "_ux_in_render" in vars(self) or may_write(self, name)
            ):
                _refuse_changeable(self, name, value)
            super().__setattr__(name, value)

        def __delattr__(self, name: str) -> None:
            if _shared_in_page(self) and not may_write(self, name, "__delete__"):
                raise AttributeError(_not_in_a_page(self, name))
            super().__delattr__(name)

    __iter__ = _AsChild()

    def control(self, action_name: str, **args) -> dict:
        """Progressive control attrs. Delegates to helpers.control."""
        from ux_compose.helpers import control as _control
        return _control(action_name, **args)

    def __render__(self, pretty: bool = False, **_kw) -> str:
        """Serialize live render() output. Always current MorphState, never a construct-time snapshot."""
        from ux_compose.dom import html_text, html_value

        sink = f"{type(self).__name__}.render()"
        node = html_value(self.render(), sink=sink)
        if pretty and isinstance(node, _dom_tag):
            return str(node)
        return html_text(node, sink=sink)

    async def __async_render__(self, pretty: bool = False, **_kw) -> AsyncIterator[str]:
        """Async HTML stream for StreamingResponse / page-route plane.

        Yields the live string from ``__render__`` (single chunk). This lets
        endpoints return a Compose Component instance and still be accepted by
        ``streaming_response`` the same way a ``dom_tag`` is.
        """
        yield self.__render__(pretty=pretty)


# An input of a component that is shown. A component in it paints with the state of each visitor.
type Content = str | _dom_tag | Component


_P = inspect.Parameter
_REQUIRED_KINDS = (_P.POSITIONAL_OR_KEYWORD, _P.KEYWORD_ONLY)


class _RenderMeta:
    """Signature facts for one ``render``, computed once per class."""

    __slots__ = ("names", "positional", "required", "var_kw", "simple", "sig", "defaults", "copied")

    def __init__(self, fn) -> None:
        self.sig = inspect.signature(fn)
        params = list(self.sig.parameters.values())[1:]
        self.names = frozenset(p.name for p in params if p.kind in _REQUIRED_KINDS)
        self.positional = tuple(p.name for p in params if p.kind is _P.POSITIONAL_OR_KEYWORD)
        self.required = tuple(
            p.name for p in params if p.kind in _REQUIRED_KINDS and p.default is p.empty
        )
        self.defaults = {p.name: p.default for p in params if p.name in self.names and p.name != "id"}
        # Python has one list for ``items=["a"]`` in all calls: each paint gets its own.
        self.copied = [name for name, value in self.defaults.items() if _own_tags(value, lists=True) is not value]
        self.var_kw = any(p.kind is _P.VAR_KEYWORD for p in params)
        self.simple = not any(p.kind in (_P.POSITIONAL_ONLY, _P.VAR_POSITIONAL) for p in params)


def _states(cls: type) -> list[str]:
    found = {name: inspect.getattr_static(cls, name, None) for name in dir(cls)}
    return [name for name, value in found.items() if isinstance(value, Field) and name[0] != "_"]


def _to_kwargs(cls: type, meta: _RenderMeta, args: tuple, kwargs: dict) -> tuple[tuple, dict]:
    """Normalise call args: positional → named kwargs (simple signatures)."""
    if not meta.simple:
        return args, kwargs
    owner = cls.__name__
    if len(args) > len(meta.positional):
        raise TypeError(f"{owner}: takes {len(meta.positional)} positional params, got {len(args)}")
    out = dict(zip(meta.positional, args))
    for k, v in kwargs.items():
        if k in out:
            raise TypeError(f"{owner}: multiple values for {k!r}")
        if k not in meta.names and not meta.var_kw:
            near = difflib.get_close_matches(k, [*meta.names, *_states(cls), "id"], 1)
            end = f". Did you mean {near[0]!r}?" if near else ""
            raise TypeError(f"{owner}: unexpected keyword argument {k!r}{end}")
        out[k] = v
    return (), out


def _never_awaits(cls: type) -> bool:
    """It has actions, and they and ``render`` are all plain ``def``."""
    found = [inspect.getattr_static(cls, name, None) for name in dir(cls)]
    kinds = [one._ux_behavior_async for one in found if isinstance(one, ActionMethod)]
    if kinds and inspect.iscoroutinefunction(getattr(cls.render, "__ux_render__", cls.render)):
        name = next(name for name in dir(cls) if isinstance(inspect.getattr_static(cls, name, None), ActionMethod))
        raise TypeError(
            f"{cls.__name__}.{name} paints {cls.__name__} again when it has run, and that cannot wait for an async "
            "render. Write def render. What needs await belongs in an async def action, which keeps it in a state"
        )
    return bool(kinds) and not any(kinds)


def _refuse_async(cls: Any, name: str, value: Any) -> None:
    """It would never run: the page would say "Saved", and a check such as ``available`` would always say yes."""
    # shortcut: a plain function that returns a coroutine (``lambda x: send(x)``) is not seen, only its answer shows it.
    # When apps trip over it, let the caller look at the answer.
    call = getattr(value, "__call__", None)
    if cls._ux_never_awaits and (inspect.iscoroutinefunction(value) or inspect.iscoroutinefunction(call)):
        raise TypeError(
            f"{cls.__name__}({name}=...) is async, and nothing in {cls.__name__} awaits it, so it would never run. "
            "Give a plain function. It may wait: such an action runs in a thread of its own"
        )


class _Input:
    """``self.items`` in an action or a method: what the app gave to the constructor, or the default in ``render``."""

    def __init__(self, name: str, default: Any) -> None:
        self.name, self.default = name, default

    def __get__(self, inst: Any, owner: type | None = None) -> Any:
        if inst is None:
            return self
        if self.name in getattr(inst, "_ux_from_url", ()) and "_ux_in_render" not in vars(inst):
            raise AttributeError(
                f"{type(inst).__name__}.{self.name} comes from the address of the page, which an action does not have. "
                f"Let the button send it: **bind(self.<action>, {self.name}={self.name})"
            )
        value = vars(inst).get("_ux_kwargs", {}).get(self.name, self.default)
        if value is _P.empty:
            raise AttributeError(f"{self.name} is not given: write {type(inst).__name__}({self.name}=...)")
        if is_guarded(inst) or _shared_in_page(inst):  # every visitor has this same list
            _refuse_async(type(inst), self.name, value)  # the default of a parent that had no action
            with acting():
                value = read_only(vars(inst).get("_ux_named", {}).get(self.name, value), inst, self.name)
            if hasattr(value, "instead"):
                value.instead = "An input stays as the app gave it. What a visitor changes is a MorphState"
        elif "_ux_in_render" in vars(inst) and self.name not in vars(inst).get("_ux_kwargs", {}):
            # A default that the render of a subclass leaves out: this paint gets its own copy, and keeps it.
            value = _own_tags(value, lists=True)
            self.__set__(inst, value)
        return value

    def __set__(self, inst: Any, value: Any) -> None:
        if "_ux_in_render" in vars(inst):  # the copy of one paint
            vars(inst)["_ux_kwargs"] = {**vars(inst).get("_ux_kwargs", {}), self.name: value}
            return
        # One object serves all visitors, and what an action sees must be what the page shows.
        name = type(inst).__name__
        raise AttributeError(
            f"{name}.{self.name} is an input, which only {name}({self.name}=...) sets. In an __init__ of your own write "
            f"super().__init__({self.name}=...). What a visitor changes is a MorphState with a name of its own"
        )


def _set_inputs(cls: type) -> None:
    """An ``_Input`` for each parameter of ``render``. With any other meaning for the name, one would win silently."""
    meta = getattr(cls.__dict__.get("render"), "__ux_meta__", None)
    # Not with ``_SEAMS``: there ``arrange_slots`` writes the attributes.
    own = meta.defaults if meta and meta.simple and not hasattr(cls, "_SEAMS") else {}
    inherited = {name for base in cls.__mro__[1:] for name, value in vars(base).items() if isinstance(value, _Input)}
    for name in {*own, *inherited}:
        found = inspect.getattr_static(cls, name, None)
        if name in cls.__dict__ or found is not None and not isinstance(found, _Input):
            raise TypeError(
                f"{cls.__qualname__}.{name} is a {type(found).__name__} and an input of render. A start value of a "
                f"state is no parameter of render: {cls.__name__}({name}=...) takes it. Else give one another name"
            )
    for name, default in own.items():
        _refuse_async(cls, name, default)
        setattr(cls, name, _Input(name, default))


def _init_of(cls: Any) -> Any:
    """The constructor of a class whose ``render`` has parameters, with the signature that ``help()`` shows."""

    def __init__(self: Any, *args: Any, **kwargs: Any) -> None:
        _param_init(self, *args, **kwargs)

    meta = cls.render.__ux_meta__
    more = [_P("id", _P.KEYWORD_ONLY, default="", annotation=str)] if "id" not in meta.names else []
    more += [_P(name, _P.KEYWORD_ONLY, default=inspect.getattr_static(cls, name).default) for name in _states(cls)]
    params = list(meta.sig.parameters.values())
    at = len(params) - meta.var_kw
    __init__.__ux_inputs__ = True  # type: ignore
    __init__.__signature__ = meta.sig.replace(parameters=[*params[:at], *more, *params[at:]])  # type: ignore
    return __init__


def _param_init(self, *args: Any, **kwargs: Any) -> None:
    """Bind call-site args to ``render``'s signature (uidom pattern, spec §2).

    ``Tabs(items=[...])`` stores the args as kwargs; the outermost ``render()``
    replays them. Explicit ``render(...)`` args win.
    """
    _BehaviorComponent.__init__(self)
    if args or kwargs:
        render = type(self).render
        # A subclass whose render takes nothing has this constructor too.
        meta = getattr(render, "__ux_meta__", None) or _RenderMeta(render)
        name = type(self).__name__
        if "id" in kwargs and "id" not in meta.names:
            self.id = kwargs["id"] or self.id
            if type(self)._ux_live or not meta.var_kw:  # else it is an attribute as well, for **attrs of render
                del kwargs["id"]
        for state in [k for k in kwargs if isinstance(inspect.getattr_static(type(self), k, None), Field)]:
            setattr(self, state, kwargs.pop(state))
        if meta.simple:
            _, self._ux_kwargs = _to_kwargs(type(self), meta, args, kwargs)
            for given, value in self._ux_kwargs.items():
                _refuse_async(type(self), given, value)
        else:
            try:
                bound = meta.sig.bind_partial(self, *args, **kwargs)
            except TypeError as exc:
                raise TypeError(f"{name}(...): {exc}") from None
            self._ux_args = tuple(bound.args[1:])
            self._ux_kwargs = dict(bound.kwargs)
        # Actions read slots too, so these go on the instance. They are not replayed:
        # that would undo what an action has set.
        for slot, attr in getattr(type(self), "_SEAMS", {}).items():
            if slot in self._ux_kwargs and slot not in meta.names:
                setattr(self, attr, self._ux_kwargs.pop(slot))


def _refuse_unguarded(cls: Any) -> None:
    """``signed_in=`` holds where the wrapped ``render`` and ``_before_action`` run. Nothing may go past them."""
    ours, look = ("__render__", "__async_render__", "__iter__", "_before_action"), inspect.getattr_static
    past = [name for name in ours if look(cls, name) is not look(Component, name)]
    if cls.render is not Component.render and not hasattr(cls.render, "__ux_render__"):
        past.append("render")  # of a base that is no Component
    if past:
        raise TypeError(f"{cls.__name__} has signed_in=, which {past[0]} would go past: write render() in this class")


def _refuse_shadowed_input(cls: type) -> None:
    """``title = "x"`` in a subclass does nothing if ``title`` is an input: the constructor writes over it."""
    inputs = inspect.signature(cls.__init__).parameters
    for name in cls.__dict__:
        if name in inputs and name != "id":
            raise TypeError(
                f"{cls.__qualname__}.{name} would be ignored, as {name} is an input. Write "
                f"{cls.__mro__[1].__name__}({name}=...), or pass it on: super().__init__({name}=...)"
            )


def _written_as(cls: type) -> tuple[str, str]:
    """Name and file: one file can be imported under two module names, as two classes."""
    codes = (getattr(getattr(v, "__ux_render__", v), "__code__", None) for v in vars(cls).values())
    return cls.__qualname__, next((code.co_filename for code in codes if code), "")


def _registered(inst: Any) -> Any:
    """The app's instance for ``Tasks()`` in a page: that one has the visitor's state."""
    cls, name = type(inst), type(inst).__name__
    if not cls._ux_live or getattr(inst, "_behavior", None) is not None:
        return inst
    behavior = _app.get()
    if behavior is None:
        app = getattr(cls, "_ux_app", lambda: None)()
        if app is not None and getattr(app, "_wire", None) is not None:
            logging.getLogger("ux_compose").warning(
                "%s() is painted outside a page and an action, so it shows its start values, not a visitor's", name
            )
        return inst
    found = behavior.components().get(inst.id)
    if found is None:
        raise LookupError(f"{name} is not part of the app: write app.add({name}) after build()")
    if _written_as(type(found)) != _written_as(cls):
        raise LookupError(f"id {inst.id!r} of {name} belongs to another component, {type(found).__name__}: give {name} another id")
    if "_ux_given" in vars(inst):
        raise TypeError(
            f"{name}(...) with arguments in a page or an action: its next update would paint without them. Make it once, "
            f"{found.id} = {name}(...), write app.add({found.id}) after build(), and use {found.id} in the page"
        )
    return found


def _shared_in_page(inst: Any) -> bool:
    """``Tasks()`` while a page is made. In an action ux-behavior asks the same."""
    behavior = _app.get()
    return behavior is not None and not is_guarded(inst) and behavior.components().get(inst.id) is inst


def _copied_for_each(state: Any) -> bool:
    """ux-behavior gives each visitor a copy of the start value of these. Of ``client`` and ``store`` it does not."""
    return isinstance(state, Field) and (state.shared or state.plane in ("session", "ref") and state.custom_backend is None)


def _is_named(value: Any) -> bool:
    return isinstance(value, tuple) and hasattr(type(value), "_make")


def _read_only_in_named(value: Any, inst: Any, name: str, seen: dict[int, Any] | None = None) -> Any:
    """``read_only`` of ux-behavior leaves a named tuple as it is, so the lists in one are done here."""
    kind = type(value)
    if kind not in (list, tuple, dict) and not _is_named(value):
        return value
    seen = {} if seen is None else seen
    if id(value) not in seen:  # data can link to itself
        seen[id(value)] = value
        if kind is dict:
            new: Any = {key: _read_only_in_named(part, inst, name, seen) for key, part in value.items()}
            same = all(new[key] is value[key] for key in value)
        else:
            new = tuple(_read_only_in_named(part, inst, name, seen) for part in value)
            if kind not in (list, tuple):
                to_store(None, inst, name)  # forget the one before: an equal one can be of another class
                new = read_only(new, inst, name)
            same = all(map(operator.is_, new, value))
            new = new if kind is tuple else list(new) if kind is list else kind._make(new)
        seen[id(value)] = value if same else new
    return seen[id(value)]

def _changeable(value: Any, is_input: bool) -> Any:
    """The first list, dict or set of any class in it, also in a frozen value. A handle or a function is none."""
    seen, todo = set(), [(value, is_input)]
    while todo:
        item, read_only_later = todo.pop()
        if (id(item), read_only_later) in seen:  # data can link to itself
            continue
        seen.add((id(item), read_only_later))
        if read_only_later and (type(item) in (list, dict, tuple) or _is_named(item)):  # of an input: read-only later
            todo += [(part, True) for part in (item.values() if type(item) is dict else item)]
        elif isinstance(item, (MutableSequence, MutableMapping, MutableSet)):
            return item
        elif isinstance(item, (tuple, frozenset)):
            todo += [(part, False) for part in item]
        elif isinstance(item, Mapping):
            todo += [(part, False) for part in item.values()]
        elif is_dataclass(item) and not isinstance(item, type) and item.__dataclass_params__.frozen:
            todo += [(getattr(item, field.name, None), False) for field in fields(item)]
    return None


def _refuse_changeable(inst: Any, name: str, value: Any, is_input: bool = False) -> None:
    if (found := _changeable(value, is_input)) is None:
        return
    cls, kind = type(inst).__name__, type(found).__name__
    raise TypeError(
        f"{cls}.{name} has a {kind}, and every visitor has this one {cls}: what a page or an action puts in it, "
        "everybody sees. " + (
            "Give the input a tuple, a frozenset or a plain list" if is_input else
            "A state with backend= starts with a tuple. One without it, or with shared=True, may start with a list"
            if isinstance(inspect.getattr_static(type(inst), name, None), Field) else
            f"Write {name} = MorphState(...) in the class, make it an input of render, or give it a tuple if it never changes"
        )
    )


def _not_in_a_page(inst: Any, name: str) -> str:
    cls = type(inst).__name__
    return (
        f"{cls}.{name} is no state, and every visitor has this one {cls}. What a page shows of it is an input: "
        f"{cls}({name}=...) at the start of the app. What a visitor changes is a MorphState, which an action writes"
    )


# By id(component), beside it: nothing of a visit is kept on the shared object, and one with __eq__ may have no hash.
_seen_by: dict[int, dict[str, Any]] = {}


def _note_who_sees(inst: Any, guard: str) -> None:
    """``signed_in=`` of a component does not cover one in it that is shown elsewhere too. Said once, when a guest got it."""
    if id(inst) not in _seen_by:
        weakref.finalize(inst, _seen_by.pop, id(inst), None)
    seen = _seen_by.setdefault(id(inst), {})
    if guard:
        seen["guard"] = guard
    elif "guest" not in seen and current_user() is None:
        seen["guest"] = True
    if "guest" in seen and "guard" in seen and "said" not in seen:
        seen["said"] = True
        name = type(inst).__name__
        logging.getLogger("ux_compose").warning(
            "%s (id %r) is shown in %s, which is for signed-in users, and elsewhere to a visitor who is not signed in. "
            "If it is for signed-in users too, write class %s(..., signed_in=\"/login\"). If everybody may see it, "
            "write signed_in=False there",
            name, inst.id, seen["guard"], name,
        )


@contextmanager
def _paint(inst: Any) -> Iterator[Any]:
    """What an outermost ``render`` runs on, and the marks for the components in its tree."""
    outer, ids, guard = _painted.get() or ("", {}, "")
    name = type(inst).__name__
    if type(inst)._ux_live:
        if inst.id in ids:
            first = ids[inst.id]
            where = f" in {first} and in {outer}," if first and first != outer else ""
            raise ValueError(
                f"{name} is on this page twice,{where} with one id and one state. "
                f"For a second one write: {name}(id='second_{inst.id}')"
            )
        ids[inst.id] = outer
        if type(inst)._ux_signed_in is None:
            _note_who_sees(inst, guard)
    painted = _painted.set((name, ids, name if type(inst)._ux_signed_in else guard))
    try:
        with painting_for(getattr(inst, "_behavior", None) or _app.get()):
            yield _render_copy(inst)
    except BaseException:
        ids.pop(inst.id, None)  # a page may catch this and paint it again
        raise
    finally:
        _painted.reset(painted)


def _own_tags(value: Any, seen: dict[int, Any] | None = None, *, lists: bool = False) -> Any:
    """A tag is in one tree only: without a copy, an input that is a tag would leave the page painted before.

    ``lists``: each list and dict too, so what ``render`` puts in it is not in the next paint.
    """
    if isinstance(value, _dom_tag):
        return copy.deepcopy(value)
    kind = type(value)
    if kind not in (list, tuple, dict) and not _is_named(value):
        return value
    seen = {} if seen is None else seen
    if id(value) not in seen:  # each list once, also in data that links to itself
        seen[id(value)] = value
        if kind is dict:
            new = {key: _own_tags(item, seen, lists=lists) for key, item in value.items()}
            same = all(new[key] is value[key] for key in value)
        else:
            new = (kind if kind in (list, tuple) else kind._make)([_own_tags(item, seen, lists=lists) for item in value])
            same = all(map(operator.is_, new, value))
        seen[id(value)] = value if same and not (lists and kind in (list, dict)) else new
    return seen[id(value)]


def _render_copy(inst):
    """What ``render`` writes on ``self`` belongs to that render.

    One instance serves every visitor, so anything left on it would show in the
    next visitor's page. A ``render`` called inside it shares its copy.
    """
    shared, inst = inst, copy.copy(inst)
    vars(inst).update({name: _own_tags(value, lists=name == "_ux_kwargs") for name, value in vars(inst).items()})
    inst._ux_in_render = True
    inst._ux_shared = shared  # an action runs on that one
    inst._ux_reads = {}  # ux-behavior: one read of the store per paint, for all shared fields
    return inst


def from_address(inst: Any) -> list[str]:
    """Which inputs of this page come from its address. An action has none, so it cannot paint the page."""
    meta = None if hasattr(inst, "_SEAMS") else getattr(type(inst).render, "__ux_meta__", None)
    return [name for name in getattr(inst, "_ux_from_url", ()) if meta and (meta.var_kw or name in meta.names)]


def _with_id(inst: Any, node: Any) -> Any:
    """An update finds a component by its id, so the outer tag has one. What is in it does not count: it may be a visitor's."""
    if type(inst)._ux_live and isinstance(node, _dom_tag) and type(node).__name__ != "html":
        if "id" not in node.attributes:
            node["id"] = inst.id
    return node


def _refuse_unseen_function(inst: Any, given: dict) -> None:
    """A check or an ``on_change`` for one paint only: the page would follow it, and the action skip it."""
    shared = vars(inst)["_ux_shared"]

    def told_apart(fn: Any) -> Any:
        """``self.check`` is a new object at each access, and in a paint it belongs to the copy."""
        if not hasattr(fn, "__func__"):
            return fn
        return fn.__func__, shared if fn.__self__ is inst else fn.__self__

    for name, value in given.items():
        if not callable(value) or isinstance(value, _dom_tag):
            continue
        known = inspect.getattr_static(type(inst), name, None)
        if not isinstance(known, _Input):
            continue
        seen = vars(shared).get("_ux_kwargs", {}).get(name, known.default)
        if told_apart(value) != told_apart(seen):
            cls = type(inst).__name__
            raise TypeError(
                f"{cls}: render({name}=...) got a function that the actions of {cls} do not see. They read self.{name}. "
                f"Give it to the constructor, {cls}({name}=...), or make it the default of {name} in the render of {cls}"
            )


def _run(fn: Any, meta: _RenderMeta, inst: Any, args: tuple, kwargs: dict) -> Any:
    """``fn`` on the copy of this paint. In it ``self.items`` is ``items``, also for a method that ``fn`` calls."""
    if not meta.simple:
        return fn(inst, *args, **kwargs)
    d = vars(inst)
    given = {**dict(zip(meta.positional, args)), **kwargs}
    if type(inst)._ux_live:
        _refuse_unseen_function(inst, given)
    own = {name: _own_tags(meta.defaults[name], lists=True) for name in meta.copied if name not in given}
    given, kwargs = {**given, **own}, {**kwargs, **own}
    before = d.get("_ux_kwargs", {})
    d["_ux_kwargs"] = {**before, **meta.defaults, **given}
    try:
        return fn(inst, *args, **kwargs)
    finally:
        d["_ux_kwargs"] = before


def _bind_render(fn):
    """Wrap a subclass ``render`` so stored params replay once and gaps become placeholders.

    The outermost ``render`` runs on a copy of the instance.
    """
    meta = _RenderMeta(fn)
    if len(meta.sig.parameters) <= 1:

        @functools.wraps(fn)
        def render(self):
            if self.__dict__.get("_ux_in_render"):
                return fn(self)
            if (closed := closed_tag(found := _registered(self))) is not None:
                return closed
            with _paint(found) as inst:
                return _with_id(inst, fn(inst))

        render.__ux_render__ = fn
        return render
    required = meta.required

    @functools.wraps(fn)
    def render(self, *args, **kwargs):
        d = self.__dict__
        if not d.get("_ux_in_render"):
            if (found := _registered(self)) is not self:
                return found.render(*args, **kwargs)
            if (closed := closed_tag(self)) is not None:
                return closed
            for name in from_address(self):
                if name not in {*kwargs, *meta.positional[: len(args)]}:
                    raise RuntimeError(
                        f"{type(self).__name__}: {name} comes from the address of the page, and an update after an "
                        f"action has no address. Put what the action changes into a component of its own"
                    )
        stored = d.get("_ux_kwargs")
        if stored is None and "_ux_args" not in d:
            # Hot path: nothing bound on this instance, so nothing to replay.
            if required and not args:
                missing = [n for n in required if n not in kwargs]
                if missing:
                    from ux_compose.placeholder import render_missing

                    return render_missing(self, missing)
            if d.get("_ux_in_render"):
                return _run(fn, meta, self, args, kwargs)
            with _paint(self) as inst:
                return _with_id(inst, _run(fn, meta, inst, args, kwargs))
        if d.get("_ux_in_render"):
            # super().render(...) inside an outer render: pass through untouched.
            return _run(fn, meta, self, args, kwargs)
        stored = _own_tags(stored, lists=True)
        if meta.simple:
            if args:
                args, kwargs = _to_kwargs(type(self), meta, args, kwargs)
            if stored:
                kwargs = {**stored, **kwargs}
            if required:
                missing = [n for n in required if n not in kwargs]
                if missing:
                    from ux_compose.placeholder import render_missing

                    return render_missing(self, missing)
        else:
            if not args:
                args = _own_tags(d.get("_ux_args", ()), lists=True)
            if stored:
                kwargs = {**stored, **kwargs}
            if required:
                got = meta.sig.bind_partial(self, *args, **kwargs).arguments
                missing = [n for n in required if n not in got]
                if missing:
                    from ux_compose.placeholder import render_missing

                    return render_missing(self, missing)
        with _paint(self) as inst:
            return _with_id(inst, _run(fn, meta, inst, args, kwargs))

    render.__ux_render__ = fn
    render.__ux_meta__ = meta
    return render


def _mro_collision_msg(cls: type, base: type) -> str:
    return (
        f"{cls.__qualname__} must not inherit {base.__module__}.{base.__name__}. "
        "render() returns ux-dom tags; the live unit is Behavior. "
        "A shared MRO collides with tree verbs (add/remove/get/clear) now or later."
    )


__all__ = ["Component", "Content", "MorphState", "RefState", "ValidationError", "action"]
