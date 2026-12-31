"""Live Cap mint + Intent submit.

Isolation door only — product code never imports ux_channel. Authors reach
this through App.mint_cap / App.submit_intent (thin wrap) or this module.

Cap Law: Channel verifies the Cap at the edge; Behavior.dispatch after attach
is Host-internal (specialist contract — do not change Behavior).
"""

from __future__ import annotations

import asyncio
import gc
import json
import re
from annotationlib import Format
from collections.abc import Iterator
from contextvars import ContextVar
from copy import copy
from dataclasses import replace
from inspect import Parameter, iscoroutinefunction, signature
from types import MethodType
from typing import Any, Mapping, Optional
from weakref import WeakSet

from ux_behavior import ValidationError
from ux_behavior.fields import Field
from ux_behavior.validate import action_signature, bind_action_args

from ux_compose.component import _app, SignInNeeded, closed_here, closed_tag, from_address, painting_for, sign_in_at
from ux_compose.dom import html_text
from ux_compose.helpers import _require_control_arg_names, update_with
from ux_compose.visitor import (
    _ANON,
    _load,
    Refused,
    UserId,
    current_page,
    current_peer,
    current_subject,
    current_user,
    showing,
)

_CHANNELS: WeakSet[Any] = WeakSet()  # of the apps in this process
_INTENT: ContextVar[Any] = ContextVar("ux_compose_intent", default=None)  # the call that runs


def register_live_channel(channel: Any) -> None:
    """Set from ``App.use_channel``. ``None`` forgets them all: then ``bind`` signs nothing."""
    if channel is None:
        _CHANNELS.clear()
    else:
        _CHANNELS.add(channel)


def forget_channel(channel: Any) -> None:
    """Its app takes another one."""
    _CHANNELS.discard(channel)


def live_channel(behavior: Any = None) -> Any:
    """The Channel that signs a button: of the app of *behavior*, or of the page or action that runs here. Outside of
    one it is that of the only app."""
    behavior = _app.get() if behavior is None else behavior
    if behavior is not None:
        return behavior._wire
    if len(_CHANNELS) > 1:
        gc.collect()  # an app that is gone, as in a test before this one, does not count
    channels = list(_CHANNELS)
    if len(channels) > 1:
        raise LookupError(f"outside of a page and an action, and {len(channels)} apps are in this process")
    return channels[0] if channels else None


def _hyphenate_keys(mapping: Mapping[str, Any]) -> dict[str, str]:
    return {str(k).replace("_", "-"): str(v) for k, v in mapping.items()}


def _cap_token(raw: Mapping[str, Any]) -> str:
    return str(raw.get("data-channel-cap") or "").strip()


def _as_attr_map(result: Any) -> dict[str, str]:
    if result is None:
        return {}
    if isinstance(result, Mapping):
        return _hyphenate_keys(result)
    as_dict = getattr(result, "as_dict", None)
    if callable(as_dict):
        raw = as_dict()
        if isinstance(raw, Mapping):
            return _hyphenate_keys(raw)
    as_ux = getattr(result, "as_ux_dom", None)
    if callable(as_ux):
        raw = as_ux()
        if isinstance(raw, Mapping):
            return _hyphenate_keys(raw)
    return {}


def _signed_page() -> dict[str, str]:
    """What a Cap says about its page: where a form that the browser posts itself goes back to."""
    page = current_page()
    if page is None:
        return {}
    page.has_caps = True
    return {"page": page.address} if page.address else {}


def _call_control(
    control_fn: Any, action: str, args: Mapping[str, Any], bind: Mapping[str, Any]
) -> Any:
    payload = dict(args)
    try:
        return control_fn(action, trust=payload if payload else None, **bind)
    except TypeError:
        pass
    try:
        return control_fn(action, **bind, **payload)
    except TypeError:
        return control_fn(action, **bind)


