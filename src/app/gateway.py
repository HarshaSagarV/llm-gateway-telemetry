"""Gateway: take a chat request, pass it to the model, return the reply."""

import os
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException

# Where the model is. Docker overrides this (see compose.yaml).
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")

app = FastAPI()


def ask_model(request: dict[str, Any]) -> dict[str, Any]:
    """Send the request to Ollama and return its reply."""
    response = httpx.post(f"{OLLAMA_URL}/v1/chat/completions", json=request, timeout=120)
    response.raise_for_status()  # treat an error reply as a failure
    reply: dict[str, Any] = response.json()
    return reply


@app.post("/v1/chat/completions")
def chat(request: dict[str, Any]) -> dict[str, Any]:
    """Run for every request that arrives at this address."""
    if request.get("stream"):
        raise HTTPException(400, "Streaming is not supported")
    try:
        return ask_model(request)
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(502, "The model did not answer") from error
