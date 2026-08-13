from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field


class UIChatMessageRequest(BaseModel):
    content: str
    mode: str = "suggest"
    focusTarget: dict[str, Any] | None = None
    focusTargets: list[dict[str, Any]] = Field(default_factory=list)
    conversationId: str | None = None


class UIFocusRequest(BaseModel):
    focus: dict[str, Any] | None = None


class UIConversationCreateRequest(BaseModel):
    title: str | None = None


class UIConversationRenameRequest(BaseModel):
    title: str


@dataclass(frozen=True)
class ChatRouteDependencies:
    assert_project: Callable[[str], Path]
    resolve_conversation_id: Callable[[str | None], str]
    load_conversation_history: Callable[[str], list[dict[str, Any]]]
    save_conversation_history: Callable[[str, list[dict[str, Any]]], None]
    coordination_file_signature: Callable[[Path], dict[str, Any]]
    run_morpheus_chat: Callable[..., Any]
    sync_changed_chat_coordination_files: Callable[[Path, dict[str, Any]], Awaitable[None]]
    logger: Any
    load_conversations_index: Callable[[], list[dict[str, Any]]]
    touch_conversation_in_index: Callable[..., dict[str, Any]]
    conversation_preview: Callable[[list[dict[str, Any]]], str]
    save_chat_focus: Callable[[dict[str, Any] | None], None]
    ensure_default_conversation: Callable[[], None]
    new_conversation_id: Callable[[], str]
    conversation_path: Callable[[str], Path]
    save_conversations_index: Callable[[list[dict[str, Any]]], None]