def control_attrs(channel: Any, action: str, /, **args: Any) -> dict[str, str]:
    """Mint Channel control attrs for *action*; merge progressive data-ux-*.

    Isolation door: duck-type ``channel.control(action, …).as_dict()``
    (underscore keys become hyphen). If ``control`` is absent, duck-type
    ``channel.mint``. Never re-implements Cap crypto.

    The Cap is bound to the request's visitor (``sub=``), so only that
    visitor can spend it. Outside a request the Cap names no subject.
    """
    subject = current_subject()
    bind: dict[str, Any] = {"sub": subject} if subject else {}
    page = _signed_page()
    _require_control_arg_names(args)
    if channel is None:
        raise RuntimeError(
            "control_attrs requires a live Channel. Call App.use_channel() first "
            "(Level 2). Offline Level 1 has no Caps to mint."
        )
    raw: dict[str, str] = {}
    control_fn = getattr(channel, "control", None)
    if callable(control_fn):
        try:
            with_page = {**bind, "cap_extra": page} if page else bind
            raw = _as_attr_map(_call_control(control_fn, str(action), args, with_page))
        except Exception:
            raw = {}
    if not _cap_token(raw):
        mint_fn = getattr(channel, "mint", None)
        if callable(mint_fn):
            with_page = {**bind, "extra": page} if page else bind
            token = str(mint_fn(str(action), dict(args), **with_page) or "").strip()
            if token:
                raw.setdefault("data-channel-action", str(action))
                raw["data-channel-cap"] = token
                if args and "data-channel-args" not in raw:
                    raw["data-channel-args"] = json.dumps(
                        {k: str(v) for k, v in args.items()},
                        separators=(",", ":"),
                        ensure_ascii=True,
                    )
        elif not raw:
            raise TypeError(
                "channel has no control() or mint() — pass the Channel from use_channel()"
            )
    if not _cap_token(raw):
        raise RuntimeError(
            f"control_attrs failed to mint a Cap for {action!r}. "
            "Channel is live — refusing empty Cap (Cap Host would toast missing capability)."
        )
    raw.setdefault("data-ux-action", str(action))
    raw.setdefault("data-channel-action", str(action))
    for k, v in args.items():
        raw.setdefault(f"data-ux-arg-{k}", str(v))
    return raw


def mint_cap(
    channel: Any,
    action: str,
    args: Optional[Mapping[str, Any]] = None,
    **kwargs: Any,
) -> str:
    """Mint a real Channel Cap for *action*. Isolation door.

    Keyword args pass through to Channel.mint (``once=``, ``sub=``, …).
    Default is ``once=False`` (reusable). ``once=True`` is single-use at
    the Cap Host — compose does not own the once store. Inside a request
    the Cap is bound to its visitor unless ``sub=`` is given, as in
    ``control_attrs``.
    """
    subject = current_subject()
    if subject and "sub" not in kwargs:
        kwargs["sub"] = subject
    if page := _signed_page():
        kwargs["extra"] = {**page, **(kwargs.get("extra") or {})}
    if channel is None:
        raise RuntimeError(
            "mint_cap requires a live Channel. Call App.use_channel() first "
            "(Level 2). Offline Level 1 has no Caps to mint."
        )
    mint = getattr(channel, "mint", None)
    if not callable(mint):
        raise TypeError("channel has no mint() — pass the Channel from use_channel()")
    return mint(action, dict(args or {}), **kwargs)


def principal_for(subject: Optional[str], user: Optional[UserId] = None) -> Any:
    """The Channel principal of a visitor, or None without one.

    The id is one sign-in; the ``user_id`` claim says whose, for the audit log.
    An anonymous visitor is a ``guest``: every page opened without a cookie
    gives a new id, so Channel must not give each id a rate limit of its own.
    """
    from ux_channel import Principal  # Isolation: only wire/

    if not subject:
        return None
    claims = {} if user is None else {"user_id": user}
    return Principal(id=subject, guest=subject.startswith(_ANON), claims=claims)


def _visitor() -> dict:
    """``principal=`` and ``client=`` for an in-process dispatch: this request's visitor.

    In-process there is no request for ``auth_resolver``; without this a Cap
    bound to the visitor (``mint_cap`` inside a request) would be refused.
    ``client`` is always given: without it the call would have no rate limit.
    """
    from ux_channel.security import client_ip_from_scope  # Isolation: only wire/

    peer = current_peer()
    return {
        "principal": principal_for(current_subject(), current_user()),
        "client": client_ip_from_scope({"client": peer}) if peer else None,
    }


