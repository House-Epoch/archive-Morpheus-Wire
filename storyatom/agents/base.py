"""Agent runner: assemble prompts, call LLM, validate JSON, one repair retry."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from storyatom.config import Config
from storyatom.llm.xai_client import LlmError, LlmResult, OpenAICompatClient
from storyatom.sandbox.project import SandboxProject
from storyatom.v12.findings import ContractError
from storyatom.v12.schema_registry import SchemaRegistry, parse_and_validate_model_wire

log = logging.getLogger("storyatom.agents")


class AgentError(RuntimeError):
    pass


class AgentBase:
    def __init__(self, config: Config, project: SandboxProject):
        self.config = config
        self.project = project
        self.prompts_dir = config.prompts_dir
        self.schema_registry = SchemaRegistry(config.workspace_root)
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
        self.deepseek = OpenAICompatClient(
            api_key=config.deepseek_api,
            base_url=config.deepseek_base_url,
            model=config.deepseek_model,
            provider="deepseek",
        )

    def read_prompt(self, name: str) -> str:
        path = self.prompts_dir / name
        if not path.is_file():
            raise AgentError(f"Missing prompt file: {path}")
        return path.read_text(encoding="utf-8").strip()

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
        if key not in mapping:
            raise AgentError(f"Unknown creative freedom {freedom!r}; expected strict|balanced|creative")
        return self.read_prompt(mapping[key])

    def scope_text(self, scope: str) -> str:
        from storyatom.v12.scope import LEGACY_DELIVERABLES, DELIVERABLES

        key = scope.strip().lower().replace(" ", "_").replace("-", "_")
        key = LEGACY_DELIVERABLES.get(key, key)
        # Prompt files use hyphenated legacy names where present.
        candidates = [f"scope/{key.replace('_', '-')}.md", f"scope/{key}.md"]
        if key == "feature_film":
            candidates.extend(["scope/full-feature.md", "scope/feature-length.md"])
        if key == "comic_issue":
            candidates.append("scope/comic.md")
        if key == "short_film":
            candidates.append("scope/short-film.md")
        for fname in candidates:
            path = self.prompts_dir / fname
            if path.is_file():
                return path.read_text(encoding="utf-8").strip()
        if key not in DELIVERABLES:
            raise AgentError(f"Unknown deliverable/scope {scope!r}; expected one of {sorted(DELIVERABLES)}")
        # Deliverable is valid but has no dedicated prompt flavor file; use the compiled
        # contract object (injected separately) rather than a silent wrong preset.
        return f"(scope deliverable={key}; agents must obey compiled scope_contract, not this stub)"

    def build_system(self, role_prompt: str, freedom: str, scope: str) -> str:
        from storyatom.ingest.excerpts import format_excerpt_system_help
        import json

        compiled = {}
        if self.project.exists("graph/project_contract.json"):
            contract = self.project.read_json("graph/project_contract.json")
            compiled = {
                "contract_hash": contract.get("contract_hash"),
                "project_mode": contract.get("project_mode"),
                "creative_policy": contract.get("creative_policy"),
                "scope_contract": contract.get("scope_contract"),
                "scope_plan": contract.get("scope_plan"),
                "budget_ledger": contract.get("budget_ledger"),
                "mandatory_anchor_ids": contract.get("mandatory_anchor_ids"),
                "locks": contract.get("locks"),
            }
            if self.project.exists("graph/scope_plan.json"):
                compiled["scope_plan"] = self.project.read_json("graph/scope_plan.json")
            if self.project.exists("graph/budget_ledger.json"):
                compiled["budget_ledger"] = self.project.read_json("graph/budget_ledger.json")

        return "\n\n".join(
            [
                self.read_prompt("output_mandate.md"),
                self.freedom_text(freedom),
                self.scope_text(scope),
                "## COMPILED IMMUTABLE PROJECT CONTRACT\n" + json.dumps(compiled, sort_keys=True, ensure_ascii=False),
                self.read_prompt("context_contract.md"),
                format_excerpt_system_help(),
                role_prompt.strip(),
            ]
        )

    def client_for(self, provider: str) -> OpenAICompatClient:
        if provider == "deepseek" and not self._deepseek_disabled_reason:
            return self.deepseek
        return self.xai

    def _resolve_provider(self, requested: str) -> str:
        req = (requested or "xai").strip().lower()
        if req == "deepseek" and self._deepseek_disabled_reason:
            return "xai"
        if req == "deepseek" and not self.config.deepseek_api:
            self._deepseek_disabled_reason = "DEEPSEEK_API not set"
            return "xai"
        return req

    # Fixed sampling for all primary + repair LLM calls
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
        temperature: float | None = None,
        max_tokens: int = 32_768,
        images: list[tuple[Path, str]] | None = None,
        phase_dir_rel: str | None = None,
        extra_role_prompt: str = "",
        source_label: str = "SOURCE GRID",
        schema_example: str | None = None,
        payload_schema: str,
    ) -> dict[str, Any]:
        role_prompt = self.read_prompt(role_prompt_file)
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
        system = self.build_system(role_prompt, freedom, scope)
        user = ""
        if context_block.strip():
            user += "## GRAPH / AGENT CONTEXT\n" + context_block.strip() + "\n\n"
        user += (
            f"## {source_label}\n"
            + source_grid
            + "\n\n"
            + "## OUTPUT INSTRUCTION\n"
            + "Return ONE complete JSON object now using this exact v1.2 wire envelope: "
            + '{"schema_version":"1.2","producer_version":"<your model/agent version>",'
            + f'"phase":"{role}","payload":{{...the requested phase object...}}}}. '
            + "Do not add fields beside those four envelope fields. Prefer fuller lists and richer prose fields "
            + "over short stubs when creative freedom/scope allow. Close all brackets.\n"
            + "Honor DIRECT TARGET only when a slice is provided; use ANCESTORS / "
            + "PARTICIPATING ENTITIES / ADJACENT CONTINUITY / ORIGINAL SOURCE EXCERPT GRID as "
            + "read-only binding context.\n"
        )

        # Always 0.65 unless an explicit override is passed (tests only)
        effective_temp = self.TEMPERATURE if temperature is None else temperature

        if phase_dir_rel:
            self.project.write_text(
                f"{phase_dir_rel}/prompt_bundle.md",
                f"# {role}\n\n## SYSTEM\n\n{system}\n\n## USER (head)\n\n{user[:20000]}\n",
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
                temperature=effective_temp,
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
                    temperature=effective_temp,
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

        if phase_dir_rel:
            safe_role = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in role)[:120]
            self.project.write_text(
                f"{phase_dir_rel}/raw/{safe_role}.json",
                result.content,
            )

        try:
            return parse_and_validate_model_wire(
                result.content,
                payload_schema=payload_schema,
                phase_owner=role,
                registry=self.schema_registry,
            )
        except ContractError as first_err:
            repaired = await self._repair(
                client,
                role=role,
                system=system,
                bad_content=result.content,
                error=str(first_err),
                max_tokens=max_tokens,
            )
            self._record_usage(f"{role}_repair", repaired)
            if phase_dir_rel:
                safe_role = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in role)[:120]
                self.project.write_text(
                    f"{phase_dir_rel}/raw/{safe_role}.repair.json",
                    repaired.content,
                )
            return parse_and_validate_model_wire(
                repaired.content,
                payload_schema=payload_schema,
                phase_owner=role,
                registry=self.schema_registry,
            )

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
            f"You are a wire-envelope repair agent for {role}. "
            "Return ONLY one top-level JSON object with exactly four keys: "
            "schema_version (must be the string '1.2'), producer_version, phase, payload. "
            "Never put schema_version, producer_version, or phase inside payload. "
            "If payload.dialogue_turns exists: each turn needs schema_version '1.2'; "
            "speaker_cast_id must never appear in listener_cast_ids; "
            "do not paraphrase dialogue text. Fix only what the validation error names."
        )
        repair_user = (
            f"Parse/validation error (fix only the cited paths):\n{error}\n\n"
            f"Broken content (may be truncated):\n{bad_content[:60000]}\n\n"
            "Return corrected wire envelope JSON only."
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
