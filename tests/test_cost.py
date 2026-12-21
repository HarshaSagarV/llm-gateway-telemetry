import json
from pathlib import Path

import pytest

from app import cost, events


@pytest.fixture
def prices(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "prices.json"
    path.write_text(
        json.dumps(
            {
                "_note": "ignored",
                "cheap": {"input_per_million": 1.0, "output_per_million": 2.0},
                "*": {"input_per_million": 10.0, "output_per_million": 20.0},
            }
        ),
        encoding="utf-8",
    )
    cost.load_prices.cache_clear()
    monkeypatch.setattr(cost, "PRICE_FILE", path)
    return path


def test_costs_a_listed_model(prices: Path) -> None:
    assert cost.estimate("cheap", 1_000_000, 500_000) == pytest.approx(2.0)


def test_unlisted_models_use_the_star_rate(prices: Path) -> None:
    assert cost.estimate("other", 1000, 1000) == pytest.approx(0.03)


def test_unknown_when_tokens_are_missing(prices: Path) -> None:
    assert cost.estimate("cheap", None, 5) is None
    assert cost.estimate("cheap", 5, None) is None


def test_unknown_when_there_is_no_price_for_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "prices.json"
    path.write_text(
        json.dumps({"cheap": {"input_per_million": 1, "output_per_million": 1}}), encoding="utf-8"
    )
    cost.load_prices.cache_clear()
    monkeypatch.setattr(cost, "PRICE_FILE", path)

    assert cost.estimate("other", 10, 10) is None


@pytest.mark.parametrize("content", [None, "not json", '{"m": {"input_per_million": 1}}', "[1]"])
def test_missing_or_broken_price_file_gives_no_cost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str | None
) -> None:
    path = tmp_path / "prices.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    cost.load_prices.cache_clear()
    monkeypatch.setattr(cost, "PRICE_FILE", path)

    assert cost.estimate("m", 10, 10) is None


def test_event_carries_the_estimated_cost(prices: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(events, "secret", lambda: "test-secret")
    reply = {
        "choices": [{"message": {"content": "ok"}}],
        "usage": {"prompt_tokens": 1_000_000, "completion_tokens": 0},
    }

    event = events.make_event(
        {"model": "cheap", "messages": []},
        reply,
        request_id="r",
        session_id="s",
        presented_key="k",
        trusted=True,
        status=200,
        latency_ms=1,
    )

    assert event["cost_usd"] == pytest.approx(1.0)
