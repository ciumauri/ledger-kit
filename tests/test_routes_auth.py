"""Inventário de rotas: toda rota de escrita exige autenticação."""

from __future__ import annotations

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from ledger_kit.api import app
from ledger_kit.auth import require_api_auth

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
TEST_TOKEN = "ledger-kit-test-token"


def _route_has_auth(route: APIRoute) -> bool:
    stack = [route.dependant]
    seen: set[int] = set()
    while stack:
        dep = stack.pop()
        ident = id(dep)
        if ident in seen:
            continue
        seen.add(ident)
        if dep.call is require_api_auth:
            return True
        stack.extend(dep.dependencies)
    return False


def test_write_routes_require_auth_dependency():
    write_routes = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        methods = set(route.methods or [])
        if methods & WRITE_METHODS:
            write_routes.append(route)
            assert _route_has_auth(route), f"{sorted(methods)} {route.path} sem auth"
    assert write_routes, "o app de exemplo precisa ter rotas de escrita"


def test_write_without_token_is_unauthorized(monkeypatch):
    monkeypatch.setenv("API_TOKEN", TEST_TOKEN)
    monkeypatch.delenv("API_AUTH_DISABLED", raising=False)
    client = TestClient(app)
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in sorted(set(route.methods or []) & WRITE_METHODS):
            r = client.request(method, route.path, json={"slot_id": "slot-a"})
            assert r.status_code in (401, 403), f"{method} {route.path} -> {r.status_code}"


def test_health_and_root_remain_open(monkeypatch):
    monkeypatch.setenv("API_TOKEN", TEST_TOKEN)
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200


def test_write_with_token_ok(monkeypatch):
    monkeypatch.setenv("API_TOKEN", TEST_TOKEN)
    client = TestClient(app, headers={"Authorization": f"Bearer {TEST_TOKEN}"})
    r = client.post("/api/pause", json={"slot_id": "slot-a", "paused": True})
    assert r.status_code == 200
    assert r.json()["ok"] is True
