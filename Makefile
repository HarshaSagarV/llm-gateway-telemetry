.PHONY: setup test lint run audit

# One-time setup after cloning
setup:
	uv sync
	uv run pre-commit install

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

run:
	uv run python -m app

# Check dependencies for known vulnerabilities
audit:
	uv run pip-audit --skip-editable
