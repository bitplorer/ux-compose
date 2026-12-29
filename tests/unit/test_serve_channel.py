"""New code reaches the Channel: which files count, when it is replaced, what the page is told."""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose.cli import serve_channel
from ux_compose.cli.serve_channel import OLD_CODE, ChannelKeeper, Gate, LoadedCode, changes, why_not


def _load(code: LoadedCode, path: Path) -> None:
    code.hook("exec", (compile(path.read_text(encoding="utf-8"), str(path), "exec"),))


@pytest.fixture
def app(tmp_path):
    """An app that has loaded app.py and routes/hello.py; other.py is there but not loaded."""
    (tmp_path / "routes").mkdir()
    for name in ("app.py", "other.py", "routes/hello.py"):
        (tmp_path / name).write_text("n = 1\n", encoding="utf-8")
    code = LoadedCode([str(tmp_path)])
    _load(code, tmp_path / "app.py")
    _load(code, tmp_path / "routes" / "hello.py")
    return tmp_path, code


def _changed(root: Path, code: LoadedCode) -> list[str]:
    now = changes(code.report(), code.roots)
    base = Path(serve_channel._norm(str(root)))
    return sorted(Path(p).relative_to(base).as_posix() for p in now)


def test_only_code_that_the_worker_runs_counts_and_only_its_content(app):
    root, code = app
    assert _changed(root, code) == []
    (root / "other.py").write_text("n = 22\n", encoding="utf-8")
    (root / "notes.txt").write_text("x", encoding="utf-8")
    (root / "app.py").write_text("n = 1\n", encoding="utf-8")  # saved, the same
    assert _changed(root, code) == []
    (root / "routes" / "hello.py").write_text("n = 22\n", encoding="utf-8")
    assert _changed(root, code) == ["routes/hello.py"]
    (root / "routes" / "hello.py").write_text("n = 1\n", encoding="utf-8")  # saved back
    assert _changed(root, code) == []


def test_a_new_page_and_a_removed_one_count(app):
    root, code = app
    _changed(root, code)
    (root / "routes" / "new.py").write_text("n = 1\n", encoding="utf-8")
    (root / "routes" / "shop").mkdir()
    (root / "routes" / "shop" / "cart.py").write_text("n = 1\n", encoding="utf-8")
    (root / "routes" / ".#hello.py").write_text("an editor's own file", encoding="utf-8")
    (root / "routes" / "hello.py").unlink()
    assert _changed(root, code) == ["routes/hello.py", "routes/new.py", "routes/shop/cart.py"]


def test_installed_packages_do_not_count(tmp_path):
    lib = tmp_path / ".venv" / "Lib" / "site-packages" / "lib.py"
    lib.parent.mkdir(parents=True)
    lib.write_text("n = 1\n", encoding="utf-8")
    code = LoadedCode([str(tmp_path)])
    _load(code, lib)
    assert code.report() == {}


