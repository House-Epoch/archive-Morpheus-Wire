"""Agent-level telemetry for LLM and manifest worker calls.

The module is deliberately best-effort. Missing Supabase config, unapplied
migrations, or transient write failures must never break a pipeline run.
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import os
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Callable, Iterator

from observability.pii_redactor import _redact_string

from core.logging import configure_logging

LOGGER = configure_logging("morpheuswire-runtime")

AGENT_RUNS_TABLE = "morpheuswire_agent_runs"
_AGENT_RUNS_DISABLED_UNTIL: float = 0.0
_AGENT_RUNS_COOLDOWN_SECONDS = 300
_CURRENT_AGENT_CONTEXT: ContextVar[dict[str, Any]] = ContextVar(
    "morpheuswire_agent_context",
    default={},
)

Writer = Callable[[dict[str, Any]], Any]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _nonempty(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _jsonable_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def stable_prompt_hash(
    prompt: Any,
    *,
    prompt_version: str | None = None,
    agent_name: str | None = None,
) -> str:
    """Return a stable short hash for prompt/version identity."""
    digest = hashlib.sha256()
    digest.update((agent_name or "").strip().encode("utf-8"))
    digest.update(b"\0")
    digest.update((prompt_version or "").strip().encode("utf-8"))
    digest.update(b"\0")
    if isinstance(prompt, bytes):
        digest.update(prompt)
    elif isinstance(prompt, str):
        digest.update(prompt.encode("utf-8", errors="replace"))
    else:
        import json

        try:
            encoded = json.dumps(prompt, ensure_ascii=False, sort_keys=True, default=str)
        except Exception:
            encoded = str(prompt)
        digest.update(encoded.encode("utf-8", errors="replace"))
    return digest.hexdigest()[:32]


def _prompt_chars(prompt: Any) -> int:
    if prompt is None:
        return 0
    if isinstance(prompt, str):
        return len(prompt)
    if isinstance(prompt, bytes):
        return len(prompt)
    import json

    try:
        return len(json.dumps(prompt, ensure_ascii=False, default=str))
    except Exception:
        return len(str(prompt))


def _response_chars(response: Any) -> int:
    if response is None:
        return 0
    if isinstance(response, str):
        return len(response)
    import json

    try:
        return len(json.dumps(response, ensure_ascii=False, default=str))
    except Exception:
        return len(str(response))


def _trace_fields() -> dict[str, str]:
    try:
        from core.correlation import trace_fields

        bundle = trace_fields()
    except Exception:
        bundle = {}
    return {str(k): str(v) for k, v in bundle.items() if v}


def _attribution(context: Any = None) -> tuple[str | None, str | None, str | None]:
    try:
        from core.cost_tracking import resolve_attribution

        project_id, team_id, user_id, _tier = resolve_attribution(context)
        return project_id, team_id, user_id
    except Exception:
        return (
            _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_PROJECT_ID")),
            _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_TEAM_ID")),
            _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_USER_ID")),
        )


def current_agent_context() -> dict[str, Any]:
    """Return a copy of the current agent context for event/usage enrichment."""
    return dict(_CURRENT_AGENT_CONTEXT.get() or {})


@contextmanager
def activate_agent_context(context: dict[str, Any]) -> Iterator[dict[str, Any]]:
    token = _CURRENT_AGENT_CONTEXT.set(dict(context or {}))
    try:
        yield current_agent_context()
    finally:
        _CURRENT_AGENT_CONTEXT.reset(token)


async def _write_agent_run(row: dict[str, Any], *, writer: Writer | None = None) -> None:
    global _AGENT_RUNS_DISABLED_UNTIL
    if writer is not None:
        result = writer(row)
        if inspect.isawaitable(result):
            await result
        return
    if time.monotonic() < _AGENT_RUNS_DISABLED_UNTIL:
        return
    try:
        from persistence import get_pipeline_events_persistence

        persistence = get_pipeline_events_persistence()
        if persistence is None:
            return
        await persistence._request(  # noqa: SLF001 - observability writer shares Supabase client
            "POST",
            f"/rest/v1/{AGENT_RUNS_TABLE}",
            headers=persistence._headers({"Prefer": "return=minimal"}),  # noqa: SLF001
            json=row,
            suppress_error_log=True,
        )
    except RuntimeError as exc:
        text = str(exc)
        if "relation" in text and AGENT_RUNS_TABLE in text:
            _AGENT_RUNS_DISABLED_UNTIL = time.monotonic() + _AGENT_RUNS_COOLDOWN_SECONDS
            LOGGER.warning(
                "morpheuswire_agent_runs table missing; pausing agent telemetry for %ds.",
                _AGENT_RUNS_COOLDOWN_SECONDS,
            )
            return
        LOGGER.debug("agent_run_write_failed: %s", text)
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("agent_run_write_exception: %s", exc)


def _schedule(coro: Any) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        try:
            asyncio.run(coro)
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("agent_run_sync_write_failed: %s", exc)
        return
    loop.create_task(coro)


@dataclass
class AgentRunHandle:
    """Mutable handle yielded by record_agent_run context managers."""

    row: dict[str, Any]
    started_monotonic: float = field(default_factory=time.monotonic)
    response: Any = None
    status: str = "succeeded"
    error_type: str | None = None
    error_message: str | None = None

    def set_response(self, response: Any) -> None:
        self.response = response
        self.row["response_chars"] = _response_chars(response)

    def set_parse_result(
        self,
        *,
        success: bool | None = None,
        success_rate: float | None = None,
        self_check_score: float | None = None,
    ) -> None:
        if success is not None:
            self.row["parse_success"] = bool(success)
        if success_rate is not None:
            self.row["parse_success_rate"] = float(success_rate)
        if self_check_score is not None:
            self.row["self_check_score"] = float(self_check_score)

    def set_token_usage(self, token_usage: dict[str, Any] | None) -> None:
        if token_usage:
            self.row["token_usage"] = dict(token_usage)

    def fail(self, exc: BaseException) -> None:
        self.status = "failed"
        self.error_type = type(exc).__name__
        # str(exc) on an httpx error carries the full request URL (signed
        # Storage URLs with their token) and provider bodies can echo prompt
        # text and emails; this lands in morpheuswire_agent_runs unredacted
        # (2026-09-04 audit). Same redactor the log formatter uses.
        self.error_message = _redact_string(str(exc))[:1000]

    def finish_row(self) -> dict[str, Any]:
        finished = dict(self.row)
        finished["status"] = self.status
        finished["latency_ms"] = max(0, int((time.monotonic() - self.started_monotonic) * 1000))
        finished["completed_at"] = _utc_now_iso()
        if self.error_type:
            finished["error_type"] = self.error_type
        if self.error_message:
            finished["error_message"] = self.error_message
        return finished


def _build_row(
    *,
    agent_name: str,
    prompt: Any = None,
    prompt_version: str | None = None,
    prompt_version_hash: str | None = None,
    agent_role: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    project_id: str | None = None,
    team_id: str | None = None,
    user_id: str | None = None,
    job_key: str | None = None,
    run_id: str | None = None,
    phase: str | None = None,
    beat_id: str | None = None,
    frame_id: str | None = None,
    creative_freedom_tier: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context_project, context_team, context_user = _attribution()
    trace = _trace_fields()
    resolved_run_id = (
        _nonempty(run_id)
        or _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID"))
        or _nonempty(trace.get("run_id"))
    )
    resolved_phase = (
        _nonempty(phase)
        or _nonempty(os.getenv("MORPHEUSWIRE_CURRENT_PHASE"))
        or _nonempty(trace.get("phase"))
    )
    resolved_job_key = _nonempty(job_key) or resolved_run_id
    correlation_id = _nonempty(trace.get("correlation_id")) or _nonempty(
        os.getenv("MORPHEUSWIRE_CORRELATION_ID")
    )
    return {
        "id": str(uuid.uuid4()),
        "project_id": _nonempty(project_id) or context_project,
        "team_id": _nonempty(team_id) or context_team,
        "user_id": _nonempty(user_id) or context_user,
        "job_key": resolved_job_key,
        "run_id": resolved_run_id,
        "correlation_id": correlation_id,
        "agent_name": (agent_name or "unknown_agent")[:200],
        "agent_role": _nonempty(agent_role),
        "provider": _nonempty(provider),
        "model": _nonempty(model),
        "prompt_version_hash": (
            _nonempty(prompt_version_hash)
            or stable_prompt_hash(prompt, prompt_version=prompt_version, agent_name=agent_name)
        ),
        "prompt_chars": _prompt_chars(prompt),
        "response_chars": 0,
        "beat_id": _nonempty(beat_id),
        "frame_id": _nonempty(frame_id),
        "phase": resolved_phase,
        "creative_freedom_tier": _nonempty(creative_freedom_tier),
        "status": "running",
        "token_usage": {},
        "metadata": _jsonable_dict(metadata),
        "created_at": _utc_now_iso(),
    }


@asynccontextmanager
async def record_agent_run_async(
    *,
    agent_name: str,
    prompt: Any = None,
    prompt_version: str | None = None,
    prompt_version_hash: str | None = None,
    agent_role: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    project_id: str | None = None,
    team_id: str | None = None,
    user_id: str | None = None,
    job_key: str | None = None,
    run_id: str | None = None,
    phase: str | None = None,
    beat_id: str | None = None,
    frame_id: str | None = None,
    creative_freedom_tier: str | None = None,
    metadata: dict[str, Any] | None = None,
    writer: Writer | None = None,
) -> AsyncIterator[AgentRunHandle]:
    row = _build_row(
        agent_name=agent_name,
        prompt=prompt,
        prompt_version=prompt_version,
        prompt_version_hash=prompt_version_hash,
        agent_role=agent_role,
        provider=provider,
        model=model,
        project_id=project_id,
        team_id=team_id,
        user_id=user_id,
        job_key=job_key,
        run_id=run_id,
        phase=phase,
        beat_id=beat_id,
        frame_id=frame_id,
        creative_freedom_tier=creative_freedom_tier,
        metadata=metadata,
    )
    handle = AgentRunHandle(row)
    context = {
        key: value
        for key, value in row.items()
        if key
        in {
            "id",
            "project_id",
            "team_id",
            "user_id",
            "job_key",
            "run_id",
            "correlation_id",
            "agent_name",
            "agent_role",
            "provider",
            "model",
            "prompt_version_hash",
            "beat_id",
            "frame_id",
            "phase",
            "creative_freedom_tier",
        }
        and value is not None
    }
    token = _CURRENT_AGENT_CONTEXT.set(context)
    try:
        yield handle
    except BaseException as exc:
        handle.fail(exc)
        raise
    finally:
        _CURRENT_AGENT_CONTEXT.reset(token)
        await _write_agent_run(handle.finish_row(), writer=writer)


@contextmanager
def record_agent_run(
    *,
    agent_name: str,
    prompt: Any = None,
    prompt_version: str | None = None,
    prompt_version_hash: str | None = None,
    agent_role: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    project_id: str | None = None,
    team_id: str | None = None,
    user_id: str | None = None,
    job_key: str | None = None,
    run_id: str | None = None,
    phase: str | None = None,
    beat_id: str | None = None,
    frame_id: str | None = None,
    creative_freedom_tier: str | None = None,
    metadata: dict[str, Any] | None = None,
    writer: Writer | None = None,
) -> Iterator[AgentRunHandle]:
    row = _build_row(
        agent_name=agent_name,
        prompt=prompt,
        prompt_version=prompt_version,
        prompt_version_hash=prompt_version_hash,
        agent_role=agent_role,
        provider=provider,
        model=model,
        project_id=project_id,
        team_id=team_id,
        user_id=user_id,
        job_key=job_key,
        run_id=run_id,
        phase=phase,
        beat_id=beat_id,
        frame_id=frame_id,
        creative_freedom_tier=creative_freedom_tier,
        metadata=metadata,
    )
    handle = AgentRunHandle(row)
    token = _CURRENT_AGENT_CONTEXT.set(
        {
            key: value
            for key, value in row.items()
            if key
            in {
                "id",
                "project_id",
                "team_id",
                "user_id",
                "job_key",
                "run_id",
                "correlation_id",
                "agent_name",
                "agent_role",
                "provider",
                "model",
                "prompt_version_hash",
                "beat_id",
                "frame_id",
                "phase",
                "creative_freedom_tier",
            }
            and value is not None
        }
    )
    try:
        yield handle
    except BaseException as exc:
        handle.fail(exc)
        raise
    finally:
        _CURRENT_AGENT_CONTEXT.reset(token)
        _schedule(_write_agent_run(handle.finish_row(), writer=writer))


__all__ = [
    "AGENT_RUNS_TABLE",
    "AgentRunHandle",
    "activate_agent_context",
    "current_agent_context",
    "record_agent_run",
    "record_agent_run_async",
    "stable_prompt_hash",
]
