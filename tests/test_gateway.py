from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app import gateway
from app.ratelimit import RateLimiter

client = TestClient(gateway.app)
URL = "/v1/chat/completions"
HEADERS = {"Authorization": "Bearer test-key"}


@pytest.fixture(autouse=True)
def fresh_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give every test its own keys, counter and fake model (no Ollama needed)."""
    monkeypatch.setattr(gateway, "valid_keys", lambda: {"test-key", "other-key"})
    monkeypatch.setattr(gateway, "limiter", RateLimiter(limit=2, window=60))
    monkeypatch.setattr(gateway, "ask_model", lambda request: {"echo": request.get("model")})


def test_returns_the_model_reply() -> None:
    response = client.post(URL, json={"model": "test-model"}, headers=HEADERS)

    assert response.status_code == 200
    assert response.json() == {"echo": "test-model"}


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_refuses_a_missing_or_unknown_key(headers: dict[str, str]) -> None:
    response = client.post(URL, json={"model": "test-model"}, headers=headers)

    assert response.status_code == 401


def test_limits_each_key_separately() -> None:
    codes = [client.post(URL, json={}, headers=HEADERS).status_code for _ in range(3)]
    other = client.post(URL, json={}, headers={"Authorization": "Bearer other-key"})

    assert codes == [200, 200, 429]
    assert other.status_code == 200


def test_limit_lifts_after_the_window() -> None:
    limiter = RateLimiter(limit=1, window=10)

    assert limiter.allow("a", now=0)
    assert not limiter.allow("a", now=9)
    assert limiter.allow("a", now=10)


def test_rejects_streaming() -> None:
    response = client.post(URL, json={"stream": True}, headers=HEADERS)

    assert response.status_code == 400


def test_reports_an_unreachable_model(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(request: dict[str, Any]) -> dict[str, Any]:
        raise httpx.ConnectError("no model")

    monkeypatch.setattr(gateway, "ask_model", fail)

    response = client.post(URL, json={"model": "test-model"}, headers=HEADERS)

    assert response.status_code == 502
