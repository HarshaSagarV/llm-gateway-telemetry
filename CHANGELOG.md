# Changelog

All notable changes to this project are listed here.

## [Unreleased]

### Added

- Gateway with an OpenAI-style `POST /v1/chat/completions` endpoint in front of a local model.
- API keys made from a local secret, a per-key rate limit, and refusal of streaming.
- Redaction of secrets and personal data in saved records, using patterns plus Microsoft Presidio.
- One Parquet event per request, searchable with DuckDB, documented in `docs/log-schema.md`.
- Estimated cost per request (`cost_usd`), from token counts and the rates in `prices.json`.
- Fail-closed logging: if a record cannot be written, the request is not answered.
- Generator for 1,000 synthetic requests with an answer key, plus replay and evaluation scripts.
- Docker Compose setup for the gateway and a development container, and CI checks.
