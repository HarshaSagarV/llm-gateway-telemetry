"""Send the synthetic requests through the gateway and keep the events it records.

Run it with: python -m app.replay

Two things are faked so the run is fast and repeatable:
- The model: it answers instantly by repeating the prompt back, so redaction of replies is
  tested too.
- The clock: the rate limiter sees each request's `second` from the data, as if the hour
  really had passed.
Everything else (keys, rate limit, redaction, saving events) is the real gateway code.
"""

import shutil
import statistics
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app import events, gateway
from app.generate_data import Record, generate
from app.keys import load_secret, make_key
from app.ratelimit import RateLimiter

FOLDER = Path("data/replay")


class SimulatedClockLimiter(RateLimiter):
    """A rate limiter that reads the time we set, not the real clock."""

    def __init__(self, limit: int, window: float) -> None:
        super().__init__(limit, window)
        self.now = 0.0

    def allow(self, key: str, now: float | None = None) -> bool:
        """Same rule as the real limiter, at the time we set."""
        return super().allow(key, now=self.now)


def fake_model(request: dict[str, Any]) -> dict[str, Any]:
    """Answer instantly by repeating the last message."""
    last = request["messages"][-1]["content"]
    return {
        "choices": [{"message": {"role": "assistant", "content": f"You said: {last}"}}],
        "usage": {"prompt_tokens": len(last.split()), "completion_tokens": len(last.split()) + 2},
    }


@contextmanager
def simulated_gateway(folder: Path) -> Iterator[SimulatedClockLimiter]:
    """Point the gateway at a fake model, a fake clock and a fresh event folder."""
    saved = (events.EVENT_DIR, gateway.limiter, gateway.ask_model)
    limiter = SimulatedClockLimiter(gateway.limiter.limit, gateway.limiter.window)
    events.EVENT_DIR = folder / "events"
    gateway.limiter = limiter
    gateway.ask_model = fake_model
    try:
        yield limiter
    finally:
        events.EVENT_DIR, gateway.limiter, gateway.ask_model = saved


def replay(folder: Path = FOLDER, count: int | None = None) -> tuple[dict[int, int], list[float]]:
    """Send the requests. Return how many got each status code, and each one's time in ms."""
    shutil.rmtree(folder, ignore_errors=True)
    requests: list[Record] = generate()[0][:count]
    secret = load_secret()
    statuses: dict[int, int] = {}
    times: list[float] = []
    with simulated_gateway(folder) as limiter:
        client = TestClient(gateway.app)
        for request in requests:
            limiter.now = float(request["second"])
            started = time.perf_counter()
            response = client.post(
                "/v1/chat/completions",
                json={
                    "model": "fake-model",
                    "messages": [{"role": "user", "content": request["prompt"]}],
                },
                headers={
                    "Authorization": f"Bearer {make_key(request['key'], secret)}",
                    "X-Request-ID": request["id"],
                    "X-Session-ID": request["session"],
                },
            )
            times.append((time.perf_counter() - started) * 1000)
            statuses[response.status_code] = statuses.get(response.status_code, 0) + 1
    return statuses, times


def main() -> None:
    """Replay everything and print the status counts and the gateway's own time."""
    statuses, times = replay()
    print(f"Sent {sum(statuses.values())} requests; events are in {FOLDER / 'events'}/")
    for status, count in sorted(statuses.items()):
        print(f"  status {status}: {count}")
    p95 = statistics.quantiles(times, n=100)[94]
    print(
        "Whole trip per request with the fake model (cleaning, checks and saving included): "
        f"median {statistics.median(times):.0f} ms, p95 {p95:.0f} ms, slowest {max(times):.0f} ms"
    )


if __name__ == "__main__":
    main()
