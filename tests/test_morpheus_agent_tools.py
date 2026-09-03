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


def test_morpheus_agent_uses_grok_latest_for_both_modes() -> None:
    assert DEFAULT_MORPHEUS_AGENT_MODEL == "grok-latest"
    if not (os.getenv("MORPHEUSWIRE_MORPHEUS_AGENT_MODEL") or os.getenv("MORPHEUSWIRE_AGENT_MODEL")):
        assert MorpheusAgent.CONVERSATE_MODEL == "grok-latest"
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
    assert "review the agreement" in response.text.lower()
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


# ── agent regeneration must not cost the operator their upload ────────
#
# The regeneration writes over the composite path, which is exactly where an
# uploaded identity lives. Versioning the upload aside protects the pixels,
# but only if the two failure modes below cannot strand the card.


