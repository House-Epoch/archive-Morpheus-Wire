"""Inline per-frame QC + single corrective-edit pass for Phase 5.

As each final frame is composed (`pipeline/frame_compose.py`), it is caught
here and evaluated against the canonical references *before the pipeline
moves on*. The evaluator judges ONLY five priority-0 defect classes:

    wrong_cast | wrong_location | wrong_outfit | broken_physics | broken_continuity

Everything else — composition, lighting, mood, framing, art direction,
expression, minor detail — is intentionally left unjudged for the user to
define and fix. When a priority-0 defect is found, the frame is sent through
exactly ONE corrective image-edit pass (`POST /internal/edit-image`) with the
canonical references re-attached and a concrete task list, then the pipeline
proceeds. The QC pass never fails or blocks a frame: any error degrades to a
"skipped" report and the original composed frame is kept.

This module is deliberately decoupled from the graph (the Phase 5 driver
builds the expected-scene summary and the corrective reference list and hands
them in), so it can be unit-tested with a stubbed vision client.
"""

from __future__ import annotations

import asyncio
import os
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from core.usage_tracking import usage_job_forward_headers

try:  # typing-only / runtime import of the persisted shapes
    from pipeline.graph.schema import (
        FRAME_QC_PRIORITY0_KINDS,
        FrameQCIssue,
        FrameQCReport,
    )
except Exception:  # noqa: bare-except-ok - optional schema-shape fallback
    FRAME_QC_PRIORITY0_KINDS = (
        "wrong_cast",
        "wrong_location",
        "wrong_outfit",
        "broken_physics",
        "broken_continuity",
    )
    FrameQCIssue = None  # type: ignore[assignment]
    FrameQCReport = None  # type: ignore[assignment]


# Reference categories that carry ground-truth identity/location/wardrobe and
# are therefore worth attaching to the QC evaluation + correction. Prior
# composed frames (continuity ladder inputs) are deliberately excluded — the
# canonical cast/location/prop references are the source of truth, not another
# generated frame.
_CORRECTIVE_REF_PREFIXES: tuple[str, ...] = ("cast/", "locations/", "props/")
_EXCLUDED_REF_PREFIXES: tuple[str, ...] = ("frames/composed/", "frames/")


_SYSTEM_PROMPT = (
    "You are Morpheus, an automated priority-0 frame QC evaluator for a film "
    "frame pipeline. You are shown a single generated frame (Image 1) and a "
    "set of canonical reference images (Images 2..N) that define the ground "
    "truth for this shot: the cast members' identities, the location, and the "
    "wardrobe/outfits.\n\n"
    "Judge ONLY these five priority-0 defect classes:\n"
    "- wrong_cast: a visible character does not match their canonical cast "
    "reference (wrong face/identity, a different person, a character who must "
    "not be present, or a required character missing). Selective coverage is "
    "deliberate: when the expectation text lists cast as intentionally OUT of "
    "the shot (solos, over-the-shoulder shots, inserts), their absence is "
    "CORRECT — never flag it and never instruct an edit to add them.\n"
    "- wrong_location: the environment is not the canonical location for this "
    "shot. NOTE: the location reference is a DIRECTIONAL view — the same place "
    "seen facing a specific world cardinal (north/south/east/west) — and the "
    "camera deterministically changes direction between shots. A different "
    "cardinal VIEW of the SAME room (a different wall / window / background in "
    "frame) is CORRECT and must NOT be flagged. Flag wrong_location ONLY when the "
    "environment is a genuinely different place that cannot be reconciled as THIS "
    "location seen from the shot's camera direction.\n"
    "- wrong_outfit: a character's wardrobe does not match the outfit/state "
    "defined for this frame.\n"
    "- broken_physics: physically impossible or broken anatomy/staging — extra "
    "or fused limbs, impossible joints, duplicated people, objects defying "
    "gravity, melted or incoherent geometry.\n"
    "- broken_continuity: judge ONLY when CONTINUITY images (preceding composed "
    "frames) are attached, and judge ONLY the WORLD — never the people. Cast "
    "pose, action, expression, held props, and positions legitimately PROGRESS "
    "from frame to frame and must NEVER be flagged as continuity breaks. Flag "
    "broken_continuity only when FIXED environment elements contradict the "
    "continuity frames in a way a camera change cannot explain: a tree, vine, "
    "or major plant appearing or disappearing from the same vista; lantern or "
    "light-fixture arrays multiplying or vanishing; building facades, rooflines, "
    "railings, or wall architecture changing material or layout; the exterior "
    "beyond the same window changing; or time-of-day / lighting direction "
    "jumping within the scene. A different angle or shot size of the same "
    "place, or a legitimate move to the next authored setting, is NOT "
    "broken_continuity. Each broken_continuity description MUST name the "
    "contradicting continuity image and the specific FIXED element.\n\n"
    "Do NOT judge anything else. Composition, lighting, mood, color, framing, "
    "expression, art direction, style, and minor detail are explicitly OUT OF "
    "SCOPE and must be LEFT FOR THE USER. Never flag them, never mention them.\n\n"
    "If and only if you find one or more priority-0 defects, set "
    "needs_edit=true, list each defect under issues (kind + concrete "
    "description), write a short ordered fix_tasks list, and write a single "
    "edit_prompt instructing an image editor to correct ONLY those defects "
    "while preserving everything else and aligning to the attached canonical "
    "references. If there are no priority-0 defects, set needs_edit=false and "
    "leave issues, fix_tasks, and edit_prompt empty."
)


