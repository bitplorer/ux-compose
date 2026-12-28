"""Drop-in login card — MorphState presence and values, RefState errors, Cap on submit.

Show/Hide and tab switches attach live form values onto MorphState *before*
the morph, so email and name paint with ``value=``. The password is never
stored: ``submit`` authenticates with the posted value and drops it.

Who is signed in is not kept here: ``submit`` calls ``sign_in`` and ``logout``
calls ``sign_out``, and the card shows what ``current_user()`` says.

MorphState: ``mode``, ``show_password``, ``submitting``, ``error_dirty``.
MorphState (per visitor): ``email``, ``name``. RefState: field/form errors.
Caps: ``auth.login`` / ``auth.signup`` on ``submit``. Reveal and mode are public.
A11y: label ``html_for`` ↔ control ``id``; ``aria-invalid`` + ``aria-describedby``
on errors. Mode tabs ``role=tablist`` with ``{id}-tab-{mode}`` /
``{id}-p-{mode}`` ``aria-controls`` + ``tabpanel``. Inactive panel stays
in the tree with ``hidden``.

Host seam: constructor slots or a subclass. ``render(slot=...)`` is for that render only.
Accepted: (none — ``shell`` only); ``shell`` (bool; ``False`` renders only the interactive unit, no demo kicker/title/lede card).
Instance attrs win over class consts.
Style: edit the ``class_*`` Tailwind strings. No companion CSS.
"""

from __future__ import annotations

import logging
from typing import NamedTuple

from ux_compose.component import Component
from ux_compose.arrange import arrange_slots, wrap_in_card
from ux_compose import (
    MorphState,
    RefState,
    action,
    bind,
    current_user,
    notify,
    sign_in,
    sign_out,
    update_with,
    div,
    span,
    button,
    form,
    input_,
    label,
    p,
    h1,
    section,
)


logger = logging.getLogger(__name__)


class AuthDecision(NamedTuple):
    """Return value of ``Login.authenticate``."""

    ok: bool
    message: str = ""
    blocked: bool = False
    user_id: str | int = ""


def _email_ok(value: str) -> bool:
    v = (value or "").strip()
    return "@" in v and "." in v.split("@")[-1] and len(v) >= 5


def _password_ok(value: str, *, signup: bool) -> bool:
    v = value or ""
    if len(v) < 8:
        return False
    if signup and not any(c.isdigit() for c in v):
        return False
    return True


