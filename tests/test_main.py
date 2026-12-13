import pytest

from app.main import greet, main


def test_greet() -> None:
    assert greet("Harsha") == "Hello, Harsha!"


def test_main_prints_greeting(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    assert capsys.readouterr().out == "Hello, world!\n"
