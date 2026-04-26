from __future__ import annotations

import asyncio
from typing import Any

import graph.scene_mapper as scene_mapper


def test_scene_mapper_prompt_includes_onboarding_and_budget_guidance(monkeypatch) -> None:
    calls: list[dict[str, Any]] = []

    class FakeXAIClient:
        def __init__(self, *, api_key: str) -> None:
            assert api_key == "test-key"

        async def generate_json(self, **kwargs):
            calls.append(kwargs)
            return {
                "source_line_count": 99,
                "scene_count": 1,
                "arc_notes": "Opening to close.",
                "scenes": [
                    {
                        "scene_number": 1,
                        "title": "Signal Breaks",
                        "location_hint": "station platform",
                        "time_of_day_hint": "night",
                        "cast_hint": ["Nova"],
                        "source_lines": [1, 3],
                        "arc_position": "opening",
                        "summary": "Nova follows the broken signal.",
                        "key_dialogue_hints": [],
                    }
                ],
            }

    monkeypatch.setattr(scene_mapper, "XAIClient", FakeXAIClient)

    result = asyncio.run(
        scene_mapper.build_scene_map(
            "Nova enters.\nThe signal breaks.\nNova runs.",
            project_id="demo_project",
            api_key="test-key",
            source_files=[{"name": "pitch.md", "content": "Nova enters."}],
            onboarding={
                "projectName": "Demo",
                "frameBudget": 20,
                "creativeFreedom": "balanced",
                "extraDetails": "Keep it tense and compact.",
            },
        )
    )

    assert calls
    prompt = calls[0]["prompt"]
    assert "ONBOARDING CONFIG" in prompt
    assert '"frameBudget":20' in prompt
    assert '"creativeFreedom":"balanced"' in prompt
    assert "BUDGET GUIDANCE" in prompt
    assert '"maxEffectiveScenes":6' in prompt
    assert "Merge adjacent raw source scenes" in prompt
    assert result["source_line_count"] == 3
    assert result["budget_guidance"]["maxEffectiveScenes"] == 6
    assert result["onboarding_context"]["extraDetails"] == "Keep it tense and compact."


def test_scene_mapper_cache_key_changes_with_onboarding_budget(monkeypatch) -> None:
    cache_keys: list[str] = []

    class FakeXAIClient:
        def __init__(self, *, api_key: str) -> None:
            pass

        async def generate_json(self, **kwargs):
            cache_keys.append(kwargs["cache_key"])
            return {
                "source_line_count": 2,
                "scene_count": 0,
                "arc_notes": "",
                "scenes": [],
            }

    monkeypatch.setattr(scene_mapper, "XAIClient", FakeXAIClient)

    async def _run() -> None:
        await scene_mapper.build_scene_map(
            "A\nB",
            project_id="demo_project",
            api_key="test-key",
            onboarding={"frameBudget": 20},
        )
        await scene_mapper.build_scene_map(
            "A\nB",
            project_id="demo_project",
            api_key="test-key",
            onboarding={"frameBudget": 60},
        )

    asyncio.run(_run())

    assert len(cache_keys) == 2
    assert cache_keys[0] != cache_keys[1]
