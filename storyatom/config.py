"""Runtime configuration loaded from environment / .env."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Workspace root = parent of the storyatom package
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(WORKSPACE_ROOT / ".env")

# The tier names a wave spec is written in. `AgentSpec.model` carries one of
# these and never a provider's concrete model id: the spec says how much
# decision authority a call needs — strong where the choice is irreversible,
# cheap where it is constrained — and config says which model is currently
# serving that tier. Retiring grok-4.3 for its successor is then one env var
# rather than an edit to twenty-eight agent specs.
MODEL_TIERS: tuple[str, ...] = ("grok-4.3", "grok-4.6", "deepseek-v4", "openai-sol", "openai-astra")

# Waves where stopping to look is worth the interruption (Architecture v1.5 §4).
# Advisory only — nothing here turns a gate on; the run config does.
GATE_WORTHY_WAVES: tuple[str, ...] = ("1", "2", "3.5", "4")

# 3.5 by default because it is the last scope-independent wave and the last
# cheap one: roughly twenty calls sit above it and hundreds to thousands below.
DEFAULT_GATE_WAVES: tuple[str, ...] = ("3.5",)


def _int(name: str, default: int) -> int:
    raw = _env(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _float(name: str, default: float) -> float:
    raw = _env(name)
    if raw is None or raw.strip() == "":
        return default
    value = float(raw)
    # A zero or negative deadline is not a shorter deadline, it is no deadline
    # at all; refuse it the way `_int` refuses garbage, by keeping the default.
    return value if value > 0 else default


def _env(name: str, default: str = "", env: Mapping[str, str] | None = None) -> str:
    """Read an env var, tolerating case variants of its name.

    Environment variables are case-sensitive on Linux, so a key exported as
    `Deepseek_api` is invisible to `os.getenv("DEEPSEEK_API")`. That failure is
    silent and expensive: a missing provider key does not stop the run, it
    quietly routes every phase to the other provider. Exact match wins; a
    case-insensitive scan is the fallback.

    `env` exists so the collision cases stay testable on Windows, where the
    process environment is itself case-insensitive and two spellings of one name
    cannot coexist to be told apart.
    """
    source: Mapping[str, str] = os.environ if env is None else env
    value = source.get(name)
    if value is not None and value.strip():
        return value
    target = name.lower()
    for key, candidate in source.items():
        if key.lower() == target and candidate.strip():
            return candidate
    return default


def _waves(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """Parse a comma-separated wave list, verbatim.

    Nothing here checks a wave name against `WAVE_ORDER`. A typo therefore gates
    nothing rather than raising, which is the same trade the rest of the system
    makes: config records what it was told and the runner reports what it cannot
    honour.

    `none` spells "no gates". A blank value cannot, because `_env` reads blank
    as unset — deliberately, since that is what stops an empty variant of a name
    from shadowing a populated one.
    """
    raw = _env(name, "").strip()
    if not raw:
        return default
    if raw.lower() in ("none", "off"):
        return ()
    return tuple(part.strip() for part in raw.split(",") if part.strip())


@dataclass(frozen=True)
class ProviderSettings:
    """Everything a client needs to serve one model tier, plus the env var name.

    The env var travels with the settings so a missing key can be reported as
    the name an operator has to set. "deepseek API key is not set" is true and
    unactionable; `DEEPSEEK_API is not set` is the sentence that fixes the run.
    """

    tier: str
    provider: str
    model: str
    api_key: str
    api_key_env: str
    base_url: str
    service_tier: str | None = None
    # The output ceiling, per tier, because providers do not have the same one
    # and a single constant has to be low enough for the smallest of them. It is
    # here rather than in `agents.runner` for the same reason the
    # model id is: the wave spec names a tier and config resolves what that tier
    # can actually do.
    #
    # Raising this is the only fix there is. Every agent gets one call per target
    # and nothing continues a truncated one, so an answer that hits this ceiling
    # is an answer nobody can use and nobody will ask for again — the ceiling has
    # to sit above the largest answer an agent legitimately has.
    # `dialogue_agent` on a 1,503-row episode is the case that sets it: it wants
    # every spoken line, and 32,768 tokens did not hold them.
    max_output_tokens: int = 32_768


@dataclass(frozen=True)
class Config:
    xai_api_key: str
    xai_base_url: str
    xai_model: str
    xai_service_tier: str
    deepseek_api: str
    deepseek_base_url: str
    deepseek_model: str
    host: str
    port: int
    sandbox_root: Path
    creative_freedom: str
    scope: str
    max_concurrency: int
    max_upload_mb: int
    prompts_dir: Path
    workspace_root: Path
    # Which waves stop for a person. Defaulted rather than required so the v1
    # call sites that build a Config by hand keep constructing.
    gate_waves: tuple[str, ...] = DEFAULT_GATE_WAVES

    # The default frame budget, for a job that names none. Zero means no budget,
    # which is what every run did before this knob existed and what every run
    # keeps doing until somebody sets one. Defaulted for the same reason
    # `gate_waves` is.
    #
    # It is the LAST resort and never the answer. A budget belongs to the RUN:
    # one project is cut at four sizes over one shared spine, and a comic and a
    # feature of the same story plainly do not want the same number of pictures,
    # so a single value declared once at intake would be wrong for three of the
    # four cuts. `cli._resolve_policy` reads the invocation's flag first, then
    # the project's own intake value, then this — the same three-step ladder
    # `--scope` and `--freedom` already walk, for the same reason.
    frame_budget: int = 0

    # Output ceilings, per tier, defaulted for the same reason as `gate_waves`.
    # They are separate fields rather than one constant because the two
    # providers do not have the same ceiling, and one number has to be low
    # enough for the smaller of them — which is how a 32,768-token wall ended up
    # in front of a provider that does not have one there.
    xai_max_output_tokens: int = 131_072
    deepseek_max_output_tokens: int = 65_536
    # Optional Chrono primary. Empty key means Chrono skips OpenAI and uses the
    # Grok 4.6 xhigh fallback. Not a wave-spec tier — DeepSeek/xAI routing is
    # unchanged.
    openai_api: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-5.6-sol"
    openai_max_output_tokens: int = 128_000
    # Per-attempt wall-clock deadline for the `openai-sol` tier. Sol reasoning
    # calls routinely outlive the 180-second default transport window; the
    # tier gets one continuous attempt this long before its recorded xAI lane.
    openai_request_timeout: float = 540.0

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    # ---- prompt sources -------------------------------------------------
    # Derived from `prompts_dir` rather than stored beside it: three fields that
    # can drift from their parent are three ways to point a run at half a
    # prompt set.

    @property
    def agents_dir(self) -> Path:
        """`agent_prompts/agents/<agent>/{1_role,2_emit,3_thinking}.md`."""
        return self.prompts_dir / "agents"

    @property
    def shared_context_dir(self) -> Path:
        """`agent_prompts/shared_context/` — creative freedom and scope packs."""
        return self.prompts_dir / "shared_context"

    @property
    def design_dir(self) -> Path:
        """`agent_prompts/design/*.md` — the vendored design source of truth."""
        return self.prompts_dir / "design"

    # ---- sandbox --------------------------------------------------------

    def sandbox_for(self, project: str) -> Path:
        return self.sandbox_root / project

    def store_path(self, project: str) -> Path:
        """`sandboxes/<project>/store.db` — the source of truth (contract §11).

        A method rather than a field because one Config serves every project a
        server holds, and a single stored path would quietly merge two of them
        into one graph.
        """
        return self.sandbox_for(project) / "store.db"

    # ---- model tiers ----------------------------------------------------

    @property
    def model_map(self) -> dict[str, str]:
        """Tier name -> the concrete model id currently serving it."""
        return {
            "grok-4.3": self.xai_model,
            "grok-4.6": "grok-4.6",
            "deepseek-v4": self.deepseek_model,
            "openai-sol": self.openai_model,
            "openai-astra": "gpt-6-astra",
        }

    def model_for(self, tier: str) -> str:
        return self.provider_settings(tier).model

    def provider_settings(self, tier: str) -> ProviderSettings:
        """Resolve a wave spec's tier name to a provider, a model and a key.

        Raises `ValueError` for an unknown tier — a wave spec naming a tier that
        config cannot serve is a bug in the spec, and guessing which provider
        was meant is exactly the kind of repair this layer does not do.
        """
        if tier in ("grok-4.3", "grok-4.6"):
            return ProviderSettings(
                tier=tier,
                provider="xai",
                model="grok-4.6" if tier == "grok-4.6" else self.xai_model,
                api_key=self.xai_api_key,
                api_key_env="XAI_API_KEY",
                base_url=self.xai_base_url,
                service_tier=(
                    self.xai_service_tier
                    if self.xai_service_tier in ("standard", "priority")
                    else "standard"
                ),
                max_output_tokens=self.xai_max_output_tokens,
            )
        if tier == "deepseek-v4":
            return ProviderSettings(
                tier=tier,
                provider="deepseek",
                model=self.deepseek_model,
                api_key=self.deepseek_api,
                api_key_env="DEEPSEEK_API",
                base_url=self.deepseek_base_url,
                max_output_tokens=self.deepseek_max_output_tokens,
            )
        if tier in ("openai-sol", "openai-astra"):
            return ProviderSettings(
                tier=tier,
                provider="openai",
                model="gpt-6-astra" if tier == "openai-astra" else self.openai_model,
                api_key=self.openai_api,
                api_key_env="OPENAI_API",
                base_url=self.openai_base_url,
                max_output_tokens=self.openai_max_output_tokens,
            )
        raise ValueError(
            f"Unknown model tier {tier!r}. A wave spec names one of: "
            + ", ".join(MODEL_TIERS)
        )


def load_config() -> Config:
    root = WORKSPACE_ROOT
    sandbox = Path(_env("STORYATOM_SANDBOX_ROOT", "sandboxes"))
    if not sandbox.is_absolute():
        sandbox = root / sandbox
    return Config(
        xai_api_key=_env("XAI_API_KEY", "").strip(),
        xai_base_url=_env("XAI_BASE_URL", "https://api.x.ai/v1").rstrip("/"),
        xai_model=_env("XAI_MODEL", "grok-4.3"),
        xai_service_tier=_env("STORYATOM_XAI_SERVICE_TIER", "standard").strip().lower(),
        # Per tier, and overridable, because provider ceilings move and a wrong
        # value here is loud rather than silent: too high is a 400 naming the
        # parameter, too low is a truncated call that nothing will finish.
        xai_max_output_tokens=_int("XAI_MAX_OUTPUT_TOKENS", 131_072),
        deepseek_api=_env("DEEPSEEK_API", "").strip(),
        deepseek_base_url=_env("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/"),
        deepseek_model=_env("DEEPSEEK_MODEL", "deepseek-v4-flash"),
        deepseek_max_output_tokens=_int("DEEPSEEK_MAX_OUTPUT_TOKENS", 65_536),
        host=_env("STORYATOM_HOST", "0.0.0.0"),
        port=_int("STORYATOM_PORT", 8787),
        sandbox_root=sandbox,
        creative_freedom=_env("STORYATOM_CREATIVE_FREEDOM", "balanced"),
        scope=_env("STORYATOM_SCOPE", "full-feature"),
        # Container fan-outs (beat/frame/wave-7 per scene) run in parallel up to
        # this many in-flight LLM calls. 4 made multi-scene runs look sequential;
        # 16 is the product default for overlapping container work without
        # overwhelming typical provider rate limits. Override per machine.
        max_concurrency=max(1, _int("STORYATOM_MAX_CONCURRENCY", 16)),
        max_upload_mb=max(1, _int("STORYATOM_MAX_UPLOAD_MB", 25)),
        prompts_dir=root / "agent_prompts",
        workspace_root=root,
        gate_waves=_waves("STORYATOM_GATE_WAVES", DEFAULT_GATE_WAVES),
        # Clamped at zero rather than refused, because this is the environment's
        # default and not a job's submission: a negative value here would fail
        # every run in the workspace at policy resolution, including the ones
        # that pass a budget of their own on the command line. A job that
        # actually submits a bad number is refused, loudly, at
        # `policy.resolve_frame_budget`.
        frame_budget=max(0, _int("STORYATOM_FRAME_BUDGET", 0)),
        openai_api=(_env("OPENAI_API") or _env("OPENAI_API_KEY")).strip(),
        openai_base_url=_env("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
        openai_model=_env("OPENAI_MODEL", "gpt-5.6-sol"),
        openai_max_output_tokens=_int("OPENAI_MAX_OUTPUT_TOKENS", 128_000),
        openai_request_timeout=_float("OPENAI_REQUEST_TIMEOUT_SECONDS", 540.0),
    )
