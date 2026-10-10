from __future__ import annotations

import asyncio
import time
import uuid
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
    update_project_context: Callable[[Path, dict[str, Any]], dict[str, Any]] | None = None


# Background chat turns.
#
# A Morpheus turn runs the whole agent loop (LLM plus tool calls) and live on
# 2026-09-04 took 44-117 s. A single long POST cannot survive that path: the
# edge in front of the gateway closes an idle request at roughly 100 s and the
# browser re-sends it, which then collides with its own pending idempotency
# row and surfaces as "idempotent_request_pending". So the Studio starts a
# turn (202 + turn id), the runtime keeps working off the request, and the
# Studio polls the turn until it lands. The synchronous POST stays for
# callers that want it.
_TURN_HISTORY_LIMIT = 200


@dataclass
class ChatTurn:
    id: str
    conversation_id: str
    status: str  # running | complete | failed
    started_at: float
    finished_at: float | None = None
    response: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    task: Any = None

    def public(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "turn_id": self.id,
            "conversation_id": self.conversation_id,
            "status": self.status,
            "elapsed_seconds": round((self.finished_at or time.monotonic()) - self.started_at, 2),
        }
        if self.response is not None:
            payload["response"] = self.response
        if self.error is not None:
            payload["error"] = self.error
        return payload


def _agent_failure_payload(exc: BaseException) -> dict[str, Any]:
    return {
        "error": "Agent failed",
        "detail": str(exc),
        "recovery": "Please retry. If the error persists, check that XAI_API_KEY is set and the sidecar is healthy.",
    }


def create_chat_router(deps: ChatRouteDependencies) -> APIRouter:
    router = APIRouter()
    turns: dict[str, ChatTurn] = {}

    def _remember_turn(turn: ChatTurn) -> None:
        turns[turn.id] = turn
        while len(turns) > _TURN_HISTORY_LIMIT:
            oldest = next(iter(turns))
            del turns[oldest]

    def _user_message(req: UIChatMessageRequest) -> dict[str, Any]:
        return {
            "id": f"user-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
            "role": "user",
            "content": req.content,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "mode": req.mode,
            "focusTarget": req.focusTarget,
            "focusTargets": req.focusTargets,
        }

    async def _execute_turn(
        project_id: str,
        project_dir: Path,
        conv_id: str,
        history: list[dict[str, Any]],
        req: UIChatMessageRequest,
    ) -> dict[str, Any]:
        """Run one agent turn and persist it. Raises on agent failure."""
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
            # sync-post back into this sidecar's own port -- both require the
            # loop to stay free (mirrors skeleton.py's gate-edit path).
            response_text = await asyncio.to_thread(
                deps.run_morpheus_chat,
                req.content,
                req.focusTarget,
                req.focusTargets,
                req.mode,
                conversation_history=history,
            )
            context_updates = getattr(response_text, "project_context_updates", {})
            if deps.update_project_context is not None and isinstance(context_updates, dict) and context_updates:
                deps.update_project_context(project_dir, context_updates)
        except Exception as chat_exc:  # noqa: BLE001 - legacy API returns recovery payload
            deps.logger.exception("morpheus_chat_failed project=%s error=%s", project_id, chat_exc)
            raise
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
        return agent_message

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
        history.append(_user_message(req))
        try:
            agent_message = await _execute_turn(project_id, project_dir, conv_id, history, req)
        except Exception as chat_exc:  # noqa: BLE001 - legacy API returns recovery payload
            return JSONResponse(status_code=503, content=_agent_failure_payload(chat_exc))
        return {"response": agent_message, "conversation_id": conv_id}

    @router.post("/api/projects/{project_id}/chat/turns", status_code=202)
    async def start_project_chat_turn(project_id: str, req: UIChatMessageRequest) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        conv_id = deps.resolve_conversation_id(req.conversationId)
        history = deps.load_conversation_history(conv_id)
        history.append(_user_message(req))
        turn = ChatTurn(
            id=f"turn_{uuid.uuid4().hex}",
            conversation_id=conv_id,
            status="running",
            started_at=time.monotonic(),
        )
        _remember_turn(turn)

        async def _run() -> None:
            try:
                turn.response = await _execute_turn(project_id, project_dir, conv_id, history, req)
                turn.status = "complete"
            except Exception as chat_exc:  # noqa: BLE001 - failure is reported through the poll
                turn.error = _agent_failure_payload(chat_exc)
                turn.status = "failed"
            finally:
                turn.finished_at = time.monotonic()
                turn.task = None

        # The turn record holds the task so the loop cannot garbage-collect it.
        turn.task = asyncio.create_task(_run())
        deps.logger.info("morpheus_chat_turn_started project=%s turn=%s conv=%s", project_id, turn.id, conv_id)
        return turn.public()

    @router.get("/api/projects/{project_id}/chat/turns/{turn_id}")
    async def get_project_chat_turn(project_id: str, turn_id: str) -> Any:
        deps.assert_project(project_id)
        turn = turns.get(turn_id)
        if turn is None:
            return JSONResponse(
                status_code=404,
                content={
                    "error": "turn_not_found",
                    "detail": "This chat turn is not known to the runtime (it may have restarted). Reload the conversation to see whether the reply landed.",
                },
            )
        return turn.public()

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
