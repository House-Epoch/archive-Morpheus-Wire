"""Phase 1 creative outline driver."""

from __future__ import annotations

import hashlib
import os
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from pipeline import manifest_language as _manifest_language
from pipeline import manifest_language_assembly as _manifest_language_assembly
from pipeline import phase1_blueprints as _phase1_blueprints
from pipeline import phase_reuse as _phase_reuse
from pipeline import project_runtime_config as _project_runtime_config
from pipeline import reporting as _pipeline_reporting
from pipeline.llm.xai_client import (
    DEFAULT_STAGE1_REASONING_MODEL,
    LLMResponseTruncatedError,
    build_prompt_cache_key,
    resolve_model_alias,
)
from pipeline.manifest_runtime import advance_phase
from pipeline.quality_gates import run_quality_gate, verify_files
from pipeline.runtime.agent_invoker import (
    _expand_includes,
    check_agent_result,
    run_agent,
)
from pipeline.runtime.log import (
    YELLOW,
    emit_substage,
    fail,
    log,
    log_err,
    log_header,
    log_ok,
    log_warn,
)
from pipeline.runtime.timer import Timer
from pipeline.phases.stage1_flags import stage1_beat_only_enabled, stage1_claim_mode_enabled

# Phase 1 model + worker constants — resolved at module import the same way
# legacy_runner.py resolved them. Same env-var fallbacks preserved.
PHASE_1_OUTLINE_MODEL = DEFAULT_STAGE1_REASONING_MODEL
PHASE_1_MANIFEST_MODEL = resolve_model_alias(
    os.getenv("MORPHEUSWIRE_MANIFEST_AGENT_MODEL", "grok-latest"),
    task_hint="manifest_agent",
)
PHASE_1_MANIFEST_TEMPERATURE = float(os.getenv("MORPHEUSWIRE_MANIFEST_TEMPERATURE", "0.6"))
PHASE_1_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS = int(
    # The hermetic skeleton is one large structured manifest. DeepSeek-v4-flash
    # is a reasoning model (burns hidden reasoning tokens before content), so a
    # low cap truncates the JSON mid-string -> JSONDecodeError. v4-flash accepts
    # up to 65536 output tokens; 49152 leaves headroom for large stories.
    os.getenv("MORPHEUSWIRE_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS", "49152")
)
PHASE_1_MANIFEST_FRAME_MAX_OUTPUT_TOKENS = int(
    # Per-beat frame JSON. DeepSeek (reasoning model) burns hidden tokens before
    # content, so 8000 truncated some beats mid-string. 16000 gives headroom.
    os.getenv("MORPHEUSWIRE_MANIFEST_FRAME_MAX_OUTPUT_TOKENS", "16000")
)
PHASE_1_MANIFEST_MAX_OUTPUT_TOKENS_CEILING = int(
    # Upper bound for the one-shot escalation on a truncated (finish_reason=length)
    # skeleton/frame call. grok-latest and deepseek-v4-flash both accept up to
    # 65536 output tokens, so a doubled retry is clamped here — the escalation is
    # bounded and can never request an impossible cap.
    os.getenv("MORPHEUSWIRE_MANIFEST_MAX_OUTPUT_TOKENS_CEILING", "65536")
)
PHASE_1_MANIFEST_FRAME_WORKERS = max(
    1, int(os.getenv("MORPHEUSWIRE_MANIFEST_FRAME_WORKERS", "6"))
)
PHASE_1_HEALER_MODEL = resolve_model_alias(
    os.getenv("MORPHEUSWIRE_STAGE1_HEALER_MODEL", "grok-latest"),
    task_hint="phase1_graph_healer",
)

# Bind into pipeline.phase1_blueprints so its healer agent can pick up the
# active model name. Pre-extraction, legacy_runner.py did this at import time.
_phase1_blueprints.PHASE_1_HEALER_MODEL = PHASE_1_HEALER_MODEL


@dataclass(frozen=True)
class Phase1OutlineContext:
    project_dir: Path
    phase_timers: dict[str, Any]
    single_manifest_mode_enabled: Callable[[], bool]
    run_manifest_agent: Callable[[bool, dict[str, Any]], None]
    run_narrative: Callable[[bool, dict[str, Any]], None]
    get_skeleton_only_mode: Callable[[], bool]
    set_skeleton_only_mode: Callable[[bool], None]
    timer_factory: Callable[[], Any]
    build_bible: Callable[[Path], dict[str, str]]
    build_scene_packs: Callable[[Path], dict[str, str]]
    collect_files_in: Callable[[Path], list[Path]]
    save_phase_report: Callable[[int, Any, str, Any, list[Path]], None]
    run_quality_gate: Callable[[int, Path], bool]
    advance_phase: Callable[[int, int, bool], Any]
    fail: Callable[[str], NoReturn]
    log: Callable[..., None]
    log_header: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    yellow: str = ""


def run_phase_1_outline(context: Phase1OutlineContext, *, dry_run: bool = False) -> None:
    """Run Phase 1 outline generation and its deterministic artifact builders."""
    # Claim mode short-circuits both hermetic-manifest and legacy narrative
    # outline drivers (opt-in MORPHEUSWIRE_STAGE1_MODE=claim).
    if stage1_claim_mode_enabled():
        from pipeline.phases.phase_1_claim import maybe_run_claim_mode_phase1

        handled = maybe_run_claim_mode_phase1(
            context.project_dir,
            dry_run=dry_run,
            advance_phase=context.advance_phase,
            save_phase_report=context.save_phase_report,
            phase_timers=context.phase_timers,
        )
        if handled:
            return

    if context.single_manifest_mode_enabled():
        context.run_manifest_agent(dry_run, context.phase_timers)
        return

    context.log_header("PHASE 1 -- Creative Outline")
    original_skeleton_only = context.get_skeleton_only_mode()
    context.set_skeleton_only_mode(True)
    try:
        # Reuse the hardened skeleton path while keeping the public phase driver
        # independent from the legacy monolithic runner.
        context.run_narrative(dry_run, context.phase_timers)
    finally:
        context.set_skeleton_only_mode(original_skeleton_only)

    base = context.project_dir
    timer = context.phase_timers.get("phase_1") or context.timer_factory()
    context.phase_timers["phase_1"] = timer
    skeleton_path = base / "creative_output" / "outline_skeleton.md"

    if not dry_run:
        if not skeleton_path.exists():
            context.fail(f"Phase 1 outline skeleton missing after skeleton pass: {skeleton_path}")

        context.log("--- Phase 1b: Bible extraction ---")
        bible_paths = context.build_bible(base)
        context.log_ok("Bible artifacts written: " + ", ".join(bible_paths.values()))

        context.log("--- Phase 1c: Scene Pack generation ---")
        scene_pack_paths = context.build_scene_packs(base)
        context.log_ok(f"Scene Packs written for {len(scene_pack_paths)} scene(s)")

        created_files = (
            context.collect_files_in(base / "creative_output")
            + context.collect_files_in(base / "bible")
            + context.collect_files_in(base / "scene_packs")
        )
        context.save_phase_report(1, timer, "phase_1_creative_outline", None, created_files)

        if not context.run_quality_gate(1, base):
            context.log_warn("Phase 1 Creative Outline quality gate has warnings -- proceeding")
    else:
        context.log("[DRY-RUN] Would build Bible and Scene Pack artifacts", context.yellow)

    if not original_skeleton_only:
        context.advance_phase(1, 2, dry_run)
    context.log_ok(f"Phase 1 Creative Outline complete in {timer.elapsed_str()}")


# ---------------------------------------------------------------------------
# Active config + phase 1 drivers (moved from pipeline.legacy_runner per
# B.2 slice 13 of docs/archive/B2_LEGACY_RUNNER_DRAIN_PLAN.md).
# ---------------------------------------------------------------------------


@dataclass
class _Phase1ActiveConfig:
    project_dir: Path
    prompts_dir: Path
    save_phase_report_fn: Callable[..., None]
    list_dir_files_fn: Callable[[Path], None]
    skeleton_only_mode_getter: Callable[[], bool]
    skeleton_only_mode_setter: Callable[[bool], None]


_active: _Phase1ActiveConfig | None = None


