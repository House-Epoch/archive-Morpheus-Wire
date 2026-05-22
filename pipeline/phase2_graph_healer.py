"""Phase 2 graph-healer prompt and model-call orchestration."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from pipeline.llm.xai_client import resolve_model_alias
from pipeline import phase2_contract_healer


ParsePipeTagFields = Callable[[str], dict[str, str]]
GenerateText = Callable[..., str]
ParseHealerJson = Callable[[str], dict[str, Any]]
BuildPromptCacheKey = Callable[..., str]
ApplyGraphHealerPayload = Callable[[Path, dict[str, Any], list[str]], dict[str, Any]]
DedupeIssues = Callable[[list[str]], list[str]]
LogWarn = Callable[[str], None]
RunGraphHealer = Callable[[Path, list[str]], dict[str, Any]]
DeterministicPoseHealer = Callable[[Path, list[str]], dict[str, Any]]
WritePhaseCheckpoint = Callable[[int, dict[str, Any]], None]
RunQualityGate = Callable[[int, Path], bool]
QualityGatePhase2 = Callable[[Path], list[str]]
StampAutoResolved = Callable[[str, list[str], dict[str, Any]], None]
ReadManifest = Callable[[], dict[str, Any]]
WriteManifest = Callable[[dict[str, Any]], None]
NowIso = Callable[[], str]


def healer_context(
    project_dir: Path,
    issues: list[str],
    *,
    parse_pipe_tag_fields: ParsePipeTagFields,
) -> str:
    creative_output_path = project_dir / "creative_output" / "creative_output.md"
    if not creative_output_path.exists():
        return ""
    issue_scenes = phase2_contract_healer.issue_scene_ids(issues)
    text = creative_output_path.read_text(encoding="utf-8", errors="replace")
    blocks = phase2_contract_healer.contract_blocks_from_text(text)

    skeleton_context: list[str] = []
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if skeleton_path.exists():
        skeleton_text = skeleton_path.read_text(encoding="utf-8", errors="replace")
        for line in skeleton_text.splitlines():
            if line.startswith(("///CAST:", "///LOCATION:", "///PROP:")):
                skeleton_context.append(line)
                continue
            if line.startswith(("///BEAT:", "///SCENE:")):
                fields = parse_pipe_tag_fields(line.split(":", 1)[1].strip())
                scene_id = phase2_contract_healer.normalize_scene_id(fields.get("id"))
                if not issue_scenes or scene_id in issue_scenes:
                    skeleton_context.append(line)
                continue
            if line.startswith("///FRAME:"):
                fields = parse_pipe_tag_fields(line.removeprefix("///FRAME:").strip())
                scene_id = phase2_contract_healer.normalize_scene_id(fields.get("scene"))
                if not issue_scenes or scene_id in issue_scenes:
                    skeleton_context.append(line)

    excerpts: list[str] = []
    if skeleton_context:
        excerpts.append("SKELETON / CANONICAL ENTITY CONTEXT:\n" + "\n".join(skeleton_context[:120]))
    for block in blocks:
        if issue_scenes and block["scene_id"] not in issue_scenes:
            continue
        marker = block.get("marker") or ""
        if marker:
            excerpts.append(marker)
        excerpts.append(block["text"])
    return "\n\n".join(excerpts[:80])


def build_graph_healer_messages(context: str, issues: list[str]) -> tuple[str, str]:
    system_prompt = (
        "You are the Stage 2 Graph Healer for MorpheusWire. "
        "You only correct reported, flagged, null, or missing FRAME_CONTRACT data. "
        "Do not rewrite story prose, dialogue, scene order, frame count, cast ids, prop ids, or location ids. "
        "Return JSON only."
    )
    prompt = (
        "Patch only the exact Phase 2 quality-gate failures below.\n\n"
        "Allowed output schema:\n"
        "{ \"patches\": [ { \"scene\": \"scene_02\", \"local_frame\": 3, "
        "\"fields\": { \"cast.cast_mei.facing_direction\": \"profile_left\", "
        "\"shot_description\": \"low-angle reaction frame on Mei\" } } ], \"notes\": [\"short optional note\"] }\n\n"
        "General graph-healing method:\n"
        "- Treat the skeleton tags and neighboring FRAME_CONTRACT blocks as the canonical graph shape.\n"
        "- For missing/null/malformed fields, infer the smallest valid value from sibling fields on the same node, "
        "the previous/next frame in the same scene, and the semantic meaning of the field.\n"
        "- Preserve continuity: character positions, gaze, posture, prop ownership, background sound, and movement "
        "should match surrounding frames unless the reported issue requires a small variation.\n"
        "- Keep canonical ids exactly as authored in ///CAST, ///LOCATION, and ///PROP tags.\n"
        "- Use controlled vocabularies for enum fields; use short natural language for freeform direction fields.\n"
        "- If a field is reported as repeated, vary only the least disruptive state field needed to satisfy the gate.\n"
        "- If a field is reported as null/missing, populate it with patterned data that matches the same field on "
        "nearby nodes, then specialize it to this frame's action and emotional beat.\n\n"
        "Hard limits:\n"
        "- Only include fields inside ///FRAME_CONTRACT blocks for scenes named by the failures.\n"
        "- Never include description/dialogue/screenplay_dialogue/frame_text/summary fields.\n"
        "- Prefer the smallest patch that satisfies the reported gate.\n\n"
        "Controlled vocabularies:\n"
        f"- cast.*.posture: {', '.join(sorted(phase2_contract_healer.PHASE2_POSTURE_VALUES))}\n"
        f"- cast.*.facing_direction: {', '.join(sorted(phase2_contract_healer.PHASE2_FACING_VALUES))}\n"
        f"- cast.*.eye_direction: {', '.join(sorted(phase2_contract_healer.PHASE2_EYE_DIRECTION_VALUES))}\n"
        f"- cast.*.screen_position: {', '.join(sorted(phase2_contract_healer.PHASE2_SCREEN_POSITION_VALUES))}\n"
        f"- cast.*.frame_role: {', '.join(sorted(phase2_contract_healer.PHASE2_CAST_FRAME_ROLE_VALUES))}\n"
        f"- prop.*.frame_role: {', '.join(sorted(phase2_contract_healer.PHASE2_PROP_FRAME_ROLE_VALUES))}\n"
        f"- prop.*.screen_position: {', '.join(sorted(phase2_contract_healer.PHASE2_SCREEN_POSITION_VALUES))}\n\n"
        "Failure report:\n"
        + "\n".join(f"- {issue}" for issue in issues[:50])
        + "\n\nTarget FRAME_CONTRACT context:\n"
        + context
    )
    return system_prompt, prompt


def run_graph_healer(
    project_dir: Path,
    issues: list[str],
    *,
    phase_2_healer_model: str,
    parse_pipe_tag_fields: ParsePipeTagFields,
    generate_text: GenerateText,
    parse_healer_json: ParseHealerJson,
    build_prompt_cache_key: BuildPromptCacheKey,
    apply_graph_healer_payload: ApplyGraphHealerPayload,
) -> dict[str, Any]:
    context = healer_context(
        project_dir,
        issues,
        parse_pipe_tag_fields=parse_pipe_tag_fields,
    )
    if not context:
        return {"applied": False, "reason": "no_healer_context", "patches_applied": 0}

    system_prompt, prompt = build_graph_healer_messages(context, issues)
    model = resolve_model_alias(phase_2_healer_model, task_hint="phase2_graph_healer")
    cache_key = build_prompt_cache_key(
        "phase2-graph-healer",
        project_dir.resolve().name,
        model,
        hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
    )
    try:
        raw = generate_text(
            prompt=prompt,
            system_prompt=system_prompt,
            model=model,
            task_hint="phase2_graph_healer",
            cache_key=cache_key,
        )
    except Exception as exc:
        return {"applied": False, "reason": f"healer_call_failed:{type(exc).__name__}:{exc}"}

    payload = parse_healer_json(raw)
    if not payload:
        return {"applied": False, "reason": "healer_returned_non_json"}
    result = apply_graph_healer_payload(project_dir, payload, issues)
    result["model"] = model
    return result


def stamp_phase2_auto_resolved(
    kind: str,
    issues: list[str],
    result: dict[str, Any],
    *,
    read_manifest: ReadManifest,
    write_manifest: WriteManifest,
    now_iso: NowIso | None = None,
) -> None:
    try:
        manifest = read_manifest()
        auto_log = manifest.setdefault("autoResolved", [])
        auto_log.append(
            {
                "phase": 2,
                "at": now_iso() if now_iso else datetime.now(timezone.utc).isoformat(),
                "kind": kind,
                "issues": issues[:32],
                "result": {
                    "patches_applied": result.get("patches_applied", 0),
                    "files_changed": result.get("files_changed", []),
                    "model": result.get("model"),
                },
            }
        )
        write_manifest(manifest)
    except Exception:
        pass


def heal_quality_issues(
    base: Path,
    issues: list[str],
    label: str,
    *,
    phase_2_healer_model: str,
    dedupe_issues: DedupeIssues,
    log_warn: LogWarn,
    run_graph_healer: RunGraphHealer,
    deterministic_pose_healer: DeterministicPoseHealer,
    write_phase_checkpoint: WritePhaseCheckpoint,
    run_quality_gate: RunQualityGate,
    quality_gate_phase_2: QualityGatePhase2,
    stamp_auto_resolved: StampAutoResolved,
) -> bool:
    issues = dedupe_issues(issues)
    if not issues:
        return True

    log_warn(
        f"Phase 2 {label}: running graph healer on {phase_2_healer_model} "
        f"for {len(issues)} quality issue(s)"
    )
    healer_result = run_graph_healer(base, issues)
    if not healer_result.get("applied"):
        log_warn(
            "Phase 2 graph healer did not apply a model patch: "
            f"{healer_result.get('reason', 'unknown')}; trying deterministic fallback"
        )
        healer_result = deterministic_pose_healer(base, issues)

    if not healer_result.get("applied"):
        log_warn(
            "Phase 2 graph healer did not apply a fallback patch: "
            f"{healer_result.get('reason', 'unknown')}"
        )
        return False

    log_warn(
        "Applied Phase 2 graph healer patch "
        f"({healer_result.get('patches_applied', 0)} field(s) changed)"
    )
    write_phase_checkpoint(
        2,
        {
            "stage": f"{label}_graph_healer",
            "issueCount": len(issues),
            "patchesApplied": healer_result.get("patches_applied", 0),
            "filesChanged": healer_result.get("files_changed", []),
            "model": healer_result.get("model", phase_2_healer_model),
        },
    )
    if run_quality_gate(2, base):
        stamp_auto_resolved("graph_healer", issues, healer_result)
        return True

    remaining = quality_gate_phase_2(base)
    if any("high_tension_pose_repetition" in issue for issue in remaining):
        fallback_result = deterministic_pose_healer(base, remaining)
        if fallback_result.get("applied"):
            log_warn(
                "Applied Phase 2 deterministic pose fallback "
                f"({fallback_result.get('patches_applied', 0)} field(s) changed)"
            )
            if run_quality_gate(2, base):
                stamp_auto_resolved("graph_healer_deterministic_pose", remaining, fallback_result)
                return True
    return False
