from __future__ import annotations

import json
from pathlib import Path

import web.workspace_api as workspace_api
import web.workspace_chat as workspace_chat


def test_build_chat_history_loads_list_payload(tmp_path: Path) -> None:
    history_path = tmp_path / "logs" / "ui_chat_history.json"
    history_path.parent.mkdir()
    history_path.write_text(
        json.dumps([{"role": "user", "content": "Hello"}]),
        encoding="utf-8",
    )

    assert workspace_chat._build_chat_history(tmp_path) == [{"role": "user", "content": "Hello"}]


def test_build_chat_history_rejects_non_list_payload(tmp_path: Path) -> None:
    history_path = tmp_path / "logs" / "ui_chat_history.json"
    history_path.parent.mkdir()
    history_path.write_text(json.dumps({"role": "user"}), encoding="utf-8")

    assert workspace_chat._build_chat_history(tmp_path) == []


def test_workspace_api_reexports_workspace_chat_helper() -> None:
    assert workspace_api._build_chat_history is workspace_chat._build_chat_history
