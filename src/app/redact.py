"""Replace secrets and personal details with placeholders such as [EMAIL_1].

Two layers: patterns (regex) for things with a fixed shape, then Presidio, which also
understands language, for names, places and some identifiers.
"""

import functools
import re

from presidio_analyzer import AnalyzerEngine


def passes_luhn(number: str) -> bool:
    """The checksum real card numbers satisfy. It rules out most random digit runs."""
    digits = [int(c) for c in number if c.isdigit()]
    total = sum(digits[-1::-2])
    total += sum(sum(divmod(2 * d, 10)) for d in digits[-2::-2])
    return total % 10 == 0


# Layer 1. One (label, pattern) pair per kind of secret. Order matters: longer shapes go first.
# A group named "secret" means "hide only this part".
PATTERNS = [
    (
        "PRIVATE_KEY",
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)",
                   re.DOTALL),
    ),
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    # Keys with a known start: sk-..., AWS (AKIA...), GitHub (ghp_...)
    ("API_KEY", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{6,}|AKIA[0-9A-Z]{16}|gh[pousr]_\w{30,})")),
    ("TOKEN", re.compile(r"(?i)\bbearer\s+(?P<secret>[\w.~+/-]{8,}=*)")),
    ("CARD", re.compile(r"(?<!\w)\d(?:[ -]?\d){12,18}(?!\w)")),
    ("SSN", re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])")),
    (
        "PHONE",
        re.compile(r"(?<![\w-])(?:\+\d{1,3}[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}"
                   r"(?![\w-])"),
    ),
    (
        "PASSWORD",
        # "password: x", "password=x", or "password is x" when x has a digit or symbol
        re.compile(r"(?i)\b(?:password|passwd|pwd)(?:\s*[:=]\s*|\s+is\s+(?=\S*[\d!@#$%^&*]))"
                   r"(?P<secret>\S+?)(?=[.,;]?(?:\s|$))"),
    ),
]  # fmt: skip

# Layer 2. Presidio's name for a kind of data, and the label we write instead.
# Dates and IP addresses are left alone: they are everywhere in ordinary prompts, and
# hiding them would make the records less useful for spotting abuse.
PRESIDIO_LABELS = {
    "PERSON": "PERSON",
    "LOCATION": "LOCATION",
    "PHONE_NUMBER": "PHONE",
    "EMAIL_ADDRESS": "EMAIL",
    "CREDIT_CARD": "CARD",
    "US_SSN": "SSN",
    "US_BANK_NUMBER": "BANK_ACCOUNT",
    "IBAN_CODE": "BANK_ACCOUNT",
    "US_PASSPORT": "ID_NUMBER",
    "US_DRIVER_LICENSE": "ID_NUMBER",
}


class Placeholders:
    """Hands out [LABEL_n]. The same secret always gets the same placeholder."""

    def __init__(self) -> None:
        self.given: dict[tuple[str, str], str] = {}
        self.hidden = 0  # how many places were hidden

    def get(self, label: str, secret: str) -> str:
        """Return the placeholder for this secret, making a new one if needed."""
        self.hidden += 1
        if (label, secret) not in self.given:
            number = 1 + sum(1 for other, _ in self.given if other == label)
            self.given[(label, secret)] = f"[{label}_{number}]"
        return self.given[(label, secret)]


@functools.cache  # loading the language model takes seconds, so do it once
def analyzer() -> AnalyzerEngine:
    """Presidio's detector."""
    return AnalyzerEngine()


def hide_by_pattern(text: str, placeholders: Placeholders) -> str:
    """Layer 1: hide everything that has a recognisable shape."""
    for label, pattern in PATTERNS:

        def swap(match: re.Match[str], label: str = label) -> str:
            whole = match.group(0)
            secret = match.groupdict().get("secret") or whole
            if label == "CARD" and not passes_luhn(secret):
                return whole
            return whole.replace(secret, placeholders.get(label, secret))

        text = pattern.sub(swap, text)
    return text


def hide_by_meaning(text: str, placeholders: Placeholders) -> str:
    """Layer 2: ask Presidio what else looks personal, and hide it."""
    found = analyzer().analyze(text=text, language="en", entities=list(PRESIDIO_LABELS))
    found.sort(key=lambda hit: (hit.start, -(hit.end - hit.start)))  # earliest, then longest
    pieces: list[str] = []
    position = 0
    for hit in found:
        if hit.start < position:
            continue  # overlaps one we already hid
        pieces.append(text[position : hit.start])
        secret = text[hit.start : hit.end]
        pieces.append(placeholders.get(PRESIDIO_LABELS[hit.entity_type], secret))
        position = hit.end
    pieces.append(text[position:])
    return "".join(pieces)


def redact_all(texts: list[str]) -> tuple[list[str], int]:
    """Hide secrets in several texts. The same secret gets the same placeholder in all of them."""
    placeholders = Placeholders()
    cleaned = [hide_by_meaning(hide_by_pattern(t, placeholders), placeholders) for t in texts]
    return cleaned, placeholders.hidden


def redact(text: str) -> tuple[str, int]:
    """Return the text with secrets hidden, and how many were hidden."""
    cleaned, hidden = redact_all([text])
    return cleaned[0], hidden