def test_the_reason_names_the_line_of_the_app(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code = LoadedCode([str(tmp_path)])
    page = tmp_path / "page.py"

    def reason(text: str) -> str:
        page.write_text(text, encoding="utf-8")
        with pytest.raises(BaseException) as caught:
            exec(compile(text, str(page), "exec"), {})
        return why_not(caught.value, code)

    assert reason("a = 1\nb = nope\n") == "NameError: name 'nope' is not defined (page.py, line 2)"
    assert reason("a = 1\ndef f(:\n") == "SyntaxError: invalid syntax (page.py, line 2)"
    wrapped = "try:\n    nope\nexcept NameError as e:\n    raise RuntimeError('scan failed') from e\n"
    assert reason(wrapped) == "NameError: name 'nope' is not defined (page.py, line 2)"


class _Worker:
    """The Channel worker as origin sees it."""

    def __init__(self, root: Path, monkeypatch):
        monkeypatch.setattr(serve_channel, "QUIET_S", 0.01)
        self.root, self.gate = root, Gate()
        self.running, self.up, self.wanted = 0, True, None
        self.error, self.swaps, self.answers = "", [], []
        self.ran = {}  # what a new worker that fails says it ran
        self._load()
        self.keeper = ChannelKeeper(
            gate=self.gate,
            roots=[str(root)],
            ask=self._ask,
            alive=lambda: self.up,
            swap=self._swap,
            request=self._request,
            answer=lambda token, status: self.answers.append(status),
            stopping=threading.Event(),
        )

    def _ask(self) -> dict:
        assert self.up, "without a worker the port may be another program's"
        return {"files": self.code.report(), "running": self.running}

    def _request(self) -> tuple[str, bool] | None:
        wanted, self.wanted = self.wanted, None
        return wanted

    def _load(self) -> None:
        self.code = LoadedCode([str(self.root)])
        _load(self.code, self.root / "app.py")

    def _swap(self, fresh: bool) -> tuple[str, dict[str, str]]:
        assert not self.gate.enter(), "a click reached the Channel while it was replaced"
        self.swaps.append(fresh)
        if not self.error:
            self.up = True
            self._load()
        return self.error, self.ran

    def save(self, text: str) -> None:
        (self.root / "app.py").write_text(text, encoding="utf-8")


@pytest.fixture
def worker(tmp_path, monkeypatch):
    (tmp_path / "app.py").write_text("n = 1\n", encoding="utf-8")
    return _Worker(tmp_path, monkeypatch)


def test_new_code_replaces_an_idle_worker_once_and_keeps_the_state(worker):
    worker.keeper.tick()
    assert worker.swaps == []
    worker.save("n = 22\n")
    for _ in range(3):
        worker.keeper.tick()
    assert worker.swaps == [False]
    assert worker.gate.note == ""
    assert worker.gate.enter()


def test_a_worker_that_died_is_started_again_without_a_save(worker, capsys):
    worker.keeper.tick()
    worker.up = False
    for _ in range(3):
        worker.keeper.tick()
    assert worker.swaps == [False] and worker.gate.note == ""
    assert capsys.readouterr().err.count("the channel worker ended. Starting it again.") == 1


@pytest.mark.parametrize("repair", ["app.py", "missing.py"])
def test_a_first_start_that_failed_waits_for_the_repair(worker, repair):
    app = serve_channel._norm(str(worker.root / "app.py"))
    worker.up = False
    worker.keeper.started({}, "ImportError: missing", {app: serve_channel._digest(app)})
    assert "ImportError: missing. Clicks fail until it does." in worker.gate.note
    assert worker.gate.enter() is None
    for _ in range(3):
        worker.keeper.tick()
    assert worker.swaps == []  # nothing was saved
    (worker.root / repair).write_text("n = 22\n", encoding="utf-8")
    for _ in range(3):
        worker.keeper.tick()
    assert worker.swaps == [False] and worker.gate.note == ""
    assert worker.gate.enter()


@pytest.mark.parametrize("repaired", [False, True])
def test_an_old_worker_that_dies_after_a_broken_save_is_replaced_once(worker, repaired):
    app = serve_channel._norm(str(worker.root / "app.py"))
    worker.save("nope\n")
    worker.error, worker.ran = "NameError: nope", {app: serve_channel._digest(app)}
    for _ in range(3):
        worker.keeper.tick()
    assert worker.swaps == [False] and "Clicks still run the old code." in worker.gate.note

    worker.up = False
    worker.error = "" if repaired else worker.error  # what stopped it was outside of the app
    for _ in range(3):
        worker.keeper.tick()
    assert worker.swaps == [False, False]
    assert worker.gate.enter() is (True if repaired else None)
    assert ("Clicks fail until it does." in worker.gate.note) is not repaired


def test_open_calls_do_not_keep_a_dead_worker(worker):
    worker.keeper.tick()
    assert worker.gate.enter()  # on POSIX it waits in the socket that origin holds
    worker.up = False
    worker.keeper.tick()
    assert worker.swaps == [False] and worker.gate.note == ""


def test_many_saves_in_a_row_are_one_restart(worker, monkeypatch):
    texts = iter(["n = 333\n", "n = 4444\n", None, None])

    def wait(seconds):
        if text := next(texts):
            worker.save(text)
        return False

    monkeypatch.setattr(worker.keeper.stopping, "wait", wait)
    worker.save("n = 22\n")
    worker.keeper.tick()
    worker.keeper.tick()
    assert worker.swaps == [False]


def test_an_open_call_is_not_ended_and_the_author_is_told(worker, capsys):
    assert worker.gate.enter()  # a stream, or a call that waits
    worker.save("n = 22\n")
    for _ in range(3):
        worker.keeper.tick()
    assert worker.swaps == [] and worker.gate.note == OLD_CODE
    assert capsys.readouterr().err.count("restart-channel") == 1  # said once, not at every look
    assert worker.gate.enter()  # further clicks go on
    worker.gate.leave()
    worker.gate.leave()
    worker.keeper.tick()
    worker.keeper.tick()
    assert worker.swaps == [False] and worker.gate.note == ""


def test_an_action_that_outlives_its_request_is_not_ended(worker):
    worker.running = 1
    worker.save("n = 22\n")
    worker.keeper.tick()
    assert worker.swaps == [] and worker.gate.note == OLD_CODE
    worker.running = 0
    worker.keeper.tick()
    assert worker.swaps == [False]


def test_code_that_does_not_start_leaves_the_old_worker_and_says_why(worker):
    worker.error = "NameError: name 'nope' is not defined (app.py, line 1)"
    worker.save("n = nope\n")
    for _ in range(3):
        worker.keeper.tick()
    assert worker.swaps == [False]  # one try for one save
    assert worker.error in worker.gate.note and "still run the old code" in worker.gate.note
    assert worker.gate.enter()
    worker.gate.leave()
    worker.save("n = 1\n")  # saved back: the old worker is right again
    worker.keeper.tick()
    assert worker.gate.note == ""


def test_a_worker_that_ended_at_its_start_gets_the_next_save(worker):
    worker.up, worker.error = False, "It ended with exit code 3"
    worker.save("n = 22\n")
    worker.keeper.loaded = worker.code.report()
    worker.keeper.tick()
    assert "Clicks fail" in worker.gate.note
    worker.error = ""
    worker.save("n = 333\n")
    worker.keeper.tick()
    assert worker.swaps == [False, False] and worker.gate.note == ""


def test_the_repair_of_a_file_that_only_the_new_code_imports_counts(worker, monkeypatch):
    """The old worker never ran b.py, so its change means nothing to that one."""
    (worker.root / "lib").mkdir()
    b = worker.root / "lib" / "b.py"
    b.write_text("n = = 1\n", encoding="utf-8")
    worker.save("import lib.b\n")
    new = LoadedCode([str(worker.root)])
    _load(new, worker.root / "app.py")
    with pytest.raises(SyntaxError) as caught:
        compile(b.read_text(encoding="utf-8"), str(b), "exec")
    worker.error, worker.ran = why_not(caught.value, new), new.files
    for _ in range(3):
        worker.keeper.tick()
    assert worker.swaps == [False]
    worker.error = ""
    b.write_text("n = 1\n", encoding="utf-8")
    for _ in range(3):
        worker.keeper.tick()
    assert worker.swaps == [False, False] and worker.gate.note == ""


def test_code_that_ended_the_old_worker_too_and_is_saved_back_starts(worker):
    worker.keeper.tick()
    worker.up, worker.error = False, "It ended with exit code 3"
    worker.save("n = 22\n")
    worker.keeper.tick()
    worker.error = ""
    worker.save("n = 1\n")
    worker.keeper.tick()
    worker.keeper.tick()
    assert worker.swaps == [False, False] and worker.gate.note == ""


def test_saved_back_while_an_action_runs(worker):
    worker.running = 1
    worker.save("n = 22\n")
    worker.keeper.tick()
    assert worker.gate.note == OLD_CODE
    worker.save("n = 1\n")
    worker.running = 0
    worker.keeper.tick()
    assert worker.swaps == [] and worker.gate.note == ""


@pytest.mark.parametrize("own_limit", [None, 7])
def test_an_action_counts_until_it_ends(own_limit):
    """Not its request: ux-channel can end that one first."""
    from ux_channel import Intent

    from ux_compose import App
    from ux_compose.wire import boot

    settings = {"max_in_flight": own_limit} if own_limit else {}
    ch = boot.attach_channel(App.boot("count", level=1), channel_settings=settings)
    actions = boot.count_actions()
    inside, end = threading.Event(), threading.Event()

    @ch.on("slow")
    def slow():
        inside.set()
        end.wait(30)

    call = threading.Thread(target=ch.registry.dispatch, args=(Intent(action="slow", cap=ch.mint("slow", {})),))
    before = actions()
    call.start()
    assert inside.wait(30) and actions() == before + 1
    end.set()
    call.join(30)
    assert actions() == before


@pytest.mark.parametrize("fresh", [False, True])
def test_a_request_replaces_the_worker_also_when_a_call_is_open(worker, fresh):
    assert worker.gate.enter()
    worker.wanted = ("ab" * 16, fresh)
    worker.keeper.tick()
    worker.keeper.tick()
    assert worker.swaps == [fresh] and worker.answers == ["started", "ok"]
    worker.error, worker.wanted = "no", ("cd" * 16, fresh)
    worker.keeper.tick()
    assert worker.answers[-1].startswith("fail The new code does not start. no")


@pytest.mark.parametrize("fails, came", [("started", ["ok"]), ("ok", ["started", "ok"])])
def test_an_answer_that_could_not_be_written_is_written_later(worker, capsys, fails, came):
    """Another program can hold the file. The command waits for the answer, so it must come."""
    left = [PermissionError("held")]

    def answer(token, status):
        if status == fails and left:
            raise left.pop()
        worker.answers.append(status)

    worker.keeper.answer = answer
    worker.wanted = ("ab" * 16, False)
    worker.keeper.tick()
    worker.keeper.tick()
    assert worker.answers == came and worker.swaps == [False]
    assert "trying again. held" in capsys.readouterr().err


def test_a_restart_that_breaks_off_has_an_answer(worker, monkeypatch):
    def swap(fresh):
        raise OSError("no more processes")

    worker.keeper.swap = swap
    worker.wanted = ("ab" * 16, False)
    with pytest.raises(OSError, match="no more processes"):
        worker.keeper.tick()
    assert worker.answers == ["started", "fail The restart broke off: look at the terminal"]
    assert worker.gate.enter()


def test_a_request_during_a_start_is_heard_at_once_and_done_after_it(worker):
    swap = worker.keeper.swap

    def slow(fresh):
        if not worker.answers:
            worker.wanted = ("ab" * 16, True)
            worker.keeper.hear()
            worker.keeper.hear()
        return swap(fresh)

    worker.keeper.swap = slow
    worker.save("n = 22\n")
    worker.keeper.tick()
    assert worker.answers == ["started"] and worker.swaps == [False]
    worker.keeper.tick()
    assert worker.answers == ["started", "ok"] and worker.swaps == [False, True]


def test_a_second_request_during_the_first_is_done_too(worker):
    swap = worker.keeper.swap

    def slow(fresh):
        if not worker.swaps:
            worker.wanted = ("cd" * 16, True)
            worker.keeper.hear()
        return swap(fresh)

    worker.keeper.swap = slow
    worker.wanted = ("ab" * 16, False)
    worker.keeper.tick()
    worker.keeper.tick()
    assert worker.answers == ["started", "started", "ok", "ok"] and worker.swaps == [False, True]


def test_a_request_does_not_wait_until_the_saves_end(worker, monkeypatch):
    saves = iter(range(100, 1000))

    def wait(seconds):
        worker.save(f"n = {next(saves)}\n")  # never quiet
        worker.wanted = ("ab" * 16, False)
        return False

    monkeypatch.setattr(worker.keeper.stopping, "wait", wait)
    worker.save("n = 22\n")
    worker.keeper.tick()
    assert worker.answers == ["started"] and worker.swaps == []
    worker.keeper.tick()
    assert worker.answers == ["started", "ok"] and worker.swaps == [False]


def _origin(gate: Gate, channel_url: str = "http://127.0.0.1:9"):
    from ux_compose.cli.serve_dev import make_origin_asgi

    hosts = ["testserver", "demo.example"]
    return make_origin_asgi(ui_url="http://127.0.0.1:9", channel_url=channel_url, hosts=hosts, gate=gate)


def test_a_click_waits_for_the_new_worker(monkeypatch):
    """It reaches the new worker, or it did not run and the client sends it again."""
    gate = Gate()
    seen: list[int] = []

    async def answer(self, request):
        seen.append(gate._open)
        return httpx.Response(200, text="new")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", answer)
    client = TestClient(_origin(gate))
    gate.shut()
    threading.Timer(0.3, gate.reopen).start()
    assert client.post("/ux-channel/action").text == "new"
    assert seen == [1] and gate.shut(only_idle=True)  # counted while it ran, and not after
    monkeypatch.setattr(gate, "WAIT_S", 0.1, raising=False)
    late = client.post("/ux-channel/action")
    assert late.status_code == 503 and "did not run" in late.text
    assert client.get("/hello").status_code == 200  # pages do not wait for the Channel


def test_without_a_worker_origin_answers_itself(monkeypatch):
    gate = Gate()
    gate.missing = True
    asked = []

    async def answer(self, request):
        asked.append(request.url.path)
        return httpx.Response(200)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", answer)
    monkeypatch.setattr(gate, "WAIT_S", 1e9, raising=False)  # it does not wait for a worker
    client = TestClient(_origin(gate))
    click = client.post("/ux-channel/action")
    assert click.status_code == 503 and "did not run" in click.text
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ux-channel/ws"):
            pass
    assert client.get("/hello").status_code == 200
    assert asked == ["/hello"]


@pytest.mark.parametrize("left", [False, True])
def test_an_event_stream_counts_until_it_ends_or_the_browser_leaves(monkeypatch, left):
    import asyncio

    gate = Gate()
    seen: list[int] = []

    async def pieces():
        seen.append(gate._open)
        yield b"data: 1\n\n"

    async def answer(self, request):
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=pieces())

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        if left:
            raise OSError("the browser is gone")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", answer)
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"}, "http_version": "1.1", "method": "GET",
        "scheme": "http", "path": "/ux-channel/events", "raw_path": b"/ux-channel/events", "query_string": b"",
        "root_path": "", "headers": [(b"host", b"testserver")], "client": ("127.0.0.1", 1), "server": ("testserver", 80),
    }
    try:
        asyncio.run(_origin(gate)(scope, receive, send))
    except Exception:
        assert left
    assert seen == ([] if left else [1])
    assert gate.shut(only_idle=True)  # a count that stays would keep the old code forever


