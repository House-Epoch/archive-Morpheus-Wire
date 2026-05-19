from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from web.sidecar_chat_state import SidecarChatState
from web.workspace_state import load_json


def _state(project_dir: Path, sync: Any | None = None) -> SidecarChatState:
    async def noop_sync(_project_dir: Path, _rel_path: str) -> None:
        return None

    return SidecarChatState(
        project_dir=lambda: project_dir,
        load_json=load_json,
        sync_project_asset_if_needed=sync or noop_sync,
    )


def test_default_conversation_migrates_legacy_chat_history(tmp_path: Path) -> None:
    legacy_path = tmp_path / "logs" / "ui_chat_history.json"
    legacy_path.parent.mkdir(parents=True)
    legacy_path.write_text(
        json.dumps([{"role": "user", "content": "Hello from the old chat"}]),
        encoding="utf-8",
    )

    state = _state(tmp_path)
    conversation_id = state.ensure_default_conversation()

    index = json.loads((tmp_path / "logs/morpheus_conversations/index.json").read_text(encoding="utf-8"))
    history = json.loads((tmp_path / f"logs/morpheus_conversations/{conversation_id}.json").read_text(encoding="utf-8"))
    assert index == [
        {
            "id": conversation_id,
            "title": "Initial conversation",
            "created_at": index[0]["created_at"],
            "updated_at": index[0]["updated_at"],
            "message_count": 1,
            "preview": "Hello from the old chat",
        }
    ]
    assert history == [{"role": "user", "content": "Hello from the old chat"}]


def test_conversation_path_sanitizes_ids(tmp_path: Path) -> None:
    state = _state(tmp_path)

    assert state.conversation_path("../conv:one!.json").name == "convonejson.json"
    with pytest.raises(ValueError):
        state.conversation_path("!!!")


def test_save_conversation_history_schedules_project_asset_sync(tmp_path: Path) -> None:
    synced: list[tuple[Path, str]] = []

    async def sync(project_dir: Path, rel_path: str) -> None:
        synced.append((project_dir, rel_path))

    state = _state(tmp_path, sync=sync)

    async def exercise() -> None:
        state.save_conversation_history("conv-1", [{"role": "user", "content": "Sync me"}])
        await asyncio.sleep(0)

    asyncio.run(exercise())

    assert synced == [(tmp_path, "logs/morpheus_conversations/conv-1.json")]


def test_save_chat_focus_writes_atomic_payload(tmp_path: Path) -> None:
    state = _state(tmp_path)

    state.save_chat_focus({"kind": "frame", "id": "f_001"})

    payload = json.loads((tmp_path / "logs/ui_chat_focus.json").read_text(encoding="utf-8"))
    leftovers = list((tmp_path / "logs").glob("ui_chat_focus.json.*.tmp"))
    assert payload == {"focus": {"kind": "frame", "id": "f_001"}}
    assert leftovers == []
