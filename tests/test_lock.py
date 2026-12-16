"""Segunda instância não obtém o lock de arquivo."""

from __future__ import annotations

from pathlib import Path

import pytest

from ledger_kit.lock import InstanceLock


def test_file_lock_blocks_second(tmp_path: Path):
    path = tmp_path / "executor.lock"
    a = InstanceLock(database_url="", lock_path=path)
    a.acquire()
    b = InstanceLock(database_url="", lock_path=path)
    with pytest.raises(RuntimeError, match="outra instância"):
        b.acquire()
    a.release()
    b.acquire()
    b.release()


def test_file_lock_context_manager(tmp_path: Path):
    path = tmp_path / "e.lock"
    with InstanceLock(database_url="", lock_path=path):
        second = InstanceLock(database_url="", lock_path=path)
        with pytest.raises(RuntimeError):
            second.acquire()
    third = InstanceLock(database_url="", lock_path=path)
    third.acquire()
    third.release()