def test_the_page_hears_what_the_terminal_says():
    gate = Gate()
    gate.note = OLD_CODE
    client = TestClient(_origin(gate), client=("127.0.0.1", 5000))
    with client.websocket_connect("ws://127.0.0.1/__uxcompose/note", headers={"origin": "http://127.0.0.1"}) as ws:
        assert ws.receive_text() == OLD_CODE
        gate.note = ""
        assert ws.receive_text() == ""
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/__uxcompose/note", headers={"origin": "http://evil.example"}):
            pass


@pytest.mark.parametrize(
    "host,peer,headers",
    [
        ("127.0.0.1", "127.0.0.1", {"x-forwarded-for": "203.0.113.9"}),  # a tunnel
        ("demo.example", "127.0.0.1", {}),
        ("127.0.0.1", "192.0.2.4", {}),
    ],
)
def test_only_this_computer_reads_the_error_of_the_code(host, peer, headers):
    gate = Gate()
    gate.note = "The new code does not start. KeyError: 'price' (routes/shop.py, line 3)."
    for here in (False, True):
        at, who = ("localhost", "127.0.0.1") if here else (host, peer)
        client = TestClient(_origin(gate), client=(who, 5000))
        with client.websocket_connect(f"ws://{at}/__uxcompose/note", headers={} if here else headers) as ws:
            assert ws.receive_text() == (gate.note if here else serve_channel.FOR_OTHERS)


