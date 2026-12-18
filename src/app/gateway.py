"""Gateway: check who is asking and how often, pass the request to the model, record it."""

import functools
import os
import re
import time
import uuid
from typing import Annotated, Any

import httpx
from fastapi import FastAPI, Header, HTTPException

from app import events
from app.keys import CALLERS, load_secret, make_key
from app.ratelimit import RateLimiter

# Where the model is. Docker overrides this (see compose.yaml).
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")

limiter = RateLimiter(
    limit=int(os.environ.get("RATE_LIMIT", "5")),
    window=float(os.environ.get("RATE_WINDOW_SECONDS", "10")),
)

app = FastAPI()


@functools.cache  # work the list out once, then remember it
def valid_keys() -> set[str]:
    """The keys that are let in."""
    secret = load_secret()
    return {make_key(caller, secret) for caller in CALLERS}


def check_caller(key: str) -> None:
    """Refuse the request if the key is unknown or has sent too much."""
    if key not in valid_keys():
        raise HTTPException(401, "Missing or unknown API key")
    if not limiter.allow(key):
        raise HTTPException(429, "Too many requests, slow down")


def ask_model(request: dict[str, Any]) -> dict[str, Any]:
    """Send the request to Ollama and return its reply."""
    response = httpx.post(f"{OLLAMA_URL}/v1/chat/completions", json=request, timeout=120)
    response.raise_for_status()  # treat an error reply as a failure
    reply: dict[str, Any] = response.json()
    return reply


def clean_id(value: str | None) -> str:
    """Use the caller's own ID if it looks harmless, otherwise make one."""
    if value and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        return value
    return uuid.uuid4().hex


@app.post("/v1/chat/completions")
def chat(
    request: dict[str, Any],
    authorization: Annotated[str | None, Header()] = None,
    x_session_id: Annotated[str | None, Header()] = None,
    x_request_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Run for every request that arrives at this address."""
    if not events.ready():
        raise HTTPException(503, "The log cannot be written, so nothing is forwarded")

    started = time.perf_counter()
    key = (authorization or "").removeprefix("Bearer ")
    reply: dict[str, Any] | None = None
    failure: HTTPException | None = None
    try:
        check_caller(key)  # first, so refused requests never reach the model
        if request.get("stream"):
            raise HTTPException(400, "Streaming is not supported")
        try:
            reply = ask_model(request)
        except (httpx.HTTPError, ValueError) as error:
            raise HTTPException(502, "The model did not answer") from error
    except HTTPException as error:
        failure = error

    event = events.make_event(
        request,
        reply,
        request_id=clean_id(x_request_id),
        session_id=clean_id(x_session_id) if x_session_id else "",
        presented_key=key,
        trusted=key in valid_keys(),
        status=failure.status_code if failure else 200,
        latency_ms=round((time.perf_counter() - started) * 1000),
    )
    try:
        events.write_event(event)
    except Exception as error:  # fail closed: no record means no reply
        raise HTTPException(500, "The log could not be written") from error

    if failure:
        raise failure
    assert reply is not None  # noqa: S101 (no failure means the model answered)
    return reply
