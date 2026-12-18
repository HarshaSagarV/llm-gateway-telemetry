from pathlib import Path

import pytest

from app import events


def test_flattens_messages_including_odd_content() -> None:
    request = {
        "messages": [
            {"role": "system", "content": "Be brief."},
            {"role": "user", "content": [{"type": "text", "text": "Hi"}]},
            "not a message",
        ]
    }

    assert (
        events.prompt_text(request) == 'system: Be brief.\nuser: [{"type": "text", "text": "Hi"}]'
    )


def test_reads_tool_calls_and_tokens_from_a_reply() -> None:
    reply = {
        "choices": [
            {"message": {"content": None, "tool_calls": [{"function": {"name": "search"}}]}}
        ],
        "usage": {"prompt_tokens": 3, "completion_tokens": 4},
    }

    assert events.reply_parts(reply) == ("", "search", 3, 4)
    assert events.reply_parts(None) == ("", "", None, None)


def test_ready_is_false_when_the_folder_cannot_be_made(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(events, "EVENT_DIR", blocker / "events")  # a file is in the way

    assert not events.ready()
