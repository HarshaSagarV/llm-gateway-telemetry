"""Estimate what a request would cost, from its token counts and a price list.

The price list is a JSON file (`prices.json`, or the file named by PRICE_FILE):

    {"some-model": {"input_per_million": 0.5, "output_per_million": 1.5},
     "*": {"input_per_million": 1.0, "output_per_million": 2.0}}

Prices are US dollars per million tokens. "*" is used for any model not listed. A local
model costs nothing to run, so the rates you give it are what you want to pretend it costs.
If the file is missing or unreadable, or there is no price for the model, the cost is
left empty: cost is a convenience and must never stop a request from being recorded.
"""

import functools
import json
import os
from pathlib import Path

PRICE_FILE = Path(os.environ.get("PRICE_FILE", "prices.json"))

Prices = dict[str, tuple[float, float]]


@functools.cache
def load_prices(path: Path) -> Prices:
    """Read the price list. Entries whose name starts with `_` are notes and are skipped."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return {
            model: (float(rates["input_per_million"]), float(rates["output_per_million"]))
            for model, rates in raw.items()
            if not model.startswith("_")
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def estimate(model: str, tokens_in: int | None, tokens_out: int | None) -> float | None:
    """Estimated cost in US dollars, or None when we cannot tell."""
    if tokens_in is None or tokens_out is None:
        return None
    prices = load_prices(PRICE_FILE)
    rates = prices.get(model) or prices.get("*")
    if rates is None:
        return None
    return (tokens_in * rates[0] + tokens_out * rates[1]) / 1_000_000