_HTML_OPS = frozenset({"morph", "swap"})
_PLAIN_ID = re.compile(r"-?[^\W\d][\w-]*")


def id_target(id: str) -> str:
    """The selector of the element with this id: ``#id``, where CSS reads all of it as the id."""
    if _PLAIN_ID.fullmatch(id):
        return f"#{id}"
    from ux_channel.protocol.targets import having  # Isolation: only wire/

    return having("id", id)


def _wire_html(html: Any, sink: str) -> str:
    """HTML for the client, under the HTML sink contract (``html_text``)."""
    return str(html_text(html, sink=sink))


def _wire_plan(node: Any) -> Any:
    """Copy of a motion plan whose ``html`` fields follow the contract."""
    if isinstance(node, Mapping):
        out = {key: _wire_plan(value) for key, value in node.items()}
        if node.get("html") is not None:
            out["html"] = _wire_html(node["html"], "motion enter html")
        return out
    if isinstance(node, (list, tuple)):
        return [_wire_plan(item) for item in node]
    return node


def _wire_dict(op: Mapping) -> dict:
    out = dict(op)
    if out.get("op") in _HTML_OPS and "html" in out:
        out["html"] = _wire_html(out["html"], f"{out['op']} op html")
    if "plan" in out:
        out["plan"] = _wire_plan(out["plan"])
    return out


def _targets(node: Any) -> Iterator[str]:
    """Each place that an op names, also in a motion plan and in the ops that ``seq`` or a timer holds."""
    if isinstance(node, Mapping):
        yield str(node.get("target", ""))
        if "op" in node:  # a bridge op has the id alone; an id in its data is a row
            yield str(node.get("id", ""))
        node = list(node.values())
    if isinstance(node, (list, tuple)):
        for item in node:
            yield from _targets(item)


def _without_closed(ops: list[dict]) -> list[dict]:
    """Every op of an action goes through here. One for a component that this visitor has to sign in for becomes
    the empty tag, whatever it carries: HTML, a text, the props of a chart."""
    closed = closed_here()
    if not closed:
        return ops
    out: list[dict] = []
    for op in ops:
        names = [*_targets(op)]
        for id, part in closed.items():
            # "#desk .rows" too, but not "#desk-2"
            at = re.compile(rf"#{re.escape(id)}(?![\w-])|\[id[~|^$*]?=[\"']?{re.escape(id)}[\"']?\]")
            if any(name == id or at.search(name) for name in names):
                op = {"op": "morph", "target": id_target(id), "html": str(closed_tag(part))}
                if op not in out:
                    out.append(op)
                break
        else:
            out.append(op)
    return out


def ops_to_wire(ops: Any) -> list[dict]:
    """Project Behavior Op objects to Channel wire-shape dicts.

    Every HTML field the client inserts (morph / swap ``html``, motion
    ``enter`` ``html``) follows the HTML sink contract
    (``ux_compose.dom.html_text``): ``str`` / ``bytes`` → ux-dom
    ``sanitize_html``; ``__html__`` / a ux-dom tree → as written; any other
    type → ``TypeError``.
    """
    out: list[dict] = []
    if not ops:
        return out
    seq = ops if isinstance(ops, (list, tuple)) else [ops]
    for o in seq:
        if o is None:
            continue
        if isinstance(o, dict) and "op" in o:
            out.append(_wire_dict(o))
            continue
        ns = str(getattr(o, "ns", "") or "")
        name = str(getattr(o, "name", "") or "")
        payload = dict(getattr(o, "payload", None) or {})
        fq = f"{ns}.{name}" if ns else name
        if name == "morph" or fq.endswith(".morph"):
            html = payload.get("patch") if payload.get("patch") is not None else payload.get("html", "")
            target = str(payload.get("target") or "")
            if target and not target.startswith(("#", "[")):
                target = id_target(target)
            out.append({"op": "morph", "target": target, "html": _wire_html(html, "morph html")})
        elif name in ("append", "notify", "toast") or ns in ("log", "notify"):
            out.append(
                {
                    "op": "toast",
                    "message": str(payload.get("message", "")),
                    "level": str(payload.get("level", "info")),
                }
            )
        elif fq == "ui.focus":
            target = str(payload.get("target") or "")
            target = target if target.startswith(("#", "[")) else id_target(target)
            out.append({"op": "focus", "target": target, "select": bool(payload.get("select"))})
        elif fq == "ui.theme":
            out.append({"op": "set_attr", "target": "html", "attrs": {"data-theme": payload.get("name") or None}})
        elif fq == "nav.push":
            href = str(payload.get("href") or "")
            out.append({"op": "navigate", "href": href} if href else {"op": "reload"})
        elif name == "play" or ns == "transition":
            out.append({"op": "transition.play", "plan": _wire_plan(payload.get("plan", payload))})
        else:
            d = {"op": fq or "custom"}
            d.update(payload)
            out.append(_wire_dict(d))
    return _without_closed(out)


