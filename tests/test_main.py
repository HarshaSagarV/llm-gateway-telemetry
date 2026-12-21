import pytest

from app.main import main


def test_main_explains_how_to_start(capsys: pytest.CaptureFixture[str]) -> None:
    main()

    output = capsys.readouterr().out
    assert "docker compose up gateway" in output
    assert "python -m app.replay" in output
