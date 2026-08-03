"""Ownership-aware hard/soft validation and legal targeted repair."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable

from storyatom.v12.findings import Finding


HARD_OWNERS = {"schema": "source_phase", "graph": "package", "evidence": "evidence", "creative_policy": "canon", "scope": "scope", "dialogue": "dialogue", "state": "state", "prop": "state", "location": "coverage", "coverage": "coverage", "frame": "frame", "prompt": "prompt"}


def hard_finding(code: str, category: str, path: str, message: str, *, affected_ids: tuple[str, ...] = ()) -> Finding:
    owner = HARD_OWNERS[category]
    return Finding(severity="error", code=code, phase_owner=owner, path=path, affected_ids=affected_ids, evidence={"category": category}, repair_route=owner, message=message)


def soft_cinematic_findings(frames: list[dict[str, Any]]) -> list[Finding]:
    findings: list[Finding] = []
    for index in range(1, len(frames)):
        prior, current = frames[index - 1], frames[index]
        if (prior.get("camera") or {}).get("shot_scale") == (current.get("camera") or {}).get("shot_scale"):
            findings.append(Finding(severity="warning", code="SHOT_REPETITION", phase_owner="frame", path=f"$.frames[{index}].camera.shot_scale", affected_ids=(current["id"],), evidence={"previous_frame_id": prior["id"]}, repair_route="frame", allowed_patch_fields=("camera.shot_scale",), message="Consecutive shot scale repeats without declared purpose"))
        prior_lens = (prior.get("camera") or {}).get("focal_length")
        current_lens = (current.get("camera") or {}).get("focal_length")
        if prior_lens and current_lens and prior_lens != current_lens and (current.get("camera") or {}).get("movement") == "continuous":
            findings.append(Finding(severity="warning", code="LENS_DISCONTINUITY", phase_owner="frame", path=f"$.frames[{index}].camera.focal_length", affected_ids=(prior["id"], current["id"]), evidence={"previous": prior_lens, "current": current_lens, "affected_neighborhood": [prior["id"], current["id"]]}, repair_route="frame", allowed_patch_fields=("camera.focal_length",), message="Continuous movement changes lens without a declared cut"))
    return findings


def repair_soft_sequence(frames: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[Finding]]:
    """Apply deterministic legal repairs, recording every patch and revalidating."""
    out = deepcopy(frames)
    before = soft_cinematic_findings(out)
    repairs: list[dict[str, Any]] = []
    by_id = {frame["id"]: index for index, frame in enumerate(out)}
    scale_cycle = {"extreme_wide": "wide", "wide": "medium", "medium": "close", "close": "medium", "medium_close": "close"}
    for finding in before:
        target_id = finding.affected_ids[-1]
        index = by_id[target_id]
        if finding.code == "SHOT_REPETITION":
            current = (out[index].get("camera") or {}).get("shot_scale", "medium")
            replacement = scale_cycle.get(current, "close")
            if index and replacement == (out[index - 1].get("camera") or {}).get("shot_scale"):
                replacement = scale_cycle.get(replacement, "wide")
            patch = {"field": "camera.shot_scale", "value": replacement}
        elif finding.code == "LENS_DISCONTINUITY":
            patch = {"field": "camera.focal_length", "value": (out[index - 1].get("camera") or {}).get("focal_length")}
        else:
            continue
        out[index] = apply_targeted_repair(out[index], finding, patch)
        repairs.append({"finding_id": finding.id, "target_id": target_id, "patch": patch, "allowed_fields": list(finding.allowed_patch_fields)})
    after = soft_cinematic_findings(out)
    validate_repair(before, after, "")
    return out, repairs, after


def apply_targeted_repair(document: dict[str, Any], finding: Finding, patch: dict[str, Any]) -> dict[str, Any]:
    field = patch.get("field")
    if finding.severity == "error" and finding.phase_owner != "frame":
        raise ValueError(f"Canonical hard failure routes upstream to {finding.phase_owner}")
    if field not in finding.allowed_patch_fields:
        raise ValueError("Repair patch field is not permitted by finding")
    out = deepcopy(document)
    target = out
    parts = field.split(".")
    for part in parts[:-1]:
        target = target.setdefault(part, {})
    target[parts[-1]] = deepcopy(patch["value"])
    return out


def validate_repair(before_findings: list[Finding], after_findings: list[Finding], target_id: str) -> None:
    unresolved = [item for item in after_findings if target_id in item.affected_ids and item.severity == "error"]
    new_hard = [item for item in after_findings if item.severity == "error" and item.id not in {old.id for old in before_findings}]
    if unresolved or new_hard:
        raise ValueError("Repair failed revalidation or introduced a new hard finding")