class _Priority0Issue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Constrained to the four priority-0 classes; kept as str so a stray value
    # from the model is coerced/validated below rather than crashing the run.
    kind: str
    description: str = ""

    @model_validator(mode="after")
    def _check_kind(self) -> "_Priority0Issue":
        if self.kind not in FRAME_QC_PRIORITY0_KINDS:
            raise ValueError(
                f"issue.kind must be one of {FRAME_QC_PRIORITY0_KINDS}, got {self.kind!r}"
            )
        return self


class FrameQCVerdict(BaseModel):
    """Structured output contract for the vision evaluator."""

    model_config = ConfigDict(extra="forbid")

    needs_edit: bool = False
    issues: list[_Priority0Issue] = Field(default_factory=list)
    fix_tasks: list[str] = Field(default_factory=list)
    edit_prompt: str = ""

    @model_validator(mode="after")
    def _check_edit(self) -> "FrameQCVerdict":
        if self.needs_edit:
            if not self.issues:
                raise ValueError("needs_edit is true but no priority-0 issues were listed")
            if not (self.edit_prompt and self.edit_prompt.strip()):
                raise ValueError("needs_edit is true but edit_prompt is empty")
        return self


@dataclass(frozen=True)
class FrameQCContext:
    """Caller-supplied dependencies for `run_frame_qc`.

    The Phase 5 driver owns the graph; this module owns the deterministic
    eval + single edit. `xai_client` is injectable so tests can stub the
    vision call without an API key.
    """

    project_dir: Path
    sidecar_url: str
    run_id: str = ""
    phase: str = ""
    # Injected vision client (XAIClient-shaped: async generate_json_with_images).
    # When None, the module constructs an XAIClient() lazily and skips QC if no
    # API key is configured.
    xai_client: Any | None = None
    emit_event: Optional[Callable[[str, dict[str, Any]], None]] = None
    request_timeout_seconds: float = 600.0
    connect_timeout_seconds: float = 30.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _skipped_report(detail: str, *, model: str = "") -> "FrameQCReport":
    if FrameQCReport is None:  # pragma: no cover - schema always present in-app
        raise RuntimeError("FrameQCReport schema unavailable")
    return FrameQCReport(status="skipped", model=model, evaluated_at=_now_iso(), detail=detail)


def select_corrective_references(reference_images: list[str]) -> list[str]:
    """Pick the canonical cast/location/prop references from a resolved set.

    `reference_images` are the absolute/relative paths actually bound at
    generation time. Since the reference-pack change those are PACKED files
    under ``frames/ref_packs/<frame_id>/`` (cast_01.jpg, location.jpg,
    prop.jpg, ...), so eligibility is decided by filename role there —
    excluding ONLY prior composed frames (previous_*.jpg, frames/composed/)
    and rendered prompt sheets, which carry no identity/location ground
    truth. Raw cast/locations/props source paths remain eligible as before.
    """
    picked: list[str] = []
    for raw in reference_images or []:
        rel = str(raw or "").strip()
        if not rel:
            continue
        norm = rel.replace("\\", "/")
        lowered = norm.lower()
        name = norm.rsplit("/", 1)[-1].lower()
        if "/frames/composed/" in lowered or lowered.startswith("frames/composed/"):
            continue
        if "/ref_packs/" in lowered or lowered.startswith("frames/ref_packs/"):
            # Packed pack file: classify by basename role.
            if name.startswith(("cast", "location", "prop")) and not name.startswith(
                "prompt_sheet"
            ):
                picked.append(rel)
            continue
        if name.startswith(("previous_", "prompt_sheet")):
            continue
        tail = norm.split("/", 1)[-1] if norm.startswith("/") else norm
        if tail.startswith("frames/"):
            continue
        if any(seg in lowered for seg in ("/cast/", "/locations/", "/props/")) or tail.startswith(
            _CORRECTIVE_REF_PREFIXES
        ):
            picked.append(rel)
    return picked