def submit_intent(
    channel: Any,
    action: str,
    *,
    cap: Optional[str] = None,
    mint: bool = False,
    args: Optional[Mapping[str, Any]] = None,
    **kwargs: Any,
) -> Any:
    """Dispatch an Intent on Channel.registry.

    *mint=True* mints a real Cap first (Host path). Pass ``once=True``
    through to mint when the Cap should be single-use (default ``once=False``).
    *cap=* supplies an already-minted token.
    Missing Cap with require_cap=True → Result.ok is False (Cap Law).
    """
    if channel is None:
        raise RuntimeError(
            "submit_intent requires a live Channel. Call App.use_channel() first."
        )
    from ux_channel import Intent  # Isolation: only wire/

    payload = dict(args or {})
    token = cap
    mint_kw = {
        k: kwargs.pop(k)
        for k in ("once", "jti", "sub", "scopes", "extra")
        if k in kwargs
    }
    if token is None and mint:
        token = mint_cap(channel, action, payload, **mint_kw)
    intent = Intent(action=action, args=payload, cap=token)
    registry = getattr(channel, "registry", None)
    if registry is None or not hasattr(registry, "dispatch"):
        raise TypeError("channel has no registry.dispatch")
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return registry.dispatch(intent, **_visitor())
    raise RuntimeError(
        "submit_intent() called from a running event loop; "
        "use await async_submit_intent(...) instead"
    )


async def async_submit_intent(
    channel: Any,
    action: str,
    *,
    cap: Optional[str] = None,
    mint: bool = False,
    args: Optional[Mapping[str, Any]] = None,
    **kwargs: Any,
) -> Any:
    """Async Intent dispatch for ASGI handlers."""
    if channel is None:
        raise RuntimeError(
            "submit_intent requires a live Channel. Call App.use_channel() first."
        )
    from ux_channel import Intent  # Isolation: only wire/

    payload = dict(args or {})
    token = cap
    mint_kw = {
        k: kwargs.pop(k)
        for k in ("once", "jti", "sub", "scopes", "extra")
        if k in kwargs
    }
    if token is None and mint:
        token = mint_cap(channel, action, payload, **mint_kw)
    intent = Intent(action=action, args=payload, cap=token)
    registry = getattr(channel, "registry", None)
    if registry is None:
        raise TypeError("channel has no registry")
    adisp = getattr(registry, "async_dispatch", None)
    if not callable(adisp):
        return registry.dispatch(intent, **_visitor())
    return await adisp(intent, **_visitor())


def _note_intent(intent: Any, _args: Any) -> None:
    _INTENT.set(intent)


def _login_first(behavior: Any, intent: Any, _args: Any) -> Any:
    """Who may call comes before what they sent: Channel asks this before it reads the values."""
    from ux_channel import Result  # Isolation: only wire/

    to = sign_in_at(behavior.components().get(intent.action.rpartition(".")[0]))
    return None if to is None else Result.success(*ops_to_wire([_load(to)]))


