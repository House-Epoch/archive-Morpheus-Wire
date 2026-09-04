"""The assistant can look at a frame (WP-11 O2).

``review_picture`` sends the rendered frame first and the plates it was drawn
from after it, tells the model which plate is whom, and returns the model's
structured findings. Without a vision key it says so instead of guessing.
"""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.llm.project_tools import make_project_tool_executor
from pipeline.llm.vision_review import REVIEW_SCHEMA, VISION_MODEL, review_picture
from tests.support.storyatom_project import make_project


class _Vision:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def generate_json_with_images(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "verdict": "needs_edit",
            "summary": "two figures share one face",
            "entities_seen": [
                {"entity_id": "cast_ada", "present": True, "matches_reference": True, "where": "frame left", "note": ""},
            ],
            "issues": [{"kind": "duplicate_identity", "description": "the man on the right has Ada's face"}],
            "suggested_edit_prompt": "change only the man on the right to match image 2",
            "confidence": 0.8,
        }


def test_the_frame_goes_first_and_every_plate_is_named(tmp_path: Path) -> None:
    project = make_project(tmp_path, frames=1, rendered={"frame_0001", "cast_ada"})
    vision = _Vision()

    payload = review_picture(project, "frame_0001", question="who is in this shot?", client=vision)

    assert payload["available"] is True
    assert payload["verdict"] == "needs_edit"
    assert payload["issues"][0]["kind"] == "duplicate_identity"
    observe, call = vision.calls[0], vision.calls[1]
    # Pass 1 sees only the frame and is told nothing; pass 2 gets the plates.
    assert len(observe["image_paths"]) == 1 and "Do not identify" in observe["prompt"]
    assert Path(call["image_paths"][0]).name == Path(payload["image"]).name
    assert len(call["image_paths"]) == 1 + len(payload["plates"])
    assert "What a first pass saw" in call["prompt"]
    assert call["schema"] is REVIEW_SCHEMA and call["model"] == VISION_MODEL
    assert "Image 1 is frame frame_0001" in call["prompt"]
    assert "who is in this shot?" in call["prompt"]
    assert any(row["entity_id"] == "cast_ada" for row in payload["expected_entities"])


def test_without_a_vision_key_the_review_names_the_miss(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    project = make_project(tmp_path, frames=1, rendered={"frame_0001", "cast_ada"})

    payload = review_picture(project, "frame_0001")

    assert payload["available"] is False
    assert "XAI_API_KEY" in payload["reason"]
    assert "Image 1 is frame frame_0001" in payload["prompt"]


def test_an_unrendered_frame_is_not_reviewed(tmp_path: Path) -> None:
    project = make_project(tmp_path, frames=2, rendered={"frame_0001"})

    payload = review_picture(project, "frame_0002", client=_Vision())

    assert payload["available"] is False and "no rendered image" in payload["reason"]


def test_the_tool_returns_the_review_as_json(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    project = make_project(tmp_path, frames=1, rendered={"frame_0001", "cast_ada"})
    execute = make_project_tool_executor(
        project_root=project,
        repo_root=Path(__file__).resolve().parents[1],
        skills_dir=tmp_path / "skills",
    )

    payload = json.loads(execute("review_picture", json.dumps({"frame_id": "frame_0001"})))

    assert payload["frame_id"] == "frame_0001"
    assert "available" in payload


def test_the_reviewer_reads_the_whole_story_slice_not_just_the_prompt(tmp_path: Path) -> None:
    from pipeline.storyatom.context_slice import picture_context, render_picture_context
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    project = make_project(tmp_path, frames=1, rendered={"frame_0001", "cast_ada"})
    sa = open_story_atom_graph(project)
    picture = next(p for p in sa.pictures() if p.cid == "frame_0001")

    context = picture_context(sa, picture)
    text = render_picture_context(context)

    assert context["picture_id"] == "frame_0001"
    assert [row["cast_id"] for row in context["cast"]] == ["cast_ada"]
    assert set(context["cast"][0]) >= {"cast", "age", "state", "plate", "blocking"}
    assert "Cast " in text and "cast_ada" in text
    vision = _Vision()
    payload = review_picture(project, "frame_0001", client=vision)
    assert "The story slice the frame was built from:" in vision.calls[1]["prompt"]
    assert payload["context"]["picture_id"] == "frame_0001"