class Login(Component):
    """Sign-in / sign-up card. Copy or subclass, and write ``authenticate()``.

    Chrome and values are MorphState. Field errors are RefState. Submit
    spends ``auth.login`` / ``auth.signup``. Reveal and mode switches are
    public — they attach typed values, then morph.

    Until ``authenticate()`` is written nobody can sign in.
    """

    id = "login"
    after = ""  # the path to load after a sign-in; "" is this page again
    _SEAMS = {}

    class_card = (
        "[grid-area:card] self-center mx-auto flex w-full max-w-md flex-col rounded-3xl border "
        "border-stone-200 bg-white p-8 text-stone-900 shadow-sm"
    )
    class_head = "mb-8"
    class_title = "m-0 font-serif text-2xl font-semibold tracking-tight"
    class_lede = "mt-1.5 mb-0 text-sm leading-relaxed text-stone-500"
    class_tabs = "mb-6 grid grid-cols-2 gap-1 rounded-full bg-stone-100 p-1"
    class_tab = (
        "min-h-11 cursor-pointer rounded-full border-0 bg-transparent "
        "px-4 text-sm font-medium text-stone-500 "
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-900/15"
    )
    class_tab_on = (
        "min-h-11 cursor-pointer rounded-full border-0 bg-white "
        "px-4 text-sm font-medium text-stone-900 shadow-sm "
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-stone-900/15"
    )
    class_alert = "mb-4 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3"
    class_alert_text = "text-sm text-rose-700"
    class_form = "flex flex-col gap-4"
    class_field = "flex flex-col gap-1.5"
    class_label = "text-sm font-medium"
    class_input = (
        "w-full min-h-11 rounded-2xl border border-stone-200 bg-stone-50 "
        "px-4 py-3 text-sm text-stone-900 outline-none "
        "focus:border-stone-400 focus:bg-white focus:ring-2 "
        "focus:ring-stone-900/10"
    )
    class_input_err = (
        "w-full min-h-11 rounded-2xl border border-rose-300 bg-stone-50 "
        "px-4 py-3 text-sm text-stone-900 outline-none "
        "focus:border-rose-400 focus:bg-white focus:ring-2 "
        "focus:ring-rose-200"
    )
    class_pw_wrap = "relative"
    class_input_pw = "pr-16"
    class_reveal = (
        "absolute inset-y-1 right-1 min-h-0 cursor-pointer rounded-xl border-0 "
        "bg-transparent px-3 text-xs font-medium text-stone-500 hover:text-stone-900"
    )
    class_hint = "text-xs text-stone-400"
    class_hint_err = "text-xs text-rose-600"
    class_submit = (
        "mt-2 min-h-11 w-full cursor-pointer rounded-full border-0 "
        "bg-stone-800 px-5 py-3 text-sm font-semibold text-stone-50 "
        "hover:bg-stone-700 focus-visible:outline-none "
        "focus-visible:ring-2 focus-visible:ring-stone-900/20"
    )
    class_switch = "mt-6 mb-0 text-center text-sm text-stone-500"
    class_text_btn = (
        "min-h-0 cursor-pointer border-0 bg-transparent p-0 font-medium "
        "text-stone-900 underline underline-offset-2"
    )
    class_ok = "flex flex-col items-center text-center"
    class_mark = (
        "flex h-12 w-12 items-center justify-center rounded-full "
        "bg-emerald-50 text-xs font-semibold uppercase tracking-widest "
        "text-emerald-700"
    )
    class_out = (
        "mt-8 min-h-11 cursor-pointer rounded-full border border-stone-200 "
        "bg-white px-5 py-2.5 text-sm font-medium text-stone-900 "
        "hover:bg-stone-100"
    )

    mode = MorphState("login")
    show_password = MorphState(False)
    submitting = MorphState(False)
    error_dirty = MorphState("idle")

    email = MorphState("", validate=lambda e: str(e)[:255])  # raw, unstripped: length 255 iff cut (RFC 5321 max is 254); submit refuses it
    name = MorphState("", validate=lambda n: str(n)[:200])  # cap per-visitor store
    err_email = RefState("")
    err_password = RefState("")
    err_name = RefState("")
    err_form = RefState("")

    @staticmethod
    def Accept(user_id: str | int) -> AuthDecision:
        """``user_id`` is what ``current_user()`` gives from now on."""
        return AuthDecision(True, user_id=user_id)

    @staticmethod
    def Reject(message: str, *, blocked: bool = False) -> AuthDecision:
        return AuthDecision(False, message, blocked)

    def authenticate(self, *, email: str, password: str, name: str, signup: bool) -> AuthDecision:
        """Write this one: look the user up, check the password, ``Accept`` the user's id.

        The form of the values has been checked already. The sign-in guide
        (docs/guides/SIGN_IN.md) has a whole example.
        """
        logger.warning("%s.authenticate() is not written, so nobody can sign in", type(self).__name__)
        return self.Reject("Signing in is not set up yet.")

    def greeting(self, user_id: str | int) -> str:
        """The line under "You're in". Show the name here, once you can look it up."""
        return "You are signed in."

    def render(self, *, shell=None, **slots):
        arrange_slots(self, seams=getattr(self, '_SEAMS', {}), shell=shell, **slots)
        user = current_user()
        if user is not None:
            return self._render_success(user)
        return self._render_card()

    def _render_success(self, user):
        return wrap_in_card(self,
            div(
                span("In", className=self.class_mark),
                h1("You're in", className=self.class_title + " mt-4"),
                p(self.greeting(user), className=self.class_lede),
                button(
                    "Sign out",
                    type="button",
                    className=self.class_out,
                    **bind(self.logout),
                ),
                className=self.class_ok,
            ),
            id=self.id,
            className=self.class_card,
        )

    def _render_card(self):
        mode = str(self.mode or "login")
        is_signup = mode == "signup"
        show_pw = bool(self.show_password)
        busy = bool(self.submitting)

        title = "Create account" if is_signup else "Welcome back"
        subtitle = (
            "Join in under a minute. No spam, ever."
            if is_signup
            else "Sign in to continue to your workspace."
        )
        submit_label = (
            "Creating…" if (is_signup and busy)
            else "Signing in…" if busy
            else ("Create account" if is_signup else "Sign in")
        )

        kids = [
            div(
                h1(title, className=self.class_title),
                p(subtitle, className=self.class_lede),
                className=self.class_head,
            ),
            div(
                button(
                    "Sign in",
                    type="button",
                    id=f"{self.id}-tab-login",
                    role="tab",
                    aria_selected="false" if is_signup else "true",
                    aria_controls=f"{self.id}-p-login",
                    tabindex="0" if not is_signup else "-1",
                    className=self.class_tab_on if not is_signup else self.class_tab,
                    **bind(self.set_mode, mode="login"),
                ),
                button(
                    "Sign up",
                    type="button",
                    id=f"{self.id}-tab-signup",
                    role="tab",
                    aria_selected="true" if is_signup else "false",
                    aria_controls=f"{self.id}-p-signup",
                    tabindex="0" if is_signup else "-1",
                    className=self.class_tab_on if is_signup else self.class_tab,
                    **bind(self.set_mode, mode="signup"),
                ),
                className=self.class_tabs,
                role="tablist",
                aria_label="Account mode",
            ),
        ]

        form_err = str(self.err_form or "")
        if form_err:
            kids.append(div(
                span(form_err, className=self.class_alert_text),
                className=self.class_alert,
                role="alert",
            ))

        fields = []
        if is_signup:
            fields.append(self._field(
                "name", "Full name", "text",
                str(self.name or ""), str(self.err_name or ""),
                placeholder="Ada Lovelace", autocomplete="name",
            ))
        fields.append(self._field(
            "email", "Email", "email",
            str(self.email or ""), str(self.err_email or ""),
            placeholder="you@company.com", autocomplete="email",
        ))
        fields.append(self._password_field(
            "", str(self.err_password or ""),
            show_pw,
        ))

        form_tree = form(
            *fields,
            button(
                submit_label,
                type="submit",
                className=self.class_submit,
                **bind(self.submit),
            ),
            id=f"{self.id}-form",
            method="post",
            className=self.class_form,
        )
        active_mode = "signup" if is_signup else "login"
        for mode in ("login", "signup"):
            on = mode == active_mode
            panel_attrs = {
                "id": f"{self.id}-p-{mode}",
                "role": "tabpanel",
                "aria_labelledby": f"{self.id}-tab-{mode}",
                "tabindex": "0" if on else "-1",
            }
            if not on:
                panel_attrs["hidden"] = True
            kids.append(section(form_tree, **panel_attrs) if on else section(**panel_attrs))

        if is_signup:
            kids.append(p(
                "Already have an account? ",
                button(
                    "Sign in",
                    type="button",
                    className=self.class_text_btn,
                    **bind(self.set_mode, mode="login"),
                ),
                className=self.class_switch,
            ))
        else:
            kids.append(p(
                "New here? ",
                button(
                    "Create an account",
                    type="button",
                    className=self.class_text_btn,
                    **bind(self.set_mode, mode="signup"),
                ),
                className=self.class_switch,
            ))

        return div(*kids, id=self.id, className=self.class_card)

    def _field(self, name, caption, input_type, value, error, *, placeholder="", autocomplete="off"):
        fid = f"login-{name}"
        err_id = f"{fid}-err"
        kids = [
            label(caption, className=self.class_label, html_for=fid),
            input_(
                type=input_type,
                name=name,
                id=fid,
                value=value,
                placeholder=placeholder,
                autocomplete=autocomplete,
                className=self.class_input_err if error else self.class_input,
                aria_invalid="true" if error else "false",
                **({"aria_describedby": err_id} if error else {}),
                **bind(self.set_field, field=name),
            ),
        ]
        if error:
            kids.append(span(error, id=err_id, className=self.class_hint_err, role="alert"))
        return div(*kids, className=self.class_field)

    def _password_field(self, value, error, show):
        inp = (
            f"{self.class_input_err} {self.class_input_pw}"
            if error
            else f"{self.class_input} {self.class_input_pw}"
        )
        kids = [
            label("Password", className=self.class_label, html_for="login-password"),
            div(
                input_(
                    type="text" if show else "password",
                    name="password",
                    id="login-password",
                    value=value,
                    placeholder="At least 8 characters",
                    autocomplete="current-password",
                    data_ux_keep_value="1",
                    className=inp,
                    aria_invalid="true" if error else "false",
                    **({"aria_describedby": "login-password-err"} if error else {}),
                    **bind(self.set_field, field="password"),
                ),
                button(
                    "Hide" if show else "Show",
                    type="button",
                    className=self.class_reveal,
                    **bind(self.toggle_password),
                ),
                className=self.class_pw_wrap,
            ),
        ]
        if error:
            kids.append(span(error, id="login-password-err", className=self.class_hint_err, role="alert"))
        if str(self.mode or "") == "signup" and not error:
            kids.append(span(
                "Use 8+ characters with at least one number.",
                className=self.class_hint,
            ))
        return div(*kids, className=self.class_field)

    def _mark_error_dirty(self):
        self.error_dirty = "b" if self.error_dirty == "a" else "a"

    def _clear_errors(self):
        self.err_email = self.err_password = self.err_name = self.err_form = ""

    def _take_fields(self, email: str = "", name: str = ""):
        """Attach live form values onto MorphState before a morph. Never the password."""
        if email:
            self.email = str(email)
        if name:
            self.name = str(name)

    @action(caps=())
    def set_mode(self, mode: str = "login", email: str = "", password: str = "", name: str = ""):
        self._take_fields(email=email, name=name)
        self.mode = mode if mode in ("login", "signup") else "login"
        self._clear_errors()
        self.submitting = False
        return update_with(self)

    @action(caps=())
    def toggle_password(self, email: str = "", password: str = "", name: str = ""):
        self._take_fields(email=email, name=name)
        self.show_password = not bool(self.show_password)
        return update_with(self)

    @action(caps=())
    def set_field(
        self, field: str = "", value: str = "", email: str = "", password: str = "", name: str = ""
    ):
        # The browser posts the whole form under the inputs' own names. The
        # password is accepted and discarded here: it is never stored.
        del password
        raw = str(value or {"email": email, "name": name}.get(field, "") or "")
        if field == "email":
            self.email, self.err_email = raw, ""
        elif field == "password":
            self.err_password = ""  # the password is never stored
        elif field == "name":
            self.name, self.err_name = raw, ""
        else:
            return None
        self.err_form = ""
        return update_with(self)

    @action(caps=("auth.login", "auth.signup"))
    def submit(
        self,
        email: str = "",
        password: str = "",
        name: str = "",
    ):
        self._take_fields(email=email, name=name)
        self._clear_errors()
        is_signup = str(self.mode or "login") == "signup"
        email = str(self.email or "").strip()
        password = str(password or "")  # this request's value only; never stored
        name = str(self.name or "").strip()

        ok = True
        if is_signup and len(name) < 2:
            self.err_name = "Enter your full name."
            ok = False
        if len(str(self.email or "")) > 254 or not _email_ok(email):
            self.err_email = "Enter a valid email address."
            ok = False
        if not password:
            # Only a missing password. Whitespace keeps its bytes.
            self.err_password = "Enter your password."
            ok = False
        elif not _password_ok(password, signup=is_signup):
            self.err_password = (
                "Use 8+ characters with at least one number."
                if is_signup else "Password must be at least 8 characters."
            )
            ok = False

        if not ok:
            self._mark_error_dirty()
            return update_with(self, extra_ops=[notify("Check the highlighted fields")])

        decision = self.authenticate(
            email=email, password=password, name=name, signup=is_signup,
        )
        if not decision.ok:
            self.err_form = decision.message or "Sign-in was refused."
            self._mark_error_dirty()
            return update_with(
                self,
                extra_ops=[notify("Sign-in blocked" if decision.blocked else decision.message)],
            )

        return sign_in(decision.user_id, to=self.after)

    @action(caps=("auth.logout",))
    def logout(self):
        return sign_out()
