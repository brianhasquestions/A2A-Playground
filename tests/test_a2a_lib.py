"""Unit tests for the shared a2a helper library (no servers)."""

import time

import pytest

from a2a import client, config, server


def test_make_task_shape():
    task = server.make_task(
        [server.artifact("a", [server.text_part("hi")])],
        state="completed",
        status_message="done",
    )
    assert task["status"]["state"] == "completed"
    assert task["status"]["message"]["parts"][0]["text"] == "done"
    assert task["artifacts"][0]["parts"][0]["text"] == "hi"


def test_agent_card_auth_scheme():
    card = server.agent_card("x", "d", 9000, [], requires_auth=True)
    assert card["securitySchemes"]["bearer"]["scheme"] == "bearer"
    assert card["security"] == [{"bearer": []}]
    plain = server.agent_card("y", "d", 9000, [])
    assert "securitySchemes" not in plain


def test_extract_helpers():
    msg = {"parts": [
        {"kind": "text", "text": "hello"},
        {"kind": "data", "data": {"n": 1}},
    ]}
    assert server.extract_text(msg) == "hello"
    assert server.extract_data(msg) == {"n": 1}


def test_timedtask_advances_with_time():
    plan = [
        {"after": 0.0, "state": "working", "note": "start"},
        {"after": 5.0, "state": "completed", "note": "end", "artifacts": []},
    ]
    fresh = server.TimedTask("id", "ctx", plan, created_at=time.time())
    assert fresh.snapshot()["status"]["state"] == "working"

    aged = server.TimedTask("id", "ctx", plan, created_at=time.time() - 10)
    assert aged.snapshot()["status"]["state"] == "completed"


def test_taskstore_missing_id_raises():
    store = server.TaskStore()
    with pytest.raises(server.A2AError):
        store.snapshot("nope")


def test_client_message_and_readers():
    msg = client.build_message(text="hi", data={"k": "v"})
    assert msg["parts"][0]["text"] == "hi"
    assert msg["parts"][1]["data"] == {"k": "v"}

    task = server.make_task(
        [server.artifact("a", [server.text_part("out"),
                               server.data_part({"z": 9})])],
        status_message="note",
    )
    assert client.task_text(task) == "out"
    assert client.task_data(task) == {"z": 9}
    assert client.status_note(task) == "note"


def test_config_defaults(monkeypatch):
    # With no config.toml and no env var, there's no key and a default model.
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    config.load_config.cache_clear()
    assert config.get_model() == "claude-opus-4-8"
