from __future__ import annotations

from pipeline.directing.image_compile import compile_image_request
from pipeline.directing.prompts import LEGACY_RELEASE, RELEASE, verify_release


def test_director_prompt_release_is_versioned_and_legacy_is_restorable() -> None:
    assert RELEASE == "ms.directors/1.1.0"
    assert LEGACY_RELEASE == "ms.directors/1.0.0"
    current = verify_release(RELEASE)
    legacy = verify_release(LEGACY_RELEASE)
    assert any(
        item["path"].endswith("frame_director_agent/4_renderer_prompt.md")
        for item in current["files"]
    )
    assert all(
        not item["path"].endswith("frame_director_agent/4_renderer_prompt.md")
        for item in legacy["files"]
    )


def test_compiler_preserves_exact_director_authored_prompt() -> None:
    prompt = (
        "Medium eye-level still. Mara holds before reaching for the brass key; "
        "preserve the accepted table geography and the approved quiet amber look."
    )
    compiled = compile_image_request(
        prompt=prompt,
        references=[],
        operation="generate",
        base_artifact_id=None,
        revision={"story_revision": "story_v1"},
    )
    assert compiled["payload"]["input"]["prompt"] == prompt
