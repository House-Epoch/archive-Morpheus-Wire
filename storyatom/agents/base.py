"""Agent runner: assemble prompts, call LLM, validate JSON, one repair retry."""

from __future__ import annotations

import logging
import re
from typing import Any

from storyatom.config import Config
from storyatom.ingest.image import ImageAttachment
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
        # Calls DeepSeek could not take that xAI served instead. Counted rather
        # than merely logged: a run served largely by the fallback is a different
        # run, and the report should be able to say so.
        self._transient_failovers = 0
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
                # The same argument as the dialogue contract below, applied to
                # the camera. Blocking is decided at the beat and the lens at
                # the frame, and every relation between them is computed — but
                # that split was stated nowhere, so each role prompt carried its
                # own fragment of it and none carried the grammar. `axis_flags`
                # and `eyeline_flags` graded frames against a 180-degree rule and
                # an eyeline rule that appeared in no prompt, and `cross_axis` —
                # the field that declares a deliberate cross — existed only in
                # the checker. One contract in the stable prefix, in the same
                # six-direction units the checkers measure in.
                self.read_prompt("composition_contract.md"),
                # The controlled vocabularies, in one place, because the failure
                # they cause is silent. `normalize_role`, `pace_weight`,
                # `normalize_facing_direction` and the lettering styles all return
                # None for a term off their list — so an off-list value is not a
                # slightly-wrong value, it is an absent one, and the artifact
                # looks the same either way. Stating them was previously each
                # role prompt's own business and three of them did not: the
                # scene prompt never named `UNIT_ROLES` while emitting `role`,
                # never named the six directions while its own example emits
                # `view`, and the page prompt never named `PACE_SCALE` while its
                # `pace` becomes the beat weight the piece is measured on.
                # One list in the stable prefix, checked against the code.
                self.read_prompt("vocabulary_contract.md"),
                # Every phase that can carry a spoken line gets the same three
                # rules — point at source rather than retyping it, place a line
                # on the moment that speaks it, lose none of them. Kept as one
                # contract in the stable prefix rather than copied into the
                # scene, beat, page and cut prompts, because four copies of a
                # rule is four places for it to drift, and the beat prompt
                # drifting from the pipeline is exactly what dropped dialogue.
                self.read_prompt("dialogue_contract.md"),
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

    # How much of the user prompt the sandbox artifact keeps. Large enough that
    # a realistic phase prompt lands whole — the pages phase runs ~150k — and
    # the file states the omission when it does not.
    BUNDLE_CHARS = 400_000

    async def run_json(
        self,
        *,
        role: str,
        provider: str,
        role_prompt_file: str,
        source_grid: str,
        context_block: str = "",
        # The part of the context that is unique to this call. Split from
        # `context_block` so the stable majority can sit in front of it and stay
        # inside the cached prefix; a phase that has no such split leaves it
        # empty and nothing about its prompt changes.
        call_context: str = "",
        freedom: str = "balanced",
        scope: str = "full-feature",
        max_tokens: int = 32_768,
        # `ImageAttachment`s. Only world and story pass any: the picture is read
        # there, written into fields, and travels as reference text from then on.
        images: list[ImageAttachment] | None = None,
        phase_dir_rel: str | None = None,
        extra_role_prompt: str = "",
        source_label: str = "SOURCE GRID",
        # Whether `source_grid` is the same text for every call of the phase.
        # World, story, scenes, cut and pages send the whole grid, which is
        # run-stable and belongs at the front. Enrich, beats and frames send a
        # coordinate slice resolved for one entity, scene or event — call-unique
        # text, which at the front breaks the prefix before anything stable has
        # been read. Those phases set this and the slice moves back with the rest
        # of the per-call material.
        source_is_call_scoped: bool = False,
        schema_example: str | None = None,
        # Which `schemas/*.schema.json` describes this call's response. The
        # schemas existed and were read by nothing; validating here — on the raw
        # response, before any normaliser has added a legacy alias or flattened
        # a pointer — is the only place they describe exactly what is in front
        # of them. Reported, never raised: a phase that produced usable content
        # with one bad enum should not lose the run.
        validate_as: str | None = None,
        policy: RunPolicy | None = None,
    ) -> dict[str, Any]:
        effective_policy = policy or resolve_policy(freedom, scope)
        role_prompt = self.read_role_prompt(role_prompt_file, effective_policy.scope.key)
        # `extra_role_prompt` used to be spliced in here, between the role prompt
        # and the schema example — per-call text in the middle of the system
        # message. Since the request is [system, user], the system message *is*
        # the cache prefix, so a per-call splice broke the prefix before the user
        # message began, and every byte after it was billed uncached: the schema
        # example (5,771 chars on frames, 8,048 on pages) and the whole user
        # message with it. The directive now travels at the tail of the user
        # message instead. Same text, same binding force, stated later.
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
        # The whole prompt is ordered by **how often each block changes**, most
        # stable first, because that is what a provider bills on.
        #
        # Providers cache on a matching *prefix*: everything up to the first byte
        # that differs from an earlier request is served from cache, everything
        # after it is charged at the full input rate. So a block that is
        # byte-identical across forty calls is still paid for forty times if one
        # per-call line sits in front of it. Order is a price, not a reading
        # preference.
        #
        #   system  : shared stack -> role prompt -> schema example   (run-stable)
        #   user    : source grid, when whole                         (run-stable)
        #             GRAPH / AGENT CONTEXT                           (scene/beat-stable)
        #             source grid, when a per-call slice              (call-unique)
        #             THIS CALL                                       (call-unique)
        #             CALL DIRECTIVE                                  (call-unique)
        #             OUTPUT INSTRUCTION                              (run-stable, but tiny)
        #
        # The source block sits on whichever side of that line it belongs to.
        # Putting it unconditionally first was right for the phases that read the
        # whole grid and wrong for the three that resolve a slice per call — and
        # those three are most of the calls in a run. A frames excerpt at the
        # front diverges on the first line of the user message, which strands
        # every stable block behind it however carefully the rest is ordered.
        #
        # `context_block` and `call_context` are split for the same reason the
        # grid comes first: a frames call's ancestors and participating entities
        # are identical for every event under one beat, while its direct target
        # and adjacent continuity are not. Interleaving them made the stable
        # nine-tenths uncacheable on account of the moving tenth.
        #
        # Nothing about the instruction changes: OUTPUT INSTRUCTION still names
        # which block binds and which is read-only, and `context_contract.md`
        # declares CALL DIRECTIVE as binding so authority does not depend on
        # which message carries it.
        source_block = f"## {source_label}\n" + source_grid + "\n\n"
        user = "" if source_is_call_scoped else source_block
        if context_block.strip():
            user += "## GRAPH / AGENT CONTEXT\n" + context_block.strip() + "\n\n"
        if source_is_call_scoped:
            user += source_block
        if call_context.strip():
            user += "## THIS CALL\n" + call_context.strip() + "\n\n"
        if extra_role_prompt.strip():
            user += "## CALL DIRECTIVE (binding)\n" + extra_role_prompt.strip() + "\n\n"
        user += (
            "## OUTPUT INSTRUCTION\n"
            + "Return ONE complete JSON object now. Prefer fuller lists and richer prose fields "
            + "over short stubs when creative freedom/scope allow. Close all brackets.\n"
            + "Honor DIRECT TARGET only when a slice is provided; use ANCESTORS / "
            + "PARTICIPATING ENTITIES / ADJACENT CONTINUITY / ORIGINAL SOURCE EXCERPT GRID as "
            + "read-only binding context.\n"
            + "CALL DIRECTIVE is part of your instructions for this call and binds.\n"
        )

        # Fixed for every call, with no way to pass an override. Freedom is an
        # instruction and these agents follow instructions; making it a sampling
        # knob would blur the directive rather than sharpen it. That claim is
        # only worth making if the code cannot do otherwise — a caller-supplied
        # temperature left it true by convention, and nothing ever supplied one.

        if phase_dir_rel:
            # The bundle is the only record of what an agent was asked, and it
            # used to lie twice: it kept `user[:20000]` of a prompt that ran to
            # six figures, and every pass wrote the same filename, so a revision
            # erased the call it was revising. Both together are how a reader
            # concludes an agent never received context it was sent. The cut is
            # far higher now and, where it still bites, says so in the file.
            head, cut = user[:self.BUNDLE_CHARS], max(0, len(user) - self.BUNDLE_CHARS)
            omission = (
                f"\n\n[... {cut:,} of {len(user):,} characters omitted from this "
                f"artifact — the model received all {len(user):,} ...]\n"
                if cut
                else ""
            )
            slug = re.sub(r"[^a-z0-9]+", "_", role.lower()).strip("_") or "call"
            self.project.write_text(
                f"{phase_dir_rel}/prompt_bundle.{slug}.md",
                f"# {role}\n\n"
                f"- freedom: {effective_policy.freedom.key} · scope: {effective_policy.scope.key}\n"
                f"- scenes: {effective_policy.scene_target()}-{effective_policy.scene_ceiling()} · "
                f"beats/scene: {effective_policy.beat_target()}-{effective_policy.beat_ceiling()}\n"
                f"- temperature: {self.TEMPERATURE} · max_tokens: {max_tokens}\n"
                f"- user prompt: {len(user):,} chars sent, {len(head):,} recorded here\n\n"
                f"## SYSTEM\n\n{system}\n\n## USER\n\n{head}{omission}",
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
            billing_fail = e.is_insufficient_balance or e.status_code == 402
            # A busy provider is not a broken one. DeepSeek answers 503
            # "Service is too busy. We advise users to temporarily switch to
            # alternative LLM API service providers" — advice this runner used to
            # ignore, because only billing failures crossed to xAI. One live
            # trailer lost 8 of 17 frames to that gap and still reported
            # `in_scope: True`, because each failed call becomes a stub frame
            # rather than an error. `is_retryable_transport` already classified
            # these correctly (408 / 429 / 5xx) and nothing read it.
            transient_fail = e.is_retryable_transport and not billing_fail
            can_cross = effective_provider == "deepseek" and bool(self.config.xai_api_key)

            if can_cross and billing_fail:
                # Billing does not heal on its own, so the whole job moves.
                self._deepseek_disabled_reason = (
                    f"DeepSeek HTTP {e.status_code}: insufficient balance "
                    f"(top up at https://platform.deepseek.com). Falling back to xAI for this job."
                )
                log.error("deepseek.disabled %s", self._deepseek_disabled_reason)
                self.project.update_status(provider_note=self._deepseek_disabled_reason)
            elif can_cross and transient_fail:
                # This call only. Leaving `_deepseek_disabled_reason` unset keeps
                # DeepSeek first choice for the next one, so a momentary spike
                # does not silently move a whole run onto the other provider.
                self._transient_failovers += 1
                log.warning(
                    "provider.transient_failover role=%s deepseek HTTP %s -> xai (%s) [%s so far]",
                    role, e.status_code, self.config.xai_model, self._transient_failovers,
                )
                self.project.update_status(
                    provider_note=(
                        f"DeepSeek HTTP {e.status_code} (transient) — {self._transient_failovers} "
                        f"call(s) served by xAI {self.config.xai_model}. DeepSeek remains first choice."
                    )
                )
            elif e.is_insufficient_balance:
                raise AgentError(
                    f"{e.provider or effective_provider} insufficient balance / payment required. "
                    f"Top up the provider account and retry. Detail: {e}"
                ) from e
            else:
                raise

            client = self.xai
            result = await client.chat_json(
                system,
                user,
                temperature=self.TEMPERATURE,
                max_tokens=max_tokens,
                images=images,
            )

        self._record_usage(role, result)

        try:
            data = parse_json_loose(result.content)
            if not isinstance(data, dict):
                raise AgentError("Top-level JSON must be an object")
            self._validate(data, validate_as, role)
            return data
        except Exception as first_err:
            repaired = await self._repair(
                client,
                role=role,
                system=system,
                bad_content=result.content,
                error=str(first_err),
                max_tokens=max_tokens,
                schema_hint=schema_example or "",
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
        schema_hint: str = "",
    ) -> LlmResult:
        """Re-ask on the *same* system message the failed call used.

        This built its own `repair_system` string, which cost twice over. A new
        system message is a new cache prefix, so a repair was a guaranteed 0% hit
        on top of a call that had already failed — the most expensive possible
        response to the cheapest possible fault. And a repair agent briefed only
        "fix the JSON" has not read the output mandate, the id discipline or the
        pointer contract, so it was free to fix the JSON into a shape
        `normalize_*` then rejected.

        Reusing the phase's system keeps the warm prefix and keeps the contracts.
        """
        repair_user = (
            "## REPAIR\n"
            "Your previous response for this call did not parse as one JSON object.\n\n"
            f"Parse/validation error:\n{error}\n\n"
            f"Broken content (may be truncated):\n{bad_content[:60000]}\n\n"
            "Return the corrected JSON object only — same schema, same ids, nothing omitted. "
            "No markdown fences, no commentary."
            # A bare filename is not a shape. The reused system message already
            # carries the whole `## SCHEMA EXAMPLE (<name>)` block, so naming
            # the file on its own told the model nothing it could act on and
            # read as an attachment that never arrived; pointing at the block it
            # already holds costs the same handful of tokens and resolves.
            + (
                f"\nMatch the SCHEMA EXAMPLE ({schema_hint}) already given in your system message."
                if schema_hint
                else ""
            )
        )
        return await client.chat_json(
            system,
            repair_user,
            temperature=self.TEMPERATURE,
            max_tokens=max_tokens,
        )

    def _validate(self, data: dict[str, Any], phase: str | None, role: str) -> None:
        """Check a raw response against its schema and log what fails.

        Logged rather than returned because `run_json` hands back the document
        itself and every caller normalises it immediately; a phase that wants
        these in its remark stream reads them from `validate_phase` directly.
        """
        if not phase:
            return
        from storyatom.graph.validate import validate_phase

        found = validate_phase(data, phase, workspace=self.config.workspace_root)
        for flag in found:
            log.warning("%s schema_violation %s — %s", role, flag["path"], flag["message"])
        if found:
            self.project.update_status(
                provider_note=(
                    f"{role}: {len(found)} schema violation(s) against "
                    f"{phase} — see the log for paths"
                )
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
