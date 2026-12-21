"""Build one event for each request and save it as a Parquet file.

Each event is its own small file in EVENT_DIR. DuckDB reads them all as one table:
    SELECT * FROM 'data/events/*.parquet'
"""

import functools
import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from app import cost
from app.keys import keyed_hash, load_secret
from app.redact import redact_all

EVENT_DIR = Path(os.environ.get("EVENT_DIR", "data/events"))
# Longest text we clean and keep, so one huge request cannot stall the gateway.
MAX_TEXT = 50_000

COLUMNS = [
    ("request_id", "VARCHAR"),
    ("time", "TIMESTAMP"),  # UTC
    ("session_id", "VARCHAR"),
    ("key_hash", "VARCHAR"),
    ("model", "VARCHAR"),
    ("prompt", "VARCHAR"),  # secrets hidden
    ("response", "VARCHAR"),  # secrets hidden
    ("prompt_hash", "VARCHAR"),
    ("response_hash", "VARCHAR"),
    ("masked_count", "INTEGER"),
    ("tool_calls", "VARCHAR"),
    ("tokens_in", "INTEGER"),
    ("tokens_out", "INTEGER"),
    ("cost_usd", "DOUBLE"),  # estimate from prices.json, empty if unknown
    ("latency_ms", "INTEGER"),
    ("status", "INTEGER"),
]
Event = dict[str, Any]


@functools.cache
def secret() -> str:
    """The local secret used for fingerprints."""
    return load_secret()


def ready() -> bool:
    """Can we write to the log right now?"""
    try:
        EVENT_DIR.mkdir(parents=True, exist_ok=True)
        probe = EVENT_DIR / f".probe-{uuid.uuid4().hex}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError:
        return False
    return True


def prompt_text(request: Event) -> str:
    """Flatten the messages into one text, one line per message."""
    lines = []
    for message in request.get("messages") or []:
        if isinstance(message, dict):
            content = message.get("content")
            text = content if isinstance(content, str) else json.dumps(content)
            lines.append(f"{message.get('role', '?')}: {text}")
    return "\n".join(lines)


def reply_parts(reply: Event | None) -> tuple[str, str, int | None, int | None]:
    """Pull out the answer text, tool names and token counts from the model's reply."""
    if not reply:
        return "", "", None, None
    choice = (reply.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    text = message.get("content") or ""
    calls = [c.get("function", {}).get("name", "?") for c in message.get("tool_calls") or []]
    usage = reply.get("usage") or {}
    return str(text), ",".join(calls), usage.get("prompt_tokens"), usage.get("completion_tokens")


def make_event(
    request: Event,
    reply: Event | None,
    *,
    request_id: str,
    session_id: str,
    presented_key: str,
    trusted: bool,
    status: int,
    latency_ms: int,
) -> Event:
    """Describe one request. Text is kept only for callers whose key was accepted."""
    prompt = prompt_text(request)
    answer, tool_calls, tokens_in, tokens_out = reply_parts(reply)
    saved_prompt = saved_response = ""
    masked = 0
    if trusted:  # unknown callers cost us nothing: we only keep fingerprints
        (saved_prompt, saved_response), masked = redact_all([prompt[:MAX_TEXT], answer[:MAX_TEXT]])
    return {
        "request_id": request_id,
        "time": datetime.now(UTC).replace(tzinfo=None),
        "session_id": session_id,
        "key_hash": keyed_hash(presented_key, secret(), "key") if presented_key else "",
        "model": str(request.get("model") or ""),
        "prompt": saved_prompt,
        "response": saved_response,
        "prompt_hash": keyed_hash(prompt, secret(), "prompt"),
        "response_hash": keyed_hash(answer, secret(), "response") if answer else "",
        "masked_count": masked,
        "tool_calls": tool_calls,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": cost.estimate(str(request.get("model") or ""), tokens_in, tokens_out),
        "latency_ms": latency_ms,
        "status": status,
    }


def write_event(event: Event) -> None:
    """Save the event as one Parquet file. Raises if it cannot."""
    EVENT_DIR.mkdir(parents=True, exist_ok=True)
    stem = f"{event['time']:%Y%m%dT%H%M%S}-{uuid.uuid4().hex}"
    draft = EVENT_DIR / f"{stem}.tmp"
    connection = duckdb.connect()
    try:
        columns = ", ".join(f"{column} {kind}" for column, kind in COLUMNS)
        connection.execute(f"CREATE TABLE event ({columns})")  # noqa: S608
        marks = ", ".join("?" for _ in COLUMNS)
        connection.execute(f"INSERT INTO event VALUES ({marks})", [event[c] for c, _ in COLUMNS])  # noqa: S608
        # The path is built here from a fixed folder and a random name, never from user input.
        connection.execute(f"COPY event TO '{draft.as_posix()}' (FORMAT parquet)")  # noqa: S608
    finally:
        connection.close()
    draft.replace(EVENT_DIR / f"{stem}.parquet")  # appears whole or not at all