def create_chat_router(deps: ChatRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{project_id}/chat")
    async def get_project_chat(project_id: str, conversation_id: str | None = None) -> dict[str, Any]:
        deps.assert_project(project_id)
        conv_id = deps.resolve_conversation_id(conversation_id)
        return {
            "conversation_id": conv_id,
            "messages": deps.load_conversation_history(conv_id),
        }

    @router.post("/api/projects/{project_id}/chat")
    async def send_project_chat(project_id: str, req: UIChatMessageRequest) -> Any:
        project_dir = deps.assert_project(project_id)
        conv_id = deps.resolve_conversation_id(req.conversationId)
        history = deps.load_conversation_history(conv_id)
        user_message = {
            "id": f"user-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
            "role": "user",
            "content": req.content,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "mode": req.mode,
            "focusTarget": req.focusTarget,
            "focusTargets": req.focusTargets,
        }
        history.append(user_message)

        chat_start = time.monotonic()
        deps.logger.info(
            "morpheus_chat_request_received project=%s mode=%s content_len=%d focus=%s conv=%s",
            project_id,
            req.mode,
            len(req.content or ""),
            bool(req.focusTarget or req.focusTargets),
            conv_id,
        )
        coordination_before = deps.coordination_file_signature(project_dir)
        try:
            # Off the event loop: the agent run is a long synchronous chain whose
            # media tools call asyncio.run() internally and whose legacy tools
            # sync-post back into this sidecar's own port — both require the
            # loop to stay free (mirrors skeleton.py's gate-edit path).
            response_text = await asyncio.to_thread(
                deps.run_morpheus_chat,
                req.content,
                req.focusTarget,
                req.focusTargets,
                req.mode,
                conversation_history=history,
            )
        except Exception as chat_exc:  # noqa: BLE001 - legacy API returns recovery payload
            deps.logger.exception("morpheus_chat_failed project=%s error=%s", project_id, chat_exc)
            return JSONResponse(
                status_code=503,
                content={
                    "error": "Agent failed",
                    "detail": str(chat_exc),
                    "recovery": "Please retry. If the error persists, check that XAI_API_KEY is set and the sidecar is healthy.",
                },
            )
        finally:
            await deps.sync_changed_chat_coordination_files(project_dir, coordination_before)
        deps.logger.info(
            "morpheus_chat_request_completed project=%s elapsed=%.2fs response_len=%d conv=%s",
            project_id,
            time.monotonic() - chat_start,
            len(response_text.text or ""),
            conv_id,
        )
        agent_message = {
            "id": f"agent-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
            "role": "agent",
            "content": response_text.text,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "mode": req.mode,
            "attachments": response_text.attachments,
        }
        if response_text.approval_plan:
            agent_message["approvalPlan"] = response_text.approval_plan
        if response_text.settlement:
            agent_message["settlement"] = response_text.settlement
        history.append(agent_message)
        deps.save_conversation_history(conv_id, history)

        index = deps.load_conversations_index()
        entry = next((e for e in index if e.get("id") == conv_id), None)
        auto_title = None
        if entry and entry.get("title") in {None, "", "New conversation"}:
            first_user = next((m.get("content") for m in history if m.get("role") == "user"), "")
            if first_user:
                auto_title = str(first_user).strip().split("\n", 1)[0][:60]
        deps.touch_conversation_in_index(
            conv_id,
            title=auto_title,
            preview=deps.conversation_preview(history),
            message_count=len(history),
        )
        return {"response": agent_message, "conversation_id": conv_id}

    @router.post("/api/projects/{project_id}/chat/focus")
    async def set_project_chat_focus(project_id: str, req: UIFocusRequest) -> dict[str, bool]:
        deps.assert_project(project_id)
        deps.save_chat_focus(req.focus)
        return {"ok": True}

    @router.delete("/api/projects/{project_id}/chat")
    async def clear_project_chat(project_id: str, conversation_id: str | None = None) -> dict[str, Any]:
        deps.assert_project(project_id)
        conv_id = deps.resolve_conversation_id(conversation_id)
        deps.save_conversation_history(conv_id, [])
        deps.touch_conversation_in_index(conv_id, preview="", message_count=0)
        deps.save_chat_focus(None)
        return {"ok": True, "conversation_id": conv_id}

    @router.get("/api/projects/{project_id}/chat/conversations")
    async def list_project_chat_conversations(project_id: str) -> dict[str, Any]:
        deps.assert_project(project_id)
        deps.ensure_default_conversation()
        index = sorted(
            deps.load_conversations_index(),
            key=lambda entry: entry.get("updated_at") or "",
            reverse=True,
        )
        return {"conversations": index}

    @router.post("/api/projects/{project_id}/chat/conversations")
    async def create_project_chat_conversation(
        project_id: str,
        req: UIConversationCreateRequest,
    ) -> dict[str, Any]:
        deps.assert_project(project_id)
        conv_id = deps.new_conversation_id()
        deps.save_conversation_history(conv_id, [])
        entry = deps.touch_conversation_in_index(
            conv_id,
            title=(req.title or "").strip() or "New conversation",
            preview="",
            message_count=0,
        )
        return {"conversation": entry}

    @router.patch("/api/projects/{project_id}/chat/conversations/{conv_id}")
    async def rename_project_chat_conversation(
        project_id: str,
        conv_id: str,
        req: UIConversationRenameRequest,
    ) -> dict[str, Any]:
        deps.assert_project(project_id)
        if not deps.conversation_path(conv_id).exists():
            raise HTTPException(status_code=404, detail="Conversation not found")
        title = (req.title or "").strip() or "New conversation"
        entry = deps.touch_conversation_in_index(conv_id, title=title)
        return {"conversation": entry}

    @router.delete("/api/projects/{project_id}/chat/conversations/{conv_id}")
    async def delete_project_chat_conversation(project_id: str, conv_id: str) -> dict[str, bool]:
        deps.assert_project(project_id)
        path = deps.conversation_path(conv_id)
        if path.exists():
            path.unlink()
        index = [entry for entry in deps.load_conversations_index() if entry.get("id") != conv_id]
        deps.save_conversations_index(index)
        if not index:
            deps.ensure_default_conversation()
        return {"ok": True}

    return router
