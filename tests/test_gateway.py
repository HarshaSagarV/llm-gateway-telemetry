from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app import gateway

client = TestClient(gateway.app)
URL = "/v1/chat/completions"


# These tests swap in a fake model, so they run without Ollama.
def test_returns_the_model_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gateway, "ask_model", lambda request: {"echo": request["model"]})

    response = client.post(URL, json={"model": "test-model"})

    assert response.status_code == 200
    assert response.json() == {"echo": "test-model"}


def test_rejects_streaming() -> None:
    response = client.post(URL, json={"stream": True})

    assert response.status_code == 400


def test_reports_an_unreachable_model(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(request: dict[str, Any]) -> dict[str, Any]:
        raise httpx.ConnectError("no model")

    monkeypatch.setattr(gateway, "ask_model", fail)

    response = client.post(URL, json={"model": "test-model"})

    assert response.status_code == 502
