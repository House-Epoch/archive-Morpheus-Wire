"""Story-Atom-native entity reference generation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from pipeline.ensemble.edit_presets import age_change_prompt
from pipeline.handlers.models import CastImageInput, PROP_REFERENCE_ASPECT_RATIO
from pipeline.media.workflow import MediaWorkflowError, SpendGrant, WorkflowReport, _authorized_plan
from pipeline.storyatom.graph_handle import StoryAtomGraph, open_story_atom_graph
from pipeline.storyatom.production_state import get_artifact


def _text(value: Any) -> str:
    return str(value or "").strip()


def _parents(row: dict[str, Any]) -> list[str]:
    return [
        _text(edge.get("to"))
        for edge in row.get("edges") or []
        if isinstance(edge, dict)
        and _text(edge.get("type")) == "belongs_to"
        and _text(edge.get("to"))
    ]


# Fields that may enter a *generated* identity plate. Wave-1 / world keys
# (era, architecture, aes register) stay out — the authored description
# already carries the world. Genotype/phenotype stay for first plates only.
_GENERATED_DETAIL_KEYS = (
    "name",
    "label",
    "appearance",
    "physical_description",
    "wardrobe",
    "condition",
    "color",
    "build",
    "face",
    "hair",
    "marks",
)
# After an operator upload, only age and garments may still be written.
_UPLOADED_AGE_KEYS = ("name", "label", "stage", "years")
_UPLOADED_WARDROBE_KEYS = ("wardrobe", "condition")


def _row_is_uploaded(sa: StoryAtomGraph, row: dict[str, Any], role: str) -> bool:
    declared = _text(row.get("uploaded_base_identity"))
    if declared:
        return True
    if str(row.get("composite_status") or "").strip().lower() == "user_uploaded":
        return True
    record = get_artifact(sa.production, _text(row.get("cid")))
    return _text(record.get("source")) == "user_uploaded" or bool(record.get("user_uploaded"))


_WARDROBE_GARMENT_KEYS = (
    "headware",
    "headwear",
    "top",
    "bottoms",
    "footware",
    "footwear",
)


def _wardrobe_line(value: Any) -> str:
    if isinstance(value, dict):
        worn = ", ".join(
            f"{key}: {value[key]}"
            for key in _WARDROBE_GARMENT_KEYS
            if str(value.get(key) or "").strip()
        )
        return worn
    return str(value or "").strip()


def _detail_lines(row: dict[str, Any], keys: tuple[str, ...]) -> list[str]:
    lines: list[str] = []
    for key in keys:
        value = row.get(key)
        if key == "wardrobe":
            worn = _wardrobe_line(value)
            if worn:
                lines.append(f"wardrobe: {worn}")
            continue
        if value not in (None, "", [], {}):
            lines.append(f"{key.replace('_', ' ')}: {value}")
    return lines


def _node_prompt(sa: StoryAtomGraph, row: dict[str, Any], *, role: str) -> str:
    cid = _text(row.get("cid"))
    uploaded = _row_is_uploaded(sa, row, role)
    if uploaded and role in {"cast", "cast_age"}:
        details = _detail_lines(row, _UPLOADED_AGE_KEYS)
        age_of_life = (
            _text(row.get("label"))
            or _text(row.get("stage"))
            or _text(row.get("years"))
            or _text(row.get("name"))
            or cid
        )
        lock = age_change_prompt(age_of_life)
        body = ". ".join([*details, lock]) or lock
    elif uploaded and role == "cast_state":
        details = _detail_lines(row, _UPLOADED_WARDROBE_KEYS)
        lock = (
            "Wardrobe and surface condition only. Ignore any wording that "
            "describes face, hair, build, or identity — keep those as pictured. "
            "Do not infer personal details from the clothes."
        )
        body = ". ".join([*details, lock]) or cid
    elif uploaded:
        body = (
            f"{_text(row.get('name') or cid)} as pictured in the uploaded image. "
            "Do not rewrite the object or place from prose."
        )
    else:
        details = _detail_lines(row, _GENERATED_DETAIL_KEYS)
        body = ". ".join(details) or cid
    constraints = {
        "cast": "One full-body identity reference, head to toe, one neutral pose, plain background.",
        "cast_age": "One full-body age identity reference, head to toe, same person, plain background. Age difference must be clear.",
        "cast_state": "One full-body wardrobe/state identity reference, same person and age, plain background.",
        "prop": "One clear object identity reference, square composition, no people, plain background.",
        "location": "One empty wide establishing identity reference, landscape 16:9, no people.",
    }[role]
    return sa.style_led_prompt(f"{body}. {constraints}")


def _input_hash(sa: StoryAtomGraph, row: dict[str, Any], role: str) -> str:
    payload = {"role": role, "node": row, "mediaStylePrefix": sa.media_style_prefix}
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class _ReferenceTask:
    cid: str
    role: str
    row: dict[str, Any]
    target: Path
    cast_id: str
    base: Path | None = None


def _tasks(sa: StoryAtomGraph) -> list[_ReferenceTask]:
    root = sa.project_dir
    tasks: list[_ReferenceTask] = []
    ages_by_id = {_text(row.get("cid")): row for row in sa.nodes("age_")}
    cast_by_age: dict[str, str] = {}
    for age_id, row in ages_by_id.items():
        cast_by_age[age_id] = _text(row.get("cast_id")) or next(
            (parent for parent in _parents(row) if parent.startswith("cast_")), ""
        )

    for row in sa.cast():
        cid = _text(row.get("cid"))
        if cid:
            tasks.append(_ReferenceTask(cid, "cast", row, root / "cast" / "composites" / f"{cid}_ref.png", cid))
    for row in sa.nodes("age_"):
        cid = _text(row.get("cid"))
        cast_id = cast_by_age.get(cid, "")
        if cid and cast_id:
            tasks.append(
                _ReferenceTask(
                    cid, "cast_age", row,
                    root / "cast" / "variants" / f"{cast_id}_{cid}_ref.png",
                    cast_id,
                    root / "cast" / "composites" / f"{cast_id}_ref.png",
                )
            )
    for row in sa.nodes("state_"):
        cid = _text(row.get("cid"))
        parents = _parents(row)
        age_id = _text(row.get("age_id")) or next(
            (parent for parent in parents if parent.startswith("age_")), ""
        )
        cast_id = _text(row.get("cast_id")) or cast_by_age.get(age_id, "") or next(
            (parent for parent in parents if parent.startswith("cast_")), ""
        )
        if cid and cast_id:
            base = root / "cast" / "variants" / f"{cast_id}_{age_id}_ref.png" if age_id else root / "cast" / "composites" / f"{cast_id}_ref.png"
            tasks.append(
                _ReferenceTask(
                    cid, "cast_state", row,
                    root / "cast" / "variants" / f"{cast_id}_{age_id}_{cid}.png",
                    cast_id, base,
                )
            )
    for row in sa.props():
        cid = _text(row.get("cid"))
        if cid:
            tasks.append(_ReferenceTask(cid, "prop", row, root / "props" / "grids" / f"{cid}.png", cid))
    for row in sa.locations():
        cid = _text(row.get("cid"))
        if cid:
            tasks.append(_ReferenceTask(cid, "location", row, root / "locations" / "primary" / f"{cid}.png", cid))
    return tasks


async def run_reference_generation(
    project_dir: Path | str,
    *,
    handler: Any,
    only: Sequence[str] | None = None,
    force: bool = False,
    require_spend: bool = True,
    grant: SpendGrant | None = None,
) -> WorkflowReport:
    """Render entity references and stamp them on their authored CIDs."""
    sa = open_story_atom_graph(project_dir)
    if not sa.ready:
        raise MediaWorkflowError(f"no Story Atom graph to render from at {project_dir}")
    wanted = {_text(item) for item in (only or []) if _text(item)}
    report = WorkflowReport(kind="reference_generation", stage="references")
    pending: list[_ReferenceTask] = []
    for task in _tasks(sa):
        if wanted and task.cid not in wanted:
            continue
        record = get_artifact(sa.production, task.cid)
        current_hash = _input_hash(sa, task.row, task.role)
        available = sa._artifact_available(task.cid, "image_artifact_id")
        if available and not force and (
            not _text(record.get("input_hash")) or record.get("input_hash") == current_hash
        ):
            report.skipped.append(_text(record.get("image_artifact_id")))
            continue
        pending.append(task)
    report.planned = [task.cid for task in pending]
    if not pending:
        report.notes.append("nothing to render; every requested reference already has its artifact")
        return report

    plan = _authorized_plan(
        sa,
        project_id=sa.project_dir.name,
        stage="references",
        items=tuple(f"reference:{task.cid}" for task in pending),
        clip_seconds=None,
        require_spend=require_spend,
        grant=grant,
    )
    report.plan_hash = plan.plan_hash
    report.estimated_max_usd = plan.estimated_max_usd

    async with handler:
        for task in pending:
            task.target.parent.mkdir(parents=True, exist_ok=True)
            try:
                output = await handler.generate(
                    CastImageInput(
                        cast_id=task.cast_id,
                        prompt=_node_prompt(sa, task.row, role=task.role),
                        media_style=sa.media_style,
                        media_style_prefix=sa.media_style_prefix,
                        output_dir=sa.project_dir,
                        output_path=task.target,
                        base_image=task.base if task.base and task.base.is_file() else None,
                        aspect_ratio="16:9" if task.role == "location" else (
                            PROP_REFERENCE_ASPECT_RATIO if task.role == "prop" else ""
                        ),
                    )
                )
                produced = Path(output.image_path) if getattr(output, "image_path", None) else None
                if produced is None or not produced.is_file():
                    raise MediaWorkflowError(getattr(output, "error", "reference provider returned no image"))
                if produced != task.target:
                    produced.replace(task.target)
                rel = task.target.relative_to(sa.project_dir).as_posix()
                sa.stamp_image(
                    task.cid,
                    image_artifact_id=rel,
                    prompt=_node_prompt(sa, task.row, role=task.role),
                    input_hash=_input_hash(sa, task.row, task.role),
                    kind=task.role,
                )
                report.rendered.append(rel)
            except Exception as exc:  # noqa: BLE001 - report each payable unit
                report.fail(task.cid, f"{type(exc).__name__}: {exc}")
    sa.save_production()
    return report


__all__ = ["run_reference_generation"]