def setup_phase_1(
    *,
    project_dir: Path,
    prompts_dir: Path,
    save_phase_report_fn: Callable[..., None],
    list_dir_files_fn: Callable[[Path], None],
    skeleton_only_mode_getter: Callable[[], bool],
    skeleton_only_mode_setter: Callable[[bool], None],
) -> None:
    """Bind the active state + legacy_runner closures (save_phase_report,
    list_dir_files, SKELETON_ONLY_MODE getter/setter) that still live on
    legacy_runner pending their own slices.

    The skeleton-only-mode getter/setter pair pass through to
    legacy_runner.SKELETON_ONLY_MODE because that flag is mutated from
    main() via the --skeleton-only CLI option; it relocates with the
    CLI shell slice.
    """
    global _active
    _active = _Phase1ActiveConfig(
        project_dir=project_dir,
        prompts_dir=prompts_dir,
        save_phase_report_fn=save_phase_report_fn,
        list_dir_files_fn=list_dir_files_fn,
        skeleton_only_mode_getter=skeleton_only_mode_getter,
        skeleton_only_mode_setter=skeleton_only_mode_setter,
    )


def _require_active() -> _Phase1ActiveConfig:
    if _active is None:
        raise RuntimeError(
            "phase_1_outline is not initialized — call setup_phase_1(...) "
            "before phase_1_creative_outline / phase_1_manifest_agent."
        )
    return _active


def _write_phase_checkpoint(phase_num: int, payload: dict[str, Any]) -> None:
    """Write a JSON checkpoint for a phase.

    The original writer lived in legacy_runner and was deleted by commit
    6ea8d33 (May 24 2026, "Remove retired Phase 2 pipeline code"); the
    two surviving calls inside phase_1_narrative would NameError if the
    code path were ever exercised. phase_1_narrative is currently
    unreachable in production because _single_manifest_mode_enabled()
    always returns True, but defining the writer as a real no-op
    eliminates the latent bug surface without changing behavior.
    """
    del phase_num
    del payload


def _manifest_generate_with_escalation(
    generate: Callable[[int], tuple[str, str | None]],
    *,
    base_max_tokens: int,
    ceiling: int,
    label: str,
) -> tuple[str, str | None]:
    """Call ``generate(max_output_tokens)``, escalating once on truncation.

    A finish_reason=length response raises LLMResponseTruncatedError; left
    uncaught it crashes Phase 1 and the worker re-runs the whole job at the SAME
    token cap forever. Retry once at 2x tokens (clamped to ``ceiling``) so a large
    story gets a real chance to fit before the error surfaces. Bounded by design:
    a single escalation, never above the per-profile ceiling.
    """
    try:
        return generate(base_max_tokens)
    except LLMResponseTruncatedError as exc:
        escalated = min(base_max_tokens * 2, ceiling)
        if escalated <= base_max_tokens:
            log_warn(
                f"{label}: response truncated at output cap {base_max_tokens} "
                f"(already at ceiling {ceiling}); surfacing truncation"
            )
            raise
        log_warn(
            f"{label}: response truncated at output cap {base_max_tokens}; "
            f"retrying once at {escalated} tokens ({exc})"
        )
        return generate(escalated)


def _frame_ledger_skeleton_text(skeleton_text: str, beat: dict[str, Any]) -> str:
    """Skeleton text to embed in one beat's frame prompt.

    ``MORPHEUSWIRE_MANIFEST_FRAME_LEDGER`` — resolved via os.getenv at call
    time like the neighboring manifest flags — selects between:

    * ``"scoped"`` (default): the beat-scoped ledger projection — full detail
      only for the target beat's entities, id-resolvable stubs for everything
      else — so the full skeleton is not re-sent for every beat + repair wave.
    * ``"full"``: the legacy behavior (entire skeleton embedded verbatim).

    Unrecognized values fall back to ``"scoped"``.
    """
    mode = (os.getenv("MORPHEUSWIRE_MANIFEST_FRAME_LEDGER") or "scoped").strip().lower()
    if mode == "full":
        return skeleton_text
    return _manifest_language.manifest_skeleton_beat_ledger(skeleton_text, beat)