def _bridge_handler(behavior: Any, name: str) -> Any:
    """The Channel handler for one action. Channel reads the action's own signature, with the fields of
    a form in place of the form: it converts the arguments and fills ``principal`` and ``ctx`` when the
    action asks for them. A ``ValidationError`` is a failed Result; its ops paint the component with the
    errors and the typed text in its form."""
    from ux_channel import ActionError  # Isolation: only wire/

    component_id, method = name.rsplit(".", 1)
    component = behavior.get(component_id)
    action = MethodType(getattr(component, method).__func__, component)
    sig = action_signature(action)
    # Not `*args` or `**args`: those are no parameter called `args`.
    named = {p.name for p in sig.parameters.values() if p.kind not in (Parameter.VAR_POSITIONAL, Parameter.VAR_KEYWORD)}

    def _posted(kw: dict[str, Any]) -> dict[str, Any]:
        # Channel adds the principal unasked; ux-behavior would unpack "args" over the checked arguments.
        return {k: v for k, v in kw.items() if k in named or k not in ("principal", "args")}

    def _refused(intent: Any, exc: ValidationError) -> ActionError:
        fields = {field: [text] for field, text in exc.fields.items()}
        now = behavior.get(component_id)  # build() puts another object in its place after this was made
        with showing(Refused(name, dict(intent.args), exc.message, fields, dict(intent.form or {}))):
            ops = [] if from_address(now) else ops_to_wire(update_with(now))
        return ActionError("validation", exc.message, ops_list=ops, fields=fields)

    def _check(bound: dict[str, Any]) -> None:
        # Channel asks before it spends a once-Cap: a call that cannot run spends none.
        try:
            bind_action_args(action, _posted(bound))
        except ValidationError as exc:
            # The visitor reads a sentence. Why it was refused is only here, as ux-behavior never gets this call.
            said = f"{name}: {exc.detail or exc.message}"
            behavior.diagnostics.warn("VALIDATION_FAILED", said, action=name, fields=dict(exc.fields))
            raise _refused(_INTENT.get(), exc) from exc

    if iscoroutinefunction(action):
        async def _handler(**kw: Any) -> list[dict]:
            intent = _INTENT.get()  # now: the action may send another one
            try:
                with painting_for(behavior):
                    return ops_to_wire(await behavior.async_dispatch_verified(name, _posted(kw)))
            except SignInNeeded as exc:  # an action that this one called
                return ops_to_wire([_load(exc.to)])
            except ValidationError as exc:
                raise _refused(intent, exc) from exc
    else:
        def _handler(**kw: Any) -> list[dict]:
            intent = _INTENT.get()  # now: the action may send another one
            try:
                with painting_for(behavior):
                    return ops_to_wire(behavior.dispatch_verified(name, _posted(kw)))
            except SignInNeeded as exc:  # an action that this one called
                return ops_to_wire([_load(exc.to)])
            except ValidationError as exc:
                raise _refused(intent, exc) from exc

    params = list(sig.parameters.values())
    if not any(param.kind is Parameter.VAR_KEYWORD for param in params):
        # An unknown field reaches ux-behavior, which refuses it.
        params.append(Parameter("_unknown", Parameter.VAR_KEYWORD))
    _handler.__signature__ = sig.replace(parameters=params)  # type: ignore[attr-defined]
    _handler._precheck = (_handler, _check)  # type: ignore[attr-defined]
    _handler.__wrapped__ = action  # type: ignore[attr-defined]  # its module resolves the annotations
    _handler._ux_owner = _Owner(behavior, component)  # type: ignore[attr-defined]
    return _handler


class _Owner:
    """``(component, per_visitor)`` for Channel, which runs the actions of one component one after the other.

    ``per_visitor``: each visitor has a line of their own, if every field is kept for each visitor. One line for
    all where a field is ``shared=True`` or in a store of the app: ux-compose cannot know how that one keeps it.
    Asked at each click, because ``state.use`` can come after the actions are registered.
    """

    def __init__(self, behavior: Any, component: Any) -> None:
        self.behavior, self.component = behavior, component

    def __iter__(self) -> Iterator[Any]:
        kept = self.behavior.state.report
        names = {name: value for cls in reversed(type(self.component).__mro__) for name, value in vars(cls).items()}
        yield self.component
        yield not any(
            fld.shared or fld.plane != "ref" and (fld.custom_backend is not None or kept[fld.plane] != "channel")
            for fld in names.values()
            if isinstance(fld, Field)
        )


