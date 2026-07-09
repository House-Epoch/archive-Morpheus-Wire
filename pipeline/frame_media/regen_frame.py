"""G-C5 — single-frame regenerate contract (media.regen_frame).

Loads **act_frame.json + FrameNode / FramePrompt fields only**. Never calls
Stage 1 story/bible/stager.

Dirty kinds:
  - ``regen_image`` — re-render still from act_frame/FCW prompt seed
  - ``regen_act_camera`` — re-run MapCog camera stamp then image (soft if MapCog off)
  - ``regen_act_place`` — re-run MapCog place+camera then image (soft if MapCog off)

Q-E: missing act_frame → ``mode=fcw_only``; generation still allowed.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Literal, Mapping, Optional, Union

from pydantic import BaseModel, Field

logger = logging.getLogger("morpheuswire.media.regen_frame")

DirtyKind = Literal["regen_image", "regen_act_camera", "regen_act_place"]
DIRTY_KINDS: tuple[str, ...] = ("regen_image", "regen_act_camera", "regen_act_place")

# Forbidden subsystems for this step (truth-pass / guards)
FORBIDDEN_CALLERS = (
    "stage1",
    "phase_1",
    "story_claim",
    "bible_claim",
    "scene_stager",
    "prose_writer",
    "manifest_hermetic",
)


class FrameRegenPlan(BaseModel):
    """Plan returned by :func:`build_frame_regen_plan` — ready for worker/API."""

    step_type: str = "media.regen_frame"
    project_id: str = ""
    frame_id: str = ""
    scene_id: str = ""
    beat_id: str = ""
    dirty_kind: DirtyKind = "regen_image"
    mode: str = "fcw_only"  # act_frame | fcw_only
    blocking: bool = False  # always False under Q-E
    # Prompt seed for image gen (from act_frame or FrameNode — never Stage 1 invent)
    prompt: str = ""
    prompt_seed: dict[str, Any] = Field(default_factory=dict)
    act_frame_path: str = ""
    reference_image_keys: list[str] = Field(default_factory=list)
    # Spatial re-run intent (MapCog) — informational until MapCog client lands
    spatial_action: str = ""  # "" | "camera" | "place+camera"
    spatial_status: str = "not_required"  # not_required | requested | skipped_no_mapcog
    notes: list[str] = Field(default_factory=list)
    # Explicit: this path must not invoke Stage 1
    forbids_stage1: bool = True


def normalize_dirty_kind(raw: Any) -> DirtyKind:
    text = str(raw or "regen_image").strip().lower()
    if text in {"regen_act_camera", "act_camera", "camera"}:
        return "regen_act_camera"
    if text in {"regen_act_place", "act_place", "place"}:
        return "regen_act_place"
    return "regen_image"


def build_frame_regen_plan(
    project_dir: Path | str,
    frame_id: str,
    *,
    dirty_kind: Any = "regen_image",
    graph: Any = None,
    project_id: str = "",
    override_prompt: str = "",
) -> FrameRegenPlan:
    """Build a regen plan from act_frame + graph frame/prompt only.

    Does **not** load story spine packets, hermetic skeleton, or stager.
    """
    from pipeline.spatial.act_frame import load_act_frame_for_generation

    project_dir = Path(project_dir)
    kind = normalize_dirty_kind(dirty_kind)
    notes: list[str] = []

    if graph is None:
        try:
            from pipeline.graph.store import GraphStore

            graph = GraphStore(str(project_dir)).load()
        except Exception as exc:  # noqa: BLE001
            notes.append(f"graph load skipped: {type(exc).__name__}: {exc}")
            graph = None

    frame_node = None
    scene_id = ""
    beat_id = ""
    if graph is not None:
        frames = getattr(graph, "frames", None) or {}
        frame_node = frames.get(frame_id) if isinstance(frames, Mapping) else None
        if frame_node is None and hasattr(frames, "get"):
            frame_node = frames.get(frame_id)
        if frame_node is not None:
            scene_id = str(getattr(frame_node, "scene_id", "") or "")
            beat_id = str(
                getattr(frame_node, "parent_beat_id", None)
                or getattr(frame_node, "beat_id", None)
                or scene_id
            )

    act_load = load_act_frame_for_generation(
        project_dir,
        frame_id=frame_id,
        scene_id=scene_id,
        beat_id=beat_id,
        frame_node=frame_node,
    )
    mode = str(act_load.get("mode") or "fcw_only")
    seed = dict(act_load.get("prompt_seed") or {})
    act_payload = act_load.get("act_frame")

    # Prefer FramePromptNode text when present (Phase 3/4 assembly) — still not Stage 1.
    prompt_text = (override_prompt or "").strip()
    if not prompt_text and graph is not None:
        prompt_text = _frame_prompt_text(graph, frame_id)
    if not prompt_text:
        prompt_text = _compose_prompt_from_seed(seed)
    if not prompt_text and frame_node is not None:
        prompt_text = str(getattr(frame_node, "shot_description", "") or "").strip()

    act_frame_path = ""
    if act_payload is not None:
        from pipeline.spatial.act_frame import act_frame_path as _afp

        path = _afp(
            project_dir,
            scene_id=scene_id or getattr(act_payload, "scene_id", "") or "scene",
            beat_id=beat_id or getattr(act_payload, "beat_id", "") or "beat",
            frame_id=frame_id,
        )
        if path.is_file():
            try:
                act_frame_path = str(path.relative_to(project_dir)).replace("\\", "/")
            except ValueError:
                act_frame_path = str(path)

    spatial_action = ""
    spatial_status = "not_required"
    if kind == "regen_act_camera":
        spatial_action = "camera"
        spatial_status = "skipped_no_mapcog"
        notes.append(
            "regen_act_camera requested; MapCog client not invoked in this slice — "
            "image regen proceeds from existing act_frame/FCW seed."
        )
    elif kind == "regen_act_place":
        spatial_action = "place+camera"
        spatial_status = "skipped_no_mapcog"
        notes.append(
            "regen_act_place requested; MapCog place+camera not invoked in this slice — "
            "image regen proceeds from existing act_frame/FCW seed."
        )

    if mode == "fcw_only":
        notes.append("no act_frame.json — Q-E FCW-only gen allowed")
        # G-H8: stamp soft-fail policy on regen notes
        try:
            from pipeline.spatial.soft_fail import phase5_without_act_frame

            sf = phase5_without_act_frame(frame_id=frame_id)
            notes.append(f"soft_fail={sf.action.value}")
        except Exception:  # noqa: BLE001
            pass

    if kind in {"regen_act_camera", "regen_act_place"}:
        try:
            from pipeline.spatial.soft_fail import place_or_camera_failure

            kind_leaf = "camera" if kind == "regen_act_camera" else "place"
            sf = place_or_camera_failure(
                kind=kind_leaf,
                frame_id=frame_id,
                reason="mapcog_client_not_invoked",
            )
            notes.append(f"spatial_soft_fail={sf.action.value};no_fake_mu")
        except Exception:  # noqa: BLE001
            pass

    plan = FrameRegenPlan(
        project_id=project_id or project_dir.name,
        frame_id=frame_id,
        scene_id=scene_id,
        beat_id=beat_id,
        dirty_kind=kind,
        mode=mode,
        blocking=False,
        prompt=prompt_text,
        prompt_seed=seed,
        act_frame_path=act_frame_path,
        reference_image_keys=list(seed.get("reference_image_keys") or []),
        spatial_action=spatial_action,
        spatial_status=spatial_status,
        notes=notes,
        forbids_stage1=True,
    )
    log_frame_regen_dirty(plan)
    return plan


def _frame_prompt_text(graph: Any, frame_id: str) -> str:
    """Read assembled FramePromptNode / audit prompt — not Stage 1 skeleton."""
    nodes = getattr(graph, "frame_prompt_nodes", None) or {}
    node = nodes.get(frame_id) if isinstance(nodes, Mapping) else None
    if node is not None:
        for attr in ("prompt_text", "image_prompt", "shot_description"):
            value = getattr(node, attr, None)
            if value and str(value).strip():
                return str(value).strip()
        if isinstance(node, Mapping):
            for key in ("prompt_text", "image_prompt", "shot_description"):
                if node.get(key):
                    return str(node[key]).strip()
    # Optional: on-disk prompt audit written by Phase 5
    return ""


def _compose_prompt_from_seed(seed: Mapping[str, Any]) -> str:
    parts = [
        str(seed.get("shot_description") or "").strip(),
        str(seed.get("lighting") or "").strip(),
        str(seed.get("emotion") or "").strip(),
        str(seed.get("background_visual_description") or "").strip(),
    ]
    return "\n".join(p for p in parts if p).strip()


def log_frame_regen_dirty(plan: FrameRegenPlan) -> None:
    """Structured dirty-kind log for workers / Studio audit."""
    logger.info(
        "media.regen_frame dirty_kind=%s frame_id=%s mode=%s spatial=%s status=%s forbids_stage1=%s",
        plan.dirty_kind,
        plan.frame_id,
        plan.mode,
        plan.spatial_action or "-",
        plan.spatial_status,
        plan.forbids_stage1,
    )


def plan_to_public_dict(plan: FrameRegenPlan) -> dict[str, Any]:
    """JSON surface for API responses (camelCase where Studio expects it)."""
    data = plan.model_dump(mode="json")
    return {
        "stepType": data["step_type"],
        "projectId": data["project_id"],
        "frameId": data["frame_id"],
        "sceneId": data["scene_id"],
        "beatId": data["beat_id"],
        "dirtyKind": data["dirty_kind"],
        "mode": data["mode"],
        "blocking": data["blocking"],
        "prompt": data["prompt"],
        "promptSeed": data["prompt_seed"],
        "actFramePath": data["act_frame_path"],
        "referenceImageKeys": data["reference_image_keys"],
        "spatialAction": data["spatial_action"],
        "spatialStatus": data["spatial_status"],
        "notes": data["notes"],
        "forbidsStage1": data["forbids_stage1"],
    }
