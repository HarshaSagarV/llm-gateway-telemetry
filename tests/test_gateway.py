from pathlib import Path
from typing import Any

import duckdb
import httpx
import pytest
from fastapi.testclient import TestClient

from app import events, gateway
from app.ratelimit import RateLimiter

client = TestClient(gateway.app)
URL = "/v1/chat/completions"
KEY = "test-key"
HEADERS = {"Authorization": f"Bearer {KEY}"}
REQUEST = {"model": "test-model", "messages": [{"role": "user", "content": "Mail a@example.com"}]}
REPLY = {
    "choices": [{"message": {"role": "assistant", "content": "Sent to a@example.com"}}],
    "usage": {"prompt_tokens": 5, "completion_tokens": 7},
}


@pytest.fixture(autouse=True)
def fresh_gateway(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Give every test its own keys, counter, log folder and fake model (no Ollama needed)."""
    monkeypatch.setattr(gateway, "valid_keys", lambda: {KEY, "other-key"})
    monkeypatch.setattr(gateway, "limiter", RateLimiter(limit=2, window=60))
    monkeypatch.setattr(gateway, "ask_model", lambda request: REPLY)
    monkeypatch.setattr(events, "EVENT_DIR", tmp_path / "events")
    monkeypatch.setattr(events, "secret", lambda: "test-secret")


def saved_events() -> list[dict[str, Any]]:
    """Read every saved event back with DuckDB, oldest first."""
    connection = duckdb.connect()
    cursor = connection.execute(
        "SELECT * FROM read_parquet(?) ORDER BY time", [f"{events.EVENT_DIR.as_posix()}/*.parquet"]
    )
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def test_returns_the_model_reply() -> None:
    response = client.post(URL, json=REQUEST, headers=HEADERS)

    assert response.status_code == 200
    assert response.json() == REPLY


def test_saves_a_cleaned_event() -> None:
    client.post(URL, json=REQUEST, headers=HEADERS | {"X-Session-ID": "s-01"})

    (event,) = saved_events()
    assert event["status"] == 200
    assert event["session_id"] == "s-01"
    assert event["model"] == "test-model"
    assert event["prompt"] == "user: Mail [EMAIL_1]"
    assert event["response"] == "Sent to [EMAIL_1]"  # same email, same placeholder
    assert event["masked_count"] == 2
    assert (event["tokens_in"], event["tokens_out"]) == (5, 7)
    assert KEY not in event["key_hash"]
    assert len(event["key_hash"]) == 32
    assert "a@example.com" not in str(event)


def test_uses_a_safe_caller_id_or_makes_one() -> None:
    client.post(URL, json=REQUEST, headers=HEADERS | {"X-Request-ID": "r-0042"})
    client.post(URL, json=REQUEST, headers=HEADERS | {"X-Request-ID": "bad id!"})

    first, second = saved_events()
    assert first["request_id"] == "r-0042"
    assert second["request_id"] != "bad id!"
    assert len(second["request_id"]) == 32


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_refuses_a_missing_or_unknown_key(headers: dict[str, str]) -> None:
    response = client.post(URL, json=REQUEST, headers=headers)

    assert response.status_code == 401
    (event,) = saved_events()
    assert event["status"] == 401
    assert event["prompt"] == ""  # nothing kept from callers we do not know
    assert len(event["prompt_hash"]) == 32


def test_limits_each_key_separately() -> None:
    codes = [client.post(URL, json=REQUEST, headers=HEADERS).status_code for _ in range(3)]
    other = client.post(URL, json=REQUEST, headers={"Authorization": "Bearer other-key"})

    assert codes == [200, 200, 429]
    assert other.status_code == 200
    assert sorted(e["status"] for e in saved_events()) == [200, 200, 200, 429]


def test_limit_lifts_after_the_window() -> None:
    limiter = RateLimiter(limit=1, window=10)

    assert limiter.allow("a", now=0)
    assert not limiter.allow("a", now=9)
    assert limiter.allow("a", now=10)


def test_rejects_streaming_and_records_it() -> None:
    response = client.post(URL, json={"stream": True}, headers=HEADERS)

    assert response.status_code == 400
    assert [e["status"] for e in saved_events()] == [400]


def test_reports_an_unreachable_model_and_records_it(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(request: dict[str, Any]) -> dict[str, Any]:
        raise httpx.ConnectError("no model")

    monkeypatch.setattr(gateway, "ask_model", fail)

    response = client.post(URL, json=REQUEST, headers=HEADERS)

    assert response.status_code == 502
    assert [e["status"] for e in saved_events()] == [502]


def test_forwards_nothing_when_the_log_is_unwritable(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[int] = []

    def spy(request: dict[str, Any]) -> dict[str, Any]:
        called.append(1)
        return REPLY

    monkeypatch.setattr(events, "ready", lambda: False)
    monkeypatch.setattr(gateway, "ask_model", spy)

    response = client.post(URL, json=REQUEST, headers=HEADERS)

    assert response.status_code == 503
    assert called == []


def test_gives_no_reply_when_the_event_cannot_be_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(event: dict[str, Any]) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(events, "write_event", fail)

    response = client.post(URL, json=REQUEST, headers=HEADERS)

    assert response.status_code == 500
    assert "choices" not in response.text
