"""Garante uma única instância do executor — advisory lock PG ou arquivo."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# Namespace local de duas chaves inteiras (pg_try_advisory_lock).
_LOCK_CLASS = 910_001
_LOCK_OBJ = 7


class InstanceLock:
    """Mantém o lock enquanto o objeto existir / até release()."""

    def __init__(self, *, database_url: str = "", lock_path: str | Path) -> None:
        self.database_url = (database_url or "").strip()
        self.lock_path = Path(lock_path)
        self._pg_conn: Any = None
        self._fd: int | None = None
        self._held = False

    def acquire(self) -> None:
        if self._held:
            return
        if self.database_url:
            self._acquire_pg()
        else:
            self._acquire_file()
        self._held = True

    def release(self) -> None:
        if not self._held:
            return
        try:
            if self._pg_conn is not None:
                try:
                    from sqlalchemy import text

                    self._pg_conn.execute(
                        text(f"SELECT pg_advisory_unlock({_LOCK_CLASS}, {_LOCK_OBJ})")
                    )
                except Exception:  # noqa: BLE001
                    log.exception("pg_advisory_unlock falhou")
                try:
                    self._pg_conn.close()
                except Exception:  # noqa: BLE001
                    pass
                self._pg_conn = None
                eng = getattr(self, "_pg_engine", None)
                if eng is not None:
                    try:
                        eng.dispose()
                    except Exception:  # noqa: BLE001
                        pass
                    self._pg_engine = None
            if self._fd is not None:
                try:
                    import fcntl

                    fcntl.flock(self._fd, fcntl.LOCK_UN)
                    os.close(self._fd)
                except Exception:  # noqa: BLE001
                    log.exception("file unlock falhou")
                self._fd = None
        finally:
            self._held = False

    def _acquire_pg(self) -> None:
        from sqlalchemy import create_engine, text

        engine = create_engine(self.database_url, pool_pre_ping=True)
        conn = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
        row = conn.execute(
            text(f"SELECT pg_try_advisory_lock({_LOCK_CLASS}, {_LOCK_OBJ})")
        ).scalar()
        if not row:
            conn.close()
            engine.dispose()
            raise RuntimeError(
                "outra instância já está rodando (pg_try_advisory_lock recusado) — "
                "encerre a outra instância antes de subir esta"
            )
        self._pg_conn = conn
        self._pg_engine = engine
        log.info("lock PG adquirido")

    def _acquire_file(self) -> None:
        import fcntl

        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.lock_path), os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            os.close(fd)
            raise RuntimeError(
                f"outra instância já está rodando (lock {self.lock_path}) — "
                "encerre a outra instância antes de subir esta"
            ) from exc
        os.write(fd, f"{os.getpid()}\n".encode())
        self._fd = fd
        log.info("lock arquivo adquirido (%s)", self.lock_path)

    def __enter__(self) -> InstanceLock:
        self.acquire()
        return self

    def __exit__(self, *args: object) -> None:
        self.release()
