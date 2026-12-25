"""Serve-dev store lifecycle — compose prepares the file; Channel owns the class."""
from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ux_compose.cli.serve_state import (
    REDIS_URL_ENV,
    STATE_STORE_ENV,
    STATE_STORE_NAME,
    clear_shared_state,
    drop_shared_state,
    prepare_shared_state,
)


def test_frozen_names():
    assert STATE_STORE_ENV == "UXCOMPOSE_STATE_STORE"
    assert STATE_STORE_NAME == ".uxcompose-serve-dev.state"
    assert REDIS_URL_ENV == "REDIS_URL"


def test_lifecycle_exports_env_and_clears_kv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _track_state_store(monkeypatch)
    monkeypatch.delenv("REDIS_URL", raising=False)
    path = prepare_shared_state(tmp_path)
    assert path.name == STATE_STORE_NAME
    assert os.environ[STATE_STORE_ENV] == str(path)
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT, ver INTEGER)")
    conn.execute("INSERT INTO kv VALUES ('n', '1', 1)")
    conn.commit()
    conn.close()
    clear_shared_state()
    conn = sqlite3.connect(str(path))
    assert conn.execute("SELECT COUNT(*) FROM kv").fetchone()[0] == 0
    conn.close()
    drop_shared_state(tmp_path)
    assert not path.exists()
    assert _state_store_will_be_undone(monkeypatch)


def test_restart_clear_keeps_once_cap_use_so_a_replay_is_refused(tmp_path, monkeypatch):
    from cek_host import OnceUsed
    from ux_channel.cek.runtime_host import StateStoreOnceBackend
    from ux_channel.host.stores import FileStateStore

    path = tmp_path / STATE_STORE_NAME
    monkeypatch.setenv(STATE_STORE_ENV, str(path))
    store = FileStateStore(str(path))
    store.set("n", 1)
    StateStoreOnceBackend(store, ttl_s=600).commit("jti-1")
    store.close()

    assert clear_shared_state()

    store = FileStateStore(str(path))
    try:
        assert store.get("n") is None
        with pytest.raises(OnceUsed):
            StateStoreOnceBackend(store, ttl_s=600).ensure_available("jti-1")
    finally:
        store.close()


def test_restart_clear_keeps_ticket_revokes(tmp_path, monkeypatch):
    from ux_channel.devtools import ticket_revoke
    from ux_channel.host.stores import FileStateStore

    path = tmp_path / STATE_STORE_NAME
    monkeypatch.setenv(STATE_STORE_ENV, str(path))
    store = FileStateStore(str(path))
    store.set("n", 1)
    key = "ticket/revoked/0123abcd"
    # The pinned ux-channel has no such store yet; once it has, this checks its real key.
    revocations = getattr(ticket_revoke, "StateRevocationStore", None)
    if revocations is not None:
        revocations(store).revoke("0123abcd", ttl_s=600)
        assert store.get(key) is not None
    else:
        store.set_if_absent(key, 1, ttl_s=600)
    store.close()

    assert clear_shared_state()

    store = FileStateStore(str(path))
    try:
        assert store.get("n") is None
        assert store.get(key) is not None
    finally:
        store.close()


def test_restart_clear_keeps_a_spent_confirmation_token(tmp_path, monkeypatch):
    from ux_channel.host import nonce
    from ux_channel.host.stores import FileStateStore

    path = tmp_path / STATE_STORE_NAME
    monkeypatch.setenv(STATE_STORE_ENV, str(path))
    store = FileStateStore(str(path))
    key = "mcp-confirm:0123abcd"
    # The pinned ux-channel has no such store yet; once it has, this checks its real key.
    nonces = getattr(nonce, "StateNonceStore", None)

    def use_once() -> bool:
        return nonces(store).use_once(key) if nonces else store.set_if_absent("nonce/" + key, 1, ttl_s=600)

    try:
        assert use_once()
        assert clear_shared_state()
        assert not use_once()
    finally:
        store.close()


def test_prepare_does_not_export_file_store_when_redis_url_set(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/0")
    monkeypatch.setenv(STATE_STORE_ENV, str(tmp_path / "stale.state"))
    path = prepare_shared_state(tmp_path)
    assert path is None
    assert STATE_STORE_ENV not in os.environ
    leftover = tmp_path / STATE_STORE_NAME
    assert not leftover.exists()


def test_drop_unlinks_wal_sidecars(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _track_state_store(monkeypatch)
    monkeypatch.delenv("REDIS_URL", raising=False)
    path = prepare_shared_state(tmp_path)
    path.write_bytes(b"x")
    wal = Path(str(path) + "-wal")
    shm = Path(str(path) + "-shm")
    wal.write_bytes(b"w")
    shm.write_bytes(b"s")
    drop_shared_state(tmp_path)
    assert not path.exists()
    assert not wal.exists()
    assert not shm.exists()
    assert _state_store_will_be_undone(monkeypatch)


def _track_state_store(monkeypatch):
    """Record an undo before prepare_shared_state writes the env itself.

    setenv stores NOTSET when the name is absent, so teardown deletes the
    path prepare wrote. delenv on a missing name records nothing.
    """
    monkeypatch.setenv(STATE_STORE_ENV, os.environ.get(STATE_STORE_ENV, ""))


def _state_store_will_be_undone(monkeypatch):
    """prepare_shared_state writes os.environ directly.

    delenv on a missing name records nothing, so the write survives the
    test and the next test inherits the sqlite path.
    """
    return any(
        mapping is os.environ and key == STATE_STORE_ENV
        for mapping, key, _old in monkeypatch._setitem
    )


def test_clear_without_env_is_noop(monkeypatch):
    monkeypatch.delenv(STATE_STORE_ENV, raising=False)
    clear_shared_state()


def test_compose_does_not_own_a_store_class():
    import ast

    banned = {
        "FileStateStore",
        "MemoryStateStore",
        "RedisStateStore",
        "StateConflict",
        "EditSlot",
    }
    root = ROOT / "src" / "ux_compose"
    for path in root.rglob("*.py"):
        if "wire" in path.parts:
            continue
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src)
        names = {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
        assert not (names & banned), (path, names & banned)
        if path.name == "serve_state.py":
            assert "import pickle" not in src
            assert "pickle.dumps" not in src
            assert "pickle.loads" not in src
            assert "import ux_channel" not in src
            assert "from ux_channel" not in src
    boot = (root / "wire" / "boot.py").read_text(encoding="utf-8")
    assert "_bind_shared_draft" not in boot
    assert "channel.state =" not in boot
