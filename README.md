# llm-gateway-telemetry

A gateway in front of an AI model that records privacy-aware events for abuse investigation. Early design stage: see [docs/design.md](docs/design.md).

## Problem

What goes wrong today, and why it matters.

## Threat model

| Question | Answer |
|---|---|
| What are we protecting? | |
| Who is the attacker, and what can they do? | |
| What is out of scope? | |

## Architecture

```mermaid
flowchart LR
    Input --> App --> Output
```

## Quickstart

You need [uv](https://docs.astral.sh/uv/) and `make`.

```sh
make setup   # install dependencies and git hooks
make test    # run the tests
make run     # run the program
```

Or run everything inside a Linux container:

```sh
docker compose run --rm dev uv run pytest
docker compose run --rm dev uv run pre-commit run --all-files
```

To start the gateway on `http://localhost:8000` (needs [Ollama](https://ollama.com/) running):

```sh
docker compose up gateway
```

Every request needs a key in the header `Authorization: Bearer <key>`. The keys are made
from a random secret, created on first use in `data/key_secret.txt` (not committed). To
print the key for the test caller `key-01`:

```sh
docker compose run --rm dev uv run python -m app.keys key-01
```

Every request is recorded in `data/events/`: see [docs/log-schema.md](docs/log-schema.md).

An unknown key gets `401`. A key that sends more than 5 requests in 10 seconds gets `429`.

To run the packaged program:

```sh
docker build -t app .
docker run --rm app
```

## Results

Numbers, compared with at least one baseline, and where it fails.

## Limitations

What this does not do, and what has not been tested.

## What I would do next

## Ethical use

For learning and defensive research. Test only systems you own or have written
permission to test. Use synthetic data: no real personal data or secrets.

## Sources
