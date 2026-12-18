"""Compare redaction with the answer key: what was caught, missed or wrongly hidden?

Run it with: python -m app.measure_redaction
"""

from app.generate_data import generate
from app.redact import redact


def measure() -> dict[str, int]:
    """Redact every synthetic request and count the results."""
    requests, answers = generate()
    totals = {"planted": 0, "caught": 0, "missed": 0, "wrongly_hidden": 0}
    for request, answer in zip(requests, answers, strict=True):
        clean, hidden = redact(request["prompt"])
        caught = sum(1 for secret in answer["planted"] if secret not in clean)
        totals["planted"] += len(answer["planted"])
        totals["caught"] += caught
        totals["missed"] += len(answer["planted"]) - caught
        totals["wrongly_hidden"] += max(hidden - caught, 0)
    return totals


def main() -> None:
    """Print the counts."""
    for name, count in measure().items():
        print(f"{name}: {count}")


if __name__ == "__main__":
    main()