def test_only_origin_reads_the_files_that_the_worker_runs(monkeypatch):
    from starlette.applications import Starlette

    monkeypatch.setenv(serve_channel.WORKER_KEY_ENV, "k" * 32)
    monkeypatch.delenv(serve_channel.STANDBY_ENV, raising=False)
    monkeypatch.setattr(sys, "addaudithook", lambda hook: None)
    client = TestClient(serve_channel.load_worker(Starlette))
    proof = {serve_channel.PROOF_HEADER.decode(): serve_channel.origin_proof("k" * 32)}
    assert client.get(serve_channel.LOADED_PATH, headers=proof).json()["running"] == 0
    for headers in ({}, {serve_channel.PROOF_HEADER.decode(): "k" * 32}):
        assert client.get(serve_channel.LOADED_PATH, headers=headers).status_code == 404


def test_ctrl_c_does_not_wait_for_a_click_that_waits():
    import uvicorn

    from ux_compose.cli.serve_dev import STOP_WAIT_S, listen_loopback

    gate = Gate()
    gate.shut()
    sock = listen_loopback()
    config = uvicorn.Config(_origin(gate), timeout_graceful_shutdown=STOP_WAIT_S, log_level="critical", lifespan="off")
    server = uvicorn.Server(config)
    serving = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
    serving.start()
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/ux-channel/action"

    waiting = threading.Thread(target=httpx.post, args=(url,), kwargs={"timeout": 50})
    waiting.start()
    while not server.server_state.tasks:
        assert waiting.is_alive()
        time.sleep(0.05)
    server.should_exit = True
    serving.join(30)  # Gate.WAIT_S is 60
    assert not serving.is_alive()
    waiting.join(30)


def test_serve_prod_never_replaces_anything(tmp_path, monkeypatch):
    import uvicorn

    from ux_compose.cli import main
    from ux_compose.cli.serve_dev import listen_loopback

    (tmp_path / "app.py").write_text("asgi = None\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    with listen_loopback() as sock:
        port = str(sock.getsockname()[1])
    ran = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: ran.append((app, kw.get("reload"))))
    monkeypatch.setattr(ChannelKeeper, "run", lambda self: pytest.fail("a keeper in serve prod"))
    assert main(["serve", "prod", "--port", port]) == 0
    assert ran == [("app:asgi", None)]
    assert not [t for t in threading.enumerate() if t.name == "serve-dev-channel"]
