"""Agent runner: assemble prompts, call LLM, validate JSON, one repair retry."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from storyatom.config import Config
from storyatom.llm.xai_client import LlmError, LlmResult, OpenAICompatClient, parse_json_loose
from storyatom.policy import RunPolicy, resolve_policy, resolve_scope
from storyatom.sandbox.project import SandboxProject

log = logging.getLogger("storyatom.agents")


class AgentError(RuntimeError):
    pass


class AgentBase:
    def __init__(self, config: Config, project: SandboxProject):
        self.config = config
        self.project = project
        self.prompts_dir = config.prompts_dir
        # Once DeepSeek reports insufficient balance, skip it for the rest of the job.
        self._deepseek_disabled_reason: str | None = None
        # Stable conv id per project → better xAI prompt-cache hit rates (accurate cache billing)
        conv_id = f"storyatom-{project.project_id}"
        tier = getattr(config, "xai_service_tier", None) or "standard"
        self.xai = OpenAICompatClient(
            api_key=config.xai_api_key,
            base_url=config.xai_base_url,
            model=config.xai_model,
            provider="xai",
            conv_id=conv_id,
            service_tier=tier if tier in ("standard", "priority") else "standard",
        )
        # Built only when a key exists. OpenAICompatClient raises on an empty key
        # at construction, which made the "DEEPSEEK_API not set → fall back to
        # xAI" path in _resolve_provider unreachable and left an xAI-only setup
        # unable to run any phase at all.
        self.deepseek: OpenAICompatClient | None = None
        if config.deepseek_api:
            self.deepseek = OpenAICompatClient(
                api_key=config.deepseek_api,
                base_url=config.deepseek_base_url,
                model=config.deepseek_model,
                provider="deepseek",
            )
        else:
            self._deepseek_disabled_reason = "DEEPSEEK_API not set"

    def read_prompt(self, name: str) -> str:
        path = self.prompts_dir / name
        if not path.is_file():
            raise AgentError(f"Missing prompt file: {path}")
        return path.read_text(encoding="utf-8").strip()

    def read_role_prompt(self, name: str, scope: str) -> str:
        """Base role prompt, plus the scope's overlay when one exists.

        A trailer beat and a comic beat are different jobs, not the same job at a
        different token budget. `agent_prompts/scope/<scope>/<role>.md` lets a
        scope re-brief an agent for its medium without forking the base prompt.
        """
        base = self.read_prompt(name)
        overlay = self.prompts_dir / "scope" / resolve_scope(scope).overlay_dir() / name
        if overlay.is_file():
            body = overlay.read_text(encoding="utf-8").strip()
            if body:
                return base + "\n\n" + body
        return base

    def read_schema_example(self, name: str) -> str:
        """Load a schemas/*_graph_example.json file as a shape contract for the call."""
        path = self.config.workspace_root / "schemas" / name
        if not path.is_file():
            # allow bare path relative to workspace
            alt = self.config.workspace_root / name
            if alt.is_file():
                path = alt
            else:
                raise AgentError(f"Missing schema example: {path}")
        return path.read_text(encoding="utf-8").strip()

    def freedom_text(self, freedom: str) -> str:
        key = freedom.strip().lower()
        mapping = {
            "strict": "creative/strict.md",
            "balanced": "creative/balanced.md",
            "creative": "creative/creative.md",
        }
        return self.read_prompt(mapping.get(key, "creative/balanced.md"))

    def scope_text(self, scope: str) -> str:
        key = scope.strip().lower().replace("_", "-")
        fname = f"scope/{key}.md"
        path = self.prompts_dir / fname
        if path.is_file():
            return path.read_text(encoding="utf-8").strip()
        return self.read_prompt("scope/full-feature.md")

    def build_system(
        self,
        role_prompt: str,
        freedom: str,
        scope: str,
        policy: RunPolicy | None = None,
    ) -> str:
        from storyatom.ingest.excerpts import format_excerpt_system_help

        # One source of truth for every selector. Reading the freedom/scope files
        # from the raw arguments while taking the directive block from the
        # resolved policy would let a trailer policy ship full-feature prompts.
        effective = policy or resolve_policy(freedom, scope)
        return "\n\n".join(
            [
                self.read_prompt("output_mandate.md"),
                self.freedom_text(effective.freedom.key),
                self.scope_text(effective.scope.key),
                # The resolved band and permissions, as numbers the agent can act
                # on while writing a single scene.
                effective.directive_block(),
                self.read_prompt("atmosphere_contract.md"),
                self.read_prompt("context_contract.md"),
                format_excerpt_system_help(),
                role_prompt.strip(),
            ]
        )

    def client_for(self, provider: str) -> OpenAICompatClient:
        if provider == "deepseek" and self.deepseek and not self._deepseek_disabled_reason:
            return self.deepseek
        return self.xai

    def _resolve_provider(self, requested: str) -> str:
        req = (requested or "xai").strip().lower()
        if req == "deepseek" and self._deepseek_disabled_reason:
            return "xai"
        return req

    # Fixed sampling for all primary + repair LLM calls. Creative freedom is
    # carried by the prompt, not by randomness.
    TEMPERATURE = 0.65

    async def run_json(
        self,
        *,
        role: str,
        provider: str,
        role_prompt_file: str,
        source_grid: str,
        context_block: str = "",
        freedom: str = "balanced",
        scope: str = "full-feature",
        max_tokens: int = 32_768,
        images: list[tuple[Path, str]] | None = None,
        phase_dir_rel: str | None = None,
        extra_role_prompt: str = "",
        source_label: str = "SOURCE GRID",
        schema_example: str | None = None,
        policy: RunPolicy | None = None,
    ) -> dict[str, Any]:
        effective_policy = policy or resolve_policy(freedom, scope)
        role_prompt = self.read_role_prompt(role_prompt_file, effective_policy.scope.key)
        if extra_role_prompt:
            role_prompt = role_prompt + "\n\n" + extra_role_prompt
        if schema_example:
            try:
                example_body = self.read_schema_example(schema_example)
            except AgentError:
                example_body = ""
            if example_body:
                role_prompt = (
                    role_prompt
                    + "\n\n## SCHEMA EXAMPLE ("
                    + schema_example
                    + ")\n"
                    + "Shape contract for your JSON output. Match field names, nesting, and pointer "
                    + "shapes (cast_age_state / prop_state). Do not copy example story content.\n\n"
                    + "```json\n"
                    + example_body
                    + "\n```\n"
                )
        system = self.build_system(role_prompt, freedom, scope, effective_policy)
        user = ""
        if context_block.strip():
            user += "## GRAPH / AGENT CONTEXT\n" + context_block.strip() + "\n\n"
        user += (
            f"## {source_label}\n"
            + source_grid
            + "\n\n"
            + "## OUTPUT INSTRUCTION\n"
            + "Return ONE complete JSON object now. Prefer fuller lists and richer prose fields "
            + "over short stubs when creative freedom/scope allow. Close all brackets.\n"
            + "Honor DIRECT TARGET only when a slice is provided; use ANCESTORS / "
            + "PARTICIPATING ENTITIES / ADJACENT CONTINUITY / ORIGINAL SOURCE EXCERPT GRID as "
            + "read-only binding context.\n"
        )

        # Fixed for every call, with no way to pass an override. Freedom is an
        # instruction and these agents follow instructions; making it a sampling
        # knob would blur the directive rather than sharpen it. That claim is
        # only worth making if the code cannot do otherwise — a caller-supplied
        # temperature left it true by convention, and nothing ever supplied one.

        if phase_dir_rel:
            self.project.write_text(
                f"{phase_dir_rel}/prompt_bundle.md",
                f"# {role}\n\n"
                f"- freedom: {effective_policy.freedom.key} · scope: {effective_policy.scope.key}\n"
                f"- scenes: {effective_policy.scene_target()}-{effective_policy.scene_ceiling()} · "
                f"beats/scene: {effective_policy.beat_target()}-{effective_policy.beat_ceiling()}\n"
                f"- temperature: {self.TEMPERATURE} · max_tokens: {max_tokens}\n\n"
                f"## SYSTEM\n\n{system}\n\n## USER (head)\n\n{user[:20000]}\n",
            )

        effective_provider = self._resolve_provider(provider)
        if effective_provider != provider:
            log.warning(
                "provider.fallback role=%s requested=%s using=%s reason=%s",
                role,
                provider,
                effective_provider,
                self._deepseek_disabled_reason,
            )

        client = self.client_for(effective_provider)
        try:
            result = await client.chat_json(
                system,
                user,
                temperature=self.TEMPERATURE,
                max_tokens=max_tokens,
                images=images,
            )
        except LlmError as e:
            # DeepSeek out of credit / hard billing fail → switch job to xAI
            if (
                effective_provider == "deepseek"
                and (e.is_insufficient_balance or e.status_code == 402)
                and self.config.xai_api_key
            ):
                self._deepseek_disabled_reason = (
                    f"DeepSeek HTTP {e.status_code}: insufficient balance "
                    f"(top up at https://platform.deepseek.com). Falling back to xAI for this job."
                )
                log.error("deepseek.disabled %s", self._deepseek_disabled_reason)
                self.project.update_status(
                    provider_note=self._deepseek_disabled_reason,
                )
                client = self.xai
                result = await client.chat_json(
                    system,
                    user,
                    temperature=self.TEMPERATURE,
                    max_tokens=max_tokens,
                    images=images,
                )
            elif e.is_insufficient_balance:
                raise AgentError(
                    f"{e.provider or effective_provider} insufficient balance / payment required. "
                    f"Top up the provider account and retry. Detail: {e}"
                ) from e
            else:
                raise

        self._record_usage(role, result)

        try:
            data = parse_json_loose(result.content)
            if not isinstance(data, dict):
                raise AgentError("Top-level JSON must be an object")
            return data
        except Exception as first_err:
            repaired = await self._repair(
                client,
                role=role,
                system=system,
                bad_content=result.content,
                error=str(first_err),
                max_tokens=max_tokens,
            )
            self._record_usage(f"{role}_repair", repaired)
            data = parse_json_loose(repaired.content)
            if not isinstance(data, dict):
                raise AgentError(f"{role}: repair still not an object") from first_err
            return data

    async def _repair(
        self,
        client: OpenAICompatClient,
        *,
        role: str,
        system: str,
        bad_content: str,
        error: str,
        max_tokens: int,
    ) -> LlmResult:
        repair_system = (
            f"You are a repair agent for {role}. Fix the JSON to be valid and complete. "
            "Return ONLY a JSON object. Do not omit required fields."
        )
        repair_user = (
            f"Parse/validation error:\n{error}\n\n"
            f"Broken content (may be truncated):\n{bad_content[:60000]}\n\n"
            "Return corrected JSON only."
        )
        return await client.chat_json(
            repair_system,
            repair_user,
            temperature=self.TEMPERATURE,
            max_tokens=max_tokens,
        )

    def _record_usage(self, role: str, result: LlmResult) -> None:
        from storyatom.usage.calculator import enrich_call_record
        from storyatom.usage.pricing import PricingTable

        usage_raw = result.usage_raw or {
            "prompt_tokens": result.input_tokens,
            "completion_tokens": result.output_tokens,
        }
        record = enrich_call_record(
            role=role,
            provider=result.provider,
            model=result.model,
            usage_raw=usage_raw,
            finish_reason=result.finish_reason,
            pricing=PricingTable.from_env(),
        )
        self.project.append_usage(record)

    def dump_phase(self, phase_key: str, data: dict[str, Any], graph_rel: str | None = None) -> None:
        from storyatom.sandbox import paths as P

        out_rel = P.phase_output(phase_key)
        self.project.write_json(out_rel, data)
        if graph_rel:
            self.project.write_json(graph_rel, data)
