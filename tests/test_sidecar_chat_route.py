from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.chat import ChatRouteDependencies, create_chat_router


@dataclass
class FakeMorpheusResult:
    text: str
    attachments: list[dict[str, Any]]
    approval_plan: dict[str, Any] | None = None
    settlement: dict[str, Any] | None = None
    project_context_updates: dict[str, Any] = None  # type: ignore[assignment]

    def __len__(self) -> int:
        return len(self.text)


class FakeLogger:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def info(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def exception(self, message: str, *_args: Any, **_kwargs: Any) -> None:
        self.errors.append(message)


def _client_for(
    project_dir: Path,
    *,
    conversations: list[dict[str, Any]] | None = None,
    histories: dict[str, list[dict[str, Any]]] | None = None,
    calls: list[tuple[str, Any]] | None = None,
    fail_chat: bool = False,
    context_updates: list[dict[str, Any]] | None = None,
    extracted_context: dict[str, Any] | None = None,
) -> TestClient:
    index = conversations if conversations is not None else [{"id": "conv-1", "title": "New conversation", "updated_at": "1"}]
    history_map = histories if histories is not None else {"conv-1": []}
    focus_state: dict[str, Any] = {}
    logger = FakeLogger()

    def record(name: str, payload: Any = None) -> None:
        if calls is not None:
            calls.append((name, payload))

    def update_project_context(_project_dir: Path, values: dict[str, Any]) -> dict[str, Any]:
        if context_updates is not None:
            context_updates.append(dict(values))
        return dict(values)

    def resolve_conversation_id(conversation_id: str | None) -> str:
        return conversation_id or "conv-1"

    def load_conversation_history(conversation_id: str) -> list[dict[str, Any]]:
        return history_map.setdefault(conversation_id, [])

    def save_conversation_history(conversation_id: str, history: list[dict[str, Any]]) -> None:
        history_map[conversation_id] = list(history)
        record("save_history", (conversation_id, len(history)))

    def run_morpheus_chat(*args: Any, **kwargs: Any) -> FakeMorpheusResult:
        record("run_chat", {"args": args, "history_len": len(kwargs.get("conversation_history") or [])})
        if fail_chat:
            raise RuntimeError("boom")
        return FakeMorpheusResult(
            text="Agent reply",
            attachments=[{"type": "frame", "id": "f_001"}],
            approval_plan={"summary": "approve"},
            project_context_updates=extracted_context or {},
        )

    async def sync_changed_chat_coordination_files(_project_dir: Path, before: dict[str, Any]) -> None:
        record("sync_coordination", before)

    def touch_conversation_in_index(conv_id: str, **kwargs: Any) -> dict[str, Any]:
        entry = next((item for item in index if item.get("id") == conv_id), None)
        if entry is None:
            entry = {"id": conv_id, "title": kwargs.get("title") or "New conversation", "updated_at": "2"}
            index.append(entry)
        entry.update({key: value for key, value in kwargs.items() if value is not None})
        record("touch", (conv_id, kwargs))
        return entry

    def ensure_default_conversation() -> None:
        if not index:
            index.append({"id": "conv-default", "title": "New conversation", "updated_at": "0"})
        record("ensure_default", None)

    def conversation_path(conv_id: str) -> Path:
        path = project_dir / "chat" / f"{conv_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    app = FastAPI()
    app.include_router(
        create_chat_router(
            ChatRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                resolve_conversation_id=resolve_conversation_id,
                load_conversation_history=load_conversation_history,
                save_conversation_history=save_conversation_history,
                coordination_file_signature=lambda _project_dir: {"sig": 1},
                run_morpheus_chat=run_morpheus_chat,
                sync_changed_chat_coordination_files=sync_changed_chat_coordination_files,
                logger=logger,
                load_conversations_index=lambda: index,
                touch_conversation_in_index=touch_conversation_in_index,
                conversation_preview=lambda history: str(history[-1]["content"]) if history else "",
                save_chat_focus=lambda focus: focus_state.update({"focus": focus}),
                ensure_default_conversation=ensure_default_conversation,
                new_conversation_id=lambda: "conv-new",
                conversation_path=conversation_path,
                save_conversations_index=lambda next_index: index[:] == next_index or index.clear() or index.extend(next_index),
                update_project_context=update_project_context,
            )
        )
    )
    client = TestClient(app)
    client.fake_logger = logger  # type: ignore[attr-defined]
    client.focus_state = focus_state  # type: ignore[attr-defined]
    client.index = index  # type: ignore[attr-defined]
    client.histories = history_map  # type: ignore[attr-defined]
    return client


