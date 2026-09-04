"""The investigation runs before the model reasons (WP-11 S10).

Identify the targets, collect their slices, look at the pictures, classify
the change and quote it — with the read-only tools, mechanically — and hand
the model a numbered findings sheet plus the exact call to run on approval.
"""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.llm.morpheus_dossier import classify_change, ids_in_text, investigate
from pipeline.llm.project_tools import make_project_tool_executor
from tests.support.storyatom_project import make_project


class _Tools:
    """A project as the read-only tools would report it."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, name: str, arguments_json: str) -> str:
        args = json.loads(arguments_json or "{}")
        self.calls.append((name, args))
        if name == "get_project_index":
            return json.dumps({"cast": [{"cid": "cast_jimmy_bowen", "name": "Jimmy Bowen"}, {"cid": "cast_frank_sinatra", "name": "Frank Sinatra"}], "props": [], "locations": [], "scenes": []})
        if name == "preview_contact_tree":
            return json.dumps({"entity_id": args["entity_id"], "touching_pictures": ["frame_scene_0003_0003", "frame_scene_0003_0006"]})
        if name == "get_frame_context":
            return json.dumps({"image_artifact": "frames/composed/x.png", "context": {"cast": [{"cast_id": "cast_frank_sinatra"}, {"cast_id": "cast_jimmy_bowen"}], "blocking_marks": [{"subject": "cast_jimmy_bowen", "placement": "right midground near the door"}], "scene": {"title": "chairman refuses"}}})
        if name == "review_picture":
            return json.dumps({"available": True, "frame_id": args["frame_id"], "verdict": "needs_edit", "entities_seen": [{"entity_id": "cast_frank_sinatra", "present": True, "matches_reference": True, "where": "left"}, {"entity_id": "cast_jimmy_bowen", "present": True, "matches_reference": False, "where": "right", "note": "no fedora"}], "issues": [{"kind": "identity_mismatch", "description": "right figure is not Bowen"}], "suggested_edit_prompt": "replace the man on the right"})
        if name == "preview_entity_swap":
            return json.dumps({"entity_id": args["entity_id"], "frames": args.get("frame_ids") or [], "cost": {"available": True, "credits_billed": 1, "lines": []}})
        if name == "plan_media_edit":
            return json.dumps({"pictures": [{"cid": c, "kind": "frame"} for c in args["picture_ids"]], "cost": {"available": True, "credits_billed": 3, "lines": []}})
        if name == "estimate_edit_cost":
            return json.dumps({"available": True, "credits_billed": 7, "lines": []})
        return "{}"


def test_names_ids_and_focus_are_identified_and_the_sheet_reads_in_steps() -> None:
    tools = _Tools()
    dossier = investigate(
        "Bowen is wrong in frame_scene_0003_0003 — swap him in from his plate",
        execute=tools,
    )
    assert dossier.entities == ["cast_jimmy_bowen"]
    assert dossier.pictures == ["frame_scene_0003_0003"]
    assert dossier.steps[0].startswith("Step 1 — Identified: Jimmy Bowen (cast_jimmy_bowen), frame_scene_0003_0003")
    assert "expects Frank Sinatra (cast_frank_sinatra), Jimmy Bowen (cast_jimmy_bowen)" in dossier.steps[1]
    assert "right midground near the door" in dossier.steps[1]
    assert dossier.looked and "NOT matching" in dossier.steps[2]
    assert dossier.change_kind == "swap"
    assert dossier.quoted_call == {"tool": "preview_entity_swap", "arguments": {"entity_id": "cast_jimmy_bowen", "frame_ids": ["frame_scene_0003_0003"]}}
    assert dossier.cost["credits_billed"] == 1
    assert "~1 credit(s) to paint Jimmy Bowen" in dossier.steps[4] and "swap_entity" in dossier.steps[4]
    assert "MECHANICAL FINDINGS" in dossier.render()


def test_the_swap_target_is_the_person_the_reviewer_found_missing_not_the_face_named() -> None:
    tools = _Tools()
    dossier = investigate(
        "There are two Sinatras in frame_scene_0003_0003, replace the second Frank Sinatra",
        execute=tools,
    )
    # Both names appear; the request names Sinatra; the reviewer says Bowen is the one missing.
    assert set(dossier.entities) >= {"cast_frank_sinatra"}
    assert dossier.quoted_call["arguments"]["entity_id"] == "cast_jimmy_bowen"
    swap_calls = [args for name, args in tools.calls if name == "preview_entity_swap"]
    assert swap_calls == [{"entity_id": "cast_jimmy_bowen", "frame_ids": ["frame_scene_0003_0003"]}]


def test_a_question_looks_but_quotes_nothing_and_a_text_edit_is_free() -> None:
    tools = _Tools()
    dossier = investigate("Who is in frame_scene_0003_0003? Are both men right?", execute=tools)
    assert dossier.change_kind == "" and dossier.looked and not dossier.cost
    assert "Step 5 — Quote: none" in dossier.steps[4]

    text = investigate("Rename Jimmy Bowen's studio morning wardrobe description", execute=_Tools(), look=False)
    assert text.change_kind == "text"
    assert "costs nothing" in text.steps[4]


def test_a_fix_on_named_frames_is_priced_as_edits_and_frames_come_from_the_entity_when_unnamed() -> None:
    tools = _Tools()
    dossier = investigate("fix the lamp in frame_scene_0003_0006", execute=tools, look=False)
    assert dossier.change_kind == "edit"
    assert dossier.quoted_call["tool"] == "plan_media_edit"
    assert dossier.cost["credits_billed"] == 3

    by_entity = investigate("fix Bowen's frames", execute=_Tools(), look=False)
    assert by_entity.pictures == ["frame_scene_0003_0003", "frame_scene_0003_0006"]


def test_the_investigation_runs_against_the_real_tools_on_the_fixture(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    project = make_project(tmp_path, frames=2, rendered={"frame_0001", "cast_ada"})
    execute = make_project_tool_executor(
        project_root=project,
        repo_root=Path(__file__).resolve().parents[1],
        skills_dir=tmp_path / "skills",
    )

    dossier = investigate("Swap Ada into frame_0001 from her plate", execute=execute)

    assert dossier.entities == ["cast_ada"] and dossier.pictures == ["frame_0001"]
    assert "could not look" in dossier.steps[2], "no vision key: the miss is named, not guessed"
    assert dossier.quoted_call["arguments"] == {"entity_id": "cast_ada", "frame_ids": ["frame_0001"]}
    assert dossier.cost["credits_billed"] >= 1


def test_helpers() -> None:
    assert ids_in_text("{{cast:cast_a}} and frame_0002 and loc_bar") == (["cast_a", "loc_bar"], ["frame_0002"])
    assert classify_change("regenerate the shot") == "regenerate"
    assert classify_change("what happened?") == ""
