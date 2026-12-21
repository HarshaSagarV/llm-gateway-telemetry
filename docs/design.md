# Design note: llm-gateway-telemetry

Status: implemented as described below. The README has the results and limits.

## Problem

Security teams have little visibility into what passes between applications and AI
models. This gateway records each exchange as a structured, privacy-aware event, so
known abuse can be detected and unusual behaviour, including new jailbreaks, can be
investigated. It is a log source for SIEM-style detection, not the detector itself.

## How a request flows

Client → gateway (check key, rate limit, forward) → local model (Ollama) → gateway
(redact, record) → client. The log is stored as Parquet and queried with DuckDB.

![Architecture diagram](gateway-architecture.png)

## Decision: store redacted text

| Option | Why not, or why |
|---|---|
| Hashes only | A paraphrase changes the hash, so investigation is very limited |
| Full text | Most visibility, but too damaging if stolen, and hard to justify under privacy rules |
| **Redacted text (chosen)** | Keeps meaning for investigation and lowers exposure. Masking can miss things |

## What each event records

- Request ID, time, session ID, keyed hash of the API key, model
- Redacted prompt and response, with typed placeholders (`[EMAIL_1]`, `[API_KEY_1]`)
- Keyed hashes of the prompt and response
- Count of masked items
- Tool calls, tokens in and out, latency, status

"Refused or not" is not recorded, because detecting it reliably needs its own test.

## Threats

| Threat | Response |
|---|---|
| Calling the model directly, around the gateway | Out of scope for this build, where the model runs on the same computer. A deployment should put the model on a private network that only the gateway can reach |
| Overloading the gateway | Rate limit per key; if it cannot log, it does not forward |
| Unlogged paths, such as streaming | Reject what is not supported |
| Session splitting | Record the key hash so sessions can be grouped |
| Rotating jailbreaks, many slow keys, disguised text | Known limitation |
| Stolen logs, or text crafted to mislead whoever reads them | Known limitation: treat logs as sensitive and untrusted |

## Done means

1. 1,000 synthetic requests give exactly 1,000 events, including failed and rejected ones.
2. Redaction is measured on planted fake data: caught, missed, wrongly masked.
3. SQL queries find the abuse patterns planted in the test data.
4. `docker compose up gateway` starts it, the log schema is documented, p95 latency is
   reported, and tests pass.
