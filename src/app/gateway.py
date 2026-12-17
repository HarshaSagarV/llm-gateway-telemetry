"""Gateway: check who is asking and how often, then pass the request to the model."""

import functools
import os
from typing import Annotated, Any

import httpx
from fastapi import FastAPI, Header, HTTPException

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


def check_caller(authorization: str | None) -> str:
    """Return the caller's key, or refuse the request."""
    key = (authorization or "").removeprefix("Bearer ")
    if key not in valid_keys():
        raise HTTPException(401, "Missing or unknown API key")
    if not limiter.allow(key):
        raise HTTPException(429, "Too many requests, slow down")
    return key


def ask_model(request: dict[str, Any]) -> dict[str, Any]:
    """Send the request to Ollama and return its reply."""
    response = httpx.post(f"{OLLAMA_URL}/v1/chat/completions", json=request, timeout=120)
    response.raise_for_status()  # treat an error reply as a failure
    reply: dict[str, Any] = response.json()
    return reply


@app.post("/v1/chat/completions")
def chat(
    request: dict[str, Any], authorization: Annotated[str | None, Header()] = None
) -> dict[str, Any]:
    """Run for every request that arrives at this address."""
    check_caller(authorization)  # first, so refused requests never reach the model
    if request.get("stream"):
        raise HTTPException(400, "Streaming is not supported")
    try:
        return ask_model(request)
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(502, "The model did not answer") from error