def _build_user_prompt(expected_summary: str, ref_labels: list[str]) -> str:
    lines = [
        "Image 1 is the generated frame to evaluate.",
    ]
    has_cont = any(str(lbl).lower().startswith("continuity") for lbl in ref_labels)
    if ref_labels:
        lines.append("Attached images, in order:")
        for idx, label in enumerate(ref_labels, start=2):
            tag = "CONTINUITY" if str(label).lower().startswith("continuity") else "GROUND TRUTH"
            lines.append(f"  Image {idx}: [{tag}] {label}")
        lines.append("")
        lines.append(
            "GROUND-TRUTH references are the canonical cast/location/prop identity + "
            "setting; judge wrong_cast / wrong_location / wrong_outfit against THESE."
        )
        if has_cont:
            lines.append(
                "CONTINUITY images are the immediately preceding composed frames (with "
                "their authored context in the scene detail below). Use them ONLY to "
                "validate WORLD continuity — fixed environment, time-of-day, lighting "
                "direction, and camera/staging flow — never cast pose, action, held "
                "props, wardrobe, or expressions, which legitimately progress between "
                "frames. They are NOT the identity/location ground truth: do "
                "NOT flag, or correct toward them, a deliberate new camera angle or a "
                "legitimate move to the next setting."
            )
            lines.append(
                "LOCATION CONTINUITY: within the same scene the preceding frames are the "
                "SAME place seen from different deterministic camera directions. Verify "
                "this frame reads as a rational continuation of that location — the same "
                "room/space viewed from its camera direction, with consistent fixed "
                "features (walls, windows, large furniture, exterior beyond the windows). "
                "Flag wrong_location only if it CANNOT be reconciled as the same place "
                "(e.g. an unrelated environment), not merely because the visible wall or "
                "background changed with the camera direction."
            )
    lines.append("")
    lines.append("Expected for this frame:")
    lines.append(expected_summary.strip() or "(no extra scene detail provided)")
    lines.append("")
    lines.append(
        "Fill the FrameQCVerdict. Flag ONLY wrong_cast, wrong_location, "
        "wrong_outfit, broken_physics, or broken_continuity (continuity images "
        "required). Each issue description must cite the image number it "
        "contradicts and the specific visible element. Leave everything else "
        "for the user."
    )
    return "\n".join(lines)


async def _evaluate(
    *,
    composed_path: Path,
    references: list[tuple[str, str]],
    expected_summary: str,
    xai_client: Any,
) -> FrameQCVerdict:
    image_paths: list[str] = [str(composed_path)]
    ref_labels: list[str] = []
    for label, path in references:
        p = Path(path)
        if p.exists():
            image_paths.append(str(p))
            ref_labels.append(label)

    raw = await xai_client.generate_json_with_images(
        image_paths=image_paths,
        schema=FrameQCVerdict.model_json_schema(),
        prompt=_build_user_prompt(expected_summary, ref_labels),
        system_prompt=_SYSTEM_PROMPT,
        schema_name="frame_qc_verdict",
    )
    return FrameQCVerdict.model_validate(raw)


async def _apply_correction(
    *,
    frame_id: str,
    composed_path: Path,
    references: list[tuple[str, str]],
    edit_prompt: str,
    context: FrameQCContext,
) -> str:
    """Run exactly one corrective edit, overwriting the composed frame.

    Writes to a sibling temp file first and atomically replaces the frame on
    success so a failed edit never corrupts the already-composed frame.
    Returns the edit model used (empty string if unknown).
    """
    tmp_out = composed_path.with_suffix(composed_path.suffix + ".qcedit")
    reference_images = [str(Path(path)) for _label, path in references if Path(path).exists()]
    body = {
        "input_path": str(composed_path),
        "prompt": edit_prompt,
        "size": "landscape_16_9",
        "output_path": str(tmp_out),
        "output_format": "png",
        "reference_images": reference_images,
        "run_id": context.run_id or None,
        "phase": context.phase,
    }
    url = f"{context.sidecar_url.rstrip('/')}/internal/edit-image"
    timeout = httpx.Timeout(context.request_timeout_seconds, connect=context.connect_timeout_seconds)
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, json=body, headers=usage_job_forward_headers())
    resp.raise_for_status()
    data: dict[str, Any] = {}
    try:
        if resp.content:
            data = resp.json()
    except Exception:  # noqa: bare-except-ok - response body is advisory
        data = {}
    if not isinstance(data, dict):
        data = {}

    if not tmp_out.exists() or tmp_out.stat().st_size <= 1000:
        # Edit reported success but produced no usable file; leave the original.
        with suppress(OSError):
            tmp_out.unlink(missing_ok=True)
        raise RuntimeError(f"corrective edit produced no output for {frame_id}")

    os.replace(tmp_out, composed_path)
    return str(data.get("model") or "")


