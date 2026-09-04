from __future__ import annotations

import json
import os
from pathlib import Path

from PIL import Image

from pipeline.llm.morpheus_agent import (
    DEFAULT_MORPHEUS_AGENT_MODEL,
    MorpheusAgent,
    MorpheusResult,
    extract_visual_references,
)
from pipeline.llm.project_tools import build_project_tools, make_project_tool_executor


def _write_test_image(path: Path, color: tuple[int, int, int] = (80, 50, 120)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (96, 64), color).save(path)


def test_question_phrasing_defers_action_verb_heuristic() -> None:
    # Benign questions that merely contain an action verb / correction word
    # must read as questions so the deterministic execute heuristic does not
    # force them into the approval flow.
    questions = [
        "What does the set look like in scene 2?",
        "Where do the characters move during the chase?",
        "Are the lights off in the final frame?",
        "Can you tell me what changes between f_002 and f_003?",
        "How is Nova lit on the rooftop?",
    ]
    for prompt in questions:
        assert MorpheusAgent._looks_like_question(prompt), prompt

    # Genuine imperatives are not questions and still hit the verb heuristic.
    imperatives = [
        "switch Lyra to base for scene_03",
        "regenerate f_002 with the pager in her hand",
        "the coat color is wrong, fix it",
    ]
    for prompt in imperatives:
        assert not MorpheusAgent._looks_like_question(prompt), prompt
        assert (
            MorpheusAgent._ACTION_VERB_PATTERN.search(prompt)
            or MorpheusAgent._IMPLIED_CORRECTION_PATTERN.search(prompt)
            or MorpheusAgent._looks_like_desired_change(prompt)
        ), prompt


def test_morpheus_agent_uses_the_pinned_text_model_for_both_modes() -> None:
    # Pinned, never "grok-latest": xAI floats that alias to its newest model,
    # which is how the assistant was billed at the wrong card (audit M-1).
    from core.financials import DEFAULT_TEXT_MODEL

    assert DEFAULT_MORPHEUS_AGENT_MODEL == DEFAULT_TEXT_MODEL
    assert DEFAULT_MORPHEUS_AGENT_MODEL != "grok-latest"
    if not (os.getenv("MORPHEUSWIRE_MORPHEUS_AGENT_MODEL") or os.getenv("MORPHEUSWIRE_AGENT_MODEL")):
        assert MorpheusAgent.CONVERSATE_MODEL == DEFAULT_TEXT_MODEL
    assert MorpheusAgent.EXECUTE_MODEL == MorpheusAgent.CONVERSATE_MODEL


def test_visual_reference_extraction_keeps_readable_id() -> None:
    text, refs = extract_visual_references("I would inspect {{frame:f_007}} first.")

    assert text == "I would inspect f_007 first."
    assert refs == [{"type": "frame", "id": "f_007"}]


def test_morpheus_requests_permission_before_mutation(tmp_path: Path) -> None:
    agent = MorpheusAgent(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
        client=object(),  # type: ignore[arg-type]
    )

    response = agent.run(
        "Change frame f_008 so Lin is downstairs on the street.",
        system_prompt="",
        conversation_history=[],
    )

    assert isinstance(response, MorpheusResult)
    assert "review and approve" in response.text.lower()
    assert response.approval_plan is not None
    assert "Lin is downstairs" in response.approval_plan["task"]
    assert response.approval_plan["status"] == "pending"


def test_morpheus_approval_resolves_previous_permission_request(tmp_path: Path) -> None:
    agent = MorpheusAgent(
        project_root=tmp_path,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd() / "pipeline" / "agent" / "skills",
        client=object(),  # type: ignore[arg-type]
    )
    history = [
        {"role": "user", "content": "Change frame f_008 so Lin is downstairs on the street."},
        {
            "role": "agent",
            "content": "I checked the project and this needs a targeted frame correction.",
            "approvalPlan": {
                "task": "Change frame f_008 so Lin is downstairs on the street.",
                "steps": ["Patch the frame location.", "Regenerate the affected image."],
            },
        },
        {"role": "user", "content": "yes do it"},
    ]

    # The approved plan is returned in FULL (task + steps), so the execute tier can
    # replay the SHOWN plan instead of re-deriving "underspecified" and no-opping.
    plan = agent._approved_pending_task("yes do it", history)
    assert isinstance(plan, dict)
    assert plan["task"] == "Change frame f_008 so Lin is downstairs on the street."
    assert plan["steps"] == ["Patch the frame location.", "Regenerate the affected image."]