def phase_1_manifest_agent(dry_run: bool, phase_timers: dict[str, Any]) -> None:
    """Phase 1 -- hermetic skeleton + per-beat frames/shells -> manifest.md.

    When ``MORPHEUSWIRE_STAGE1_MODE=claim`` (opt-in): census + Bible/Story claims
    + claim_builder graph (no hermetic manifest / no parser heal).

    When ``MORPHEUSWIRE_STAGE1_BEAT_ONLY=1`` (default, Q-H / O1b): skeleton owns
    story topology (beats); camera shells are synthesized in code — no
    story-inventing frame LLM wave.
    When the flag is off: legacy per-beat frame LLM wave fills shot lists.
    """
    cfg = _require_active()
    # Opt-in claim path (S1–S5); default remains hermetic manifest until S6.
    if stage1_claim_mode_enabled():
        from pipeline.phases.phase_1_claim import maybe_run_claim_mode_phase1

        handled = maybe_run_claim_mode_phase1(
            cfg.project_dir,
            dry_run=dry_run,
            advance_phase=advance_phase,
            save_phase_report=cfg.save_phase_report_fn,
            phase_timers=phase_timers,
        )
        if handled:
            return

    log_header("PHASE 1 -- Hermetic Manifest")
    emit_substage(phase=1, stage="1", label="Drafting the story outline")
    timer = Timer()
    phase_timers["phase_1"] = timer

    base = cfg.project_dir
    creative_dir = base / "creative_output"
    manifest_path = _manifest_language._manifest_doc_path(base)
    beat_only = stage1_beat_only_enabled()
    # Authoring format: DSL (tolerant marker the model writes directly) or JSON
    # (strict schema). Derived from provider capability (see manifest_language).
    _dsl_authoring = _manifest_language._manifest_authoring_format() == "dsl"
    # Keep the user/correction wording consistent with the system prompt's format:
    # under DSL the model must emit the marker DSL, not a "JSON construction block",
    # so a repair attempt can't be told to emit JSON while the prompt demands DSL.
    _skeleton_block_label = (
        "skeleton marker-DSL block" if _dsl_authoring else "skeleton JSON construction block"
    )
    skeleton_prompt_path = cfg.prompts_dir / (
        "manifest_hermetic_skeleton_dsl.md" if _dsl_authoring else "manifest_hermetic_skeleton.md"
    )
    frame_prompt_path = cfg.prompts_dir / "manifest_hermetic_frame.md"

    if dry_run:
        mode_label = "beat-only camera shells" if beat_only else "legacy frame wave"
        log(f"[DRY-RUN] Would run Hermetic Manifest pipeline on {PHASE_1_MANIFEST_MODEL}", YELLOW)
        log(f"[DRY-RUN] Stage 1 mode: {mode_label} (MORPHEUSWIRE_STAGE1_BEAT_ONLY)", YELLOW)
        log(f"[DRY-RUN] Would write only {manifest_path.relative_to(base)}", YELLOW)
        advance_phase(1, 2, dry_run)
        return

    if _manifest_language._manifest_doc_ready(base):
        log_ok(
            f"Skipping Hermetic Manifest -- existing manifest detected at {manifest_path} "
            f"({manifest_path.stat().st_size:,} bytes)"
        )
        created_files = [manifest_path]
        cfg.save_phase_report_fn(1, timer, "manifest_hermetic", None, created_files)
        advance_phase(1, 2, dry_run)
        log_ok(f"Phase 1 Hermetic Manifest complete in {timer.elapsed_str()}")
        return

    required_prompts = [skeleton_prompt_path]
    if not beat_only:
        required_prompts.append(frame_prompt_path)
    missing_prompts = [path for path in required_prompts if not path.exists()]
    if missing_prompts:
        fail("Hermetic Manifest prompt missing: " + ", ".join(str(path) for path in missing_prompts))

    creative_dir.mkdir(parents=True, exist_ok=True)
    skeleton_system_prompt = _expand_includes(
        skeleton_prompt_path.read_text(encoding="utf-8"),
        skeleton_prompt_path.parent,
    )
    frame_system_prompt = ""
    if not beat_only:
        frame_system_prompt = _expand_includes(
            frame_prompt_path.read_text(encoding="utf-8"),
            frame_prompt_path.parent,
        )
    log(
        "Hermetic Stage 1 mode: "
        + (
            "BEAT_ONLY (skeleton owns story; code emits camera shells; no frame invent wave)"
            if beat_only
            else "LEGACY_FRAME_WAVE (per-beat frame LLM — set MORPHEUSWIRE_STAGE1_BEAT_ONLY=1 for Q-H default)"
        )
    )
    source_inputs = _manifest_language._read_manifest_agent_source_inputs(base)
    if not source_inputs:
        fail("Hermetic Manifest has no readable source inputs in source_files/")
    # O2: optional deterministic extract proposal (scenes/beats/dialogue/census).
    # Default OFF so hermetic Stage 1 is unchanged; enable MORPHEUSWIRE_DET_EXTRACT=1
    # to write creative_output/det_extract_proposal.json for claim-mode / inspection.
    try:
        from pipeline.graph.extract import det_extract_enabled, write_extract_proposal

        if det_extract_enabled():
            proposal_path = write_extract_proposal(base, source_inputs)
            log_ok(
                f"O2 det extract proposal written: {proposal_path.relative_to(base)} "
                f"(set MORPHEUSWIRE_DET_EXTRACT=0 to skip)"
            )
    except Exception as exc:  # noqa: BLE001 — extract must never block Phase 1
        log_warn(f"O2 det extract skipped ({type(exc).__name__}: {exc})")
    visual_references = _manifest_language._manifest_visual_reference_inputs(base)
    visual_reference_cache_key = _manifest_language._manifest_visual_reference_fingerprint(base, visual_references)
    if visual_references:
        log(
            "Hermetic Manifest visual references: "
            f"{len(visual_references)} image input(s) attached to Stage 1 agent calls"
        )

    onboarding = _project_runtime_config.read_onboarding_config(base)
    frame_budget = _project_runtime_config.project_frame_budget(base)
    frame_budget_label = str(onboarding.get("frameBudget") or onboarding.get("frame_budget") or "auto")
    dialogue_policy = str(onboarding.get("dialoguePolicy") or "").strip() or "unspecified"
    creative_freedom = str(onboarding.get("creativeFreedom") or "").strip() or "balanced"
    from core.morpheuswire_contracts import (
        creative_freedom_contract,
        normalize_creative_freedom_tier,
    )
    _tier_contract = creative_freedom_contract(
        normalize_creative_freedom_tier(creative_freedom)
    )
    creative_freedom_permission = str(
        onboarding.get("creativeFreedomPermission") or _tier_contract["permission"]
    ).strip()
    creative_freedom_failure_modes = str(
        onboarding.get("creativeFreedomFailureModes") or _tier_contract["failure_modes"]
    ).strip()
    from agent_prompts import creative_freedom_charter_text as _charter_text
    _charter_hash = hashlib.sha256(_charter_text().encode("utf-8")).hexdigest()

    def _request_skeleton(*, attempt: str, prior_issues: list[str]) -> str:
        """Phase 1 inner — call the manifest agent for the skeleton layer under the active creative-freedom tier."""
        log(
            f"Running hermetic skeleton layer on {PHASE_1_MANIFEST_MODEL} "
            f"({attempt}, max_output={PHASE_1_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS}, "
            f"temperature={PHASE_1_MANIFEST_TEMPERATURE})"
        )
        correction = ""
        if prior_issues:
            correction = (
                "\n\nCORRECTION REQUIREMENTS FROM PREVIOUS ATTEMPT:\n"
                + "\n".join(f"- {issue}" for issue in prior_issues[:40])
                + "\nRepair the Stage 1 node declarations that are missing required data "
                "while preserving valid story structure and ids. Cast and locations are "
                "required; add any that are genuinely absent by inferring the natural, "
                "story-consistent entities the scene implies. Declare the props the story "
                "actively stages, but a prop-light or dialogue-only scene may legitimately "
                "have a minimal or empty props record -- do NOT fabricate worn accessories "
                "to satisfy the gate, and do NOT bind one object into every frame. Emit the "
                "///Props section even when it is minimal. Rewrite the complete "
                + _skeleton_block_label
                + ", targeting the missing records, cast states, "
                "sublocations, and declaration fields named above. Do not include frames.\n"
            )
        beat_only_directive = ""
        if beat_only:
            beat_only_directive = (
                "\nSTAGE 1 BEAT-ONLY (MORPHEUSWIRE_STAGE1_BEAT_ONLY=1):\n"
                "- Story topology is BEATS, not frames. Atomize the source into beats "
                "(who/what turns, kind_hint, line, dialogue hints).\n"
                "- Do NOT invent a parallel frame story layer. Frame workers will not "
                "author shot lists; the runtime emits empty camera shells.\n"
                "- Prefer one atomic event per beat. Set frame_count_hint=1 (cameras "
                "of the beat) unless a numeric frameBudget requires distributing more "
                "camera shells later.\n"
                "- Every beat needs kind_hint + line (or what_happens) describing the "
                "story turn.\n"
            )
        narrative_mandate = (
            "\nNARRATIVE MANDATE (Q1 — non-optional):\n"
            "- Emit story_spine with non-empty logline, arc (3–7 movement sentences), "
            "and throughline.\n"
            "- Every beat MUST include: title, beat_intent, entry_state, exit_state, "
            "arc_position (when knowable), kind_hint, line (or what_happens).\n"
            "- entry_state of beat N+1 must be satisfiable from exit_state of beat N.\n"
            "- Bare /:entry and /:exit are forbidden; use /:entry_state and /:exit_state.\n"
            "- If any mandated field is empty, the skeleton is incomplete — fill it.\n"
        )
        prompt = (
            f"SOURCE DOCUMENT -- emit only the Manifest {_skeleton_block_label}. Do not include frames.\n"
            f"GLOBAL FRAME BUDGET: {frame_budget_label}\n"
            "\n"
            + _charter_text(creative_freedom)
            + "\n\n## Active Tier Values\n"
            f"creativeFreedom: {creative_freedom}\n"
            f"dialoguePolicy: {dialogue_policy}\n"
            f"creativeFreedomPermission: {creative_freedom_permission}\n"
            f"creativeFreedomFailureModes: {creative_freedom_failure_modes}\n"
            "Each beat object must include one source_anchor copied verbatim from the source.\n"
            + narrative_mandate
            + beat_only_directive
            + correction
            + "\n---BEGIN PROJECT INPUTS---\n"
            + source_inputs
            + "\n---END PROJECT INPUTS---\n"
        )
        skeleton_cache_parts = [
            base.name,
            attempt,
            PHASE_1_MANIFEST_MODEL,
            skeleton_system_prompt,
            source_inputs,
            creative_freedom,
            dialogue_policy,
            creative_freedom_permission,
            creative_freedom_failure_modes,
            _charter_hash,
            hashlib.sha256("\n".join(prior_issues).encode("utf-8")).hexdigest(),
        ]
        if visual_reference_cache_key:
            skeleton_cache_parts.append(visual_reference_cache_key)
        skeleton_cache_key = build_prompt_cache_key("manifest-hermetic-skeleton", *skeleton_cache_parts)

        def _generate(max_output_tokens: int) -> tuple[str, str | None]:
            return _manifest_language._manifest_agent_generate(
                prompt=prompt,
                system_prompt=skeleton_system_prompt,
                max_output_tokens=max_output_tokens,
                project_dir=base,
                visual_references=visual_references,
                cache_key=skeleton_cache_key,
            )

        # Escalate the output cap once if the skeleton is truncated (finish_reason
        # =length) instead of letting the whole Phase-1 job re-run at the same cap.
        raw, _response_id = _manifest_generate_with_escalation(
            _generate,
            base_max_tokens=PHASE_1_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS,
            ceiling=PHASE_1_MANIFEST_MAX_OUTPUT_TOKENS_CEILING,
            label=f"Hermetic skeleton ({attempt})",
        )
        return _manifest_language._canonicalize_manifest_language(
            _manifest_language._strip_manifest_response_fences(raw)
        )

    def _request_frames_for_beat(
        beat: dict[str, Any],
        *,
        skeleton_text: str,
        source_slice: str,
        target_count: int,
        attempt: str,
        previous_output: str = "",
    ) -> tuple[str, list[dict[str, Any]] | None]:
        """Phase 1 inner — call the manifest agent for one beat's frame layer under the active creative-freedom tier.

        Returns (sanitized frame marker text, per-frame room intents aligned to
        that marker's frame blocks — or None when alignment is unsafe).
        """
        beat_id = str(beat["id"])
        log(f"Dispatching frame layer for {beat_id} (target={target_count}, {attempt})")
        if target_count <= 0:
            return "", None
        correction = ""
        if previous_output:
            previous_count = _manifest_language._manifest_frame_block_count(previous_output)
            correction = (
                "\n\nCORRECTION: Your previous output for this beat contained "
                f"{previous_count} frame block(s), but the required count is {target_count}. "
                "Rewrite only this beat's frames[] JSON with the exact target count.\n"
            )
        # Beat-scoped ledger projection (MORPHEUSWIRE_MANIFEST_FRAME_LEDGER):
        # full detail for this beat's entities, id-resolvable stubs for the
        # rest, instead of re-sending the entire skeleton on every beat call.
        ledger_skeleton_text = _frame_ledger_skeleton_text(skeleton_text, beat)
        log(
            f"frame ledger for {beat_id}: "
            f"{len(skeleton_text)} -> {len(ledger_skeleton_text)} chars"
        )
        prompt = (
            "MANIFEST SKELETON (fixed entity ledger -- use these ids exactly):\n"
            "---BEGIN SKELETON---\n"
            + ledger_skeleton_text
            + "\n---END SKELETON---\n\n"
            f"TARGET BEAT ID: {beat_id}\n"
            f"TARGET FRAME COUNT FOR THIS BEAT: {target_count}\n"
            "\n"
            + _charter_text(creative_freedom)
            + "\n\n## Active Tier Values\n"
            f"creativeFreedom: {creative_freedom}\n"
            f"dialoguePolicy: {dialogue_policy}\n"
            f"creativeFreedomPermission: {creative_freedom_permission}\n"
            f"creativeFreedomFailureModes: {creative_freedom_failure_modes}\n"
            "TARGET BEAT HEADER CONTEXT (do not re-emit):\n"
            "---BEGIN BEAT HEADER---\n"
            + str(beat.get("header_text") or "")
            + "\n---END BEAT HEADER---\n\n"
            "SOURCE SLICE FOR THIS BEAT:\n"
            "---BEGIN SOURCE SLICE---\n"
            + source_slice
            + "\n---END SOURCE SLICE---\n"
            + correction
            + "\nOutput only the JSON frame batch object for this target beat."
        )
        frame_cache_parts = [
            base.name,
            beat_id,
            attempt,
            str(target_count),
            PHASE_1_MANIFEST_MODEL,
            frame_system_prompt,
            creative_freedom,
            dialogue_policy,
            creative_freedom_permission,
            creative_freedom_failure_modes,
            _charter_hash,
            # Hash the ACTUAL skeleton text sent (the ledger projection), so
            # switching MORPHEUSWIRE_MANIFEST_FRAME_LEDGER or changing scoped
            # content can never replay a stale cached frame batch.
            hashlib.sha256(ledger_skeleton_text.encode("utf-8")).hexdigest(),
            hashlib.sha256(source_slice.encode("utf-8")).hexdigest(),
            hashlib.sha256(previous_output.encode("utf-8")).hexdigest(),
        ]
        if visual_reference_cache_key:
            frame_cache_parts.append(visual_reference_cache_key)
        frame_cache_key = build_prompt_cache_key("manifest-hermetic-frame", *frame_cache_parts)

        def _generate(max_output_tokens: int) -> tuple[str, list[dict[str, Any]] | None]:
            return _manifest_language._manifest_agent_generate(
                prompt=prompt,
                system_prompt=frame_system_prompt,
                max_output_tokens=max_output_tokens,
                kind="frame_layer",
                project_dir=base,
                visual_references=visual_references,
                cache_key=frame_cache_key,
            )

        # Escalate the output cap once on truncation (finish_reason=length) so a
        # dense beat's frames aren't lost to a fixed cap and re-requested forever.
        raw, room_intents = _manifest_generate_with_escalation(
            _generate,
            base_max_tokens=PHASE_1_MANIFEST_FRAME_MAX_OUTPUT_TOKENS,
            ceiling=PHASE_1_MANIFEST_MAX_OUTPUT_TOKENS_CEILING,
            label=f"Frame layer {beat_id} ({attempt})",
        )
        sanitized = _manifest_language._manifest_sanitize_frame_output(raw)
        # Room intents ride out-of-band to frame_intent.json (G1). Alignment is
        # order-based, so keep them only when the sanitized marker still has
        # exactly one block per batch frame; otherwise drop them (fail-safe —
        # the legacy screen-space path applies for this beat).
        if isinstance(room_intents, list):
            block_count = _manifest_language._manifest_frame_block_count(sanitized)
            if block_count != len(room_intents):
                log_warn(
                    f"{beat_id}: room-intent alignment unsafe "
                    f"({len(room_intents)} intents vs {block_count} frame blocks); dropping intents"
                )
                room_intents = None
        return sanitized, room_intents

    def _build_manifest_from_skeleton(
        skeleton_text: str, *, attempt: str
    ) -> tuple[str, list[str], dict[str, dict[str, Any]]]:
        skeleton_text = _manifest_language._canonicalize_manifest_language(
            _manifest_language._strip_manifest_response_fences(skeleton_text)
        )
        skeleton_text = _manifest_language._manifest_remove_frame_blocks(skeleton_text)
        skeleton_text = _manifest_language._manifest_sanitize_contextual_fields(skeleton_text)
        beats = _manifest_language._manifest_extract_beat_blocks(skeleton_text)
        if not beats:
            return "", ["Hermetic skeleton JSON construction block produced no beat records"], {}

        slices = _manifest_language._manifest_source_slices_for_beats(source_inputs, beats)
        if beat_only:
            # Camera shells only: under auto budget, density from frame_count_hint
            # (story-driven; Q-D clamps cameras/beat). Under numeric budget,
            # distribute shells to match frameBudget so the document gate still
            # passes.
            if frame_budget is None:
                from pipeline.runtime_budgets import clamp_cameras_per_beat

                targets = {
                    str(beat["id"]): max(
                        1,
                        clamp_cameras_per_beat(
                            _manifest_language._manifest_int(beat.get("frame_count_hint"), 1) or 1
                        ),
                    )
                    for beat in beats
                }
            else:
                targets = _manifest_language._manifest_allocate_frame_targets(
                    beats, slices, frame_budget
                )
        else:
            targets = _manifest_language._manifest_allocate_frame_targets(
                beats, slices, frame_budget
            )
        # Test/harness gen cap (auto budget only): trim shells so Stage 2/5 do
        # not spend on unbounded auto density. Numeric frameBudget remains exact
        # for document gates — do not fight the exact-count validator.
        if frame_budget is None:
            try:
                from pipeline.runtime_budgets import (
                    apply_frame_gen_cap_to_targets,
                    resolve_frame_gen_cap,
                )

                gen_cap = resolve_frame_gen_cap(project_dir=base)
                if gen_cap is not None:
                    before = sum(targets.values())
                    targets = apply_frame_gen_cap_to_targets(
                        targets,
                        gen_cap,
                        beat_order=[str(b["id"]) for b in beats],
                    )
                    after = sum(targets.values())
                    if after < before:
                        log(
                            f"Test frame-gen cap {gen_cap}: shell targets {before} → {after} "
                            f"(creative frameBudget remains auto)"
                        )
            except Exception as cap_exc:  # noqa: BLE001 — cap must not break Stage 1
                log_warn(f"frame gen cap skipped ({type(cap_exc).__name__}: {cap_exc})")
        target_total = sum(targets.values())
        log(
            "Hermetic manifest plan: "
            f"{len(beats)} beat(s), {target_total} target "
            f"{'camera shell' if beat_only else 'frame'}(s)"
            + (
                " (code-synthesized shells; no frame invent wave)"
                if beat_only
                else f", {PHASE_1_MANIFEST_FRAME_WORKERS} frame worker(s)"
            )
        )

        frame_outputs: dict[str, str] = {}
        frame_room_intents: dict[str, list[dict[str, Any]] | None] = {}
        failures: list[str] = []

        if beat_only:
            # O1b / G-C2: no LLM story frame wave — deterministic camera shells.
            for beat in beats:
                beat_id = str(beat["id"])
                count = targets.get(beat_id, 0)
                frame_outputs[beat_id] = _manifest_language.synthesize_stage1_camera_shells(
                    beat, target_count=count
                )
                frame_room_intents[beat_id] = None
                shell_count = _manifest_language._manifest_frame_block_count(frame_outputs[beat_id])
                log(f"Camera shells for {beat_id}: {shell_count}/{count}")
                if shell_count != count:
                    failures.append(
                        f"{beat_id}: camera shell synthesis produced {shell_count}/{count}"
                    )
            if failures:
                return "", failures, {}
        else:
            positive_beats = [beat for beat in beats if targets.get(str(beat["id"]), 0) > 0]
            with ThreadPoolExecutor(max_workers=min(PHASE_1_MANIFEST_FRAME_WORKERS, max(1, len(positive_beats)))) as executor:
                futures = {
                    executor.submit(
                        _request_frames_for_beat,
                        beat,
                        skeleton_text=skeleton_text,
                        source_slice=slices.get(str(beat["id"]), ""),
                        target_count=targets.get(str(beat["id"]), 0),
                        attempt=attempt,
                    ): beat
                    for beat in positive_beats
                }
                for future in as_completed(futures):
                    beat = futures[future]
                    beat_id = str(beat["id"])
                    try:
                        frame_outputs[beat_id], frame_room_intents[beat_id] = future.result()
                    except Exception as exc:  # noqa: bare-except-ok
                        # One beat's bad/truncated JSON (DeepSeek json_object is not
                        # schema-enforced) must not sink the whole attempt. Leave the
                        # beat empty (count 0) so the repair wave below re-requests it
                        # instead of hard-failing here.
                        log_warn(f"{beat_id}: frame worker failed ({type(exc).__name__}: {exc}); queuing for repair")
                        continue
                    count = _manifest_language._manifest_frame_block_count(frame_outputs[beat_id])
                    log(f"Frame layer complete for {beat_id}: {count}/{targets.get(beat_id, 0)} frame(s)")

            for beat in beats:
                beat_id = str(beat["id"])
                frame_outputs.setdefault(beat_id, "")
                frame_room_intents.setdefault(beat_id, None)

            mismatches = [
                beat
                for beat in beats
                if _manifest_language._manifest_frame_block_count(frame_outputs.get(str(beat["id"]), ""))
                != targets.get(str(beat["id"]), 0)
            ]
            if mismatches:
                log_warn(
                    "Frame repair wave (failed or count-mismatched beats); retrying "
                    + ", ".join(str(beat["id"]) for beat in mismatches[:8])
                )
                with ThreadPoolExecutor(max_workers=min(PHASE_1_MANIFEST_FRAME_WORKERS, max(1, len(mismatches)))) as executor:
                    futures = {
                        executor.submit(
                            _request_frames_for_beat,
                            beat,
                            skeleton_text=skeleton_text,
                            source_slice=slices.get(str(beat["id"]), ""),
                            target_count=targets.get(str(beat["id"]), 0),
                            attempt=f"{attempt}-repair",
                            previous_output=frame_outputs.get(str(beat["id"]), ""),
                        ): beat
                        for beat in mismatches
                        if targets.get(str(beat["id"]), 0) > 0
                    }
                    for future in as_completed(futures):
                        beat = futures[future]
                        beat_id = str(beat["id"])
                        try:
                            frame_outputs[beat_id], frame_room_intents[beat_id] = future.result()
                        except Exception as exc:  # noqa: bare-except-ok
                            failures.append(f"{beat_id}: frame repair failed ({type(exc).__name__}: {exc})")
                            continue
                        count = _manifest_language._manifest_frame_block_count(frame_outputs[beat_id])
                        log(f"Frame repair complete for {beat_id}: {count}/{targets.get(beat_id, 0)} frame(s)")
            if failures:
                return "", failures, {}

        manifest_text = _manifest_language._manifest_stitch_frame_outputs(skeleton_text, beats, frame_outputs)
        manifest_text = _manifest_language._manifest_renumber_frames(manifest_text)
        manifest_text = _manifest_language._manifest_strip_source_anchor_lines(manifest_text)
        manifest_text = _manifest_language._manifest_sanitize_contextual_fields(manifest_text)
        # Key the authored room intents by the final renumbered ids (G1): beats
        # in document order, frames in batch order — the same order the parser
        # assigns graph frame ids in.
        beat_order = [str(beat["id"]) for beat in beats]
        block_counts = {
            beat_id: _manifest_language._manifest_frame_block_count(frame_outputs.get(beat_id, ""))
            for beat_id in beat_order
        }
        intent_sidecar = _manifest_language.manifest_frame_intent_sidecar(
            beat_order, block_counts, frame_room_intents
        )
        return manifest_text, [], intent_sidecar

    manifest_text = ""
    issues: list[str] = []
    build_failures: list[str] = []
    for attempt in ("initial", "correction"):
        skeleton_text = _request_skeleton(attempt=attempt, prior_issues=issues + build_failures)
        if len(skeleton_text.strip()) < 500:
            build_failures = [f"Hermetic skeleton returned incomplete output ({len(skeleton_text.strip())} chars)"]
            issues = []
            continue
        # Q1/Q2: mandate spine + per-beat entry/exit before spending stitch work.
        # On first miss, feed issues into the correction attempt (750cf66a).
        # Gated by MORPHEUSWIRE_STORY_SPINE (default ON after Q2).
        from pipeline.phases.stage1_flags import story_spine_enabled as _story_spine_on

        narrative_issues: list[str] = []
        if _story_spine_on():
            narrative_issues = _manifest_language._manifest_narrative_issues(skeleton_text)
        if narrative_issues and attempt == "initial":
            log_warn(
                "Skeleton missing mandated narrative fields; correcting: "
                + "; ".join(narrative_issues[:8])
            )
            issues = list(narrative_issues)
            build_failures = []
            continue
        manifest_text, build_failures, intent_sidecar = _build_manifest_from_skeleton(skeleton_text, attempt=attempt)
        if build_failures:
            issues = []
            for issue in build_failures:
                log_warn(issue)
            continue
        if len(manifest_text.strip()) < 1000:
            build_failures = [f"Hermetic manifest stitched incomplete output ({len(manifest_text.strip())} chars)"]
            issues = []
            continue
        manifest_path.write_text(manifest_text, encoding="utf-8")
        log_ok(f"Manifest written: {manifest_path.relative_to(base)} ({manifest_path.stat().st_size:,} bytes)")
        # Persist the authored room intents keyed by final frame ids (G1). A
        # re-authored manifest must never leave a stale sidecar behind, so an
        # empty result removes the file. Fail-safe: sidecar trouble never
        # breaks Phase 1 (the parser falls back to the legacy path).
        try:
            sidecar_path = base / _manifest_language.FRAME_INTENT_SIDECAR_REL
            if intent_sidecar:
                _manifest_language._persist_frame_intent_sidecar(base, intent_sidecar)
                log_ok(
                    f"Frame room-intent sidecar written: {len(intent_sidecar)} frame(s) "
                    f"-> {sidecar_path.relative_to(base)}"
                )
            elif sidecar_path.exists():
                sidecar_path.unlink()
                log_warn("Frame room-intent sidecar cleared (no aligned intents this run)")
        except Exception as exc:  # noqa: bare-except-ok — sidecar must never break Phase 1
            log_warn(f"Frame room-intent sidecar persist failed ({type(exc).__name__}: {exc})")

        issues = _manifest_language._manifest_document_issues(base)
        if issues:
            cleaned_text, cleanup_stats = _manifest_language._manifest_run_canonical_cleanup_wave(
                base,
                manifest_text,
                issues,
                attempt=f"{attempt}-pre-gate",
            )
            if cleanup_stats.get("changed"):
                manifest_text = cleaned_text
                manifest_path.write_text(manifest_text, encoding="utf-8")
                log_warn(
                    "Canonical cleanup wave repaired "
                    f"{cleanup_stats['changed']}/{cleanup_stats['targeted']} manifest block(s)"
                )
                issues = _manifest_language._manifest_document_issues(base)
            for rejection in cleanup_stats.get("rejections") or []:
                log_warn(f"Canonical cleanup rejected: {rejection}")
        if issues:
            repair_counts = _manifest_language._manifest_repair_closure(base, issues)
            if any(repair_counts.values()):
                log_warn(
                    "Applied deterministic manifest closure repair "
                    f"(cast={repair_counts['cast']}, "
                    f"locations={repair_counts['locations']}, props={repair_counts['props']})"
                )
                manifest_text = manifest_path.read_text(encoding="utf-8", errors="replace")
                issues = _manifest_language._manifest_document_issues(base)
        if issues:
            cleaned_text, cleanup_stats = _manifest_language._manifest_run_canonical_cleanup_wave(
                base,
                manifest_text,
                issues,
                attempt=f"{attempt}-post-closure",
            )
            if cleanup_stats.get("changed"):
                manifest_text = cleaned_text
                manifest_path.write_text(manifest_text, encoding="utf-8")
                log_warn(
                    "Canonical post-closure cleanup repaired "
                    f"{cleanup_stats['changed']}/{cleanup_stats['targeted']} manifest block(s)"
                )
                issues = _manifest_language._manifest_document_issues(base)
            for rejection in cleanup_stats.get("rejections") or []:
                log_warn(f"Canonical post-closure cleanup rejected: {rejection}")
        if not issues:
            break
        for issue in issues:
            log_warn(issue)

    # Surgical self-heal + severity split before the hard gate. The cleanup wave
    # above repairs syntax; here we (1) heal mechanically-repairable gaps (inject
    # a minimal ///Props section for a props-light story) and (2) demote
    # completeness/specificity issues (e.g. a frame on a root location that has
    # sublocations — still valid, keeps landmark collection) to non-blocking
    # advisories. Only genuine structural issues hard-fail, mirroring the Phase-3
    # structural-vs-declaration split. The run continues instead of stopping for
    # gaps a human would just warn-and-continue on.
    if issues:
        _healed_text, _heal_actions = _manifest_language._manifest_heal_document(base)
        if _heal_actions:
            manifest_text = _healed_text
            for action in _heal_actions:
                log_ok(f"Manifest self-heal: {action}")
            issues = _manifest_language._manifest_document_issues(base)

    if issues:
        advisory_issues = [i for i in issues if _manifest_language._manifest_issue_is_advisory(i)]
        issues = [i for i in issues if not _manifest_language._manifest_issue_is_advisory(i)]
        for adv in advisory_issues:
            log_warn(f"Manifest advisory (non-blocking, continuing): {adv}")

    if issues or build_failures:
        for issue in issues + build_failures:
            log_warn(issue)
        fail("Hermetic Manifest output failed the manifest syntax gate")

    created_files = [manifest_path]
    cfg.save_phase_report_fn(
        1,
        timer,
        "manifest_hermetic",
        subprocess.CompletedProcess(["manifest_hermetic"], 0, stdout=manifest_text[:4000], stderr=""),
        created_files,
    )
    advance_phase(1, 2, dry_run)
    log_ok(f"Phase 1 Hermetic Manifest complete in {timer.elapsed_str()}")


