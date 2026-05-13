"""Mechanical Phase 2 schema coercions for scene drafts."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable


ReassembleCreativeOutput = Callable[[Path], None]


def flip_dialogue_coverage_for_frame(
    text: str,
    frame_number: str,
    new_coverage: str,
) -> str:
    """Rewrite a target FRAME_CONTRACT block's dialogue coverage value."""
    try:
        target = int(frame_number)
    except (TypeError, ValueError):
        return text

    lines = text.splitlines()
    out: list[str] = []
    in_target_block = False
    coverage_replaced_in_block = False
    any_replacement = False

    def header_matches(header: str) -> bool:
        frame_eq_match = re.search(
            r"(?:\blocal_frame|\bframe)[\s=:_]+(\d+)",
            header,
            re.IGNORECASE,
        )
        if frame_eq_match:
            try:
                return int(frame_eq_match.group(1)) == target
            except ValueError:
                return False
        frame_id_match = re.search(r"\bf_0*(\d+)\b", header, re.IGNORECASE)
        if frame_id_match:
            try:
                return int(frame_id_match.group(1)) == target
            except ValueError:
                return False
        return False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("///FRAME_CONTRACT:"):
            in_target_block = header_matches(stripped)
            coverage_replaced_in_block = False
            out.append(line)
            continue
        if stripped.startswith("///") and in_target_block:
            in_target_block = False
        if (
            in_target_block
            and not coverage_replaced_in_block
            and stripped.startswith("|")
            and "dialogue.coverage" in stripped
            and ":" in stripped
        ):
            prefix_match = re.match(r"^(\s*\|\s*dialogue\.coverage\s*:\s*)", line)
            if prefix_match:
                out.append(f"{prefix_match.group(1)}{new_coverage}")
                coverage_replaced_in_block = True
                any_replacement = True
                continue
        out.append(line)
    if not any_replacement:
        return text
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def auto_coerce_phase_2_schema_misses(
    project_dir: Path,
    final_issues: list[str],
    *,
    reassemble_creative_output_for_path: ReassembleCreativeOutput | None = None,
) -> list[str]:
    """Apply mechanical schema-aligning fixes to scene drafts."""
    notes: list[str] = []
    scenes_dir = project_dir / "creative_output" / "scenes"
    if not scenes_dir.is_dir():
        return notes

    pattern_a = re.compile(
        r"(scene_(\d+))\s+frame\s+(\d+)\s+primary_dialogue_missing_marker",
        re.IGNORECASE,
    )
    targets: dict[tuple[str, str], set[str]] = {}
    for issue in final_issues:
        match = pattern_a.search(str(issue))
        if match:
            scene_id = match.group(1).lower()
            frame_num = match.group(3)
            targets.setdefault((scene_id, frame_num), set()).add("dialogue_to_reaction")

    if not targets:
        return notes

    for (scene_id, frame_num), _kinds in sorted(targets.items()):
        draft_path = scenes_dir / f"{scene_id}_draft.md"
        if not draft_path.exists():
            try:
                num = int(scene_id.split("_", 1)[-1])
                draft_path = scenes_dir / f"scene_{num:02d}_draft.md"
            except (ValueError, IndexError):
                continue
        if not draft_path.exists():
            continue

        original = draft_path.read_text(encoding="utf-8", errors="ignore")
        updated = flip_dialogue_coverage_for_frame(original, frame_num, "reaction")
        if updated and updated != original:
            draft_path.write_text(updated, encoding="utf-8")
            # Do not mark downstream dirty here; Phase 2 reassembles and
            # Phase 3 rebuilds immediately after this in the same run.
            notes.append(
                f"{scene_id} frame {frame_num}: dialogue.coverage 'primary' → 'reaction' "
                f"(no dialogue line written; auto-classified as reaction shot)"
            )

    if notes:
        reassemble = reassemble_creative_output_for_path
        if reassemble is None:
            try:
                from pipeline.llm.project_tools import _reassemble_creative_output_for_path as reassemble
            except ImportError:
                reassemble = None
        if reassemble:
            try:
                reassemble(project_dir)
            except Exception:
                pass

    return notes
