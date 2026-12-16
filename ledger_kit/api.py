"""API mínima do kit — só rotas de demonstração da trava de autenticação.

Não expõe estratégia, journal real nem contas.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI
from pydantic import BaseModel

from ledger_kit.auth import require_api_auth

app = FastAPI(title="ledger-kit", docs_url=None, redoc_url=None, openapi_url=None)


class PauseIn(BaseModel):
    slot_id: str
    paused: bool = True
    reason: str | None = None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
def root() -> dict[str, str]:
    return {"product": "ledger-kit", "api": "ok"}


@app.get("/api/status", dependencies=[Depends(require_api_auth)])
def status() -> dict[str, str]:
    return {"running": "demo"}


@app.post("/api/pause", dependencies=[Depends(require_api_auth)])
def pause_set(body: PauseIn) -> dict:
    return {"ok": True, "slot_id": body.slot_id, "paused": body.paused}


@app.post("/api/reconcile", dependencies=[Depends(require_api_auth)])
def reconcile_run() -> dict:
    """Dispara conciliação em memória de exemplo — não lê conta real."""
    return {"ok": True, "note": "use ledger_kit.reconcile with local snapshots"}