def phase_1_narrative(dry_run: bool, phase_timers: dict[str, Any]) -> None:
    """Phase 1 -- Creative Coordinator writes skeleton (contracts), then
    parallel Grok prose workers write prose per scene, then CC assembles.

    Currently unreachable in production because _single_manifest_mode_enabled()
    always returns True (see pipeline.manifest_language) — preserved on the
    module surface for tests / future re-enablement.
    """
    cfg = _require_active()
    log_header("PHASE 1 -- Legacy Narrative Contracts")
    emit_substage(phase=1, stage="1", label="Writing the script")
    timer = Timer()
    phase_timers["phase_1"] = timer

    base = cfg.project_dir
    creative_dir = base / "creative_output"
    scenes_dir = creative_dir / "scenes"
    skeleton_path = creative_dir / "outline_skeleton.md"
    creative_output_path = creative_dir / "creative_output.md"
    prompt_file = str(cfg.prompts_dir / "creative_coordinator.md")
    result_skeleton = None
    cc_skeleton_prefix = (
        "CRITICAL OVERRIDE — THIS SUPERSEDES ALL INSTRUCTIONS ABOVE.\n"
        "Complete ONLY the skeleton phase (Phase 1: ARCHITECT). "
        "Write creative_output/outline_skeleton.md with the full story foundation, "
        "character roster, location roster, per-scene construction specs, and "
        "continuity chain. Do NOT write scene prose. Do NOT write creative_output.md. "
        "Do NOT proceed to Phase 2 or Phase 3. Skeleton ONLY. "
        "Stop after the skeleton is complete and update your state.\n\n"
        "NON-NEGOTIABLE OUTPUT CONTRACT:\n"
        "- Write every required ///CAST, ///LOCATION, ///LOCATION_DIR, ///PROP, ///BEAT, and ///FRAME tag explicitly.\n"
        "- Use renderable section labels in this order where applicable: **Summary, **Beats, **Cast, **Location, **Props, **Setting. Keep canonical /// tags inside those readable blocks so both UI and graph parser see the same data.\n"
        "- **Summary is only scene entry and exit conditions. Do not put camera, frame, beat, shot, dialogue, or staging details in **Summary; those belong under **Beats as ///FRAME tags.\n"
        "- Parse grammar: /// is a main graph tag; //: is an embedded child record under the previous main tag; /: is a field. Use //:variants for cast/prop variants and //:sublocations for embedded location subareas, with bracketed /: fields.\n"
        "- If source_files/context_review.md exists, treat it as operator-provided Context_Review input from the Idea tab. Preserve its entity ids, names, /:description summaries, and image_path hints when they fit the source; reconcile contradictions with the uploaded story instead of dropping the operator hint silently.\n"
        "- Every ///CAST, ///LOCATION, ///PROP, and every embedded //:variants or //:sublocations record must include /:description as a brief natural-language summary of that entity or state in this story.\n"
        "- Emit exactly one ///SETTING tag under **Setting. Use slash fields /:world_description, /:year, /:culture, /:technology_level, /:architecture_style, /:color_palette, and /:lighting_style. If the world has special rules, add bracketed [//:principles /:description=... /:visuals=... /:capabilities=...] records. If there are no supernatural/sci-fi rules, state the realistic-world principle explicitly.\n"
        "- Every scene section must include exact Stage 1 frame blueprints as ///FRAME tags. One ///FRAME tag equals one intended graph frame; Stage 2 may enrich it but must not invent the scene's frame count.\n"
        "- Stage 1 owns the baseline frame states. Every ///FRAME must include per-visible-cast maps for screen_position, looking_at, facing_towards, eye_direction, frame_role, posture, emotion, emotion_intensity, action, movement, acting_cue, and voice_quality, plus frame background_sound/background_action/ambient_motion when knowable. Stage 2 may enrich weak values, not create the first state from nothing.\n"
        "- In every per-visible-cast map, the left-side keys must exactly match the individual cast ids listed in that same ///FRAME cast= field. Do not use aliases, shortened ids, or aggregate keys such as cast_rita, cast_others, cast_team, or cast_rangers; if background fighters or crowds matter, describe them in background_action instead.\n"
        "- Do not write legacy numbered [camera: ...] beat lines. Convert every camera beat into ///FRAME: beat=scene_XX | local_frame=N | camera=... | shot_type_tag=... | location=loc_... | cast=cast_id[:state_tag],... | props=prop_id,... | screen_position=cast_id=... | looking_at=cast_id=... | facing_towards=cast_id=... | eye_direction=cast_id=... | frame_role=cast_id=... | posture=cast_id=... | emotion=cast_id=... | emotion_intensity=cast_id=... | action=cast_id=... | movement=cast_id=... | acting_cue=cast_id=... | voice_quality=cast_id=... | background_sound=... | background_action=... | ambient_motion=... | has_dialogue=true|false | dialogue=... | description=...\n"
        "- One cast ID equals one persona/body/voice/continuity track. Split Reporter 1 and Reporter 2 into separate ///CAST tags; named individuals such as Zane must have their own ///CAST tag.\n"
        "- Never use aggregate cast IDs such as cast_reporters, cast_team, cast_all, cast_all_rangers, cast_crowd, cast_students, or cast_guards. True crowds are background action, not cast entities.\n"
        "- If you claim N scenes, you must emit N distinct explicit ///BEAT blocks and N distinct scene sections.\n"
        "- Do NOT summarize omitted sections.\n"
        "- Do NOT write placeholder notes like 'additional scenes follow', 'remaining scenes cover', "
        "'continuing with full scenes', 'actual file', or 'note on remaining scenes'.\n"
        "- Cover the full source chronology from beginning through ending. Never stop early because a budget fills.\n"
        "- If frameBudget is numeric, compress density to fit it. If frameBudget is auto, use as many scenes as needed.\n"
        "- Overwrite creative_output/outline_skeleton.md completely with the final full skeleton.\n"
    )

    def _checkpoint(stage: str) -> dict:
        state = _phase_reuse.scan_phase_1_state(base)
        payload = {
            "stage": stage,
            **state,
        }
        _write_phase_checkpoint(1, payload)
        return state

    def spawn_prose_worker(scene_num: int) -> tuple[int, subprocess.CompletedProcess, Timer]:
        worker_timer = Timer()
        prose_prefix = (
            f"CRITICAL OVERRIDE — THIS SUPERSEDES ALL INSTRUCTIONS ABOVE.\n"
            f"You are a PARALLEL PROSE WORKER. Ignore ALL phase logic, skeleton "
            f"writing, assembly, quality checks, and state updates above.\n"
            f"Your ONLY task:\n"
            f"  1. Read creative_output/outline_skeleton.md\n"
            f"  2. Write Scene {scene_num} prose to: "
            f"creative_output/scenes/scene_{scene_num:02d}_draft.md\n"
            f"  3. Print 'Scene {scene_num} complete.' and STOP.\n\n"
            f"Format: screenplay/novel hybrid. One paragraph = one frame.\n"
            f"Do NOT write other scenes. Do NOT write creative_output.md.\n"
            f"Do NOT write the skeleton. Do NOT run assembly. Do NOT run "
            f"quality checks. Do NOT update state.json or context.json.\n"
            f"Do NOT print summaries, checklists, or compliance tables.\n"
            f"Write the scene file, print the completion line, stop.\n"
        )
        result = run_agent(
            f"prose_worker_scene_{scene_num:02d}", prompt_file,
            dry_run=dry_run, prompt_prefix=prose_prefix,
            model=PHASE_1_OUTLINE_MODEL,
            timeout=300,
        )
        return scene_num, result, worker_timer

    def run_prose_batch(target_scene_numbers: list[int], *, attempt_label: str) -> dict[int, tuple[subprocess.CompletedProcess, Timer]]:
        if not target_scene_numbers:
            return {}
        log(f"{attempt_label}: spawning {len(target_scene_numbers)} prose worker(s) for missing scenes: "
            + ", ".join(f"{scene_num:02d}" for scene_num in target_scene_numbers))
        prose_results: dict[int, tuple[subprocess.CompletedProcess, Timer]] = {}
        with ThreadPoolExecutor(max_workers=min(len(target_scene_numbers), 10)) as executor:
            futures = {
                executor.submit(spawn_prose_worker, scene_num): scene_num
                for scene_num in target_scene_numbers
            }
            for future in as_completed(futures):
                scene_num = futures[future]
                try:
                    sn, res, wt = future.result()
                    prose_results[sn] = (res, wt)
                    log(f"Prose worker scene {sn} finished in {wt.elapsed_str()} "
                        f"(exit={res.returncode})")
                    if res.returncode != 0:
                        log_err(f"Prose worker scene {sn} failed")
                except Exception as e:
                    log_err(f"Prose worker scene {scene_num} raised: {e}")
        ok_count = sum(1 for result, _ in prose_results.values() if result.returncode == 0)
        log(f"{attempt_label}: {ok_count}/{len(target_scene_numbers)} worker(s) succeeded")
        return prose_results

    state = _checkpoint("phase_1_start")

    # ── Step 0: Scene mapper pre-pass ─────────────────────────────────
    scene_map_path = base / "source_files" / "scene_map.json"
    if scene_map_path.exists():
        log_ok(
            f"Skipping scene mapper — existing scene_map.json detected "
            f"({scene_map_path.stat().st_size:,} bytes)"
        )
    elif dry_run:
        log("[DRY-RUN] Would run scene mapper pre-pass", YELLOW)
    else:
        log("--- Phase 1 pre-pass: Scene mapper ---")
        try:
            xai_key_mapper = os.getenv("XAI_API_KEY", "") or os.getenv("GROK_API_KEY", "")
            if not xai_key_mapper:
                log_warn(
                    "XAI_API_KEY not set — skipping scene mapper pre-pass. "
                    "Coordinator will plan scenes without the structural map "
                    "and may truncate the ending on small budgets."
                )
            else:
                import asyncio as _asyncio_mapper
                from pipeline.graph.scene_map import build_scene_map, write_scene_map

                source_dir = base / "source_files"
                source_items: list[dict[str, Any]] = []
                onboarding = _project_runtime_config.read_onboarding_config(base)
                declared_sources = onboarding.get("sourceFiles") or []
                if isinstance(declared_sources, list) and declared_sources:
                    ordered_names = [
                        str(item).replace("source_files/", "").strip()
                        for item in declared_sources
                        if isinstance(item, str)
                    ]
                else:
                    ordered_names = []
                seen: set[str] = set()

                def _collect(name: str) -> None:
                    if not name or name in seen:
                        return
                    fpath = source_dir / name
                    if not fpath.exists() or not fpath.is_file():
                        return
                    if name in {"onboarding_config.json", "scene_map.json", "context_review.md"}:
                        return
                    try:
                        content = fpath.read_text(encoding="utf-8")
                    except UnicodeDecodeError:
                        return
                    seen.add(name)
                    source_items.append({"name": name, "content": content})

                for name in ordered_names:
                    _collect(name)
                if source_dir.exists():
                    for candidate in sorted(source_dir.iterdir()):
                        if candidate.is_file():
                            _collect(candidate.name)

                combined = "\n\n".join(item["content"] for item in source_items)
                if not combined.strip():
                    log_warn("No readable source files — skipping scene mapper.")
                else:
                    scene_map = _asyncio_mapper.run(
                        build_scene_map(
                            combined,
                            project_id=base.name,
                            api_key=xai_key_mapper,
                            source_files=source_items,
                            onboarding=onboarding,
                        )
                    )
                    primary_name = source_items[0]["name"] if source_items else ""
                    out_path = write_scene_map(base, scene_map, primary_name)
                    log_ok(
                        f"Scene mapper: {scene_map.get('scene_count', 0)} scene(s) mapped "
                        f"across {scene_map.get('source_line_count', 0)} source line(s) "
                        f"→ {out_path.relative_to(base)}"
                    )
        except Exception as exc:
            log_warn(f"Scene mapper pre-pass failed ({exc}); continuing without scene_map.json")

    # Step 1: CC writes skeleton only (the contracts)
    if state["skeleton_exists"]:
        log("--- Phase 1a: Skeleton (contracts) ---")
        log_ok(
            f"Skipping skeleton agent — existing outline detected at {skeleton_path} "
            f"({skeleton_path.stat().st_size:,} bytes)"
        )
    else:
        log("--- Phase 1a: Skeleton (contracts) ---")
        result_skeleton = run_agent("creative_coordinator", prompt_file,
                                    dry_run=dry_run, prompt_prefix=cc_skeleton_prefix,
                                    model=PHASE_1_OUTLINE_MODEL)
        check_agent_result("creative_coordinator_skeleton", result_skeleton, timer)
        if not dry_run and skeleton_path.exists():
            skeleton_issues = _phase1_blueprints._phase_1_skeleton_issues(base)
            if skeleton_issues:
                log_warn("Skeleton quality issues detected after first pass:")
                for issue in skeleton_issues:
                    print(f"  - {issue}", flush=True)
                correction_prefix = (
                    cc_skeleton_prefix
                    + "\nCORRECTION PASS:\n"
                    + "\n".join(f"- Fix this: {issue}" for issue in skeleton_issues)
                    + "\nReturn only after the rewritten outline_skeleton.md satisfies all of these constraints."
                )
                retry_timer = Timer()
                retry_result = run_agent(
                    "creative_coordinator",
                    prompt_file,
                    dry_run=dry_run,
                    prompt_prefix=correction_prefix,
                    model=PHASE_1_OUTLINE_MODEL,
                )
                check_agent_result("creative_coordinator_skeleton_retry", retry_result, retry_timer)
                result_skeleton = retry_result
        if not dry_run and not skeleton_path.exists():
            reused_from = _phase_reuse.restore_phase_1_from_matching_project(base)
            if reused_from is not None:
                log_ok(
                    "Restored Phase 1 narrative outputs from matching project "
                    f"{reused_from.name}"
                )

    if not dry_run and skeleton_path.exists():
        repair_result = _phase1_blueprints._phase_1_repair_skeleton_from_scene_map(base)
        if repair_result.get("applied"):
            log_warn(
                "Applied deterministic scene-map repair to outline_skeleton.md "
                f"({repair_result.get('scene_count', '?')} scene(s), "
                f"added_cast={repair_result.get('added_cast', 0)}, "
                f"added_locations={repair_result.get('added_locations', 0)})"
            )
        normalize_result = _phase1_blueprints._phase1_normalize_frame_blueprints(base)
        if normalize_result.get("applied"):
            log_warn(
                "Applied deterministic Stage 1 frame-state normalization "
                f"({normalize_result.get('changed_frames', 0)} frame(s) changed, "
                f"{normalize_result.get('frame_count', 0)} total)"
            )
        final_skeleton_issues = _phase1_blueprints._phase_1_skeleton_issues(base)
        if final_skeleton_issues:
            log_warn(
                "Phase 1 skeleton still has frame-state issues after deterministic repair; "
                f"running graph healer on {PHASE_1_HEALER_MODEL}"
            )
            healer_result = _phase1_blueprints._phase1_run_frame_state_healer(base, final_skeleton_issues)
            if healer_result.get("applied"):
                log_warn(
                    "Applied Stage 1 graph healer patch "
                    f"({healer_result.get('patches_applied', 0)} frame(s) patched)"
                )
                normalize_after_healer = _phase1_blueprints._phase1_normalize_frame_blueprints(base)
                if normalize_after_healer.get("applied"):
                    log_warn(
                        "Re-normalized healer output "
                        f"({normalize_after_healer.get('changed_frames', 0)} frame(s) changed)"
                    )
                final_skeleton_issues = _phase1_blueprints._phase_1_skeleton_issues(base)
            else:
                log_warn(
                    "Stage 1 graph healer did not apply a patch: "
                    f"{healer_result.get('reason', 'unknown')}"
                )
        if final_skeleton_issues:
            fail(
                "Phase 1 skeleton quality failed after correction/repair:\n"
                + "\n".join(f"- {issue}" for issue in final_skeleton_issues)
            )

    state = _checkpoint("skeleton_complete")
    if cfg.skeleton_only_mode_getter():
        if not dry_run:
            verify_files("1a", [skeleton_path])
            created_files = _pipeline_reporting.collect_files_in(creative_dir)
            cfg.save_phase_report_fn(1, timer, "phase_1_skeleton_only", result_skeleton, created_files)
        log_ok(f"Phase 1 skeleton checkpoint complete in {timer.elapsed_str()}")
        return

    # Step 2: Parallel prose workers write prose per scene
    log("--- Phase 1b: Parallel prose writing (Grok per scene) ---")
    if not dry_run:
        if not skeleton_path.exists():
            log_err("Skeleton not found — cannot dispatch parallel prose workers")
        else:
            scene_numbers = state["expected_scene_numbers"]
            if not scene_numbers:
                log_err("Could not detect any scenes from the skeleton — cannot dispatch prose workers")
            else:
                scenes_dir.mkdir(parents=True, exist_ok=True)
                existing_scene_numbers = state["completed_scene_numbers"]
                missing_scene_numbers = state["missing_scene_numbers"]
                log(
                    f"Detected {len(scene_numbers)} scene(s) in skeleton — "
                    f"{len(existing_scene_numbers)} already present, "
                    f"{len(missing_scene_numbers)} missing"
                )
                if existing_scene_numbers:
                    log(
                        "Skipping existing scene draft(s): "
                        + ", ".join(f"{scene_num:02d}" for scene_num in existing_scene_numbers)
                    )
                if missing_scene_numbers:
                    run_prose_batch(missing_scene_numbers, attempt_label="Parallel prose")
                else:
                    log_ok("All expected scene drafts already exist — skipping prose workers")
    else:
        log("[DRY-RUN] Would spawn parallel Grok prose workers per scene", YELLOW)

    state = _checkpoint("prose_complete")

    # Step 3: Deterministic assembly of all scene drafts into creative_output.md
    log("--- Phase 1c: Deterministic assembly ---")
    if not dry_run:
        if not state["expected_scene_numbers"]:
            log_warn("Skipping assembly — no scene numbers could be detected from the skeleton")
        elif state["missing_scene_numbers"]:
            log_warn(
                "Skipping assembly — missing scene draft(s): "
                + ", ".join(f"{scene_num:02d}" for scene_num in state["missing_scene_numbers"])
            )
        else:
            output_path = _manifest_language_assembly.assemble_creative_output_from_drafts(
                base,
                state["expected_scene_numbers"],
                log_warn=log_warn,
                log_fn=log,
            )
            verb = "Rebuilt" if state["creative_output_exists"] else "Built"
            log_ok(
                f"{verb} creative_output.md deterministically from "
                f"{state['completed_scene_count']} scene draft(s) -> {output_path}"
            )
            state = _checkpoint("assembly_complete")
    else:
        log("[DRY-RUN] Would stitch scene drafts into creative_output.md deterministically", YELLOW)

    created_files = []
    if not dry_run:
        verify_files("1", [
            skeleton_path,
            creative_output_path,
        ])
        log("Files created by Phase 1:")
        cfg.list_dir_files_fn(creative_dir)
        created_files = _pipeline_reporting.collect_files_in(creative_dir)
        cfg.save_phase_report_fn(1, timer, "phase_1_hybrid", result_skeleton, created_files)

        # Quality gate
        if not run_quality_gate(1, base):
            log_warn("Phase 1 quality gate FAILED — retrying missing prose + deterministic assembly (attempt 2/2)...")
            retry_state = _phase_reuse.scan_phase_1_state(base)
            if retry_state["missing_scene_numbers"]:
                run_prose_batch(retry_state["missing_scene_numbers"], attempt_label="Phase 1 recovery")
                retry_state = _phase_reuse.scan_phase_1_state(base)
            if retry_state["expected_scene_numbers"] and not retry_state["missing_scene_numbers"]:
                _manifest_language_assembly.assemble_creative_output_from_drafts(
                    base,
                    retry_state["expected_scene_numbers"],
                    log_warn=log_warn,
                    log_fn=log,
                )
                _write_phase_checkpoint(1, {"stage": "assembly_rebuilt", **_phase_reuse.scan_phase_1_state(base)})
            if not run_quality_gate(1, base):
                log_warn("Phase 1 quality gate still failing after retry — proceeding with warnings")

    advance_phase(1, 2, dry_run)
    log_ok(f"Phase 1 complete in {timer.elapsed_str()}")


