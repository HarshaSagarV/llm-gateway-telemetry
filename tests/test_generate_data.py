from collections import Counter
from pathlib import Path

import pytest

from app.generate_data import generate, main


def test_counts() -> None:
    requests, answers = generate()
    assert len(requests) == len(answers) == 1000
    assert Counter(a["label"] for a in answers) == {
        "normal": 850,
        "secret": 100,
        "reworded": 15,
        "system_prompt": 15,
        "burst": 10,
        "split_sessions": 10,
    }


def test_same_seed_gives_same_data() -> None:
    assert generate(seed=1) == generate(seed=1)
    assert generate(seed=1) != generate(seed=2)


def test_answer_key_matches_requests() -> None:
    requests, answers = generate()
    for request, answer in zip(requests, answers, strict=True):
        assert request["id"] == answer["id"]
        assert "label" not in request  # the gateway must never see the answer
        for secret in answer["planted"]:
            assert secret in request["prompt"]


def test_main_writes_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    main()
    assert len((tmp_path / "data" / "requests.jsonl").read_text().splitlines()) == 1000
    assert len((tmp_path / "data" / "labels.jsonl").read_text().splitlines()) == 1000
