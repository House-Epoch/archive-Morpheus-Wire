"""Deterministic model double; exercises the real doctrine assembly and validator."""
from __future__ import annotations

import json
from pathlib import Path

from pipeline.directing.director_runtime import LocalDirector


def answer(prompt: str, images: list[str], request_id: str) -> dict:
    task = json.loads(prompt.split("PINNED TASK:\n", 1)[1])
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