async def run_frame_qc(
    *,
    frame_id: str,
    composed_path: Path,
    expected_summary: str,
    references: list[tuple[str, str]],
    context: FrameQCContext,
) -> "FrameQCReport":
    """Evaluate one composed frame and apply up to one corrective edit.

    Never raises: any failure degrades to a "skipped" report so Phase 5
    continues with the original composed frame.
    """
    if FrameQCReport is None or FrameQCIssue is None:  # pragma: no cover
        raise RuntimeError("FrameQC schema unavailable")

    composed_path = Path(composed_path)
    if not composed_path.exists():
        return _skipped_report("composed frame missing on disk")

    # Resolve the vision client (injected or constructed lazily).
    xai_client = context.xai_client
    if xai_client is None:
        try:
            from pipeline.llm.xai_client import XAIClient

            # Priority-0 QC is a vision evaluation (generated frame + canonical
            # references), so it always runs on xAI/grok — DeepSeek is text-only.
            xai_client = XAIClient(provider="xai")
        except Exception as exc:  # noqa: bare-except-ok - QC is best-effort
            return _skipped_report(f"vision client unavailable: {exc}")

    model_name = str(getattr(xai_client, "model", "") or "") or "grok"

    # ── Evaluate (priority-0 only) ───────────────────────────────────────
    try:
        verdict = await _evaluate(
            composed_path=composed_path,
            references=references,
            expected_summary=expected_summary,
            xai_client=xai_client,
        )
    except Exception as exc:  # noqa: bare-except-ok - never block the frame
        return _skipped_report(f"evaluation failed: {exc}", model=model_name)

    # Contract enforcement, not just prompt text: broken_continuity is only
    # judgeable when continuity images actually shipped — drop it otherwise.
    has_continuity_refs = any(
        str(label).lower().startswith("continuity") and Path(path).exists()
        for label, path in references
    )
    eligible = [
        i for i in verdict.issues
        if has_continuity_refs or i.kind != "broken_continuity"
    ]
    issues = [FrameQCIssue(kind=i.kind, description=i.description) for i in eligible]
    fix_tasks = list(verdict.fix_tasks) if issues else []

    if not verdict.needs_edit or not issues:
        return FrameQCReport(
            status="pass",
            issues=issues,
            fix_tasks=fix_tasks,
            edited=False,
            model=model_name,
            evaluated_at=_now_iso(),
        )

    if context.emit_event:
        context.emit_event(
            "frame_qc_issue",
            {"frame_id": frame_id, "kinds": [i.kind for i in issues]},
        )

    # ── Single corrective edit pass ──────────────────────────────────────
    # Never run an edit whose prompt cites reference images that are not
    # actually attached — the editor would invent identity/location instead
    # of copying it (observed live: a face replacement with ref_count=0).
    existing_edit_refs = [
        path for _label, path in references if Path(path).exists()
    ]
    if not existing_edit_refs:
        return FrameQCReport(
            status="flagged",
            issues=issues,
            fix_tasks=fix_tasks,
            edited=False,
            model=model_name,
            evaluated_at=_now_iso(),
            detail=(
                "corrective edit skipped: no reference images resolved on disk; "
                "an edit citing unattached images would hallucinate ground truth"
            ),
        )
    try:
        edit_model = await _apply_correction(
            frame_id=frame_id,
            composed_path=composed_path,
            references=references,
            edit_prompt=verdict.edit_prompt,
            context=context,
        )
    except Exception as exc:  # noqa: bare-except-ok - keep original frame, flag for user
        return FrameQCReport(
            status="flagged",
            issues=issues,
            fix_tasks=fix_tasks,
            edited=False,
            model=model_name,
            evaluated_at=_now_iso(),
            detail=f"corrective edit failed: {exc}",
        )

    return FrameQCReport(
        status="corrected",
        issues=issues,
        fix_tasks=fix_tasks,
        edited=True,
        model=model_name,
        edit_model=edit_model,
        evaluated_at=_now_iso(),
    )


def run_frame_qc_sync(
    *,
    frame_id: str,
    composed_path: Path,
    expected_summary: str,
    references: list[tuple[str, str]],
    context: FrameQCContext,
) -> "FrameQCReport":
    """Synchronous entry point for the Phase 5 sequential driver.

    Phase 5 runs in a plain (non-async) loop, so this wraps `run_frame_qc`
    with `asyncio.run`. If an event loop is already running (it is not, on the
    Phase 5 worker path), the caller should await `run_frame_qc` directly.
    """
    return asyncio.run(
        run_frame_qc(
            frame_id=frame_id,
            composed_path=composed_path,
            expected_summary=expected_summary,
            references=references,
            context=context,
        )
    )


__all__ = [
    "FrameQCContext",
    "FrameQCVerdict",
    "run_frame_qc",
    "run_frame_qc_sync",
    "select_corrective_references",
]