# â”€â”€ agent regeneration must not cost the operator their upload â”€â”€â”€â”€â”€â”€â”€â”€
#
# The regeneration writes over the composite path, which is exactly where an
# uploaded identity lives. Versioning the upload aside protects the pixels,
# but only if the two failure modes below cannot strand the card.




def test_the_approval_card_takes_its_price_from_the_swap_preview() -> None:
    """The card never reads a credit figure from prose: it lifts the quote and
    the frame list off preview_entity_swap, the same way it did for
    estimate_edit_cost."""
    import json

    from pipeline.llm.morpheus_agent import capture_quote

    cost: dict = {}
    items: list = []
    capture_quote(
        "preview_entity_swap",
        json.dumps(
            {
                "entity_id": "cast_ada",
                "frames": ["frame_0001", "frame_0002"],
                "edits": [],
                "skipped": {},
                "cost": {"available": True, "credits_billed": 2, "credits": 2, "lines": [{"stage": "edits", "count": 2, "credits_billed": 2}]},
            }
        ),
        cost,
        items,
    )
    assert cost["credits_billed"] == 2
    assert {"kind": "frame", "id": "frame_0001"} in items
    assert {"kind": "reference", "id": "cast_ada"} in items

    # A later estimate_edit_cost replaces the price (last quote wins).
    capture_quote("estimate_edit_cost", json.dumps({"available": True, "credits_billed": 9, "lines": []}), cost, items)
    assert cost["credits_billed"] == 9
    # Prose-shaped or unrelated results change nothing.
    capture_quote("get_graph_node", json.dumps({"node": {"cid": "cast_ada"}}), cost, items)
    capture_quote("preview_entity_swap", "not json", cost, items)
    assert cost["credits_billed"] == 9


def test_a_forgotten_quote_is_taken_from_the_ids_the_model_named() -> None:
    """When research names the targets but skips the pricing tool, the card
    is still priced â€” from those ids, through the real quoting tools."""
    import json

    from pipeline.llm.morpheus_agent import auto_quote_from_research, ids_in_text

    entities, pictures = ids_in_text(
        "The man on the right of {{frame:frame_scene_0003_0003}} is a second {{cast:cast_frank_sinatra}}; "
        "it should be cast_jimmy_bowen."
    )
    assert pictures == ["frame_scene_0003_0003"]
    assert entities == ["cast_frank_sinatra", "cast_jimmy_bowen"]

    seen: list[tuple[str, dict]] = []

    def execute(name: str, arguments_json: str) -> str:
        seen.append((name, json.loads(arguments_json)))
        if name == "preview_entity_swap":
            return json.dumps({"entity_id": "cast_jimmy_bowen", "frames": ["frame_scene_0003_0003"], "cost": {"available": True, "credits_billed": 1, "lines": []}})
        return json.dumps({"cost": {"available": True, "credits_billed": 5, "lines": []}})

    cost: dict = {}
    items: list = []
    used = auto_quote_from_research(
        "Swap Jimmy Bowen into frame_scene_0003_0003 so the man on the right is Bowen.",
        "That slot is {{cast:cast_jimmy_bowen}} in {{frame:frame_scene_0003_0003}}.",
        execute,
        cost,
        items,
    )
    assert used == "preview_entity_swap"
    assert seen[0] == ("preview_entity_swap", {"entity_id": "cast_jimmy_bowen", "frame_ids": ["frame_scene_0003_0003"]})
    assert cost["credits_billed"] == 1
    assert {"kind": "frame", "id": "frame_scene_0003_0003"} in items

    # A plain picture fix quotes the pictures; nothing named quotes nothing.
    cost.clear(); items.clear(); seen.clear()
    assert auto_quote_from_research("fix the lamp", "in {{frame:frame_0002}}", execute, cost, items) == "plan_media_edit"
    assert auto_quote_from_research("make it moodier", "sure", execute, cost, items) == ""


