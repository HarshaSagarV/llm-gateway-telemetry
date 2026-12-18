"""Make API keys from a random secret that stays on this computer.

The code is public; the secret is not. Print one caller's key with:
    python -m app.keys key-01
"""

import hashlib
import hmac
import os
import secrets
import sys
from pathlib import Path

# The secret lives in data/, which git ignores.
SECRET_FILE = Path("data/key_secret.txt")
# The callers in the synthetic data: 20 ordinary users and 4 kinds of abuse.
CALLERS = [f"key-{n:02d}" for n in [*range(1, 21), 90, 91, 92, 93]]


def load_secret(path: Path = SECRET_FILE) -> str:
    """Return the secret, creating a random one the first time."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        # Write a full file first, then give it the real name, so nobody reads half a secret.
        draft = path.with_suffix(f".{os.getpid()}.tmp")
        draft.write_text(secrets.token_hex(32), encoding="utf-8")
        draft.replace(path)
    return path.read_text(encoding="utf-8").strip()


def make_key(caller: str, secret: str) -> str:
    """Return the key for one caller. Same caller and secret, same key."""
    digest = hmac.new(secret.encode(), caller.encode(), hashlib.sha256).hexdigest()
    return f"sk-local-{digest[:32]}"


def keyed_hash(value: str, secret: str, purpose: str) -> str:
    """Return a short fingerprint of `value` that only someone with the secret can recreate.

    The same value gives the same fingerprint, so records can be matched, but the value
    cannot be read back out of it.
    """
    purpose_key = hmac.new(secret.encode(), purpose.encode(), hashlib.sha256).digest()
    return hmac.new(purpose_key, value.encode(), hashlib.sha256).hexdigest()[:32]


def main() -> None:
    """Print the key for the caller named on the command line."""
    caller = sys.argv[1] if len(sys.argv) > 1 else CALLERS[0]
    if caller not in CALLERS:
        sys.exit(f"Unknown caller: {caller}")
    print(make_key(caller, load_secret()))


if __name__ == "__main__":
    main()
