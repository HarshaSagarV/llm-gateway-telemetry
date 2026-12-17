from pathlib import Path

from app.generate_data import generate
from app.keys import CALLERS, load_secret, make_key


def test_secret_is_created_once_and_reused(tmp_path: Path) -> None:
    path = tmp_path / "data" / "secret.txt"

    first = load_secret(path)

    assert len(first) == 64
    assert load_secret(path) == first


def test_each_caller_and_secret_gives_its_own_key() -> None:
    assert make_key("key-01", "a") == make_key("key-01", "a")
    assert make_key("key-01", "a") != make_key("key-02", "a")
    assert make_key("key-01", "a") != make_key("key-01", "b")


def test_every_caller_in_the_test_data_is_known() -> None:
    requests, _ = generate()

    assert {r["key"] for r in requests} <= set(CALLERS)
