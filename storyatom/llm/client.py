"""OpenAI-compatible chat client, the model-tier pool, and transport-only retry.

Moved here from `xai_client.py`, which had outgrown its name — the class serves
both providers and always did. `storyatom/llm/xai_client.py` survives as a shim
so the v1 pipeline keeps importing while v1.5 is built beside it.

Everything in this module is mechanical: it routes, calls, waits and reports. It
does not read a response. Deciding whether an answer is any good belongs to
`assistant_agent`'s gate report, not to a transport layer.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx

from storyatom.config import MODEL_TIERS, Config

# DeepSeek answers a message part it does not recognise with HTTP 400
# "unknown variant `image_url`" — it does not ignore the part, it fails the call.
# That is consistent with the design rule rather than in tension with it: images
# are read natively at waves 1 and 2, and waves 5 and 6 — the DeepSeek waves —
# are downstream of the point where an image has become nodes. So an image
# arriving here is a routing bug in the wave spec, and the honest response is to
# say so before the request leaves the machine.
PROVIDERS_REJECTING_IMAGES: frozenset[str] = frozenset({"deepseek"})

# Chrono is the only agent that may leave the wave-spec tier: OpenAI Sol first,
# then a recorded Grok 4.6 call if that API does not return an answer.
# Other agents still fail closed on their named provider.
#
# The fallback runs at xAI's documented production default, `high`. `xhigh`
# could not finish a feature-length index inside the nine-minute window, but
# `low` under-answers it: live 2026-09-04 (Morpheus Wire, "The Orchid and the
# Florist", an 8,000-word source) Sol timed out at 540 s, grok-4.6 low spent
# 378 reasoning tokens, wrote five `chr_` events for the whole story with
# `has_more: true`, and left 100+ speech tags placed on no happening. The
# outline shipped as a five-moment film. High is the level that reads the
# whole source before it answers.
CHRONO_OPENAI_EFFORT = "medium"
CHRONO_FALLBACK_MODEL = "grok-4.6"
CHRONO_FALLBACK_EFFORT = "high"
# Chrono authors the whole chronological index in one large reasoning call.
# Three short transport attempts repeatedly discard legitimate provider work at
# the 180-second boundary.  Give each provider lane one bounded, continuous
# window instead; the OpenAI -> xAI tree still finishes inside the embedding
# worker's 1,206-second subprocess lease.
CHRONO_REQUEST_TIMEOUT_SECONDS = 540.0
CHRONO_SINGLE_LANE_TIMEOUT_SECONDS = 1_100.0

# The `openai-sol` wave-spec tier (today: expand_prompt_agent at effort high)
# is the same shape of call as Chrono: one large reasoning answer that Sol
# routinely takes longer than 180 seconds to produce. Live 2026-09-04 the tier
# went through the default 3 x 180 s tree, discarded three legitimate
# in-flight answers, and the whole outline job died as a bare ``TimeoutError``
# with no second provider ever asked. Give the tier one continuous window and
# the same recorded Grok lane Chrono has; the OpenAI -> xAI tree still ends
# inside the embedding worker's 1,206-second subprocess lease
# (540 + 3 x 180 + backoff < 1,100).
SOL_REQUEST_TIMEOUT_SECONDS = 540.0
SOL_FALLBACK_MODEL = CHRONO_FALLBACK_MODEL

# Keep the transport's complete retry tree comfortably inside the embedding
# pipeline's durable execution window. Chrono may traverse two sequential
# provider lanes (OpenAI, then xAI), so a single request cannot be allowed to
# consume most of the parent's checkpoint lease by itself.
DEFAULT_REQUEST_TIMEOUT_SECONDS = 180.0
GLOBAL_VIEWER_TIMEOUT_SECONDS = 1800.0
DEFAULT_RETRY_ATTEMPTS = 3
MAX_SEQUENTIAL_PROVIDER_LANES = 2
MAX_DEFAULT_TRANSPORT_TREE_SECONDS = 1_200.0


@dataclass
class LlmResult:
    content: str
    model: str
    finish_reason: str | None
    input_tokens: int | None
    output_tokens: int | None
    provider: str
    # Full provider usage block (prompt_tokens, completion_tokens, cache fields, …)
    usage_raw: dict | None = None


class _ExternalOperatorNoTransport:
    provider = 'external_operator'
    model = 'client_reasoning'
    timeout = 30.0

    async def chat_json(self, *args, **kwargs):
        raise RuntimeError('External operator transport must pass through the durable host journal')


class LlmError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        provider: str | None = None,
        body: str | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.provider = provider
        self.body = body or ""

    @property
    def is_insufficient_balance(self) -> bool:
        """Payment-needed refusals. These are failed calls, not retries.

        402 is Payment Required even with an empty body. OpenAI often sends
        the same fact as 429 `insufficient_quota` or a 403 billing refusal —
        those count too. A plain rate-limit 429 does not.
        """
        code = self.status_code or 0
        if code == 402:
            return True
        blob = f"{self} {self.body}".lower()
        paymentish = (
            "insufficient" in blob
            or "balance" in blob
            or "payment required" in blob
            or "payment_required" in blob
            or "quota" in blob
            or "billing" in blob
        )
        return code in (403, 429) and paymentish

    @property
    def is_retryable_transport(self) -> bool:
        code = self.status_code or 0
        return code in (408, 429) or code >= 500


class OpenAICompatClient:
    """Minimal chat/completions client (JSON mode)."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        provider: str,
        timeout: float = DEFAULT_REQUEST_TIMEOUT_SECONDS,
        # xAI: stable conversation id improves prompt-cache hit rate (x-grok-conv-id)
        conv_id: str | None = None,
        # xAI service tier request hint: standard | priority (batch is async API)
        service_tier: str | None = None,
        # None means "ask the provider table". Passed explicitly only where a
        # caller knows better than the table — a new endpoint under an old
        # provider name, say.
        accepts_images: bool | None = None,
        # This tier's output ceiling. It travels on the client because it is a
        # property of the provider, not of the call: every agent on this tier
        # gets the same room, and a caller that needs less says so per call.
        max_output_tokens: int = 32_768,
    ):
        if not api_key:
            raise LlmError(f"{provider} API key is not set")
        self.max_output_tokens = max_output_tokens
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.provider = provider
        self.timeout = timeout
        self.conv_id = conv_id
        self.service_tier = (service_tier or "").strip().lower() or None
        self.accepts_images = (
            provider not in PROVIDERS_REJECTING_IMAGES
            if accepts_images is None
            else accepts_images
        )
        # One client for the whole run, not one per call. A fresh AsyncClient per
        # request opens a new TLS session every time and under a parallel fan-out
        # that serialises on connection setup — which is how container work looked
        # sequential even when the semaphore said four were free. Keepalive limits
        # are generous enough for STORYATOM_MAX_CONCURRENCY defaults.
        self._http: httpx.AsyncClient | None = None
        self._http_limits = httpx.Limits(
            max_connections=64,
            max_keepalive_connections=32,
        )

    def _http_client(self) -> httpx.AsyncClient:
        # Tests may patch `httpx.AsyncClient` with a stand-in that has no
        # `is_closed`; only rebuild when the real client reports closed.
        if self._http is None or getattr(self._http, "is_closed", False):
            self._http = httpx.AsyncClient(
                timeout=self.timeout,
                limits=self._http_limits,
            )
        return self._http

    async def aclose(self) -> None:
        """Close the shared transport. Safe to call more than once."""
        http = self._http
        self._http = None
        if http is None:
            return
        close = getattr(http, "aclose", None)
        if close is not None:
            await close()

    async def chat_json(
        self,
        system: str,
        user: str,
        *,
        temperature: float = 0.65,
        # None means "this tier's ceiling". A caller that hardcodes a number is
        # holding every provider to the smallest one, which is what produced a
        # 32,768-token wall on a provider that does not have one there.
        max_tokens: int | None = None,
        images: list[tuple[Path, str]] | None = None,
        reasoning_effort: str | None = None,
    ) -> LlmResult:
        """images: list of (path, mime)."""
        if max_tokens is None:
            max_tokens = self.max_output_tokens
        if images and not self.accepts_images:
            # Raised rather than sent-and-let-it-400, and emphatically rather
            # than quietly dropping the images: a call that silently loses its
            # pictures returns a plausible answer written from the prose alone,
            # which is exactly v1's qipao failure with no error to find it by.
            raise LlmError(
                f"{self.provider} rejects image parts (HTTP 400, unknown variant "
                f"`image_url`) and this call carries {len(images)} image(s). Images "
                f"ride at waves 1 and 2 only, so a {self.provider} call holding one "
                f"is a routing error in the wave spec — not a payload to strip.",
                provider=self.provider,
            )

        user_content: Any
        if images:
            parts: list[dict[str, Any]] = [{"type": "text", "text": user}]
            for path, mime in images:
                data = path.read_bytes()
                b64 = base64.standard_b64encode(data).decode("ascii")
                parts.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"},
                    }
                )
            user_content = parts
        else:
            user_content = user

        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_content},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        if self.provider == "xai" and self.service_tier in {"standard", "priority"}:
            # Persisting the configured lane on the client/usage record is not
            # enough: xAI selects priority only when this request field is
            # present.  Keep the transport and the later billing evidence in
            # agreement.
            body["service_tier"] = self.service_tier
        # DeepSeek: prefer non-thinking for structured JSON agents unless overridden
        if self.provider == "deepseek":
            body["thinking"] = {"type": "disabled"}
        if reasoning_effort and self.provider in {"xai", "openai"}:
            body["reasoning_effort"] = reasoning_effort
        if self.provider == "openai":
            # GPT-5.6 chat completions: completion cap is max_completion_tokens,
            # and a custom temperature is rejected unless reasoning is none.
            body.pop("max_tokens", None)
            body["max_completion_tokens"] = max_tokens
            if reasoning_effort and reasoning_effort != "none":
                body.pop("temperature", None)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        # Maximize xAI prompt-cache hits across multi-phase pipeline calls
        if self.provider == "xai" and self.conv_id:
            headers["x-grok-conv-id"] = self.conv_id

        url = f"{self.base_url}/chat/completions"
        client = self._http_client()
        from storyatom.llm.submissions import current_submission, deliver
        if current_submission() is not None:
            data = await deliver(self, body, headers, url)
        else:
            resp = await client.post(url, headers=headers, json=body)
            if resp.status_code >= 400:
                detail = (resp.text or "")[:800]
                raise LlmError(
                    f"{self.provider} HTTP {resp.status_code}: {detail}",
                    status_code=resp.status_code,
                    provider=self.provider,
                    body=detail,
                )
            data = resp.json()

        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        content = message.get("content") or ""
        if isinstance(content, list):
            # some multimodal responses
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        cleaned = extract_json_object(str(content))
        usage = data.get("usage") or {}
        # Prefer OpenAI-style fields; keep entire block for cost calculator
        usage_raw = dict(usage) if isinstance(usage, dict) else {}
        # Attach response-level service_tier when present (priority confirmation)
        if data.get("service_tier"):
            usage_raw["service_tier"] = data.get("service_tier")
        elif self.service_tier:
            usage_raw.setdefault("requested_service_tier", self.service_tier)
        return LlmResult(
            content=cleaned,
            model=data.get("model") or self.model,
            finish_reason=choice.get("finish_reason"),
            input_tokens=usage_raw.get("prompt_tokens") or usage_raw.get("input_tokens"),
            output_tokens=usage_raw.get("completion_tokens") or usage_raw.get("output_tokens"),
            provider=self.provider,
            usage_raw=usage_raw,
        )


