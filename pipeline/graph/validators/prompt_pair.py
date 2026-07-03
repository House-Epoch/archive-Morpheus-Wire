"""
MorpheusWire — Prompt Pair Validator
====================================

Deterministic consistency checks between image and video prompt dicts
for each frame, produced by prompt_assembler.

Catches drift that can arise from:
  - separate assembly paths (image vs video prompts built independently)
  - video prompt assembly omitting FrameNode entities
  - dialogue sync metadata diverging between prompt types
  - missing restaging guards in video direction

Returns a list of PromptPairIssue objects with category, severity,
description, and optional suggested_fix. Run after prompt assembly
and before asset generation.

Checks:
    a. CONTINUITY_PARITY       — cast, prop, location metadata in sync
    b. DIALOGUE_FIT_CONSISTENCY — dialogue span coverage coherent between both
    c. REFERENCE_LIST_PARITY   — ref image list coherent with FrameNode data
    d. RESTAGING_GUARD         — "Do not restage" present for guarded dialogue roles
    e. SUBJECT_COUNT_CONSISTENCY — declared visible-subject count matches described action

CLI:
    python3 pipeline/graph/validators/prompt_pair.py --project-dir ./projects/test [--json] [--strict]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from pipeline.graph.schema import FrameNode, NarrativeGraph


# ─── Constants ─────────────────────────────────────────────────────────────────

# Dialogue roles that require "Do not restage" language in the video prompt.
# Without this guard the video model may spontaneously re-choreograph the scene.
_RESTAGING_GUARD_ROLES: frozenset[str] = frozenset({
    "listener_reaction",
    "speaker_sync",
    "bridge_coverage",
})

# Maximum expected reference images per image-generation call
_MAX_REF_IMAGES: int = 14

# Known valid values for video prompt's dialogue_fit_status
_VALID_FIT_STATUSES: frozenset[str] = frozenset({
    "fits",
    "overflows",
    "no_dialogue",
    "span_allocated",
    "capped_to_model_max",
    "extension_required",
    # Emitted by prompt_assembler when the authored shot duration may clip the
    # dialogue span (core.py:1990 / 3157). It is a recognised writer status, so
    # the validator must not flag it as "unrecognised".
    "authored_duration_may_truncate_dialogue",
})

# Subtitle/caption markers that must not appear in image prompts
_SUBTITLE_MARKERS: tuple[str, ...] = (
    "subtitle",
    "caption",
    "burned-in text",
    "text overlay",
)
_NUMBER_WORDS: dict[str, int] = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
}
_NUMBER_PATTERN = r"(?:\d+|" + "|".join(_NUMBER_WORDS.keys()) + r")"
_DECLARED_SUBJECT_RE = re.compile(
    rf"\b(?:exactly|do not exceed)\s+({_NUMBER_PATTERN})\s+visible subject",
    re.IGNORECASE,
)
# The ``(?<![\d.])`` lookbehind keeps a decimal fragment from being read as a
# head-count: per-cast blocking lines render an emotion-intensity scalar next to
# the frame_role token (e.g. "cast_mei watchful 0.6 subject sitting"), so without
# the guard "0.6 subject" matched as "6 subjects" -> a false SUBJECT_COUNT
# contradiction that hard-failed Phase 3. Real counts ("three people",
# "group of 8") are unaffected.
_GROUP_COUNT_RE = re.compile(
    rf"\b(?:group|ensemble|cluster|crowd)\s+of\s+(?<![\d.])({_NUMBER_PATTERN})\b",
    re.IGNORECASE,
)
_PEOPLE_COUNT_RE = re.compile(
    rf"(?<![\d.])\b({_NUMBER_PATTERN})\s+(?:person|people|subject|subjects|faces)\b",
    re.IGNORECASE,
)
_COLLECTIVE_VISIBLE_TOKENS: tuple[str, ...] = (
    "entire group",
    "gathered group",
    "surrounding group",
    "tight gathering",
    "forms a cluster",
    "crowds around",
    "in unison",
    "all together",
    "tightens into intimate cluster",
)
_EMPTY_TRANSITION_TOKENS: tuple[str, ...] = (
    "empty room",
    "empty hallway",
    "empty frame",
    "pure transition",
    "pure black",
    "loading wheel",
    "title card",
    "no one visible",
)


# ─── Enums ────────────────────────────────────────────────────────────────────

class PromptPairCategory(str, Enum):
    """Categories of prompt pair validation checks (one per spec requirement)."""
    CONTINUITY_PARITY = "CONTINUITY_PARITY"
    DIALOGUE_FIT_CONSISTENCY = "DIALOGUE_FIT_CONSISTENCY"
    REFERENCE_LIST_PARITY = "REFERENCE_LIST_PARITY"
    RESTAGING_GUARD = "RESTAGING_GUARD"
    SUBJECT_COUNT_CONSISTENCY = "SUBJECT_COUNT_CONSISTENCY"


class IssueSeverity(str, Enum):
    """Severity of a prompt pair issue.

    Ordering (ascending): WARNING < ERROR < CRITICAL.
    - WARNING  — logged; pipeline continues without intervention.
    - ERROR    — blocks pipeline; triggers the Phase 2C circuit breaker after
                 MAX_FIX_PASSES exhausted (see pipeline/orchestrator.py).
    - CRITICAL — unrecoverable; reserved for future use where even a soft-mode
                 fallback is not permitted (e.g. data-corruption detected).
    """
    WARNING  = "WARNING"   # logged; pipeline continues
    ERROR    = "ERROR"     # blocks pipeline after repair passes
    CRITICAL = "CRITICAL"  # unrecoverable; hard halt always


# ─── Issue Model ──────────────────────────────────────────────────────────────

@dataclass
class PromptPairIssue:
    """A single validation problem found between an image/video prompt pair.

    Attributes:
        category:      Which check produced this issue.
        frame_id:      The frame being validated.
        severity:      WARNING (pipeline continues) or ERROR (blocks pipeline).
        description:   Human-readable description of the problem.
        suggested_fix: Optional actionable guidance for resolution.
    """
    category: PromptPairCategory
    frame_id: str
    severity: IssueSeverity
    description: str
    suggested_fix: Optional[str] = None

    def to_dict(self) -> dict:
        """Serialize to a JSON-compatible dict (matches continuity_validator.py style)."""
        d: dict = {
            "category": self.category.value,
            "frame_id": self.frame_id,
            "severity": self.severity.value,
            "description": self.description,
        }
        if self.suggested_fix:
            d["suggested_fix"] = self.suggested_fix
        return d


# ─── Helpers ──────────────────────────────────────────────────────────────────

_INVARIANT_LABEL_RE = re.compile(r"^([A-Z][A-Z0-9_ ]{0,29}):")


def _has_restaging_guard(video_prompt_text: str) -> bool:
    """Return True if the video prompt text contains a restaging prohibition phrase."""
    lower = video_prompt_text.lower()
    return (
        "do not restage" in lower
        or "do not re-stage" in lower
        or "no restaging" in lower
    )


def _labels_from_invariants(invariants: list[str]) -> list[str]:
    """Extract entity labels from invariant-style lines.

    Invariant lines are formatted as "LABEL: description…".
    Returns the LABEL portion only (uppercased).
    """
    labels: list[str] = []
    for line in invariants:
        m = _INVARIANT_LABEL_RE.match(line)
        if m:
            labels.append(m.group(1).strip())
    return labels


def _frame_id_from_prompts(image_prompt: dict, video_prompt: dict) -> str:
    """Best-effort frame_id extraction from either prompt dict."""
    return (
        image_prompt.get("frame_id")
        or video_prompt.get("frame_id")
        or "unknown"
    )


def _parse_number_token(token: str) -> Optional[int]:
    value = (token or "").strip().lower()
    if not value:
        return None
    if value.isdigit():
        return int(value)
    return _NUMBER_WORDS.get(value)


def _extract_declared_subject_limit(prompt_text: str) -> Optional[int]:
    limits = [
        value
        for match in _DECLARED_SUBJECT_RE.finditer(prompt_text or "")
        for value in [_parse_number_token(match.group(1))]
        if value is not None
    ]
    return min(limits) if limits else None


def _implied_subject_floor_from_text(text: str) -> int:
    """Infer only explicit current-frame visible subject counts from prose.

    Persisted graph visibility is the source of truth for ordinary cast count.
    This text pass is deliberately narrow: it catches direct contradictions
    such as "three people" in a one-subject prompt, but it does not count
    hyphenated camera/transition adjectives such as "two-person supervision"
    or "two-shot". Those phrases often describe prior staging or variation
    intent, not the current visible cast contract.
    """
    lowered = (text or "").lower()
    if any(token in lowered for token in _EMPTY_TRANSITION_TOKENS):
        return 0

    counts: list[int] = []
    for regex in (_GROUP_COUNT_RE, _PEOPLE_COUNT_RE):
        for match in regex.finditer(lowered):
            value = _parse_number_token(match.group(1))
            if value is not None:
                counts.append(value)

    if counts:
        return max(counts)
    if any(token in lowered for token in _COLLECTIVE_VISIBLE_TOKENS):
        return 2
    return 0


def _extract_entering_cast_count(continuity_deltas: list[str]) -> int:
    count = 0
    for delta in continuity_deltas or []:
        lower = (delta or "").lower()
        if not lower.startswith("cast entering frame:"):
            continue
        members = [part.strip() for part in delta.split(":", 1)[1].split(",") if part.strip()]
        count = max(count, len(members))
    return count


@dataclass
class FramePromptEvidence:
    frame_id: str
    scene_id: str
    location_id: str
    subject_count: int
    visible_cast_ids: list[str]
    visible_prop_ids: list[str]
    current_beat: str
    video_optimized_prompt_block: str
    shot_description: str
    continuity_deltas: list[str]
    dialogue_turn_count: int
    staged_off_screen_count: int = 0


def _frame_beat_id(frame: FrameNode) -> str:
    return str(getattr(frame, "beat_id", "") or getattr(frame, "parent_beat_id", "") or getattr(frame, "scene_id", "") or "")


def _referenced_cast_ids_from_frame(frame: FrameNode) -> set[str]:
    """Cast ids staged out of the rendered shot.

    Covers both frame_role == "referenced" and position == "off_screen"
    (the engine/contract can stage cast off_screen for solos, OTS, and
    inserts). Mirrors the assembler-side filter (prompt_assembler/core.py)
    so SUBJECT COUNT evidence and prompt assembly agree (audit G11/G2).
    """
    referenced: set[str] = set()
    for item in getattr(frame, "cast_visible", []) or []:
        if isinstance(item, dict):
            cast_id = str(item.get("cast_id") or "")
            role = item.get("frame_role")
            position = item.get("position")
        else:
            cast_id = str(getattr(item, "cast_id", "") or "")
            role = getattr(item, "frame_role", None)
            position = getattr(item, "position", None)
        role_value = str(getattr(role, "value", role) or "").strip().lower()
        position_value = str(getattr(position, "value", position) or "").strip().lower()
        if cast_id and (role_value == "referenced" or position_value == "off_screen"):
            referenced.add(cast_id)
    return referenced


def _token_present(label: str, text: str) -> bool:
    """Token-boundary presence check — `cast_mei` must not be satisfied by
    `cast_meilin` appearing in the prompt text (audit G11)."""
    label = (label or "").strip().lower()
    if not label or not text:
        return False
    return bool(
        re.search(
            r"(?<![a-z0-9_])" + re.escape(label) + r"(?![a-z0-9_])",
            text.lower(),
        )
    )


def _visible_cast_ids_from_frame(graph: NarrativeGraph, frame: FrameNode) -> list[str]:
    prompt_node = (getattr(graph, "frame_prompt_nodes", {}) or {}).get(frame.frame_id)
    ids: list[str] = []
    if prompt_node is not None:
        ids.extend(prompt_node.visible_cast_ids or [])
    ids.extend(getattr(frame, "cast_ids", []) or [])
    ids.extend(
        str(getattr(item, "cast_id", "") or "")
        for item in getattr(frame, "cast_visible", []) or []
    )
    referenced = _referenced_cast_ids_from_frame(frame)
    known_cast = getattr(graph, "cast", {}) or {}
    return list(dict.fromkeys(
        cast_id
        for cast_id in ids
        if cast_id and cast_id in known_cast and cast_id not in referenced
    ))


def _visible_prop_ids_from_frame(graph: NarrativeGraph, frame: FrameNode) -> list[str]:
    prompt_node = (getattr(graph, "frame_prompt_nodes", {}) or {}).get(frame.frame_id)
    ids: list[str] = []
    if prompt_node is not None:
        ids.extend(prompt_node.visible_prop_ids or [])
    ids.extend(getattr(frame, "prop_ids", []) or [])
    ids.extend(
        str(getattr(item, "prop_id", "") or "")
        for item in getattr(frame, "prop_visible", []) or []
    )
    return list(dict.fromkeys(prop_id for prop_id in ids if prop_id))


def _build_frame_prompt_evidence(graph: NarrativeGraph, frame_id: str) -> FramePromptEvidence:
    frame = graph.frames[frame_id]
    previous_frame = None
    next_frame = None
    order = list(getattr(graph, "frame_order", []) or [])
    if frame_id in order:
        idx = order.index(frame_id)
        if idx > 0:
            previous_frame = graph.frames.get(order[idx - 1])
        if idx + 1 < len(order):
            next_frame = graph.frames.get(order[idx + 1])

    continuity_deltas: list[str] = []
    if previous_frame is not None:
        continuity_deltas.append("Previous frame: " + (
            getattr(previous_frame, "shot_description", "")
            or getattr(previous_frame, "background_visual_description", "")
            or previous_frame.frame_id
        ))
    if next_frame is not None:
        continuity_deltas.append("Next frame: " + (
            getattr(next_frame, "shot_description", "")
            or getattr(next_frame, "background_visual_description", "")
            or next_frame.frame_id
        ))

    visible_cast_ids = _visible_cast_ids_from_frame(graph, frame)
    staged_off_screen = _referenced_cast_ids_from_frame(frame)
    return FramePromptEvidence(
        frame_id=frame_id,
        scene_id=_frame_beat_id(frame),
        location_id=str(getattr(frame, "location_id", "") or ""),
        subject_count=len(visible_cast_ids),
        visible_cast_ids=visible_cast_ids,
        visible_prop_ids=_visible_prop_ids_from_frame(graph, frame),
        current_beat=getattr(frame, "shot_description", "") or getattr(frame, "narrative_beat", "") or getattr(frame, "source_text", ""),
        video_optimized_prompt_block=getattr(frame, "video_optimized_prompt_block", ""),
        shot_description=getattr(frame, "shot_description", ""),
        continuity_deltas=continuity_deltas,
        dialogue_turn_count=len(getattr(frame, "dialogue", []) or []),
        staged_off_screen_count=len(staged_off_screen),
    )


def _subject_visibility_evidence(frame_prompt: FramePromptEvidence) -> str:
    """Return only current-frame text that can legitimately imply visible subjects.

    We intentionally exclude previous/next beat prose and generic continuity
    deltas because they often mention off-screen or adjacent-frame cast, which
    produces false positives on otherwise-correct single-subject prompts.
    """
    parts: list[str] = []
    for part in (
        frame_prompt.current_beat,
        frame_prompt.video_optimized_prompt_block,
        frame_prompt.shot_description,
    ):
        if part:
            parts.append(part)

    entering_count = _extract_entering_cast_count(frame_prompt.continuity_deltas)
    if entering_count > 0:
        parts.append(f"Cast entering frame count: {entering_count}")
    return "\n".join(parts)


# ─── PromptPairValidator ──────────────────────────────────────────────────────

class PromptPairValidator:
    """Validates consistency between an image prompt dict and a video prompt dict.

    Both dicts are produced by prompt_assembler for the same FrameNode and must
    be internally consistent. This validator detects drift introduced by separate
    assembly paths or assembly order bugs.

    Usage::

        validator = PromptPairValidator()
        issues = validator.validate(image_prompt, video_prompt, frame_prompt)
        errors = [i for i in issues if i.severity == IssueSeverity.ERROR]
    """

    def validate(
        self,
        image_prompt: dict,
        video_prompt: dict,
        frame_prompt: FramePromptEvidence,
    ) -> list[PromptPairIssue]:
        """Run all five prompt-pair checks and return aggregated issues.

        Args:
            image_prompt: Dict from assemble_image_prompt for a frame.
            video_prompt: Dict from assemble_video_prompt for the same frame.
            frame_prompt: Direct FrameNode evidence for the same frame.

        Returns:
            List of PromptPairIssue objects, ordered by check category.
        """
        issues: list[PromptPairIssue] = []
        issues.extend(self._check_continuity_parity(image_prompt, video_prompt, frame_prompt))
        issues.extend(self._check_dialogue_fit_consistency(image_prompt, video_prompt, frame_prompt))
        issues.extend(self._check_reference_list_parity(image_prompt, video_prompt, frame_prompt))
        issues.extend(self._check_restaging_guard(image_prompt, video_prompt))
        issues.extend(self._check_subject_count_consistency(image_prompt, video_prompt, frame_prompt))
        return issues

    # ── b. CONTINUITY_PARITY ───────────────────────────────────────────────

    def _check_continuity_parity(
        self,
        image_prompt: dict,
        video_prompt: dict,
        frame_prompt: FramePromptEvidence,
    ) -> list[PromptPairIssue]:
        """b. Key metadata fields must be identical across both prompts and FrameNode evidence.

        Checks:
          - frame_id and scene_id match across all three objects
          - dialogue_coverage_roles match exactly (compression must not alter them)
          - directing dict present in both or neither
          - Focal cast names (up to subject_count) appear in video prompt text
          - Location label appears in image prompt text
        """
        issues: list[PromptPairIssue] = []
        frame_id = frame_prompt.frame_id

        # frame_id and scene_id must be identical across all three sources
        for field_name in ("frame_id", "scene_id"):
            img_val = image_prompt.get(field_name)
            vid_val = video_prompt.get(field_name)
            sp_val = getattr(frame_prompt, field_name, None)
            vals = {v for v in (img_val, vid_val, sp_val) if v is not None}
            if len(vals) > 1:
                issues.append(PromptPairIssue(
                    category=PromptPairCategory.CONTINUITY_PARITY,
                    frame_id=frame_id,
                    severity=IssueSeverity.ERROR,
                    description=(
                        f"{field_name} mismatch: image={img_val!r}, "
                        f"video={vid_val!r}, frame={sp_val!r}"
                    ),
                    suggested_fix=(
                        "All three objects must reference the same frame. "
                        "Pass the same FrameNode frame_id to assemble_image_prompt "
                        "and assemble_video_prompt."
                    ),
                ))

        # dialogue_coverage_roles (coverage role strings) and
        # dialogue_coverage_ids (dialogue text coordinates) must each match
        # exactly between both prompts.
        for key, derivation in (
            ("dialogue_coverage_roles", "dialogue coverage role"),
            ("dialogue_coverage_ids", "FrameNode dialogue text_coordinate"),
        ):
            img_vals = sorted(image_prompt.get(key) or [])
            vid_vals = sorted(video_prompt.get(key) or [])
            if img_vals != vid_vals:
                issues.append(PromptPairIssue(
                    category=PromptPairCategory.CONTINUITY_PARITY,
                    frame_id=frame_id,
                    severity=IssueSeverity.ERROR,
                    description=(
                        f"{key} mismatch: "
                        f"image={img_vals} vs video={vid_vals}"
                    ),
                    suggested_fix=(
                        f"Both assemblers must derive {key} from the same "
                        f"{derivation} fields."
                    ),
                ))

        # directing dict must be present in both or absent in both
        img_has_directing = bool(image_prompt.get("directing"))
        vid_has_directing = bool(video_prompt.get("directing"))
        if img_has_directing != vid_has_directing:
            issues.append(PromptPairIssue(
                category=PromptPairCategory.CONTINUITY_PARITY,
                frame_id=frame_id,
                severity=IssueSeverity.WARNING,
                description=(
                    f"directing dict present in one prompt but not the other "
                    f"(image={img_has_directing}, video={vid_has_directing})"
                ),
                suggested_fix=(
                    "Both assemblers must populate directing from the same "
                    "FrameNode shot_description prose."
                ),
            ))

        # Focal cast (first subject_count visible cast ids) must
        # survive final video prompt assembly and appear in the video prompt text.
        vid_text = video_prompt.get("prompt", "")
        cast_labels = list(frame_prompt.visible_cast_ids)
        focal_count = min(frame_prompt.subject_count, len(cast_labels))
        for label in cast_labels[:focal_count]:
            if label and vid_text and not _token_present(label, vid_text):
                issues.append(PromptPairIssue(
                    category=PromptPairCategory.CONTINUITY_PARITY,
                    frame_id=frame_id,
                    severity=IssueSeverity.WARNING,
                    description=(
                        f"Focal cast '{label}' is missing from video prompt text "
                        "(likely omitted during video prompt assembly)"
                    ),
                    suggested_fix=(
                        f"Preserve the cast invariant for '{label}' in the final video "
                        "prompt. Focal subjects must survive prompt assembly."
                    ),
                ))

        # Location label must appear in either the lean image prompt or the
        # prompt-sheet-nodes payload that carries entity/location state.
        img_text = " ".join(
            str(image_prompt.get(key) or "")
            for key in ("prompt", "prompt_sheet_nodes_text")
        )
        loc_label = frame_prompt.location_id
        if loc_label and img_text and loc_label.lower() not in img_text.lower():
            issues.append(PromptPairIssue(
                category=PromptPairCategory.CONTINUITY_PARITY,
                frame_id=frame_id,
                severity=IssueSeverity.WARNING,
                description=f"Location '{loc_label}' from FrameNode not found in image prompt text",
                suggested_fix=(
                    "Check assemble_image_prompt. Location id should be present "
                    "in the image prompt or prompt_sheet_nodes_text."
                ),
            ))

        return issues

    # ── c. DIALOGUE_FIT_CONSISTENCY ────────────────────────────────────────

    def _check_dialogue_fit_consistency(
        self,
        image_prompt: dict,
        video_prompt: dict,
        frame_prompt: FramePromptEvidence,
    ) -> list[PromptPairIssue]:
        """c. Dialogue span coverage must be coherent between image and video prompts.

        Rules when dialogue_present=True:
          - video dialogue_line must be non-empty
          - video dialogue_fit_status must be "fits" or "overflows"
          - video dialogue_turn_count must equal FrameNode dialogue turn count
          - image prompt text must not contain subtitle/caption markers
        Rules when dialogue_present=False:
          - video dialogue_fit_status must be "no_dialogue"
          - video dialogue_line must be absent/None
        """
        issues: list[PromptPairIssue] = []
        frame_id = frame_prompt.frame_id

        img_dlg = image_prompt.get("dialogue_present", False)
        vid_dlg = video_prompt.get("dialogue_present", False)

        if img_dlg != vid_dlg:
            issues.append(PromptPairIssue(
                category=PromptPairCategory.DIALOGUE_FIT_CONSISTENCY,
                frame_id=frame_id,
                severity=IssueSeverity.ERROR,
                description=(
                    f"dialogue_present mismatch: "
                    f"image={img_dlg}, video={vid_dlg}"
                ),
                suggested_fix=(
                    "Both assemblers read dialogue_present from the same FrameNode. "
                    "Re-run both from the same FrameNode."
                ),
            ))
            # Cannot make further reliable checks without agreement on dialogue presence
            return issues

        fit_status = video_prompt.get("dialogue_fit_status", "")

        if img_dlg:
            # video must have a dialogue_line
            if not video_prompt.get("dialogue_line"):
                issues.append(PromptPairIssue(
                    category=PromptPairCategory.DIALOGUE_FIT_CONSISTENCY,
                    frame_id=frame_id,
                    severity=IssueSeverity.ERROR,
                    description=(
                        "dialogue_present=True but video prompt dialogue_line is empty/None"
                    ),
                    suggested_fix=(
                        "assemble_video_prompt must populate dialogue_line from "
                        "FrameNode dialogue turns."
                    ),
                ))

            # fit_status must reflect spoken dialogue, not silence
            if fit_status == "no_dialogue":
                issues.append(PromptPairIssue(
                    category=PromptPairCategory.DIALOGUE_FIT_CONSISTENCY,
                    frame_id=frame_id,
                    severity=IssueSeverity.ERROR,
                    description=(
                        f"dialogue_present=True but video dialogue_fit_status={fit_status!r}"
                    ),
                    suggested_fix=(
                        "dialogue_fit_status must reflect spoken dialogue when dialogue "
                        "is present. 'no_dialogue' is only valid for silent frames."
                    ),
                ))
            elif fit_status not in _VALID_FIT_STATUSES:
                issues.append(PromptPairIssue(
                    category=PromptPairCategory.DIALOGUE_FIT_CONSISTENCY,
                    frame_id=frame_id,
                    severity=IssueSeverity.WARNING,
                    description=f"Unrecognised dialogue_fit_status value: {fit_status!r}",
                    suggested_fix=(
                        f"Expected one of: {sorted(_VALID_FIT_STATUSES)}"
                    ),
                ))

            # dialogue_turn_count must equal FrameNode dialogue turn count.
            expected_turns = frame_prompt.dialogue_turn_count
            actual_turns = video_prompt.get("dialogue_turn_count", 0)
            if actual_turns != expected_turns:
                issues.append(PromptPairIssue(
                    category=PromptPairCategory.DIALOGUE_FIT_CONSISTENCY,
                    frame_id=frame_id,
                    severity=IssueSeverity.WARNING,
                    description=(
                        f"dialogue_turn_count mismatch: video prompt has {actual_turns} "
                        f"but FrameNode has {expected_turns} dialogue turn(s)"
                    ),
                    suggested_fix=(
                        "video prompt dialogue_turn_count must equal "
                        "len(FrameNode.dialogue). Re-assemble from the current FrameNode."
                    ),
                ))
        else:
            # Silent frame: fit_status must be "no_dialogue"
            if fit_status and fit_status != "no_dialogue":
                issues.append(PromptPairIssue(
                    category=PromptPairCategory.DIALOGUE_FIT_CONSISTENCY,
                    frame_id=frame_id,
                    severity=IssueSeverity.WARNING,
                    description=(
                        f"dialogue_present=False but video dialogue_fit_status={fit_status!r}"
                    ),
                    suggested_fix=(
                        "Set dialogue_fit_status='no_dialogue' for silent frames."
                    ),
                ))

            # dialogue_line must be absent/None
            if video_prompt.get("dialogue_line"):
                issues.append(PromptPairIssue(
                    category=PromptPairCategory.DIALOGUE_FIT_CONSISTENCY,
                    frame_id=frame_id,
                    severity=IssueSeverity.WARNING,
                    description=(
                        f"dialogue_present=False but video dialogue_line is set: "
                        f"{video_prompt['dialogue_line']!r}"
                    ),
                    suggested_fix=(
                        "Clear dialogue_line when the frame has no dialogue coverage."
                    ),
                ))

        return issues

    # ── d. REFERENCE_LIST_PARITY ───────────────────────────────────────────

    def _check_reference_list_parity(
        self,
        image_prompt: dict,
        video_prompt: dict,
        frame_prompt: FramePromptEvidence,
    ) -> list[PromptPairIssue]:
        """d. Image ref list must be coherent with FrameNode; video input must match image out.

        Checks:
          - image ref_images is non-empty
          - ref_images count does not exceed documented maximum (14)
          - visible cast is validated by structured prompt evidence; base cast
            composites are cast-bible source assets, not mandatory frame refs
          - video input_image_path filename matches image out_path filename
        """
        issues: list[PromptPairIssue] = []
        frame_id = frame_prompt.frame_id

        ref_images: list[str] = image_prompt.get("ref_images") or []
        visible_cast = frame_prompt.visible_cast_ids or []

        # ref_images must not be empty
        if not ref_images:
            issues.append(PromptPairIssue(
                category=PromptPairCategory.REFERENCE_LIST_PARITY,
                frame_id=frame_id,
                severity=IssueSeverity.WARNING,
                description="Image prompt ref_images is empty — no reference images will be sent",
                suggested_fix=(
                    "Prompt assembly should return at least one frame-owned cast media, "
                    "location primary, or prop reference image when assets exist on disk."
                ),
            ))

        # ref_images must not exceed the documented cap
        if len(ref_images) > _MAX_REF_IMAGES:
            issues.append(PromptPairIssue(
                category=PromptPairCategory.REFERENCE_LIST_PARITY,
                frame_id=frame_id,
                severity=IssueSeverity.WARNING,
                description=(
                    f"Image prompt ref_images has {len(ref_images)} entries "
                    f"(documented max is {_MAX_REF_IMAGES})"
                ),
                suggested_fix=(
                    "The resolve_ref_images cap may be bypassed. "
                    "Verify the cap logic is applying correctly."
                ),
            ))

        # video input_image_path filename must match image out_path filename
        img_out = (image_prompt.get("out_path") or "").strip()
        vid_input = (video_prompt.get("input_image_path") or "").strip()
        if img_out and vid_input:
            if Path(img_out).name != Path(vid_input).name:
                issues.append(PromptPairIssue(
                    category=PromptPairCategory.REFERENCE_LIST_PARITY,
                    frame_id=frame_id,
                    severity=IssueSeverity.ERROR,
                    description=(
                        f"Video input_image_path filename {Path(vid_input).name!r} does not "
                        f"match image out_path filename {Path(img_out).name!r}"
                    ),
                    suggested_fix=(
                        "assemble_video_prompt must set input_image_path to the composed "
                        "image file declared in image_prompt['out_path']."
                    ),
                ))

        return issues

    # ── e. RESTAGING_GUARD ─────────────────────────────────────────────────

    def _check_restaging_guard(
        self, image_prompt: dict, video_prompt: dict
    ) -> list[PromptPairIssue]:
        """e. Video prompt must contain "Do not restage" for guarded dialogue roles.

        Roles requiring an explicit restaging prohibition in the video prompt:
          - listener_reaction — tiny eye shifts, breath, and posture only
          - speaker_sync      — expression & breath only; preserve staging
          - bridge_coverage   — stitch exchange with minimal variation

        Without this guard the video model may spontaneously re-choreograph the
        scene, destroying eyeline locks and cast geography established by image gen.
        """
        issues: list[PromptPairIssue] = []
        frame_id = _frame_id_from_prompts(image_prompt, video_prompt)

        roles: list[str] = video_prompt.get("dialogue_coverage_roles") or []
        guarded = [r for r in roles if r in _RESTAGING_GUARD_ROLES]

        if not guarded:
            return []

        vid_text = video_prompt.get("prompt", "")
        if not _has_restaging_guard(vid_text):
            issues.append(PromptPairIssue(
                category=PromptPairCategory.RESTAGING_GUARD,
                frame_id=frame_id,
                severity=IssueSeverity.ERROR,
                description=(
                    f"Video prompt for dialogue role(s) {guarded} is missing "
                    "required 'Do not restage' guard language"
                ),
                suggested_fix=(
                    "Add an explicit restaging prohibition to the video prompt.\n"
                    "  listener_reaction / speaker_sync: "
                    "'Do not restage the room — tiny eye shifts, breath, and posture only.'\n"
                    "  bridge_coverage: "
                    "'Do not restage the room — stitch exchange with minimal variation; "
                    "one axis may change.'"
                ),
            ))

        return issues

    def _check_subject_count_consistency(
        self,
        image_prompt: dict,
        video_prompt: dict,
        frame_prompt: FramePromptEvidence,
    ) -> list[PromptPairIssue]:
        """f. Visible-subject declarations must agree with described visible activity.

        Catches cases where the prompt text describes a visible group or character
        action but FrameNode prompt sections still declare zero subjects.
        """
        issues: list[PromptPairIssue] = []
        frame_id = frame_prompt.frame_id
        image_text = image_prompt.get("prompt", "")
        video_text = video_prompt.get("prompt", "")
        joined_prompt_text = _subject_visibility_evidence(frame_prompt)

        implied_floor = max(
            len(frame_prompt.visible_cast_ids or []),
            _implied_subject_floor_from_text(joined_prompt_text),
            _extract_entering_cast_count(frame_prompt.continuity_deltas),
        )
        if implied_floor <= 0:
            return issues

        declared_limits = [
            limit
            for limit in (
                frame_prompt.subject_count,
                _extract_declared_subject_limit(image_text),
                _extract_declared_subject_limit(video_text),
            )
            if limit is not None
        ]
        declared_limit = min(declared_limits) if declared_limits else None
        if declared_limit is None or declared_limit >= implied_floor:
            return issues

        # Explicit staging outranks prose. When cast are deliberately staged
        # out of the shot (position off_screen / frame_role referenced), the
        # frame prose (shot_description grouping, action summary) often still
        # describes the full ensemble; the assembled prompt already carries an
        # explicit "Deliberately OUT of this shot (do NOT render)" directive,
        # so a prose-implied floor within the staged-out headroom is advisory,
        # not a hard contradiction.
        graph_floor = max(
            len(frame_prompt.visible_cast_ids or []),
            _extract_entering_cast_count(frame_prompt.continuity_deltas),
        )
        severity = IssueSeverity.ERROR
        if (
            frame_prompt.staged_off_screen_count > 0
            and declared_limit >= graph_floor
            and implied_floor <= declared_limit + frame_prompt.staged_off_screen_count
        ):
            severity = IssueSeverity.WARNING

        issues.append(PromptPairIssue(
            category=PromptPairCategory.SUBJECT_COUNT_CONSISTENCY,
            frame_id=frame_id,
            severity=severity,
            description=(
                f"Visible-subject contradiction: prompt text implies at least {implied_floor} visible "
                f"subject(s) but declared limit is {declared_limit}"
            ),
            suggested_fix=(
                "Rebuild the FrameNode prompt sections so SUBJECT COUNT and NEGATIVE CONSTRAINTS "
                "match the described visible cast activity. Empty-room and pure-transition beats must "
                "say so explicitly."
            ),
        ))
        return issues


# ─── Convenience Function ─────────────────────────────────────────────────────

def validate_all_prompt_pairs(
    graph: NarrativeGraph,
    image_prompts: dict[str, dict],
    video_prompts: dict[str, dict],
) -> list[PromptPairIssue]:
    """Run PromptPairValidator across all frames that have both prompt dicts.

    Iterates over every frame_id present in both *image_prompts* and
    *video_prompts* (in graph sequence order), builds direct FrameNode evidence for each,
    and collects all issues.

    Frames present in only one of the two dicts are silently skipped.
    If direct FrameNode evidence cannot be built for a frame, a CONTINUITY_PARITY ERROR is
    emitted for that frame and iteration continues.

    Args:
        graph:         Fully enriched NarrativeGraph (after Haiku enrichment).
        image_prompts: Mapping of frame_id → image prompt dict.
        video_prompts: Mapping of frame_id → video prompt dict.

    Returns:
        Flat list of PromptPairIssue objects across all validated frames,
        ordered by graph sequence then check category.
    """
    validator = PromptPairValidator()
    all_issues: list[PromptPairIssue] = []

    common_ids = set(image_prompts) & set(video_prompts)
    if not common_ids:
        return []

    # Process in graph sequence order for deterministic output
    if graph.frame_order:
        ordered_ids = [fid for fid in graph.frame_order if fid in common_ids]
    else:
        ordered_ids = sorted(common_ids)

    for frame_id in ordered_ids:
        if frame_id not in graph.frames:
            continue

        try:
            frame_prompt = _build_frame_prompt_evidence(graph, frame_id)
        except Exception as exc:  # noqa: bare-except-ok — surfaced as an ERROR issue below
            all_issues.append(PromptPairIssue(
                category=PromptPairCategory.CONTINUITY_PARITY,
                frame_id=frame_id,
                severity=IssueSeverity.ERROR,
                description=f"Could not build FrameNode prompt evidence: {exc}",
                suggested_fix=(
                    "Ensure the graph has a valid FrameNode and referenced prompt nodes. "
                    "Run the continuity validator first."
                ),
            ))
            continue

        all_issues.extend(
            validator.validate(image_prompts[frame_id], video_prompts[frame_id], frame_prompt)
        )

    return all_issues


# ─── CLI ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate image/video prompt pair consistency across all frames.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--project-dir",
        required=True,
        metavar="DIR",
        help="Project directory (must contain graph/narrative_graph.json and assembled prompts)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any WARNING issues exist (default: only ERRORs cause non-zero exit)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Output issues as a JSON array",
    )
    args = parser.parse_args()

    from pipeline.graph.store import GraphStore

    project_dir = Path(args.project_dir)
    store = GraphStore(project_dir)

    try:
        graph = store.load()
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)

    # Load pre-assembled prompt JSON files written by prompt_assembler
    frames_dir = project_dir / "frames" / "prompts"
    video_dir = project_dir / "video" / "prompts"
    image_prompts: dict[str, dict] = {}
    video_prompts: dict[str, dict] = {}

    for frame_id in (graph.frame_order or list(graph.frames)):
        img_path = frames_dir / f"{frame_id}_image.json"
        vid_path = video_dir / f"{frame_id}_video.json"
        if img_path.exists():
            with img_path.open() as fh:
                image_prompts[frame_id] = json.load(fh)
        if vid_path.exists():
            with vid_path.open() as fh:
                video_prompts[frame_id] = json.load(fh)

    if not image_prompts and not video_prompts:
        print(
            "No assembled prompt files found. Run the prompt assembler first.",
            file=sys.stderr,
        )
        sys.exit(2)

    issues = validate_all_prompt_pairs(graph, image_prompts, video_prompts)
    errors = [i for i in issues if i.severity == IssueSeverity.ERROR]
    warns  = [i for i in issues if i.severity == IssueSeverity.WARNING]

    if args.json_output:
        print(json.dumps([i.to_dict() for i in issues], indent=2))
    else:
        if not issues:
            print("[OK] No prompt pair issues found.")
        else:
            col_w = 30
            for issue in issues:
                tag  = "ERROR" if issue.severity == IssueSeverity.ERROR else " WARN"
                print(
                    f"[{tag}] {issue.frame_id:>8} | "
                    f"{issue.category.value:<{col_w}} | "
                    f"{issue.description}"
                )

        print(
            f"\nSummary: {len(errors)} error(s), {len(warns)} warning(s) "
            f"-- {len(issues)} total"
        )

    if errors:
        sys.exit(1)
    if args.strict and warns:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
