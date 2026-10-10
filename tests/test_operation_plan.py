from pipeline.llm.operation_plan import plan_output_operations


def test_plan_fails_closed_until_bible_and_references_are_ready() -> None:
    assert plan_output_operations(project_context={}, bible_ready=False, references_ready=False)["status"] == "needs_context"
    assert plan_output_operations(project_context={"desired_output": "comic"}, bible_ready=True, references_ready=False)["status"] == "references_needed"


def test_plan_asks_for_output_when_context_is_ambiguous() -> None:
    plan = plan_output_operations(project_context={}, bible_ready=True, references_ready=True)
    assert plan["status"] == "needs_clarification"
    assert plan["operations"] == []


def test_plan_selects_shared_ingredients_and_context_driven_outputs() -> None:
    plan = plan_output_operations(
        project_context={"desired_output": "both", "target_duration_seconds": 45},
        bible_ready=True,
        references_ready=True,
    )
    assert plan["status"] == "ready"
    assert plan["operations"] == ["create_cinematic_stills", "tell_story_with_video", "create_comic_pages"]
    assert plan["ingredients"] == ["story_atom_bible", "tagged_references"]
    assert plan["video_defaults"] == {"resolution": "480p", "bitrate_mode": "standard", "target_duration_seconds": 45}
    assert plan["media_submission"] is False