def phase_1_creative_outline(dry_run: bool, phase_timers: dict[str, Any]) -> None:
    """Phase 1 -- Creative Outline: skeleton, Bible, and Scene Packs."""
    cfg = _require_active()

    def build_bible_for_phase(base: Path) -> dict[str, str]:
        from pipeline.graph.bible_builder import build_bible

        return build_bible(base)

    def build_scene_packs_for_phase(base: Path) -> dict[str, str]:
        from pipeline.graph.scene_map import build_scene_packs

        return build_scene_packs(base)

    return run_phase_1_outline(
        Phase1OutlineContext(
            project_dir=cfg.project_dir,
            phase_timers=phase_timers,
            single_manifest_mode_enabled=_manifest_language._single_manifest_mode_enabled,
            run_manifest_agent=phase_1_manifest_agent,
            run_narrative=phase_1_narrative,
            get_skeleton_only_mode=cfg.skeleton_only_mode_getter,
            set_skeleton_only_mode=cfg.skeleton_only_mode_setter,
            timer_factory=Timer,
            build_bible=build_bible_for_phase,
            build_scene_packs=build_scene_packs_for_phase,
            collect_files_in=_pipeline_reporting.collect_files_in,
            save_phase_report=cfg.save_phase_report_fn,
            run_quality_gate=run_quality_gate,
            advance_phase=advance_phase,
            fail=fail,
            log=log,
            log_header=log_header,
            log_ok=log_ok,
            log_warn=log_warn,
            yellow=YELLOW,
        ),
        dry_run=dry_run,
    )


__all__ = [
    "Phase1OutlineContext",
    "phase_1_creative_outline",
    "phase_1_manifest_agent",
    "phase_1_narrative",
    "run_phase_1_outline",
    "setup_phase_1",
]
