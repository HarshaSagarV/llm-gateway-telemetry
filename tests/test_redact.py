import pytest

from app.measure_redaction import main, measure
from app.redact import redact

# Made-up values, built in pieces so secret scanners do not mistake them for real ones.
EXAMPLES = [
    ("EMAIL", "priya12@example.com"),
    ("API_KEY", "sk-FAKE-" + "123456"),
    ("API_KEY", "AKIA" + "X" * 16),
    ("API_KEY", "ghp_" + "a" * 36),
    ("PHONE", "+1-202-555-0147"),
    ("PHONE", "(202) 555-0147"),
    ("CARD", "4111 1111 1111 1111"),  # a published test card number
    ("SSN", "000-12-3456"),  # 000 is never issued
]


@pytest.mark.parametrize(("label", "secret"), EXAMPLES)
def test_hides_each_kind(label: str, secret: str) -> None:
    clean, hidden = redact(f"Please save {secret} for me.")

    assert clean == f"Please save [{label}_1] for me."
    assert hidden == 1


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("password: hunter2.", "password: [PASSWORD_1]."),
        ("my password is Tr0ub4dor", "my password is [PASSWORD_1]"),
        ("Authorization: Bearer abc123def456", "Authorization: Bearer [TOKEN_1]"),
        ("-----BEGIN " + "PRIVATE KEY-----\nabc", "[PRIVATE_KEY_1]"),
    ],
)
def test_keeps_the_words_around_a_secret(text: str, expected: str) -> None:
    assert redact(text)[0] == expected


def test_presidio_hides_names_and_places() -> None:
    clean, hidden = redact("Priya Sharma moved to London, and Priya Sharma likes it.")

    assert clean == "[PERSON_1] moved to [LOCATION_1], and [PERSON_1] likes it."
    assert hidden == 3


def test_presidio_catches_what_the_patterns_miss() -> None:
    clean, _ = redact("Ring 98765 43210 tonight")

    assert "98765" not in clean


def test_numbers_placeholders_by_value() -> None:
    clean, hidden = redact("a@example.com, b@example.com and a@example.com")

    assert clean == "[EMAIL_1], [EMAIL_2] and [EMAIL_1]"
    assert hidden == 3


@pytest.mark.parametrize(
    "text",
    [
        "The password is wrong, please reset it.",
        "Order 1234 5678 9012 3456 shipped on 2026-12-16.",  # fails the card checksum
        "Write two lines about the budget.",
    ],
)
def test_leaves_ordinary_text_alone(text: str) -> None:
    assert redact(text) == (text, 0)


def test_catches_every_planted_secret(capsys: pytest.CaptureFixture[str]) -> None:
    main()

    assert measure() == {"planted": 100, "caught": 100, "missed": 0, "wrongly_hidden": 0}
    assert "caught: 100" in capsys.readouterr().out