def test_chat_get_send_focus_and_clear_routes(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(tmp_path / "project-a", calls=calls)

    get_response = client.get("/api/projects/project-a/chat")
    send_response = client.post(
        "/api/projects/project-a/chat",
        json={"content": "Make frame one warmer", "mode": "execute", "focusTargets": [{"id": "f_001"}]},
    )
    focus_response = client.post("/api/projects/project-a/chat/focus", json={"focus": {"id": "f_001"}})
    clear_response = client.delete("/api/projects/project-a/chat")

    assert get_response.json() == {"conversation_id": "conv-1", "messages": []}
    assert send_response.status_code == 200
    assert send_response.json()["response"]["content"] == "Agent reply"
    assert send_response.json()["response"]["approvalPlan"] == {"summary": "approve"}
    assert ("run_chat", {"args": ("Make frame one warmer", None, [{"id": "f_001"}], "execute"), "history_len": 1}) in calls
    assert ("sync_coordination", {"sig": 1}) in calls
    assert focus_response.json() == {"ok": True}
    assert clear_response.json() == {"ok": True, "conversation_id": "conv-1"}
    assert client.focus_state == {"focus": None}  # type: ignore[attr-defined]


def test_chat_failure_returns_503_and_still_syncs_coordination(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(tmp_path / "project-a", calls=calls, fail_chat=True)

    response = client.post("/api/projects/project-a/chat", json={"content": "hello"})

    assert response.status_code == 503
    assert response.json()["error"] == "Agent failed"
    assert ("sync_coordination", {"sig": 1}) in calls


def test_chat_persists_explicit_context_labels_and_ignores_unlabelled_text(tmp_path: Path) -> None:
    updates: list[dict[str, Any]] = []
    client = _client_for(
        tmp_path / "project-a",
        context_updates=updates,
        extracted_context={
            "intent": "quiet mystery",
            "desired_output": "comic",
            "media_style": "ink wash",
            "open_notes": "Clarification needed: What role should the MP3 have?",
        },
    )

    response = client.post(
        "/api/projects/project-a/chat",
        json={"content": "I want a quiet mystery comic in ink wash; the MP3 is still ambiguous."},
    )

    assert response.status_code == 200
    assert updates == [{
        "intent": "quiet mystery",
        "desired_output": "comic",
        "media_style": "ink wash",
        "open_notes": "Clarification needed: What role should the MP3 have?",
    }]


def test_chat_conversation_crud_routes(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    existing = project_dir / "chat" / "conv-1.json"
    existing.parent.mkdir(parents=True)
    existing.write_text("[]", encoding="utf-8")
    client = _client_for(project_dir)

    list_response = client.get("/api/projects/project-a/chat/conversations")
    create_response = client.post("/api/projects/project-a/chat/conversations", json={"title": "  Draft  "})
    rename_response = client.patch(
        "/api/projects/project-a/chat/conversations/conv-1",
        json={"title": "  Renamed  "},
    )
    delete_response = client.delete("/api/projects/project-a/chat/conversations/conv-1")

    assert list_response.status_code == 200
    assert list_response.json()["conversations"][0]["id"] == "conv-1"
    assert create_response.json()["conversation"]["id"] == "conv-new"
    assert create_response.json()["conversation"]["title"] == "Draft"
    assert rename_response.json()["conversation"]["title"] == "Renamed"
    assert delete_response.json() == {"ok": True}


def test_chat_turn_runs_in_background_and_polls_to_completion(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(tmp_path / "project-a", calls=calls)

    started = client.post(
        "/api/projects/project-a/chat/turns",
        json={"content": "Make frame one warmer", "mode": "execute", "focusTargets": [{"id": "f_001"}]},
    )
    assert started.status_code == 202
    body = started.json()
    assert body["conversation_id"] == "conv-1"
    assert body["status"] in {"running", "complete"}
    turn_id = body["turn_id"]

    final = None
    for _ in range(50):
        polled = client.get(f"/api/projects/project-a/chat/turns/{turn_id}")
        assert polled.status_code == 200
        final = polled.json()
        if final["status"] != "running":
            break
    assert final is not None
    assert final["status"] == "complete"
    assert final["response"]["content"] == "Agent reply"
    assert final["response"]["approvalPlan"] == {"summary": "approve"}
    assert ("run_chat", {"args": ("Make frame one warmer", None, [{"id": "f_001"}], "execute"), "history_len": 1}) in calls
    assert ("sync_coordination", {"sig": 1}) in calls
    # The turn persisted both messages the way the synchronous route does.
    assert [m["role"] for m in client.histories["conv-1"]] == ["user", "agent"]  # type: ignore[attr-defined]


def test_chat_turn_failure_is_reported_through_poll(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(tmp_path / "project-a", calls=calls, fail_chat=True)

    started = client.post("/api/projects/project-a/chat/turns", json={"content": "hello"})
    assert started.status_code == 202
    turn_id = started.json()["turn_id"]

    final = None
    for _ in range(50):
        final = client.get(f"/api/projects/project-a/chat/turns/{turn_id}").json()
        if final["status"] != "running":
            break
    assert final is not None
    assert final["status"] == "failed"
    assert final["error"]["error"] == "Agent failed"
    assert final["error"]["detail"] == "boom"
    assert ("sync_coordination", {"sig": 1}) in calls


def test_unknown_chat_turn_is_404_with_recovery_hint(tmp_path: Path) -> None:
    client = _client_for(tmp_path / "project-a")
    response = client.get("/api/projects/project-a/chat/turns/turn_missing")
    assert response.status_code == 404
    assert response.json()["error"] == "turn_not_found"
