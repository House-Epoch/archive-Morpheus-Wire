"""Deterministic model double; exercises the real doctrine assembly and validator."""
from __future__ import annotations

import json
from pathlib import Path

from pipeline.directing.director_runtime import LocalDirector


# Inspections the double has been asked for, in order; add a subject to TUNE_ONCE to make it need one edit.
INSPECTIONS: list[dict] = []
# Director tasks the double has been handed, in order.
TASKS: list[dict] = []
TUNE_ONCE: set[str] = set()
# Clips whose first take the double reports as not following its board.
OFF_BOARD_ONCE: set[str] = set()


def inspection(prompt: str, images: list[str], request_id: str) -> dict:
    subject = request_id.split("_", 1)[1].rsplit("_", 1)[0]
    INSPECTIONS.append({"subject": subject, "images": images, "prompt": prompt})
    tune = subject in TUNE_ONCE
    TUNE_ONCE.discard(subject)
    off = subject in OFF_BOARD_ONCE
    OFF_BOARD_ONCE.discard(subject)
    return {"observation": f"{subject} {'stops before the turn' if off else 'shows the planned action'}.",
            "end_state": f"{subject} ends at the doorway.", "checks": {"follows_board": False} if off else {},
            "needs_tuning": tune, "tuning_instruction": "Fix the map labels." if tune else ""}


def answer(prompt: str, images: list[str], request_id: str) -> dict:
    if request_id.startswith("inspect_"):
        return inspection(prompt, images, request_id)
    task = json.loads(prompt.split("PINNED TASK:\n", 1)[1])
    TASKS.append(task)
    role = "image_director" if "frame_id" in task["locked"] else "video_director"
    result = {**task["locked"], "preserve": [], "change": [], "decision_summary": "Hold the story's required action and identity."}
    result["references"] = [{**{k: r[k] for k in ("binding_id", "artifact_id", "variant_id", "role")},
                             "reason": "Use the supplied visual anchor."} for r in task["reference_library"]]
    if role == "image_director":
        result.update(renderer_prompt="A restrained profile composition; hold the required action and visual anchors.",
                      visible_variant_ids=task["allowed_variant_ids"], shot={
            "shot_size": "medium", "angle": "eye-level profile", "lens_intent": "natural perspective",
            "camera_height": "standing eye height", "camera_axis": "hold the established screen direction",
            "composition": "character left of the doorway", "focus": "the character's eyes and hands",
            "action": task["base_shot"]["action"], "performance": "alert, shoulders tense",
            "motion_phase": "the instant before the next step"})
    else:
        result.update(start_condition="Continue from the first board cell.", end_condition="End on the last board cell.",
                      camera_motion="A motivated lateral track.", performance="Maintain the authored performance.")
    return {"schema_version": "1.0.0", "agent_role": role, "context_id": task["context_id"], "status": "ready",
            "result": result, "missing_ids": [], "errors": [], "decision_summary": result["decision_summary"]}


def director(root: Path) -> LocalDirector:
    return LocalDirector(root, call=answer)
