"""``uxcompose serve`` — mode argv. Clocks start in ``serve_dev.py``.

Frozen modes: ``dev`` / ``prod`` / ``restart-channel``.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import socket
import sys


def _missing_serve_dev_extras() -> list[str]:
    """Packages origin needs. Missing → fail closed, no second architecture."""
    missing: list[str] = []
    # Windows: watchfiles reloads the ui worker (serve_dev.ui_command).
    extra = ("watchfiles",) if sys.platform == "win32" else ()
    for name in ("httpx", "starlette", "websockets", *extra):
        try:
            __import__(name)
        except ImportError:
            missing.append(name)
    return missing


_SERVE_MODES = {
    "dev": "dev",
    "prod": "prod",
    "restart-channel": "restart-channel",
}


def _there(module: str) -> bool:
    """Can uvicorn import this from the folder we are in? Nothing is imported here."""
    sys.path.insert(0, os.getcwd())
    try:
        return importlib.util.find_spec(module.partition(".")[0]) is not None
    finally:
        sys.path.pop(0)


def _serve_help() -> None:
    print("uxcompose serve needs a mode — clocks are not flags")
    print("")
    print("  uxcompose serve dev  [app:asgi] [--host 127.0.0.1] [--port 8080]")
    print("                      [--reload-dir PATH ...] [--tunnel none|ngrok|cloudflare]")
    print("                      [--allow-host NAME ...] [--log quiet|info|debug]")
    print("  uxcompose serve prod [app:asgi] [--host 0.0.0.0] [--port 8080]")
    print("  uxcompose serve restart-channel [--fresh]")
    print("")
    print("  dev              origin + ui worker + channel worker + CSS watch")
    print("  prod             clocks hard off (local prod-like run; deploy still uses uvicorn)")
    print("  restart-channel  one-shot: a new Channel worker in a running serve dev")


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        _serve_help()
        return 0 if argv else 2
    raw = argv[0].lower()
    if raw not in _SERVE_MODES:
        print(
            f"unknown serve mode {argv[0]!r} — use 'dev', 'prod', or 'restart-channel'",
            file=sys.stderr,
        )
        _serve_help()
        return 2
    mode = _SERVE_MODES[raw]
    rest = argv[1:]

    if mode == "restart-channel":
        if rest and rest[0] in ("-h", "--help"):
            print("uxcompose serve restart-channel [--fresh]")
            print("  one-shot: a new Channel worker for a running serve dev in this directory")
            print("  ends open calls and streams; the stored state stays, --fresh clears it")
            return 0
        if rest not in ([], ["--fresh"]):
            print(
                "serve restart-channel does not accept "
                + " ".join(rest)
                + " — it is a one-shot action, not a flag",
                file=sys.stderr,
            )
            return 2
        from ux_compose.cli.serve_restart import restart_channel

        return restart_channel(fresh=bool(rest))

    p = argparse.ArgumentParser(prog=f"uxcompose serve {mode}", add_help=True)
    p.add_argument("app", nargs="?", default="app:asgi")
    # Dev mode shows errors and trace pages: only this machine, unless asked.
    p.add_argument("--host", default="127.0.0.1" if mode == "dev" else "0.0.0.0")
    p.add_argument("--port", type=int, default=8080)
    if mode == "dev":
        p.add_argument(
            "--reload-dir",
            action="append",
            default=None,
            dest="reload_dir",
            help="uvicorn reload dir (repeatable; default .)",
        )
        p.add_argument(
            "--tunnel",
            default="none",
            help="Public tunnel after health green: none|ngrok|cloudflare",
        )
        p.add_argument("--tunnel-token", default=None)
        p.add_argument(
            "--allow-host",
            action="append",
            default=[],
            metavar="NAME",
            help="also answer for this host name (repeatable); IP addresses, localhost, --host and --tunnel need none",
        )
        p.add_argument(
            "--log",
            choices=("quiet", "info", "debug"),
            default="info",
            help="quiet: errors and warnings; info: also each request and action; debug: also the whole tracebacks",
        )
        p.add_argument("--health-path", default="/")
        p.add_argument("--health-timeout", type=float, default=30.0)
    args, unknown = p.parse_known_args(rest)
    if unknown:
        print(
            f"uxcompose serve {mode} does not accept {' '.join(unknown)}",
            file=sys.stderr,
        )
        if mode == "prod":
            print("clocks live on 'serve dev', not flags on prod", file=sys.stderr)
        return 2

    from ux_compose.doctor import stdlib_shadows

    if shadow := stdlib_shadows(os.getcwd()):
        print(shadow, file=sys.stderr)
        return 2

    tunnel_value = getattr(args, "tunnel", "none")
    tunnel_token = getattr(args, "tunnel_token", None)
    health_path = getattr(args, "health_path", "/")
    health_timeout = getattr(args, "health_timeout", 30.0)
    reload_dirs = list(getattr(args, "reload_dir", None) or [])
    if not reload_dirs:
        reload_dirs = ["."]  # with every folder below it

    try:
        import uvicorn
    except ImportError:
        print("uvicorn required: pip install uvicorn", file=sys.stderr)
        return 1

    module = args.app.partition(":")[0]
    if not (_there(module) or module in sys.modules):
        print(
            f"serve {mode}: there is no {module.partition('.')[0]}.py in {os.getcwd()}. "
            "Run this in the folder of your app; `uxcompose create-app myapp` makes one",
            file=sys.stderr,
        )
        return 2

    from ux_compose.doctor import port_problem

    try:
        problem = port_problem(args.host.strip("[]"), args.port)
    except socket.gaierror:  # a name with only an IPv6 address: uvicorn answers
        problem = None
    if problem:
        print(f"serve {mode}: port {args.port} is {problem}. Stop what uses it, or take another --port", file=sys.stderr)
        return 1

    from ux_compose.cli.tunnel import browse_host, parse_provider

    try:
        provider = parse_provider(tunnel_value)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    # The URL to open: 0.0.0.0 is a bind address, not one a browser can use.
    browse = browse_host(args.host)

    if mode == "dev":
        missing = _missing_serve_dev_extras()
        if missing:
            print(
                "serve dev needs "
                + ", ".join(missing)
                + ' — from the clone: pip install -e ".[serve]"',
                file=sys.stderr,
            )
            return 1
        from ux_compose.cli.serve_dev import run as run_serve_dev

        print(
            f"uxcompose serve dev {args.app} http://{browse}:{args.port} "
            f"origin+ui+channel css_watch=on tunnel={provider}"
        )
        return run_serve_dev(
            app_ref=args.app,
            host=args.host,
            port=args.port,
            reload_dirs=reload_dirs,
            css_watch=True,
            tunnel=tunnel_value,
            tunnel_token=tunnel_token,
            health_path=health_path,
            health_timeout=health_timeout,
            allow_hosts=args.allow_host,
            log=args.log,
        )

    from ux_compose.doctor import secret_readiness

    missing = secret_readiness()
    if missing:
        print(missing, file=sys.stderr)
        return 2
    print(
        f"uxcompose serve prod {args.app} http://{browse}:{args.port} "
        f"clocks=off"
    )
    # The uvicorn CLI defaults to --app-dir "."; uvicorn.run does not, and a
    # console script never has the cwd on sys.path.
    # reset_contextvars: without it a request can start with the ContextVars of the
    # request before it on that connection, which can be another visitor's.
    uvicorn.run(
        args.app,
        host=args.host,
        port=args.port,
        app_dir=os.getcwd(),
        reset_contextvars=True,
    )
    return 0
