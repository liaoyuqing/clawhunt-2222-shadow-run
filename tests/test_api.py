"""内部运维接口：健康检查与触发影子运行（令牌校验）。"""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from app.main import create_app
from tests.factories import seed, seed_env

START = date(2026, 1, 5)


def test_healthz(env):
    client = TestClient(create_app(env.settings))
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["shadow_days"] == 14


def test_trigger_requires_token(env):
    client = TestClient(create_app(env.settings))
    assert client.post("/internal/shadow/run", json={"run_date": START.isoformat()}).status_code == 401
    assert (
        client.post(
            "/internal/shadow/run",
            json={"run_date": START.isoformat()},
            headers={"X-Internal-Token": "wrong"},
        ).status_code
        == 401
    )


def test_trigger_runs_shadow_jobs(env):
    seed_env(env, START, with_shadow=True)
    client = TestClient(create_app(env.settings))
    response = client.post(
        "/internal/shadow/run",
        json={"run_date": START.isoformat()},
        headers={"X-Internal-Token": "test-token"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["enqueued"] == 2
    assert {item["status"] for item in body["results"]} == {"done"}
