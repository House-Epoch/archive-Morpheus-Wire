"""State helper adapter for sidecar chat and workspace routes."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from web.sidecar_chat_coordination import (
    ChatCoordinationDependencies,
    coordination_file_signature as _coordination_file_signature,
    sync_changed_chat_coordination_files as _sync_changed_chat_coordination_files,
)
from web.sidecar_chat_state import SidecarChatState
from web.workspace_state import load_workspace_state, save_workspace_state


@dataclass(frozen=True)
class SidecarStateRuntime:
    project_dir: Callable[[], Path]
    load_json: Callable[[Path, Any], Any]
    sync_project_asset_if_needed: Callable[[Path, str | Path], Awaitable[Any]]
    get_graph_snapshots_persistence: Callable[..., Any]
    get_http_client: Callable[[], Any]
    log_exception: Callable[..., None]

    def _chat_state(self) -> SidecarChatState:
        return SidecarChatState(
            project_dir=self.project_dir,
            load_json=self.load_json,
            sync_project_asset_if_needed=self.sync_project_asset_if_needed,
        )

    def chat_history_path(self) -> Path:
        return self._chat_state().chat_history_path()

    def conversations_dir(self) -> Path:
        return self._chat_state().conversations_dir()

    def conversations_index_path(self) -> Path:
        return self._chat_state().conversations_index_path()

    def conversation_path(self, conversation_id: str) -> Path:
        return self._chat_state().conversation_path(conversation_id)

    def new_conversation_id(self) -> str:
        return self._chat_state().new_conversation_id()

    def load_conversations_index(self) -> list[dict[str, Any]]:
        return self._chat_state().load_conversations_index()

    def save_conversations_index(self, index: list[dict[str, Any]]) -> None:
        self._chat_state().save_conversations_index(index)

    def load_conversation_history(self, conversation_id: str) -> list[dict[str, Any]]:
        return self._chat_state().load_conversation_history(conversation_id)

    def save_conversation_history(self, conversation_id: str, history: list[dict[str, Any]]) -> None:
        self._chat_state().save_conversation_history(conversation_id, history)

    def conversation_preview(self, history: list[dict[str, Any]]) -> str:
        return self._chat_state().conversation_preview(history)

    def touch_conversation_in_index(
        self,
        conversation_id: str,
        *,
        title: str | None = None,
        preview: str | None = None,
        message_count: int | None = None,
    ) -> dict[str, Any]:
        return self._chat_state().touch_conversation_in_index(
            conversation_id,
            title=title,
            preview=preview,
            message_count=message_count,
        )

    def ensure_default_conversation(self) -> str:
        return self._chat_state().ensure_default_conversation()

    def resolve_conversation_id(self, conversation_id: str | None) -> str:
        return self._chat_state().resolve_conversation_id(conversation_id)

    def load_chat_history(self, conversation_id: str | None = None) -> list[dict[str, Any]]:
        return self._chat_state().load_chat_history(conversation_id)

    def save_chat_history(self, history: list[dict[str, Any]], conversation_id: str | None = None) -> None:
        self._chat_state().save_chat_history(history, conversation_id)

    def chat_focus_path(self) -> Path:
        return self._chat_state().chat_focus_path()

    def save_chat_focus(self, focus: dict[str, Any] | None) -> None:
        self._chat_state().save_chat_focus(focus)

    def workspace_state(self) -> dict[str, Any]:
        return load_workspace_state(self.project_dir())

    def save_workspace_state_file(self, state: dict[str, Any]) -> None:
        save_workspace_state(self.project_dir(), state)

    def coordination_file_signature(self, project_dir: Path) -> dict[str, tuple[int, int] | None]:
        return _coordination_file_signature(project_dir)

    async def sync_changed_chat_coordination_files(
        self,
        project_dir: Path,
        before_signature: dict[str, tuple[int, int] | None],
    ) -> None:
        await _sync_changed_chat_coordination_files(
            project_dir,
            before_signature,
            deps=ChatCoordinationDependencies(
                get_graph_snapshots_persistence=self.get_graph_snapshots_persistence,
                http_client=self.get_http_client(),
                sync_project_asset_if_needed=self.sync_project_asset_if_needed,
                log_exception=self.log_exception,
            ),
        )
