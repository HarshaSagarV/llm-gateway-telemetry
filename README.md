# llm-gateway-telemetry

[![CI](https://github.com/HarshaSagarV/llm-gateway-telemetry/actions/workflows/ci.yml/badge.svg)](https://github.com/HarshaSagarV/llm-gateway-telemetry/actions/workflows/ci.yml)

A gateway that turns AI model traffic into evidence for abuse investigations. It redacts
secrets before saving, keeps the text readable for an analyst, and fails closed: if a record
can't be written, the request is refused. In a replay of 1,000 synthetic requests, every
request was recorded and none of the 100 planted fake secrets stayed readable.

It also checks who is asking with a key and limits how fast each key can ask. For the design
reasoning, see [docs/design.md](docs/design.md).

## Problem

Security teams have little visibility into what passes between applications and AI models.
Logging everything is risky, because prompts and answers can hold passwords, keys and
personal data. Logging nothing leaves nothing to investigate. This gateway saves the text
with secrets replaced by placeholders such as `[EMAIL_1]`, so a person can still read what
happened. It is a log source for detection, not the detector itself.

## Why this exists

A company wants its staff and apps to use an AI model without losing control of how it is
used. Put this gateway between them and the model, and every request gets its key checked,
secrets hidden in what is saved, and one searchable record written. A security team can then
ask questions of the records, such as who sent a burst of requests, who keeps repeating
jailbreak phrases, or who pasted a secret into a prompt, without the log itself becoming a
store of secrets.

### Example: a team of AI agents

An agent is a program that calls a model over and over. A team of agents can make thousands
of calls, and nobody reads them all. Because the gateway sits in the path of every call, it
gives that team three things:

- **Who:** each agent gets its own key, so every record says which agent asked.
- **Protection:** secrets and personal data are hidden before they reach the saved log, and
  the rate limit stops one runaway agent from flooding the model.
- **A record:** every call becomes a searchable row, so you can ask who used the model,
  when, how much, and whether anyone tried abuse such as repeated jailbreak phrases.
- **Cost:** each row carries an estimated cost, worked out from its token counts and a price
  list you edit (`prices.json`), so spend per agent is one SQL query.

It records and protects the calls that go through it. It does not judge whether an agent's
actions are right, and the queries only find the patterns they are written to look for. The
same idea applies to any app or chat tool that talks to a model.

## Threat model

| Question | Answer |
|---|---|
| What are we protecting? | The model from unmetered use, and the log from becoming a pile of secrets |
| Who is the attacker, and what can they do? | A caller with a key who sends bursts of requests, repeats attack phrases, spreads them over many sessions, or pastes secrets into prompts |
| What is out of scope? | Detecting brand-new jailbreaks automatically, making the model refuse things, and running at production scale |

## Architecture

```mermaid
flowchart LR
    Client -->|key + question| Gateway
    Gateway -->|original text| Model[Local model]
    Model -->|answer| Gateway
    Gateway -->|answer| Client
    Gateway -->|redacted record| Log[(Parquet files)]
    Log --> SQL[DuckDB queries]
```

The model receives the original text. Only the saved record is redacted. If a record cannot
be written, the gateway refuses the request instead of answering without a log.

## Quickstart

### Getting started

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and
   [Ollama](https://ollama.com/), and make sure both are running.
2. Download a model in Ollama, for example `ollama pull <your-model>`, and note its name.
3. Download the project:

   ```sh
   git clone https://github.com/HarshaSagarV/llm-gateway-telemetry
   cd llm-gateway-telemetry
   ```

4. Start the gateway. It listens on `http://localhost:8000`, on your computer only:

   ```sh
   docker compose up gateway
   ```

5. In a second terminal, in the same folder, make your own key. The first run creates a
   random secret in `data/key_secret.txt`, so nobody else's key works for you:

   ```sh
   docker compose run --rm dev uv run python -m app.keys key-01
   ```

6. Send a request with that key, as shown in "Using it with your own chat app" below.
7. Look at what was recorded in `data/events/`: see [docs/log-schema.md](docs/log-schema.md).
8. Optional: replay the 1,000 synthetic requests and score the records (see "Replaying the
   synthetic requests" below).

### Keys

Every request needs a key in the header `Authorization: Bearer <key>`. The keys are made
from a random secret, created on first use in `data/key_secret.txt` (not committed). Print
the key for any caller name with `python -m app.keys <name>`, as in step 5 above.

### Using it with your own chat app

The gateway speaks the same format as OpenAI-style chat APIs. In any app or script that lets
you set the server address, use `http://localhost:8000` instead of the model's own address
and send the key in the header. For example:

```sh
curl http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer <key>" \
  -H "Content-Type: application/json" \
  -d '{"model": "<your-model>", "messages": [{"role": "user", "content": "Hello"}]}'
```

Use the name of any model you have installed in Ollama in place of `<your-model>`.

Streaming is not supported and is refused with `400`, so that nothing goes unrecorded.

An unknown key gets `401`. A key that sends more than 5 requests in 10 seconds gets `429`.
The cost estimate uses the example rates in `prices.json`: replace them with your provider's
real prices (local models are free to run, so pick the rates you want to compare against).
Every request is recorded in `data/events/`: see [docs/log-schema.md](docs/log-schema.md).

### Replaying the synthetic requests

To replay the 1,000 synthetic requests and check the records against the answer key:

```sh
docker compose run --rm dev uv run python -m app.replay
docker compose run --rm dev uv run python -m app.evaluate
```

### For development

You need [uv](https://docs.astral.sh/uv/) and `make`.

```sh
make setup   # install dependencies and git hooks
make test    # run the tests
make run     # print how to use the project
```

Or run everything inside a Linux container:

```sh
docker compose run --rm dev uv run pytest
docker compose run --rm dev uv run pre-commit run --all-files
```

To build the container image and check it runs (it prints how to use the project):

```sh
docker build -t app .
docker run --rm app
```

## Results

All figures use synthetic data: 850 ordinary requests, 100 with planted fake secrets and 50
abusive ones, each with an answer key. The replay uses the real gateway code with a fake
model that answers instantly and a simulated clock.

| Check | Result |
|---|---|
| Requests sent, events recorded | 1,000 and 1,000, none missing, none doubled |
| Answered, turned away by the rate limit | 995 and 5 (all from the one key that sent a burst) |
| Planted secrets still readable in saved prompts or answers | 0 of 100 |
| Ordinary requests wrongly changed | 0 of 900 |
| SQL query for repeated attack phrases | Finds all three planted abusers, including one that spread 10 requests over 10 sessions |
| Gateway time per request, fake model | Median 58 ms, 95% under 74 ms |

Timing with a real local model (20 short questions, one at a time):

| Measure | Result |
|---|---|
| Model time | Median 3.2 s, 95% under 12.1 s, slowest 15.0 s |
| Added by the gateway (key check, redaction, saving) | About 75 to 145 ms per request |

Nearly all the wait is the model, and it grows with the length of the answer: a 9-token
answer took 0.12 s, a 1,789-token answer took 12 s.

Redaction was first built with patterns alone, then Microsoft
[Presidio](https://microsoft.github.io/presidio/) was added on top to catch names and places
that patterns cannot. Both together caught every planted secret.

### Why the test data is synthetic

Real traffic is private, and in real traffic nobody knows the right answers. Made-up
requests let the test plant fake secrets and fake abuse in known places, so the result can
be scored: how many were caught, how many were missed, how many ordinary requests were
wrongly changed. No real personal data or secrets are used anywhere.

## Limitations

- The test data is synthetic and was written by the same code that planted the abuse, so
  the attack query proves the pieces fit together, not that unknown attacks would be found.
- Redaction can miss secrets that are written in unusual ways, and it can hide harmless
  words that look like names or places. It is a way to lower exposure, not a guarantee.
- The timing run is small: 20 short questions from one caller on one laptop with a warm
  model. Speed depends on the model and the hardware. It is not a load test.
- The gateway protects and records the traffic that goes through it.
- Events are stored one file per request, which suits thousands of requests, not millions.

## Ethical use

For learning and defensive research. Test only systems you own or have written
permission to test. Use synthetic data: no real personal data or secrets.

## License

[MIT](LICENSE). See also [SECURITY.md](SECURITY.md) for how to report a problem.

## Sources

- [Microsoft Presidio](https://microsoft.github.io/presidio/)
- [DuckDB](https://duckdb.org/docs/)
- [FastAPI](https://fastapi.tiangolo.com/)
- [Ollama](https://ollama.com/)
