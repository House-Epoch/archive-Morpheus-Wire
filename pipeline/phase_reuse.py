"""Phase prerequisite healing and reusable-artifact checks."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, NoReturn

from core.project_paths import default_projects_root
from pipeline import manifest_language
from pipeline import project_runtime_config as _project_runtime_config
from pipeline import quality_gates

PROJECTS_DIR = Path(os.getenv("SCREENWIRE_PROJECTS_ROOT", default_projects_root())).resolve()
_SCENE_DRAFT_RE = re.compile(r"scene_(\d+)_draft\.md$")


def is_morpheus_authoritative_project(project_dir: Path) -> bool:
    manifest_path = project_dir / "project_manifest.json"
    if not manifest_path.exists():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    morpheus = manifest.get("morpheusPipeline")
    return bool(isinstance(morpheus, dict) and morpheus.get("authoritative"))


def dedupe_issues(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        normalized = str(item).strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        ordered.append(normalized)
    return ordered


def detect_scene_numbers_from_skeleton(skeleton_path: Path) -> list[int]:
    if not skeleton_path.exists():
        return []

    text = skeleton_path.read_text(encoding="utf-8")
    header_matches = {
        int(match)
        for match in re.findall(r"^\s*(?:#+\s*)?(?:SCENE|Scene)\s+(\d+)\b", text, re.MULTILINE)
    }
    if header_matches:
        return sorted(header_matches)

    tag_count = len(re.findall(r"^///(?:BEAT|SCENE):\s*", text, re.MULTILINE))
    return list(range(1, tag_count + 1))


def detect_existing_scene_drafts(scenes_dir: Path, *, min_bytes: int = 200) -> dict[int, Path]:
    if not scenes_dir.exists():
        return {}
    drafts: dict[int, Path] = {}
    for path in sorted(scenes_dir.glob("scene_*_draft.md")):
        match = _SCENE_DRAFT_RE.fullmatch(path.name)
        if not match:
            continue
        if path.stat().st_size < min_bytes:
            continue
        drafts[int(match.group(1))] = path
    return drafts


def scan_phase_1_state(project_dir: Path) -> dict:
    creative_dir = project_dir / "creative_output"
    skeleton_path = creative_dir / "outline_skeleton.md"
    scenes_dir = creative_dir / "scenes"
    creative_output_path = creative_dir / "creative_output.md"
    skeleton_exists = skeleton_path.exists() and skeleton_path.stat().st_size > 0

    scene_numbers = detect_scene_numbers_from_skeleton(skeleton_path) if skeleton_exists else []
    existing_drafts = detect_existing_scene_drafts(scenes_dir)
    completed_scene_numbers = (
        [num for num in scene_numbers if num in existing_drafts]
        if scene_numbers
        else sorted(existing_drafts)
    )
    missing_scene_numbers = [num for num in scene_numbers if num not in existing_drafts]

    creative_output_exists = creative_output_path.exists() and creative_output_path.stat().st_size > 1000
    creative_output_stale = False
    if creative_output_exists and existing_drafts:
        creative_output_mtime = creative_output_path.stat().st_mtime
        creative_output_stale = any(
            path.stat().st_mtime > creative_output_mtime
            for path in existing_drafts.values()
        )

    return {
        "skeleton_exists": skeleton_exists,
        "skeleton_path": str(skeleton_path),
        "expected_scene_numbers": scene_numbers,
        "expected_scene_count": len(scene_numbers),
        "completed_scene_numbers": completed_scene_numbers,
        "completed_scene_count": len(completed_scene_numbers),
        "missing_scene_numbers": missing_scene_numbers,
        "missing_scene_count": len(missing_scene_numbers),
        "scene_draft_paths": {
            num: str(path) for num, path in sorted(existing_drafts.items())
        },
        "creative_output_exists": creative_output_exists,
        "creative_output_path": str(creative_output_path),
        "creative_output_stale": creative_output_stale,
    }


def phase_1_reuse_issues(project_dir: Path) -> list[str]:
    return dedupe_issues(manifest_language._manifest_document_issues(project_dir))


def phase_2_reuse_issues(project_dir: Path) -> list[str]:
    issues = list(manifest_language._manifest_document_issues(project_dir))
    morpheus_dir = project_dir / "morpheus"
    if (morpheus_dir / "outline.dsl").exists():
        story_path = morpheus_dir / "story.dsl"
        if not story_path.exists() or story_path.stat().st_size <= 0:
            issues.append("morpheus/story.dsl missing")
        else:
            try:
                from pipeline.morpheus_pipeline.execution import _parse_bundle

                bundle = _parse_bundle(
                    (morpheus_dir / "outline.dsl").read_text(encoding="utf-8"),
                    story_path.read_text(encoding="utf-8"),
                )
                if not bundle.scenes:
                    issues.append("morpheus/story.dsl has no scenes")
            except Exception as exc:  # noqa: BLE001 - reuse checks report, not raise
                issues.append(f"morpheus/story.dsl parse error: {type(exc).__name__}: {exc}")
    return dedupe_issues(issues)


def phase_3_outputs_cover_scene_drafts(project_dir: Path, phase_1_state: dict | None = None) -> bool:
    if is_morpheus_authoritative_project(project_dir):
        graph_path = project_dir / "graph" / "narrative_graph.json"
        image_prompts = list((project_dir / "frames" / "prompts").glob("*_image.json"))
        return graph_path.exists() and bool(image_prompts)

    state = phase_1_state or scan_phase_1_state(project_dir)
    scene_paths = [
        Path(path)
        for path in (state.get("scene_draft_paths") or {}).values()
        if path
    ]
    existing_scene_paths = [path for path in scene_paths if path.exists()]
    if not existing_scene_paths:
        return False

    latest_scene_mtime = max(path.stat().st_mtime for path in existing_scene_paths)
    required_outputs = [
        project_dir / "graph" / "narrative_graph.json",
        project_dir / "logs" / "pipeline" / "dialogue_confirmation_report.json",
    ]
    image_prompts = list((project_dir / "frames" / "prompts").glob("*_image.json"))
    video_prompts = list((project_dir / "video" / "prompts").glob("*_video.json"))
    if not image_prompts or not video_prompts:
        return False

    outputs = [*required_outputs, *image_prompts, *video_prompts]
    return all(path.exists() and path.stat().st_mtime >= latest_scene_mtime for path in outputs)


def phase_3_reuse_issues(project_dir: Path) -> list[str]:
    morpheus_authoritative = is_morpheus_authoritative_project(project_dir)
    issues = list(quality_gates.quality_gate_phase_3(project_dir))
    graph_path = project_dir / "graph" / "narrative_graph.json"
    image_prompts = list((project_dir / "frames" / "prompts").glob("*_image.json"))
    video_prompts = list((project_dir / "video" / "prompts").glob("*_video.json"))
    if not graph_path.exists():
        issues.append("graph/narrative_graph.json missing")
    if not image_prompts:
        issues.append("frames/prompts missing assembled image prompts")
    if not morpheus_authoritative and not video_prompts:
        issues.append("video/prompts missing assembled video prompts")
    dialogue_report = project_dir / "logs" / "pipeline" / "dialogue_confirmation_report.json"
    if not morpheus_authoritative and not dialogue_report.exists():
        issues.append("logs/pipeline/dialogue_confirmation_report.json missing")
    return dedupe_issues(issues)


def phase_4_reuse_issues(project_dir: Path) -> list[str]:
    return dedupe_issues(list(quality_gates.quality_gate_phase_4(project_dir)))


def phase_5_reuse_issues(project_dir: Path) -> list[str]:
    return dedupe_issues(list(quality_gates.quality_gate_phase_5(project_dir)))


def phase_6_reuse_issues(project_dir: Path) -> list[str]:
    return dedupe_issues(list(quality_gates.quality_gate_phase_6(project_dir)))


def phase_reuse_status(
    phase_num: int,
    project_dir: Path,
    *,
    log_warn: Callable[[str], None] | None = None,
) -> tuple[bool, list[str]]:
    force_reuse = (os.getenv("MORPHEUSWIRE_FORCE_PHASE_REUSE", "") or "").strip()
    if force_reuse:
        try:
            forced_set = {int(x.strip()) for x in force_reuse.split(",") if x.strip()}
        except ValueError:
            forced_set = set()
        if phase_num in forced_set:
            if log_warn is not None:
                log_warn(
                    f"phase_{phase_num}_reuse_forced: MORPHEUSWIRE_FORCE_PHASE_REUSE "
                    f"includes {phase_num}; skipping reuse-validation check"
                )
            return (True, [])

    issue_checks = {
        1: phase_1_reuse_issues,
        2: phase_2_reuse_issues,
        3: phase_3_reuse_issues,
        4: phase_4_reuse_issues,
        5: phase_5_reuse_issues,
        6: phase_6_reuse_issues,
    }
    check = issue_checks.get(phase_num)
    if check is None:
        return (True, [])
    issues = check(project_dir)
    return (not issues, issues)


def detect_resume_phase(
    manifest: dict,
    *,
    project_dir: Path,
    phase_reuse_status_fn: Callable[[int, Path], tuple[bool, list[str]]] | None = None,
    log_warn: Callable[[str], None] | None = None,
) -> int:
    """Return the first phase whose manifest state or artifacts require rerun."""
    reuse_status = phase_reuse_status_fn or (
        lambda phase, current_project_dir: phase_reuse_status(
            phase,
            current_project_dir,
            log_warn=log_warn,
        )
    )
    warn = log_warn or (lambda _message: None)
    phases = manifest.get("phases", {}) if isinstance(manifest, dict) else {}
    for phase_index in range(8):
        phase_data = phases.get(f"phase_{phase_index}", {})
        if phase_data.get("status") != "complete":
            return phase_index
        reusable, issues = reuse_status(phase_index, project_dir)
        if not reusable:
            warn(
                f"Resume will rerun phase {phase_index} - existing artifacts are incomplete: "
                + "; ".join(issues[:3])
            )
            return phase_index
    return 8


def project_resume_summary(
    project_dir: Path,
    *,
    phase_limit: int = 7,
    phase_reuse_status_fn: Callable[[int, Path], tuple[bool, list[str]]] | None = None,
) -> dict[str, int | str]:
    """Return launcher-facing resume/heal status for a project directory."""
    manifest_path = project_dir / "project_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    project_name = str(manifest.get("projectName") or project_dir.name)
    phases = manifest.get("phases", {}) if isinstance(manifest, dict) else {}
    reuse_status = phase_reuse_status_fn or phase_reuse_status

    next_phase = phase_limit
    reason = "complete"
    issue = ""
    for phase_index in range(phase_limit):
        status = phases.get(f"phase_{phase_index}", {}).get("status")
        if status != "complete":
            next_phase = phase_index
            reason = status or "not_started"
            break
        reusable, issues = reuse_status(phase_index, project_dir)
        if not reusable:
            next_phase = phase_index
            reason = "heal"
            issue = issues[0] if issues else ""
            break

    return {
        "project_name": project_name,
        "next_phase": next_phase,
        "reason": reason,
        "issue": issue,
    }


def normalized_onboarding_signature(project_dir: Path) -> dict:
    config = _project_runtime_config.read_onboarding_config(project_dir)
    normalized = {
        key: value
        for key, value in config.items()
        if key not in {"projectName", "projectId", "sourceFiles"}
    }

    source_digests: list[dict[str, str]] = []
    for rel_path in config.get("sourceFiles", []):
        abs_path = project_dir / rel_path
        if not abs_path.exists() or not abs_path.is_file():
            continue
        digest = hashlib.sha256(abs_path.read_bytes()).hexdigest()
        source_digests.append(
            {
                "name": abs_path.name,
                "sha256": digest,
                "size": str(abs_path.stat().st_size),
            }
        )

    normalized["sourceDigests"] = source_digests
    return normalized


def find_phase_1_reuse_candidate(project_dir: Path, *, projects_dir: Path | None = None) -> Path | None:
    root = projects_dir or PROJECTS_DIR
    target_sig = normalized_onboarding_signature(project_dir)
    creative_dir = project_dir / "creative_output"

    for candidate in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if candidate == project_dir or not candidate.is_dir():
            continue
        candidate_creative = candidate / "creative_output"
        candidate_state = scan_phase_1_state(candidate)
        if not candidate_state["skeleton_exists"] or not candidate_state["creative_output_exists"]:
            continue
        if candidate_creative == creative_dir:
            continue
        try:
            candidate_sig = normalized_onboarding_signature(candidate)
        except Exception:
            continue
        if candidate_sig == target_sig:
            return candidate
    return None


def restore_phase_1_from_matching_project(project_dir: Path, *, projects_dir: Path | None = None) -> Path | None:
    candidate = find_phase_1_reuse_candidate(project_dir, projects_dir=projects_dir)
    if candidate is None:
        return None

    source_dir = candidate / "creative_output"
    target_dir = project_dir / "creative_output"
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source_dir, target_dir, dirs_exist_ok=True)
    return candidate


def _read_manifest(manifest_path: Path) -> dict:
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _write_manifest(manifest_path: Path, manifest: dict) -> None:
    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.replace(tmp_path, manifest_path)


def verify_prerequisites(
    target_phase: int,
    *,
    project_dir: Path,
    manifest_path: Path,
    fail_fn: Callable[[str], NoReturn],
    phase_reuse_status_fn: Callable[[int, Path], tuple[bool, list[str]]] | None = None,
    log_warn: Callable[[str], None] | None = None,
    log_ok: Callable[[str], None] | None = None,
    schedule_manifest_sync: Callable[[Path, str], None] | None = None,
) -> None:
    if target_phase == 0:
        return

    reuse_status = phase_reuse_status_fn or (
        lambda phase, current_project_dir: phase_reuse_status(
            phase,
            current_project_dir,
            log_warn=log_warn,
        )
    )
    warn = log_warn or (lambda _message: None)
    ok = log_ok or (lambda _message: None)

    manifest = _read_manifest(manifest_path)
    phases = manifest.get("phases", {})
    healed_phases: list[int] = []

    def heal_phase(phase_index: int, phase_data: dict) -> None:
        phase_data["status"] = "complete"
        phase_data.setdefault("completedAt", datetime.now(timezone.utc).isoformat())
        for stale_key in (
            "invalidatedAt",
            "invalidationReason",
            "invalidationSource",
            "blockedReason",
            "blockedAt",
            "blockedDetails",
        ):
            phase_data.pop(stale_key, None)
        phases[f"phase_{phase_index}"] = phase_data
        healed_phases.append(phase_index)

    for phase_index in range(target_phase):
        phase_key = f"phase_{phase_index}"
        phase_data = phases.get(phase_key, {})
        status = phase_data.get("status", "not_found")
        if status != "complete":
            if target_phase >= 5 and status in {"ready", "pending"}:
                heal_phase(phase_index, phase_data)
                warn(
                    f"Prerequisite phase_{phase_index} manifest status was stale '{status}' "
                    f"during phase_{target_phase}; healing status to complete and "
                    "deferring to phase artifact gates."
                )
                continue
            if target_phase in {3, 4} or target_phase >= 5:
                reusable, issues = reuse_status(phase_index, project_dir)
                downstream_reusable_phase: int | None = None
                if not reusable:
                    for later_phase in range(target_phase - 1, phase_index, -1):
                        later_reusable, _later_issues = reuse_status(later_phase, project_dir)
                        if later_reusable:
                            downstream_reusable_phase = later_phase
                            break
                if reusable or downstream_reusable_phase is not None:
                    heal_phase(phase_index, phase_data)
                    if reusable:
                        warn(
                            f"Prerequisite phase_{phase_index} manifest status was '{status}', "
                            "but artifacts are reusable; healing status to complete."
                        )
                    else:
                        warn(
                            f"Prerequisite phase_{phase_index} manifest status was '{status}', "
                            f"but phase_{downstream_reusable_phase} artifacts are reusable; "
                            "healing status to complete."
                        )
                    continue
                warn(
                    f"Prerequisite phase_{phase_index} manifest status was '{status}' "
                    "and artifacts were not reusable: "
                    + "; ".join(issues[:3])
                )
            fail_fn(
                f"Prerequisite not met: phase_{phase_index} status is '{status}' "
                f"(expected 'complete'). Run earlier phases first or use full pipeline mode."
            )
        if target_phase >= 3:
            continue
        reusable, issues = reuse_status(phase_index, project_dir)
        if not reusable:
            fail_fn(
                f"Prerequisite artifacts for phase_{phase_index} are incomplete: "
                + "; ".join(issues[:5])
                + ". Rerun that phase or use --resume."
            )

    if healed_phases:
        manifest["phases"] = phases
        manifest["version"] = manifest.get("version", 1) + 1
        manifest["updatedAt"] = datetime.now(timezone.utc).isoformat()
        _write_manifest(manifest_path, manifest)
        if schedule_manifest_sync is not None:
            schedule_manifest_sync(project_dir, f"phase_{target_phase}_prerequisite_heal")
        ok(
            "Healed prerequisite manifest status from artifacts for "
            + ", ".join(f"phase_{phase_index}" for phase_index in healed_phases)
        )

    ok(f"All prerequisites for phase {target_phase} verified (phases 0-{target_phase - 1} complete)")
