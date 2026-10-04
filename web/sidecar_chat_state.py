from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.windows_path import path_for_io, path_is_file, path_read_text, path_write_bytes_atomic


@dataclass(frozen=True)
class SidecarChatState:
    project_dir: Callable[[], Path]
    load_json: Callable[[Path, Any], Any]
    sync_project_asset_if_needed: Callable[[Path, str], Awaitable[Any]]

    def chat_history_path(self) -> Path:
        """Legacy single-conversation history path. Kept only for migration."""
        path = self.project_dir() / "logs" / "ui_chat_history.json"
        path_for_io(path.parent).mkdir(parents=True, exist_ok=True)
        return path

    def conversations_dir(self) -> Path:
        path = self.project_dir() / "logs" / "morpheus_conversations"
        path_for_io(path.parent).mkdir(parents=True, exist_ok=True)
        return path

    def conversations_index_path(self) -> Path:
        return self.conversations_dir() / "index.json"

    def conversation_path(self, conversation_id: str) -> Path:
        safe = re.sub(r"[^A-Za-z0-9_-]", "", conversation_id or "")
        if not safe:
            raise ValueError(f"invalid conversation_id: {conversation_id!r}")
        return self.conversations_dir() / f"{safe}.json"

    def new_conversation_id(self) -> str:
        return f"conv_{int(datetime.now(timezone.utc).timestamp() * 1000)}"

    def load_conversations_index(self) -> list[dict[str, Any]]:
        path = self.conversations_index_path()
        try:
            data = json.loads(path_read_text(path)) if path_is_file(path) else []
        except (OSError, UnicodeError, json.JSONDecodeError):
            data = []
        return data if isinstance(data, list) else []

    def save_conversations_index(self, index: list[dict[str, Any]]) -> None:
        path = self.conversations_index_path()
        path_for_io(path.parent).mkdir(parents=True, exist_ok=True)
        path_write_bytes_atomic(path, (json.dumps(index, indent=2) + "\n").encode("utf-8"))

    def load_conversation_history(self, conversation_id: str) -> list[dict[str, Any]]:
        path = self.conversation_path(conversation_id)
        try:
            data = json.loads(path_read_text(path)) if path_is_file(path) else []
        except (OSError, UnicodeError, json.JSONDecodeError):
            data = []
        return data if isinstance(data, list) else []

    def save_conversation_history(self, conversation_id: str, history: list[dict[str, Any]]) -> None:
        path = self.conversation_path(conversation_id)
        path_write_bytes_atomic(path, (json.dumps(history, indent=2) + "\n").encode("utf-8"))
        self._schedule_conversation_sync(path)

    def conversation_preview(self, history: list[dict[str, Any]]) -> str:
        for message in history:
            if message.get("role") == "user":
                content = str(message.get("content") or "").strip()
                if content:
                    return content[:120]
        return ""

    def touch_conversation_in_index(
        self,
        conversation_id: str,
        *,
        title: str | None = None,
        preview: str | None = None,
        message_count: int | None = None,
    ) -> dict[str, Any]:
        index = self.load_conversations_index()
        now = datetime.now(timezone.utc).isoformat()
        for entry in index:
            if entry.get("id") == conversation_id:
                entry["updated_at"] = now
                if title is not None:
                    entry["title"] = title
                if preview is not None:
                    entry["preview"] = preview
                if message_count is not None:
                    entry["message_count"] = int(message_count)
                self.save_conversations_index(index)
                return entry

        entry = {
            "id": conversation_id,
            "title": title or "New conversation",
            "created_at": now,
            "updated_at": now,
            "message_count": int(message_count or 0),
            "preview": preview or "",
        }
        index.append(entry)
        self.save_conversations_index(index)
        return entry

    def ensure_default_conversation(self) -> str:
        """Return an existing conversation id, creating or migrating one if needed."""
        index = self.load_conversations_index()
        if index:
            index_sorted = sorted(
                index,
                key=lambda entry: entry.get("updated_at") or "",
                reverse=True,
            )
            return str(index_sorted[0].get("id"))

        legacy_path = self.chat_history_path()
        legacy_history: list[dict[str, Any]] = []
        if path_is_file(legacy_path):
            try:
                legacy_data = json.loads(path_read_text(legacy_path))
            except (OSError, UnicodeError, json.JSONDecodeError):
                legacy_data = []
            if isinstance(legacy_data, list) and legacy_data:
                legacy_history = legacy_data

        conversation_id = self.new_conversation_id()
        if legacy_history:
            self.save_conversation_history(conversation_id, legacy_history)
            self.touch_conversation_in_index(
                conversation_id,
                title="Initial conversation",
                preview=self.conversation_preview(legacy_history),
                message_count=len(legacy_history),
            )
        else:
            self.save_conversation_history(conversation_id, [])
            self.touch_conversation_in_index(
                conversation_id,
                title="New conversation",
                preview="",
                message_count=0,
            )
        return conversation_id

    def resolve_conversation_id(self, conversation_id: str | None) -> str:
        if conversation_id:
            try:
                if path_is_file(self.conversation_path(conversation_id)):
                    return conversation_id
            except ValueError:
                pass
        return self.ensure_default_conversation()

    def load_chat_history(self, conversation_id: str | None = None) -> list[dict[str, Any]]:
        conv_id = self.resolve_conversation_id(conversation_id)
        return self.load_conversation_history(conv_id)

    def save_chat_history(self, history: list[dict[str, Any]], conversation_id: str | None = None) -> None:
        conv_id = self.resolve_conversation_id(conversation_id)
        self.save_conversation_history(conv_id, history)
        self.touch_conversation_in_index(
            conv_id,
            preview=self.conversation_preview(history),
            message_count=len(history),
        )

    def chat_focus_path(self) -> Path:
        path = self.project_dir() / "logs" / "ui_chat_focus.json"
        path_for_io(path.parent).mkdir(parents=True, exist_ok=True)
        return path

    def save_chat_focus(self, focus: dict[str, Any] | None) -> None:
        target = self.chat_focus_path()
        path_write_bytes_atomic(
            target,
            (json.dumps({"focus": focus}, indent=2) + "\n").encode("utf-8"),
        )

    def _schedule_conversation_sync(self, path: Path) -> None:
        project_dir = self.project_dir()
        try:
            rel = path.relative_to(project_dir).as_posix()
        except ValueError:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        try:
            loop.create_task(self.sync_project_asset_if_needed(project_dir, rel))
        except Exception as exc:  # pragma: no cover - defensive dispatch guard
            logging.getLogger("ChatPersistence").debug(
                "conversation_sync_dispatch_failed: %s",
                exc,
            )
