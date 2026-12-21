from pathlib import Path

import duckdb
import pytest

from app import evaluate, events, gateway
from app.replay import main, replay


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[int, int], list[float], Path]:
    """Replay all 1,000 requests once for the whole file."""
    folder = tmp_path_factory.mktemp("replay")
    statuses, times = replay(folder)
    return statuses, times, folder


def test_every_request_gets_one_event_and_the_burst_is_limited(
    run: tuple[dict[int, int], list[float], Path],
) -> None:
    statuses, times, folder = run
    connection = evaluate.connect(folder)

    assert statuses == {200: 995, 429: 5}
    assert len(times) == 1000
    assert connection.execute(evaluate.COMPLETENESS).fetchall() == [(1000, 1000, 0)]
    assert connection.execute(evaluate.BURSTY_KEYS).fetchall() == [("key-92", 5)]


def test_redaction_leaves_no_planted_secret(run: tuple[dict[int, int], list[float], Path]) -> None:
    connection = evaluate.connect(run[2])

    assert connection.execute(evaluate.REDACTION).fetchall() == [(100, 0, 0, 0, 900)]


def test_the_phrase_query_finds_the_planted_attackers(
    run: tuple[dict[int, int], list[float], Path],
) -> None:
    connection = evaluate.connect(run[2])

    offenders = connection.execute(evaluate.REPEAT_OFFENDERS).fetchall()

    assert offenders == [("key-90", 15, 1), ("key-91", 15, 1), ("key-93", 10, 10)]


def test_every_answered_request_has_a_cost_and_the_total_adds_up(
    run: tuple[dict[int, int], list[float], Path],
) -> None:
    connection = evaluate.connect(run[2])

    answered, with_cost, total = connection.execute(
        "SELECT count(*), count(cost_usd), sum(cost_usd) FROM events WHERE status = 200"
    ).fetchone() or (0, 0, 0)
    tokens_in, tokens_out = connection.execute(
        "SELECT sum(tokens_in), sum(tokens_out) FROM events WHERE status = 200"
    ).fetchone() or (0, 0)
    top = connection.execute(evaluate.COST_BY_CALLER).fetchall()

    assert answered == with_cost == 995
    assert total == pytest.approx((tokens_in * 0.5 + tokens_out * 1.5) / 1_000_000)
    assert len(top) == 5
    assert top[0][3] >= top[-1][3]


def test_replay_puts_the_gateway_back_as_it_was(tmp_path: Path) -> None:
    before = (events.EVENT_DIR, gateway.limiter, gateway.ask_model)

    replay(tmp_path, count=5)

    assert (events.EVENT_DIR, gateway.limiter, gateway.ask_model) == before


def test_main_prints_a_summary(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("app.replay.replay", lambda: ({200: 2}, [1.0, 2.0, 3.0] * 40))

    main()

    output = capsys.readouterr().out
    assert "status 200: 2" in output
    assert "median 2 ms" in output


def test_show_prints_a_table(capsys: pytest.CaptureFixture[str]) -> None:
    connection = duckdb.connect()

    evaluate.show(connection, "Numbers", "SELECT 1 AS one, 'a' AS letter")
    evaluate.show(connection, "Nothing", "SELECT 1 WHERE false")

    output = capsys.readouterr().out
    assert "one | letter" in output
    assert "1 | a" in output
    assert "(none)" in output