class _NoState:
    """Stands in for ux-behavior while ``uploads=`` of an action runs: every read of a state raises."""

    def plane_get(self, _plane: str, inst: Any, state: Field) -> Any:
        raise TypeError(
            f"{type(inst).__name__}.{state.name} is a state, and the rule is made one time, at the start. "
            "Read an input of render instead, or check in the action"
        )

    def ref_get(self, inst: Any, state: Field) -> Any:
        self.plane_get("", inst, state)

    shared_get = ref_get


def _uploads_of(component: Any, action: Any, name: str) -> Any:
    """The rule of ``@action(uploads=...)``. A function gets the component, so an input of it can be the limit."""
    from ux_channel import Uploads  # Isolation: only wire/

    rule = getattr(action, "_ux_behavior_uploads", None)
    if rule is None:
        return None
    try:
        if callable(rule):
            stateless = copy(component)
            stateless._behavior = _NoState()
            rule = rule(stateless)
        if not isinstance(rule, Uploads):
            raise TypeError(f"needs an Uploads or a function that returns one, not {type(rule).__name__}")
        params = signature(action.__func__, annotation_format=Format.FORWARDREF).parameters
        if not rule.field:
            files = [param.name for param in params.values() if "UploadFile" in str(param.annotation)]
            if len(files) != 1:
                raise TypeError("write the name of the parameter that gets the files: Uploads(\"files\", ...)")
            rule = replace(rule, field=files[0])
        if rule.field not in params:
            raise TypeError(f"the action has no parameter {rule.field!r}")
        kind = str(params[rule.field].annotation)
        if "UploadFile" in kind and "list" not in kind.lower():  # one file comes as a list too
            raise TypeError(f"write {rule.field}: list[UploadFile], also for one file")
    except Exception as exc:
        raise TypeError(f"uploads= of @action {name!r}: {exc}") from exc
    return rule


def bridge_actions(behavior: Any, channel: Any) -> list[str]:
    """Register product @action names on Channel so Caps mint against author names.

    Channel verifies the Cap at the edge. The handler then calls
    ``dispatch_verified(name, payload)``, or its async twin for an ``async def``. Trust is that one call. A task
    started while the action runs does not inherit it. A bool does not
    grant trust. Attaching Channel does not skip the check by itself
    (ux-behavior >=0.4.0). ``@action(once=True)`` becomes Channel's policy: every
    Cap for the action works one time. ``@action(uploads=...)`` becomes Channel's rule
    for its files; without it Channel refuses every file.
    """
    from ux_channel import ActionPolicy  # Isolation: only wire/

    registered: list[str] = []
    if behavior is None or channel is None:
        return registered
    registry = getattr(channel, "registry", None)
    if registry is None:
        return registered
    if _note_intent not in registry.hooks.before:
        registry.before(_note_intent)
    login_first = MethodType(_login_first, behavior)
    if login_first not in registry.hooks.before:
        registry.before(login_first)
    for name in behavior.actions():
        get = getattr(registry, "get", None)
        if callable(get) and get(name) is not None:
            continue

        component_id, method = name.rsplit(".", 1)
        component = behavior.get(component_id)
        action = getattr(component, method)
        policy = ActionPolicy(once=True) if getattr(action, "_ux_behavior_once", False) else None
        uploads = _uploads_of(component, action, name)
        try:
            registry.register(name, _bridge_handler(behavior, name), policy=policy, uploads=uploads)
        except ValueError as exc:
            why = str(exc)
            if bad := re.search(r"[^A-Za-z0-9_.]", name):
                why = f"{bad[0]!r} is not allowed. Use ASCII letters, digits and _ (my_box, not my-box)"
            elif name[:1].isdigit():
                why = "the component id must not start with a digit (box_3d, not 3d_box)"
            raise ValueError(f"@action {name!r} cannot be served: {why}") from exc
        registered.append(name)
    return registered


__all__ = [
    "register_live_channel",
    "forget_channel",
    "live_channel",
    "control_attrs",
    "mint_cap",
    "submit_intent",
    "async_submit_intent",
    "bridge_actions",
    "ops_to_wire",
]