@dataclass(frozen=True)
class RetryPolicy:
    """Exponential backoff with a cap. Transport faults only — see `_is_retryable`."""

    attempts: int = DEFAULT_RETRY_ATTEMPTS
    base_delay: float = 1.0
    max_delay: float = 30.0

    def delay_for(self, attempt: int) -> float:
        """Seconds to wait after `attempt` (1-based) failed."""
        return min(self.max_delay, self.base_delay * (2 ** max(0, attempt - 1)))


DEFAULT_RETRY = RetryPolicy()


def transport_tree_budget_seconds(
    *,
    timeout: float = DEFAULT_REQUEST_TIMEOUT_SECONDS,
    retry: RetryPolicy = DEFAULT_RETRY,
    provider_lanes: int = 1,
) -> float:
    """Return the deterministic worst-case transport duration for a call tree."""
    attempts = max(1, retry.attempts)
    lanes = max(1, provider_lanes)
    backoff = sum(retry.delay_for(attempt) for attempt in range(1, attempts))
    return lanes * ((max(0.0, timeout) * attempts) + backoff)


if transport_tree_budget_seconds(
    provider_lanes=MAX_SEQUENTIAL_PROVIDER_LANES
) > MAX_DEFAULT_TRANSPORT_TREE_SECONDS:
    raise RuntimeError("default LLM transport tree exceeds its recovery budget")


