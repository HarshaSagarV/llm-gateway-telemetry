"""What `python -m app` prints: how to use the project."""

USAGE = """LLM gateway telemetry

Start the gateway:        docker compose up gateway
Print a key for a caller: python -m app.keys key-01
Replay the test data:     python -m app.replay
Check the records:        python -m app.evaluate

See README.md for the full steps.
"""


def main() -> None:
    """Print how to use the project."""
    print(USAGE, end="")