def test_the_quoted_operation_is_pinned_for_execution() -> None:
    """The card is priced from one exact call; approval runs that call."""
    import json

    from pipeline.llm.morpheus_agent import QUOTE_EXECUTES_WITH, auto_quote_from_research

    def execute(name: str, arguments_json: str) -> str:
        return json.dumps({"entity_id": "cast_ada", "frames": ["frame_0001"], "cost": {"available": True, "credits_billed": 1, "lines": []}})

    cost: dict = {}
    items: list = []
    call: dict = {}
    auto_quote_from_research("swap Ada into frame_0001", "{{cast:cast_ada}} {{frame:frame_0001}}", execute, cost, items, captured_call=call)
    assert call == {"tool": "preview_entity_swap", "arguments": {"entity_id": "cast_ada", "frame_ids": ["frame_0001"]}}
    assert QUOTE_EXECUTES_WITH[call["tool"]] == "swap_entity"


def test_a_swap_quoted_for_the_wrong_face_is_re_quoted_for_the_missing_person() -> None:
    """swap_entity paints the named person IN. If the reviewer said Bowen is
    missing in the frame and the model quoted Sinatra, the quote is redone
    for Bowen and the correction is recorded."""
    import json

    from pipeline.llm.morpheus_agent import capture_review, reconcile_quote_with_review

    mismatch: dict = {}
    capture_review(
        "review_picture",
        json.dumps(
            {
                "available": True,
                "frame_id": "frame_scene_0003_0003",
                "entities_seen": [
                    {"entity_id": "cast_frank_sinatra", "present": True, "matches_reference": True},
                    {"entity_id": "cast_jimmy_bowen", "present": True, "matches_reference": False},
                ],
            }
        ),
        mismatch,
    )
    assert mismatch == {"frame_scene_0003_0003": ["cast_jimmy_bowen"]}

    seen: list[dict] = []

    def execute(name: str, arguments_json: str) -> str:
        args = json.loads(arguments_json)
        seen.append(args)
        return json.dumps({"entity_id": args["entity_id"], "frames": args["frame_ids"], "cost": {"available": True, "credits_billed": 1, "lines": []}})

    call = {"tool": "preview_entity_swap", "arguments": {"entity_id": "cast_frank_sinatra", "frame_ids": ["frame_scene_0003_0003"]}}
    cost: dict = {"credits_billed": 1}
    items: list = [{"kind": "reference", "id": "cast_frank_sinatra"}]
    correction = reconcile_quote_with_review(call, mismatch, execute, cost, items)

    assert correction["from_entity"] == "cast_frank_sinatra" and correction["to_entity"] == "cast_jimmy_bowen"
    assert seen == [{"entity_id": "cast_jimmy_bowen", "frame_ids": ["frame_scene_0003_0003"]}]
    assert call["arguments"]["entity_id"] == "cast_jimmy_bowen"
    assert {"kind": "reference", "id": "cast_jimmy_bowen"} in items
    assert {"kind": "reference", "id": "cast_frank_sinatra"} not in items

    # A quote that already names the missing person is left alone.
    assert reconcile_quote_with_review(call, mismatch, execute, cost, items) is None


def test_capture_quote_files_one_picture_once_whatever_the_tool_called_it() -> None:
    from pipeline.llm.morpheus_dossier import capture_quote

    cost: dict = {}
    items: list = []
    capture_quote(
        "plan_media_edit",
        '{"pictures": [{"cid": "frame_scene_0001_0001", "kind": "picture"}], "cost": {"credits_billed": 1}}',
        cost,
        items,
    )
    capture_quote(
        "preview_entity_swap",
        '{"entity_id": "cast_jimmy_bowen", "frames": ["frame_scene_0001_0001"], "cost": {"credits_billed": 1}}',
        cost,
        items,
    )
    assert items == [
        {"kind": "frame", "id": "frame_scene_0001_0001"},
        {"kind": "reference", "id": "cast_jimmy_bowen"},
    ]