def _is_retryable(err: BaseException) -> bool:
    """Whether a failure is a transport fault rather than an answer.

    The distinction is the whole point of this module. 408, 429, 5xx and a
    connection that never completed are all statements about the pipe: nothing
    was decided, so asking again is asking the same question. A 400, a 401, a
    402 or a parse failure are statements about the exchange — and re-asking
    because a response *looked wrong* is a judgment about content, which code
    does not get to make. When an answer is bad, it is stored verbatim and an
    agent says so; it is never quietly replaced by the next roll of the dice.
    """
    if isinstance(err, LlmError):
        if err.is_insufficient_balance:
            return False
        return err.is_retryable_transport
    # httpx.TransportError covers timeouts, connection errors, protocol errors
    # and proxy errors — every failure where no HTTP response came back at all.
    return isinstance(err, (httpx.TransportError, TimeoutError))


async def chat_json_with_retry(
    client: OpenAICompatClient,
    system: str,
    user: str,
    *,
    temperature: float = 0.65,
    max_tokens: int | None = None,
    images: list[tuple[Path, str]] | None = None,
    reasoning_effort: str | None = None,
    retry: RetryPolicy = DEFAULT_RETRY,
    # Injected so a test can prove the backoff without living through it.
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> LlmResult:
    """`client.chat_json`, retried on transport failure and nothing else."""
    attempts = max(1, retry.attempts)
    for attempt in range(1, attempts + 1):
        try:
            # httpx's scalar timeout bounds individual socket operations. A
            # peer that keeps making partial progress can therefore remain
            # inside that transport indefinitely. The outer deadline makes an
            # attempt a real wall-clock unit in the recovery tree.
            deadline = float(
                getattr(client, "timeout", DEFAULT_REQUEST_TIMEOUT_SECONDS)
            )
            from storyatom.llm.submissions import current_submission, PERSISTENCE_MARGIN_SECONDS
            if current_submission() is not None:
                deadline += 2 * PERSISTENCE_MARGIN_SECONDS
            async with asyncio.timeout(max(0.001, deadline)):
                call_kwargs: dict[str, Any] = {
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "images": images,
                }
                if reasoning_effort is not None:
                    call_kwargs["reasoning_effort"] = reasoning_effort
                return await client.chat_json(system, user, **call_kwargs)
        except Exception as err:
            if attempt == attempts or not _is_retryable(err):
                raise
            delay = retry.delay_for(attempt)
        await sleep(delay)
    # Unreachable: the final attempt either returns or re-raises above.
    raise LlmError("chat_json_with_retry exhausted its attempts without a result")


def _stamp_fallback(
    result: LlmResult,
    *,
    reason: str,
    model: str = CHRONO_FALLBACK_MODEL,
    effort: str | None = CHRONO_FALLBACK_EFFORT,
) -> LlmResult:
    raw = dict(result.usage_raw or {})
    raw["fallback_from"] = "openai"
    raw["fallback_reason"] = reason[:400]
    raw["fallback_model"] = model
    raw["fallback_effort"] = effort
    return replace(result, usage_raw=raw)


async def _openai_lane_with_xai_fallback(
    pool: "ClientPool",
    system: str,
    user: str,
    *,
    lane: str,
    openai_effort: str | None,
    openai_timeout: float,
    openai_retry: RetryPolicy,
    fallback_model: str,
    fallback_effort: str | None,
    fallback_timeout: float,
    fallback_retry: RetryPolicy,
    temperature: float,
    max_tokens: int | None,
    images: list[tuple[Path, str]] | None,
) -> LlmResult:
    """OpenAI first, then a recorded xAI call if that *call* did not succeed.

    Fallback is for a failed call — missing key, HTTP error, transport, or
    payment/quota refusal (402 Payment Required, insufficient balance, OpenAI
    `insufficient_quota`) — not for a well-formed answer the author later
    dislikes. A successful OpenAI parse lives; a 400/401/402/403-billing/429
    after retry (or immediately on payment) and a 5xx after retry do not.
    """
    cfg = pool.config
    openai_key = (getattr(cfg, "openai_api", None) or "").strip()
    openai_model = (getattr(cfg, "openai_model", None) or "gpt-5.6-sol").strip()
    fallback_reason = ""
    if openai_key:
        primary = pool.explicit_client(
            provider="openai",
            model=openai_model,
            api_key=openai_key,
            base_url=getattr(cfg, "openai_base_url", "https://api.openai.com/v1"),
            max_output_tokens=int(getattr(cfg, "openai_max_output_tokens", 128_000)),
            timeout=openai_timeout,
        )
        try:
            return await chat_json_with_retry(
                primary,
                system,
                user,
                temperature=temperature,
                max_tokens=max_tokens,
                images=images,
                reasoning_effort=openai_effort,
                retry=openai_retry,
            )
        # ``chat_json_with_retry`` wraps every attempt in ``asyncio.timeout``.
        # When that wall-clock deadline wins it raises the built-in
        # ``TimeoutError`` rather than an httpx timeout.  Treat it exactly like
        # the socket-level transport failures above so the lane traverses its
        # declared provider tree instead of aborting the wave before xAI.
        except (LlmError, httpx.TransportError, TimeoutError) as err:
            fallback_reason = str(err) or type(err).__name__
    else:
        fallback_reason = "OPENAI_API is not set"

    if not (cfg.xai_api_key or "").strip():
        raise LlmError(
            f"{lane} OpenAI call was not successful "
            f"({fallback_reason}) and XAI_API_KEY is not set, so the "
            f"{fallback_model} {fallback_effort} fallback "
            "cannot run.",
            provider="xai",
        )
    fallback = pool.explicit_client(
        provider="xai",
        model=fallback_model,
        api_key=cfg.xai_api_key,
        base_url=cfg.xai_base_url,
        max_output_tokens=cfg.xai_max_output_tokens,
        # These lanes use an explicit provider client rather than the ordinary
        # tier resolver.  Carry the configured service lane across that seam;
        # otherwise STORYATOM_XAI_SERVICE_TIER=priority affects every xAI
        # agent except the long-running calls that need it most.
        service_tier=getattr(cfg, "xai_service_tier", "standard"),
        timeout=fallback_timeout,
    )
    result = await chat_json_with_retry(
        fallback,
        system,
        user,
        temperature=temperature,
        max_tokens=max_tokens,
        images=images,
        reasoning_effort=fallback_effort,
        retry=fallback_retry,
    )
    return _stamp_fallback(
        result, reason=fallback_reason, model=fallback_model, effort=fallback_effort
    )


async def chat_json_chrono(
    pool: "ClientPool",
    system: str,
    user: str,
    *,
    temperature: float = 0.65,
    max_tokens: int | None = None,
    images: list[tuple[Path, str]] | None = None,
    retry: RetryPolicy = DEFAULT_RETRY,
) -> LlmResult:
    """Chrono: OpenAI Sol medium, then Grok 4.6 high if that API fails."""
    cfg = pool.config
    chrono_retry = replace(retry, attempts=1)
    openai_key = (getattr(cfg, "openai_api", None) or "").strip()
    # When OpenAI is unavailable there is only one provider lane. Give that
    # lane nearly the whole embedding lease instead of preserving time for a
    # fallback that cannot run. xAI documents high as the default production
    # reasoning level; xhigh is explicitly its maximum-latency mode and proved
    # unable to finish this feature-length index inside a nine-minute window.
    lane_timeout = (
        CHRONO_REQUEST_TIMEOUT_SECONDS
        if openai_key
        else CHRONO_SINGLE_LANE_TIMEOUT_SECONDS
    )
    return await _openai_lane_with_xai_fallback(
        pool,
        system,
        user,
        lane="chrono_agent",
        openai_effort=CHRONO_OPENAI_EFFORT,
        openai_timeout=CHRONO_REQUEST_TIMEOUT_SECONDS,
        openai_retry=chrono_retry,
        fallback_model=CHRONO_FALLBACK_MODEL,
        fallback_effort=CHRONO_FALLBACK_EFFORT,
        fallback_timeout=lane_timeout,
        fallback_retry=chrono_retry,
        temperature=temperature,
        max_tokens=max_tokens,
        images=images,
    )


def sol_request_timeout_seconds(config: Any) -> float:
    """The per-attempt deadline for the `openai-sol` tier, from config.

    Falls back to the module default when the config predates the field or
    carries a non-positive value, so a stale or hand-built Config can never
    reintroduce the 180-second cut.
    """
    try:
        value = float(getattr(config, "openai_request_timeout", 0.0) or 0.0)
    except (TypeError, ValueError):
        value = 0.0
    return value if value > 0 else SOL_REQUEST_TIMEOUT_SECONDS


async def chat_json_sol_tier(
    pool: "ClientPool",
    system: str,
    user: str,
    *,
    reasoning_effort: str | None,
    temperature: float = 0.65,
    max_tokens: int | None = None,
    images: list[tuple[Path, str]] | None = None,
    retry: RetryPolicy = DEFAULT_RETRY,
    lane: str = "openai-sol",
) -> LlmResult:
    """The `openai-sol` tier: one continuous Sol attempt, then a recorded Grok call.

    Sol keeps the wave spec's reasoning effort; the xAI lane runs the same
    effort on ``SOL_FALLBACK_MODEL`` under the ordinary transport retry so a
    transient socket fault on the second provider does not end the wave.
    """
    return await _openai_lane_with_xai_fallback(
        pool,
        system,
        user,
        lane=lane,
        openai_effort=reasoning_effort,
        openai_timeout=sol_request_timeout_seconds(pool.config),
        openai_retry=replace(retry, attempts=1),
        fallback_model=SOL_FALLBACK_MODEL,
        fallback_effort=reasoning_effort,
        fallback_timeout=DEFAULT_REQUEST_TIMEOUT_SECONDS,
        fallback_retry=retry,
        temperature=temperature,
        max_tokens=max_tokens,
        images=images,
    )


class ClientPool:
    """One client per model tier, built once and reused for the whole run.

    Reused rather than rebuilt per call because the xAI conversation id is part
    of what keeps a wave's shared prefix landing on the same cache, and a client
    per call would hand out a fresh id — the wave is the cache unit, so a fan-out
    of forty frames paying forty cache writes is the failure this prevents.

    `for_model` takes a **tier** name from the wave spec ("grok-4.3",
    "deepseek-v4"), not a provider's concrete model id. Config owns that
    resolution; the spec says how much decision authority a call needs.
    """

    def __init__(
        self,
        config: Config,
        *,
        conv_id: str,
        retry: RetryPolicy = DEFAULT_RETRY,
    ) -> None:
        # `conv_id` is REQUIRED, and it is required because it was once optional.
        # Omitted, xAI cached the system message and nothing else: measured on
        # wave 1 of a 27k-token source, every non-priming call reported 192
        # cached tokens out of 27,000 — 0.7%. With a stable id the same calls
        # report 61-81% and cost two thirds less. Nothing in the output differs,
        # so no test and no eyeball catches it; the only symptom is the invoice,
        # on every fan-out, forever. A default of None made the most expensive
        # mistake in the system the easiest one to make, so there is no default.
        if not conv_id or not conv_id.strip():
            raise LlmError(
                "ClientPool needs a conv_id — a stable per-project conversation "
                "id. Without it the shared prefix a wave is built around is not "
                "cached, and every call in every fan-out pays full price for the "
                "source. Pass the project id."
            )
        self.config = config
        self.conv_id = conv_id
        self.retry = retry
        self._clients: dict[str, OpenAICompatClient] = {}

    async def aclose(self) -> None:
        """Close every tier's shared HTTP client."""
        for client in self._clients.values():
            close = getattr(client, "aclose", None)
            if close is not None:
                await close()

    def explicit_client(
        self,
        *,
        provider: str,
        model: str,
        api_key: str,
        base_url: str,
        max_output_tokens: int,
        service_tier: str | None = None,
        timeout: float = DEFAULT_REQUEST_TIMEOUT_SECONDS,
    ) -> OpenAICompatClient:
        """A client for a concrete provider+model, outside the wave-spec tier map."""
        cache_key = f"{provider}:{model}:{float(timeout):g}"
        cached = self._clients.get(cache_key)
        if cached is not None:
            return cached
        client = OpenAICompatClient(
            api_key=api_key,
            base_url=base_url,
            model=model,
            provider=provider,
            conv_id=self.conv_id,
            service_tier=service_tier,
            max_output_tokens=max_output_tokens,
            timeout=timeout,
        )
        self._clients[cache_key] = client
        return client

    def for_agent(self, spec) -> OpenAICompatClient:
        client = self.for_model(spec.model)
        from storyatom.llm.submissions import external_operator_enabled
        if external_operator_enabled():
            return client
        if spec.name != 'viewer_agent':
            return client
        return self.explicit_client(provider=client.provider, model=client.model,
            api_key=client.api_key, base_url=client.base_url, max_output_tokens=client.max_output_tokens,
            service_tier=client.service_tier, timeout=GLOBAL_VIEWER_TIMEOUT_SECONDS)

    def for_model(self, model: str) -> OpenAICompatClient:
        from storyatom.llm.submissions import external_operator_enabled
        if external_operator_enabled():
            # call_agent obtains the response from the durable host journal.
            # Never construct a provider transport or require a provider key.
            return _ExternalOperatorNoTransport()  # type: ignore[return-value]
        cached = self._clients.get(model)
        if cached is not None:
            return cached

        try:
            settings = self.config.provider_settings(model)
        except ValueError as exc:
            raise LlmError(str(exc)) from exc

        if not settings.api_key:
            # A missing provider key stops the run. v1 fell back to the other
            # provider here, which turned an unset env var into a run that
            # finished, reported success, and had answered every DeepSeek wave
            # on grok — a difference no artifact records. Loud and early beats
            # cheap and invisible.
            raise LlmError(
                f"{settings.api_key_env} is not set, and model tier "
                f"{model!r} routes to {settings.provider}. Set "
                f"{settings.api_key_env} (in .env or the environment) — this run "
                f"cannot take a {model} call without it.",
                provider=settings.provider,
            )

        client = OpenAICompatClient(
            api_key=settings.api_key,
            base_url=settings.base_url,
            model=settings.model,
            provider=settings.provider,
            conv_id=self.conv_id,
            service_tier=settings.service_tier,
            max_output_tokens=settings.max_output_tokens,
            # The Sol tier is bounded by its own continuous window even when a
            # caller reaches the tier client directly instead of through
            # `chat_json_sol_tier`; every other tier keeps the default.
            timeout=(
                sol_request_timeout_seconds(self.config)
                if settings.provider == "openai"
                else DEFAULT_REQUEST_TIMEOUT_SECONDS
            ),
        )
        self._clients[model] = client
        return client

    async def chat_json(
        self,
        model: str,
        system: str,
        user: str,
        *,
        temperature: float = 0.65,
        max_tokens: int | None = None,
        images: list[tuple[Path, str]] | None = None,
    ) -> LlmResult:
        """Resolve the tier and call it with the pool's retry policy applied.

        The one-call entry point exists so retry is the default path rather than
        something a caller has to remember to wrap `for_model` in.
        """
        return await chat_json_with_retry(
            self.for_model(model),
            system,
            user,
            temperature=temperature,
            max_tokens=max_tokens,
            images=images,
            retry=self.retry,
        )

    def known_tiers(self) -> tuple[str, ...]:
        return MODEL_TIERS


def extract_json_object(raw: str) -> str:
    trimmed = raw.strip()
    if trimmed.startswith("{"):
        return trimmed
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", trimmed, re.I)
    if fence:
        return fence.group(1).strip()
    start = trimmed.find("{")
    end = trimmed.rfind("}")
    if start >= 0 and end > start:
        return trimmed[start : end + 1]
    return trimmed


def parse_json_loose(raw: str) -> dict[str, Any]:
    cleaned = extract_json_object(raw)
    return json.loads(cleaned)
