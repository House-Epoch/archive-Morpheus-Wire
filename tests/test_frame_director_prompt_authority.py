from __future__ import annotations

from pipeline.directing.image_compile import compile_image_request
from pipeline.directing.prompts import (
    FRAME_SPEC,
    LEGACY_RELEASE,
    PREVIOUS_RELEASE,
    RELEASE,
    assemble,
    verify_release,
)
from tests.test_ms_director_release import task


def test_director_prompt_releases_are_versioned_and_restorable() -> None:
    assert RELEASE == "ms.directors/2.0.0"
    assert PREVIOUS_RELEASE == "ms.directors/1.1.0"
    assert LEGACY_RELEASE == "ms.directors/1.0.0"

    current = verify_release(RELEASE)
    previous = verify_release(PREVIOUS_RELEASE)
    legacy = verify_release(LEGACY_RELEASE)

    assert any(
        item["path"].endswith("frame_director_agent/4_model_playbook.md")
        for item in current["files"]
    )
    assert all(
        not item["path"].endswith("frame_director_agent/4_renderer_prompt.md")
        for item in current["files"]
    )
    assert any(
        item["path"].endswith("frame_director_agent/4_renderer_prompt.md")
        for item in previous["files"]
    )
    assert all(
        not item["path"].endswith("frame_director_agent/4_renderer_prompt.md")
        for item in legacy["files"]
    )


def test_v2_sources_visual_story_atom_reasoning_without_sound_or_quality_scoring() -> None:
    release = verify_release(RELEASE)
    assert release["source_story_atom_commit"] == "ef3e86da91895888f46b415ce10c393c8bae38c3"
    assert release["reasoning_sources"] == [
        "agent_prompts/agents/frame_agent/3_thinking.md",
        "agent_prompts/agents/blocking_agent/3_thinking.md",
        "agent_prompts/agents/atmosphere_agent/3_thinking.md",
    ]
    assert all("sfx_agent" not in source for source in release["reasoning_sources"])

    assembled = assemble("image_director", task("image_director"))
    instruction = assembled.instruction
    assert "cinematic still director and image-generation prompter" in instruction
    assert "This is directing, not quality assurance" in instruction
    assert "Do not score the image" in instruction
    assert "EDIT THE SUPPLIED SOURCE IMAGE" in instruction
    assert "google/nano-banana-2-lite" in instruction
    assert "google/nano-banana-pro" in instruction
    assert "grok-imagine-image-2.0" in instruction
    assert "quality score" not in instruction.lower()
    assert "acceptance score" not in instruction.lower()


def test_v2_emit_makes_frame_identity_coordination_not_pre_authored_camera() -> None:
    emit = (
        FRAME_SPEC
        / "agent_prompts/agents/frame_director_agent/2_emit.md"
    ).read_text(encoding="utf-8")
    assert "logical storage/coordination identity" in emit
    assert "you author the visual solution and exact renderer prompt" in emit.lower()
    assert "Do not add quality scores" in emit


def test_compiler_preserves_exact_director_authored_prompt() -> None:
    prompt = (
        "Edit the supplied restaurant-booth frame. Preserve character identity, "
        "wardrobe and booth geography. Change to a tighter three-quarter angle; "
        "her hand stops above the glass while her gaze drops beneath the table."
    )
    compiled = compile_image_request(
        prompt=prompt,
        references=[],
        operation="generate",
        base_artifact_id=None,
        revision={"story_revision": "story_v1"},
    )
    assert compiled["payload"]["input"]["prompt"] == prompt
