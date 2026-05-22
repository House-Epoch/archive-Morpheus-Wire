"""Unified xAI client for Grok reasoning and multi-agent calls."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import mimetypes
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger("pipeline.llm.xai_client")

# Markdown fences Grok sometimes wraps JSON in despite strict json_schema mode.
# Strip these before handing the payload to json.loads.
_JSON_FENCE_RE = re.compile(
    r"^\s*```(?:json|JSON)?\s*(.*?)\s*```\s*$",
    re.DOTALL,
)


def _parse_json_response(raw_text: str, *, context: str = "") -> dict[str, Any]:
    """Parse a model JSON response tolerant of fences + trailing data + preamble.

    Grok's `response_format.json_schema.strict=true` mode usually emits a
    clean JSON object, but we have observed frame-enricher and other
    multi-agent paths return:
    1. A fenced block (```json\\n{...}\\n```).
    2. A valid object followed by a newline and extra text.
    3. A preamble (reasoning prose, a bare string, or a bare list) followed
       by the real JSON object on a later line \u2014 this is what produced
       `Extra data: line 2 column 1 (char 202)` on every frame in Phase 2b.

    We:
    1. Strip whitespace + surrounding markdown fences.
    2. Try plain json.loads.
    3. Fall back to raw_decode to parse the first JSON value and ignore any
       trailing text.
    4. If raw_decode returns a non-dict (preamble scenario), scan for the
       first `{` that begins a balanced JSON object and retry from there.
    5. Re-raise the original JSONDecodeError if nothing resembling a dict
       can be recovered. A single ERROR-level preview is logged so the
       offending response shape can be inspected without a redeploy.
    """
    text = (raw_text or "").strip()
    fence_match = _JSON_FENCE_RE.match(text)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        decoder = json.JSONDecoder()

        def _attempt(start: int) -> tuple[Any, int] | None:
            if start < 0 or start >= len(text):
                return None
            try:
                return decoder.raw_decode(text, start)
            except json.JSONDecodeError:
                return None

        # First try raw_decode from the start.
        result = _attempt(0)
        if result is not None and isinstance(result[0], dict):
            payload, end_idx = result
            trailing = text[end_idx:].strip()
            if trailing:
                logger.debug(
                    "Discarded %d trailing chars after first JSON object%s: %r",
                    len(trailing),
                    f" ({context})" if context else "",
                    trailing[:200],
                )
            return payload

        # Preamble scenario: something non-dict came before the object. Walk
        # every top-level '{' and try to decode from there until one balances
        # into a dict. We skip nested braces so a malformed wrapper or JSON
        # array cannot silently recover the first nested scene/frame object.
        def _is_top_level_candidate(start: int) -> bool:
            stack: list[str] = []
            in_string = False
            escape = False
            for ch in text[:start]:
                if escape:
                    escape = False
                    continue
                if ch == "\\" and in_string:
                    escape = True
                    continue
                if ch == '"':
                    in_string = not in_string
                    continue
                if in_string:
                    continue
                if ch in "{[":
                    stack.append(ch)
                elif ch in "}]":
                    if stack:
                        stack.pop()
            return not stack

        for idx in (i for i, ch in enumerate(text) if ch == "{"):
            if not _is_top_level_candidate(idx):
                continue
            result = _attempt(idx)
            if result is None:
                continue
            payload, end_idx = result
            if not isinstance(payload, dict):
                continue
            preamble = text[:idx].strip()
            trailing = text[end_idx:].strip()
            logger.warning(
                "Recovered JSON object from %d-char preamble%s; preview=%r",
                len(preamble),
                f" ({context})" if context else "",
                (preamble[:160] + "\u2026") if len(preamble) > 160 else preamble,
            )
            if trailing:
                logger.debug(
                    "Discarded %d trailing chars after recovered object: %r",
                    len(trailing),
                    trailing[:200],
                )
            return payload

        # Truly unrecoverable: log enough context to diagnose without another
        # redeploy, then surface the original error so the caller can retry.
        preview = text[:300].replace("\n", "\\n")
        logger.error(
            "Failed to parse model JSON%s (len=%d, head=%r): %s",
            f" ({context})" if context else "",
            len(text),
            preview,
            exc,
        )
        raise exc

from dotenv import load_dotenv
from openai import AsyncOpenAI, OpenAI

if not os.getenv("MORPHEUSWIRE_DOTENV_LOADED"):
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    os.environ["MORPHEUSWIRE_DOTENV_LOADED"] = "1"

# Team Console usage tracking — imported lazily inside the tracking helper
# to avoid any circular import risk during bootstrap and to make the
# dependency optional for local dev environments that don't have Supabase
# creds (core.usage_tracking.get_usage_tracker() returns None in that case).
try:  # pragma: no cover - exercised via integration
    from core.usage_tracking import (
        estimate_token_cost,
        extract_usage_from_response,
        get_current_context,
        get_usage_tracker,
    )
except Exception:  # noqa: BLE001,bare-except-ok — tracking is advisory
    estimate_token_cost = None  # type: ignore[assignment]
    extract_usage_from_response = None  # type: ignore[assignment]
    get_current_context = None  # type: ignore[assignment]
    get_usage_tracker = None  # type: ignore[assignment]

DEFAULT_XAI_LANGUAGE_MODEL = os.getenv("MORPHEUSWIRE_XAI_MODEL", "grok-4.3-latest")
DEFAULT_STAGE1_REASONING_MODEL = os.getenv(
    "MORPHEUSWIRE_STAGE1_REASONING_MODEL",
    DEFAULT_XAI_LANGUAGE_MODEL,
)
DEFAULT_REASONING_MODEL = os.getenv(
    "MORPHEUSWIRE_REASONING_MODEL",
    DEFAULT_XAI_LANGUAGE_MODEL,
)
DEFAULT_MULTI_AGENT_MODEL = os.getenv(
    "MORPHEUSWIRE_MULTI_AGENT_MODEL",
    DEFAULT_XAI_LANGUAGE_MODEL,
)
XAI_BASE_URL = "https://api.x.ai/v1"
DEFAULT_XAI_REASONING_EFFORT = os.getenv("MORPHEUSWIRE_XAI_REASONING_EFFORT", "none").strip().lower()
_XAI_REASONING_EFFORTS = {"none", "low", "medium", "high"}
_GROK43_REASONING_ALIASES = {
    "grok-4.3",
    "grok-4.3-latest",
    "grok-latest",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _estimate_tokens_from_text(value: Any) -> int:
    text = json.dumps(value, ensure_ascii=False, default=str) if not isinstance(value, str) else value
    return max(0, (len(text.encode("utf-8")) + 3) // 4)


def _usage_context_metadata(context: Any) -> dict[str, Any]:
    if context is None:
        return {}
    metadata: dict[str, Any] = {}
    for key in ("run_id", "phase", "handler", "agent_name", "item_id", "frame_id", "beat_id", "round_id"):
        value = getattr(context, key, None)
        if value is not None and str(value) != "":
            metadata[key] = str(value)
    if "round_id" in metadata:
        metadata["round"] = metadata["round_id"]
    return metadata


def _append_local_usage_log(row: dict[str, Any]) -> None:
    path_text = os.getenv("SCREENWIRE_LOCAL_TOKEN_USAGE_LOG", "").strip()
    if not path_text:
        return
    try:
        path = Path(path_text)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    except Exception as exc:  # noqa: BLE001 - observability cannot break model calls
        logger.debug("local_usage_log_failed: %s", exc)


def _track_xai_usage(
    response: Any,
    *,
    model: str,
    request_kind: str,
    cache_key: str = "",
    request_payload: Any | None = None,
    response_text: str = "",
) -> None:
    """Record token usage for a completed xAI call.

    Pulls project/team/user from the active UsageContext (set by the
    request handler or worker). No-op if Team Console tracking isn't wired
    up in this process.
    """
    if extract_usage_from_response is None:
        return
    usage = extract_usage_from_response(response)
    usage_source = "provider"
    provider_reported_usage = any(usage.values())
    if not provider_reported_usage and os.getenv("SCREENWIRE_LOCAL_TOKEN_USAGE_LOG", "").strip():
        usage_source = "estimated_chars_4"
        usage = {
            "input_tokens": _estimate_tokens_from_text(request_payload),
            "output_tokens": _estimate_tokens_from_text(response_text),
            "reasoning_tokens": 0,
            "cached_input_tokens": 0,
        }
    if not any(usage.values()):
        return
    context = get_current_context() if get_current_context is not None else None
    project_id = getattr(context, "project_id", None) if context else None
    team_id = getattr(context, "team_id", None) if context else None
    user_id = getattr(context, "user_id", None) if context else None
    tier = getattr(context, "tier", None) if context else None
    metadata = _usage_context_metadata(context)
    if tier:
        metadata.setdefault("tier", tier)
    metadata["usage_source"] = usage_source
    # ThreadPoolExecutor workers don't inherit the ContextVar set in the
    # main thread (Python's threading doesn't propagate contextvars
    # automatically). The worker plants SCREENWIRE_CURRENT_* on the
    # subprocess env as a cross-thread carrier; fall back to those env
    # vars so per-project / per-user attribution still lands on
    # screenwire_token_usage rows fired from Phase 3/4 fan-outs.
    if project_id is None:
        project_id = os.getenv("SCREENWIRE_CURRENT_PROJECT_ID") or None
    if user_id is None:
        user_id = (
            os.getenv("SCREENWIRE_CURRENT_USER_ID")
            or os.getenv("SCREENWIRE_OWNER_USER_ID")
            or None
        )
    if team_id is None:
        team_id = os.getenv("SCREENWIRE_CURRENT_TEAM_ID") or None
    estimated_cost = (
        estimate_token_cost(provider="xai", model=model, **usage)
        if estimate_token_cost is not None
        else 0.0
    )
    _append_local_usage_log(
        {
            "timestamp": _utc_now_iso(),
            "provider": "xai",
            "model": model,
            "request_kind": request_kind,
            "project_id": project_id,
            "team_id": team_id,
            "user_id": user_id,
            "request_id": getattr(response, "id", None),
            "prompt_cache_key": cache_key or None,
            "input_tokens": int(usage.get("input_tokens") or 0),
            "output_tokens": int(usage.get("output_tokens") or 0),
            "reasoning_tokens": int(usage.get("reasoning_tokens") or 0),
            "cached_input_tokens": int(usage.get("cached_input_tokens") or 0),
            "total_tokens": sum(int(usage.get(key) or 0) for key in ("input_tokens", "output_tokens", "reasoning_tokens")),
            "estimated_cost_usd": estimated_cost,
            "metadata": metadata,
        }
    )
    if not provider_reported_usage or get_usage_tracker is None:
        return
    tracker = get_usage_tracker()
    if tracker is None:
        return
    try:
        coro = tracker.record_token_usage(
            provider="xai",
            model=model,
            request_kind=request_kind,
            project_id=project_id,
            team_id=team_id,
            user_id=user_id,
            request_id=getattr(response, "id", None),
            prompt_cache_key=cache_key or None,
            tier=tier,
            metadata=metadata,
            **usage,
        )
        # Schedule without awaiting — the tracker drains its own queue.
        import asyncio as _asyncio
        try:
            loop = _asyncio.get_running_loop()
            loop.create_task(coro)
        except RuntimeError:
            # Sync call site — push onto the tracker's loop if available.
            from core.usage_tracking import _submit_coroutine  # noqa: WPS433
            _submit_coroutine(coro)
    except Exception as exc:
        # Observability path — never let tracking break a generation.
        logger.debug("usage_tracking_failed: %s", exc)

_STAGE1_HINTS = (
    "creative_coordinator",
    "manifest_agent",
    "director",
)
_MULTI_AGENT_HINTS = (
    "creative_coordinator",
    "manifest_agent",
)


def build_prompt_cache_key(namespace: str, *parts: str) -> str:
    """Build a stable prompt-cache key for repeated prompt prefixes."""
    digest = hashlib.sha256()
    digest.update(namespace.encode("utf-8"))
    for part in parts:
        digest.update(b"\0")
        digest.update((part or "").encode("utf-8"))
    return f"screenwire:{namespace}:{digest.hexdigest()[:24]}"


def _looks_stage1_task(task_hint: str) -> bool:
    lowered = (task_hint or "").lower()
    return any(token in lowered for token in _STAGE1_HINTS)


def _looks_multi_agent_task(task_hint: str) -> bool:
    lowered = (task_hint or "").lower()
    return any(token in lowered for token in _MULTI_AGENT_HINTS)


def is_multi_agent_model(model: str) -> bool:
    return "multi-agent" in (model or "").lower()


def _supports_grok43_reasoning_control(model: str) -> bool:
    lowered = (model or "").strip().lower()
    return lowered in _GROK43_REASONING_ALIASES


def _xai_reasoning_effort(model: str) -> str | None:
    if not _supports_grok43_reasoning_control(model):
        return None
    if DEFAULT_XAI_REASONING_EFFORT not in _XAI_REASONING_EFFORTS:
        logger.warning(
            "Ignoring invalid MORPHEUSWIRE_XAI_REASONING_EFFORT=%r; expected one of %s",
            DEFAULT_XAI_REASONING_EFFORT,
            sorted(_XAI_REASONING_EFFORTS),
        )
        return None
    return DEFAULT_XAI_REASONING_EFFORT


def _apply_chat_reasoning_control(request: dict[str, Any], model: str) -> None:
    effort = _xai_reasoning_effort(model)
    if effort is None or "reasoning_effort" in request:
        return
    request["reasoning_effort"] = effort


def _apply_responses_reasoning_control(request: dict[str, Any], model: str) -> None:
    effort = _xai_reasoning_effort(model)
    if effort is None or "reasoning" in request:
        return
    request["reasoning"] = {"effort": effort}


def resolve_model_alias(model: str, *, task_hint: str = "") -> str:
    """Map legacy Claude names and generic defaults to Grok aliases."""
    raw = (model or "").strip()
    lowered = raw.lower()

    if not raw:
        raw = DEFAULT_REASONING_MODEL
        lowered = raw.lower()

    if lowered.startswith("grok-"):
        if lowered == DEFAULT_REASONING_MODEL and _looks_multi_agent_task(task_hint):
            return DEFAULT_MULTI_AGENT_MODEL
        if lowered == DEFAULT_REASONING_MODEL and _looks_stage1_task(task_hint):
            return DEFAULT_STAGE1_REASONING_MODEL
        return raw

    if "haiku" in lowered:
        return DEFAULT_REASONING_MODEL

    if "opus" in lowered or "sonnet" in lowered or "claude" in lowered:
        if _looks_multi_agent_task(task_hint):
            return DEFAULT_MULTI_AGENT_MODEL
        if _looks_stage1_task(task_hint):
            return DEFAULT_STAGE1_REASONING_MODEL
        return DEFAULT_REASONING_MODEL

    if _looks_multi_agent_task(task_hint):
        return DEFAULT_MULTI_AGENT_MODEL
    if _looks_stage1_task(task_hint):
        return DEFAULT_STAGE1_REASONING_MODEL
    return DEFAULT_REASONING_MODEL


def _build_messages(
    *,
    prompt: Optional[str] = None,
    system_prompt: str = "",
    messages: Optional[list[dict[str, Any]]] = None,
) -> list[dict[str, Any]]:
    if messages is not None:
        return messages

    built: list[dict[str, Any]] = []
    if system_prompt:
        built.append({"role": "system", "content": system_prompt})
    if prompt is not None:
        built.append({"role": "user", "content": prompt})
    return built


def _extract_chat_text(response: Any) -> str:
    content = response.choices[0].message.content
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
            else:
                text = getattr(item, "text", None)
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts).strip()
    return str(content).strip()


def _extract_response_text(response: Any) -> str:
    text = getattr(response, "output_text", None)
    if isinstance(text, str):
        return text.strip()
    return str(text or "").strip()


def _image_to_data_url(image_path: str | Path) -> str:
    path = Path(image_path)
    mime_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    encoded = base64.b64encode(path.read_bytes()).decode("utf-8")
    return f"data:{mime_type};base64,{encoded}"


class _BaseXAIClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.getenv("XAI_API_KEY", "")
        if not self.api_key:
            raise ValueError("XAI_API_KEY environment variable is required")


class XAIClient(_BaseXAIClient):
    """Async xAI client for runtime modules."""

    def __init__(self, api_key: str | None = None):
        super().__init__(api_key=api_key)
        self.client = AsyncOpenAI(api_key=self.api_key, base_url=XAI_BASE_URL)
        from pipeline.llm._prompt_trace import install_xai_trace
        install_xai_trace(self.client, is_async=True)

    async def _chat_create(self, **request: Any) -> Any:
        """Single chokepoint for all chat-completion calls.

        Wraps the underlying client.chat.completions.create with the
        process-wide `xai.chat` circuit breaker (CONCURRENCY_ROADMAP D3).
        Centralising the call here means every public method
        (generate_text / generate_json / generate_json_with_image /
        the multi-agent fan-out) gets the breaker for free without
        threading it through every callsite. CircuitBreakerOpenError
        propagates so callers can distinguish "xAI rejected this call"
        from "xAI is in cooldown, fail fast and retry later".
        """
        model = str(request.get("model") or "")
        _apply_chat_reasoning_control(request, model)
        try:
            from core.circuit_breaker import get_breaker
            breaker = get_breaker(
                "xai.chat",
                failure_threshold=10,
                window_seconds=60.0,
                open_seconds=30.0,
            )
        except Exception:  # noqa: bare-except-ok
            return await self.client.chat.completions.create(**request)
        return await breaker.guard(
            lambda: self.client.chat.completions.create(**request)
        )

    async def generate_text(
        self,
        *,
        prompt: str | None = None,
        system_prompt: str = "",
        messages: Optional[list[dict[str, Any]]] = None,
        model: str = DEFAULT_REASONING_MODEL,
        task_hint: str = "",
        temperature: float = 0.7,
        max_tokens: int | None = 4096,
        cache_key: str = "",
        **kwargs: Any,
    ) -> str:
        resolved_model = resolve_model_alias(model, task_hint=task_hint)
        if is_multi_agent_model(resolved_model):
            return await self.generate_multi_agent(
                prompt=prompt,
                system_prompt=system_prompt,
                input_messages=messages,
                model=resolved_model,
                cache_key=cache_key,
                **kwargs,
            )

        request: dict[str, Any] = {
            "model": resolved_model,
            "messages": _build_messages(prompt=prompt, system_prompt=system_prompt, messages=messages),
            "temperature": temperature,
            **kwargs,
        }
        if max_tokens is not None:
            request["max_tokens"] = max_tokens
        if cache_key:
            request["extra_headers"] = {"x-grok-conv-id": cache_key}
        _apply_chat_reasoning_control(request, resolved_model)
        response = await self._chat_create(**request)
        text = _extract_chat_text(response)
        _track_xai_usage(
            response,
            model=resolved_model,
            request_kind="chat",
            cache_key=cache_key,
            request_payload=request,
            response_text=text,
        )
        return text

    async def generate_json(
        self,
        *,
        schema: dict[str, Any],
        prompt: str | None = None,
        system_prompt: str = "",
        messages: Optional[list[dict[str, Any]]] = None,
        model: str = DEFAULT_REASONING_MODEL,
        task_hint: str = "",
        temperature: float = 0.0,
        max_tokens: int | None = 4096,
        cache_key: str = "",
        schema_name: str = "screenwire_output",
        **kwargs: Any,
    ) -> dict[str, Any]:
        resolved_model = resolve_model_alias(model, task_hint=task_hint)
        if is_multi_agent_model(resolved_model):
            resolved_model = DEFAULT_REASONING_MODEL

        request: dict[str, Any] = {
            "model": resolved_model,
            "messages": _build_messages(prompt=prompt, system_prompt=system_prompt, messages=messages),
            "temperature": temperature,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "schema": schema,
                    "strict": True,
                },
            },
            **kwargs,
        }
        if max_tokens is not None:
            request["max_tokens"] = max_tokens
        if cache_key:
            request["extra_headers"] = {"x-grok-conv-id": cache_key}
        _apply_chat_reasoning_control(request, resolved_model)
        response = await self._chat_create(**request)
        text = _extract_chat_text(response)
        _track_xai_usage(
            response,
            model=resolved_model,
            request_kind="chat",
            cache_key=cache_key,
            request_payload=request,
            response_text=text,
        )
        return _parse_json_response(text, context=schema_name)

    async def generate_json_with_image(
        self,
        *,
        image_path: str | Path,
        schema: dict[str, Any],
        prompt: str,
        system_prompt: str = "",
        model: str = DEFAULT_REASONING_MODEL,
        task_hint: str = "",
        temperature: float = 0.0,
        max_tokens: int | None = 4096,
        cache_key: str = "",
        schema_name: str = "screenwire_image_output",
        **kwargs: Any,
    ) -> dict[str, Any]:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": _image_to_data_url(image_path)},
                    },
                    {
                        "type": "text",
                        "text": prompt,
                    },
                ],
            }
        )
        return await self.generate_json(
            schema=schema,
            messages=messages,
            model=model,
            task_hint=task_hint,
            temperature=temperature,
            max_tokens=max_tokens,
            cache_key=cache_key,
            schema_name=schema_name,
            **kwargs,
        )

    async def generate_multi_agent(
        self,
        *,
        prompt: str | None = None,
        system_prompt: str = "",
        input_messages: Optional[list[dict[str, Any]]] = None,
        model: str = DEFAULT_MULTI_AGENT_MODEL,
        cache_key: str = "",
        previous_response_id: str | None = None,
        **kwargs: Any,
    ) -> str:
        resolved_model = resolve_model_alias(model, task_hint="")
        if not is_multi_agent_model(resolved_model):
            resolved_model = DEFAULT_MULTI_AGENT_MODEL

        if input_messages is None:
            input_messages = _build_messages(prompt=prompt, system_prompt=system_prompt, messages=None)

        request: dict[str, Any] = {
            "model": resolved_model,
            "input": input_messages,
            **kwargs,
        }
        if cache_key:
            request["prompt_cache_key"] = cache_key
        if previous_response_id:
            request["previous_response_id"] = previous_response_id
        _apply_responses_reasoning_control(request, resolved_model)
        response = await self.client.responses.create(**request)
        text = _extract_response_text(response)
        _track_xai_usage(
            response,
            model=resolved_model,
            request_kind="responses",
            cache_key=cache_key,
            request_payload=request,
            response_text=text,
        )
        return text


class SyncXAIClient(_BaseXAIClient):
    """Sync xAI client for subprocess-style agent runners."""

    def __init__(self, api_key: str | None = None):
        super().__init__(api_key=api_key)
        self.client = OpenAI(api_key=self.api_key, base_url=XAI_BASE_URL)
        from pipeline.llm._prompt_trace import install_xai_trace
        install_xai_trace(self.client, is_async=False)

    def generate_text(
        self,
        *,
        prompt: str | None = None,
        system_prompt: str = "",
        messages: Optional[list[dict[str, Any]]] = None,
        model: str = DEFAULT_REASONING_MODEL,
        task_hint: str = "",
        temperature: float = 0.7,
        max_tokens: int | None = 4096,
        cache_key: str = "",
        **kwargs: Any,
    ) -> str:
        resolved_model = resolve_model_alias(model, task_hint=task_hint)
        if is_multi_agent_model(resolved_model):
            text, _ = self.generate_multi_agent(
                prompt=prompt,
                system_prompt=system_prompt,
                input_messages=messages,
                model=resolved_model,
                cache_key=cache_key,
                **kwargs,
            )
            return text

        request: dict[str, Any] = {
            "model": resolved_model,
            "messages": _build_messages(prompt=prompt, system_prompt=system_prompt, messages=messages),
            "temperature": temperature,
            **kwargs,
        }
        if max_tokens is not None:
            request["max_tokens"] = max_tokens
        if cache_key:
            request["extra_headers"] = {"x-grok-conv-id": cache_key}
        _apply_chat_reasoning_control(request, resolved_model)
        response = self.client.chat.completions.create(**request)
        text = _extract_chat_text(response)
        _track_xai_usage(
            response,
            model=resolved_model,
            request_kind="chat",
            cache_key=cache_key,
            request_payload=request,
            response_text=text,
        )
        return text

    def generate_json(
        self,
        *,
        schema: dict[str, Any],
        prompt: str | None = None,
        system_prompt: str = "",
        messages: Optional[list[dict[str, Any]]] = None,
        model: str = DEFAULT_REASONING_MODEL,
        task_hint: str = "",
        temperature: float = 0.0,
        max_tokens: int | None = 4096,
        cache_key: str = "",
        schema_name: str = "screenwire_output",
        **kwargs: Any,
    ) -> dict[str, Any]:
        resolved_model = resolve_model_alias(model, task_hint=task_hint)
        # Multi-agent models are routed through chat.completions for structured
        # output. The fallback to DEFAULT_REASONING_MODEL is only triggered for
        # callers that pass `task_hint` and don't explicitly want multi-agent
        # role coordination. Beat-row REP combined-mode passes the multi-agent
        # model name directly and DOES want multi-agent — so we honor it.
        force_multi_agent = kwargs.pop("force_multi_agent", False)
        if is_multi_agent_model(resolved_model) and not force_multi_agent:
            resolved_model = DEFAULT_REASONING_MODEL

        request: dict[str, Any] = {
            "model": resolved_model,
            "messages": _build_messages(prompt=prompt, system_prompt=system_prompt, messages=messages),
            "temperature": temperature,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "schema": schema,
                    "strict": True,
                },
            },
            **kwargs,
        }
        if max_tokens is not None:
            request["max_tokens"] = max_tokens
        if cache_key:
            request["extra_headers"] = {"x-grok-conv-id": cache_key}
        _apply_chat_reasoning_control(request, resolved_model)
        response = self.client.chat.completions.create(**request)
        text = _extract_chat_text(response)
        _track_xai_usage(
            response,
            model=resolved_model,
            request_kind="chat",
            cache_key=cache_key,
            request_payload=request,
            response_text=text,
        )
        return _parse_json_response(text, context=schema_name)

    def generate_text_with_tools(
        self,
        *,
        prompt: str | None = None,
        system_prompt: str = "",
        messages: Optional[list[dict[str, Any]]] = None,
        tools: list[dict[str, Any]],
        tool_executor: Callable[[str, str], str],
        model: str = DEFAULT_REASONING_MODEL,
        task_hint: str = "",
        cache_key: str = "",
        max_tool_turns: int = 24,
        **kwargs: Any,
    ) -> str:
        """Run a client-side tool loop using xAI Responses API."""
        resolved_model = resolve_model_alias(model, task_hint=task_hint)
        current_input: Any = _build_messages(
            prompt=prompt,
            system_prompt=system_prompt,
            messages=messages,
        )
        previous_response_id: str | None = None

        for _ in range(max_tool_turns):
            request: dict[str, Any] = {
                "model": resolved_model,
                "input": current_input,
                "tools": tools,
                **kwargs,
            }
            if cache_key:
                request["prompt_cache_key"] = cache_key
            if previous_response_id:
                request["previous_response_id"] = previous_response_id
            _apply_responses_reasoning_control(request, resolved_model)

            response = self.client.responses.create(**request)
            response_text = _extract_response_text(response)
            _track_xai_usage(
                response,
                model=resolved_model,
                request_kind="responses",
                cache_key=cache_key,
                request_payload=request,
                response_text=response_text,
            )

            tool_outputs: list[dict[str, Any]] = []
            for item in getattr(response, "output", []) or []:
                if getattr(item, "type", None) != "function_call":
                    continue
                tool_name = getattr(item, "name", "")
                arguments = getattr(item, "arguments", "") or ""
                call_id = getattr(item, "call_id", "")
                try:
                    result = tool_executor(tool_name, arguments)
                except Exception as exc:  # noqa: bare-except-ok
                    result = f"TOOL_ERROR: {type(exc).__name__}: {exc}"
                tool_outputs.append(
                    {
                        "type": "function_call_output",
                        "call_id": call_id,
                        "output": result,
                    }
                )

            if not tool_outputs:
                return response_text

            previous_response_id = getattr(response, "id", None)
            current_input = tool_outputs

        raise RuntimeError(
            f"Exceeded max_tool_turns={max_tool_turns} without a final model response"
        )

    def generate_multi_agent(
        self,
        *,
        prompt: str | None = None,
        system_prompt: str = "",
        input_messages: Optional[list[dict[str, Any]]] = None,
        model: str = DEFAULT_MULTI_AGENT_MODEL,
        cache_key: str = "",
        previous_response_id: str | None = None,
        **kwargs: Any,
    ) -> tuple[str, str | None]:
        resolved_model = resolve_model_alias(model, task_hint="")
        if not is_multi_agent_model(resolved_model):
            resolved_model = DEFAULT_MULTI_AGENT_MODEL

        if input_messages is None:
            input_messages = _build_messages(prompt=prompt, system_prompt=system_prompt, messages=None)

        request: dict[str, Any] = {
            "model": resolved_model,
            "input": input_messages,
            **kwargs,
        }
        if cache_key:
            request["prompt_cache_key"] = cache_key
        if previous_response_id:
            request["previous_response_id"] = previous_response_id
        _apply_responses_reasoning_control(request, resolved_model)
        response = self.client.responses.create(**request)
        text = _extract_response_text(response)
        _track_xai_usage(
            response,
            model=resolved_model,
            request_kind="responses",
            cache_key=cache_key,
            request_payload=request,
            response_text=text,
        )
        return text, getattr(response, "id", None)

    def list_models(self) -> list[str]:
        models = self.client.models.list()
        data = getattr(models, "data", []) or []
        return sorted(
            {
                getattr(model, "id", "")
                for model in data
                if getattr(model, "id", "")
            }
        )
