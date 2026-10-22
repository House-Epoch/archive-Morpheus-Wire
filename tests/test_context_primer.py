"""Unit tests for pipeline.context_primer: 5-document priming harness & session launcher."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from core.local_project import LocalProject
from pipeline.context_primer import (
    generate_agent_md,
    generate_project_manifest_md,
    ensure_reference_catalog_pdf,
    ensure_storyboard_pdf,
    prepare_project_context,
    assemble_priming_prompt,
)


@pytest.fixture
def sample_project(tmp_path: Path) -> Path:
    proj_dir = tmp_path / "primer_test_project"
    LocalProject.initialize(
        target_dir=proj_dir,
        name="Primer Test Story",
        scope="film",
        media_style="live_action",
        aspect_ratio="16:9",
    )
    # Add dummy story context
    story_ctx = {
        "cast": {
            "cast_sarah": {"name": "Sarah Connor", "cid": "cast_sarah", "description": "Resilient resistance fighter"},
            "cast_t800": {"name": "Model 101", "cid": "cast_t800", "description": "Cybernetic organism"},
        },
        "locations": {
            "loc_factory": {"name": "Steel Foundry", "cid": "loc_factory", "description": "Industrial smelting facility"},
        },
        "props": {
            "prop_chip": {"name": "Neural Net Processor", "cid": "prop_chip"},
        },
        "events": [
            {"cid": "evt_001", "line": "Sarah runs down the industrial catwalk."},
            {"cid": "evt_002", "line": "The hydraulic press activates with a loud hiss."},
        ],
    }
    (proj_dir / "story_context.json").write_text(json.dumps(story_ctx, indent=2), encoding="utf-8")

    # Add a dummy frame still using PIL
    composed_dir = proj_dir / "frames" / "composed"
    composed_dir.mkdir(parents=True, exist_ok=True)
    from PIL import Image
    test_img = Image.new("RGB", (320, 240), color=(20, 40, 80))
    test_img.save(composed_dir / "frame_0001.png")
    return proj_dir


def test_generate_agent_md(sample_project: Path) -> None:
    content = generate_agent_md(sample_project)
    # The director contract: conversation first, then the order of stages and approvals.
    assert "Conversation first." in content and "Director Boards" in content
    assert sample_project.resolve().as_posix() in content
    # Every skill is named with how it runs, and every power word is there.
    for skill in ("story_atom", "media_style_moodboard", "generate_references", "swap_reference_plate",
                  "frame_director", "video_director"):
        assert f"`{skill}`" in content
    for words in ("live action, real life", "unreal video game asset render", "`anime`", "2D animation", "claymation"):
        assert words in content
    # Clips are seam-contained, 30 s at most; the protocol is the one the studio accepts.
    assert "30-second ceiling" in content and '"stage": "moodboard"' in content
    assert "generate_cover" in content and "{{" not in content
    # The Chat-Write video doctrine rides along.
    assert "Video doctrine (Chat-Write reference)" in content
    assert (sample_project / "agent.md").is_file()


def test_generate_project_manifest_md(sample_project: Path) -> None:
    content = generate_project_manifest_md(sample_project)
    assert "# Project Manifest: Primer Test Story" in content
    assert "**Scope**: `film`" in content
    assert "Sarah Connor" in content
    assert "Steel Foundry" in content
    assert "Neural Net Processor" in content
    assert (sample_project / "project_manifest.md").is_file()


def test_manifest_lists_variants_dialogue_and_wave_provenance(tmp_path: Path) -> None:
    proj_dir = tmp_path / "manifest_variants_project"
    LocalProject.initialize(
        target_dir=proj_dir,
        name="Variant Story",
        scope="trailer",
        media_style="live_action",
        aspect_ratio="16:9",
    )
    story_ctx = {
        "cast": {"cast_courier": {"name": "The Courier", "cid": "cast_courier",
                                  "description": "A quiet fixer",
                                  "reference_image": "references/cast/cast_courier.png"}},
        "locations": {}, "props": {},
        "events": [{"cid": "chr_0002", "line": "The courier unlatches the jig."}],
        "variants": {
            "state_courier_wet": {"cid": "state_courier_wet", "kind": "wardrobe_state",
                                  "owner": "cast_courier", "name": "rain-soaked",
                                  "applies": ["chr_0002"]},
            "subloc_market_stall": {"cid": "subloc_market_stall", "kind": "sublocation",
                                    "owner": "loc_market", "name": "the voice stall", "applies": []},
        },
        "dialogue": [
            {"cid": "dlg_0001", "kind": "dialogue", "speaker_id": "cast_courier",
             "speaker_name": "The Courier", "text": "Keep your voice down.",
             "delivery": "low, urgent", "tone": "", "on_screen": True, "moments": ["chr_0002"]},
        ],
    }
    (proj_dir / "story_context.json").write_text(json.dumps(story_ctx, indent=2), encoding="utf-8")

    content = generate_project_manifest_md(proj_dir)
    assert "## Variants (authored by waves ≤3.5)" in content
    assert "Wardrobe / condition states (1)" in content
    assert "`state_courier_wet` of `cast_courier` — rain-soaked; applies: chr_0002" in content
    assert "Sublocations (1)" in content
    assert "## Dialogue Roster (1 lines)" in content
    assert "**The Courier** (on screen, low, urgent) @ chr_0002" in content
    assert "## Wave Provenance (world stage: Story Atom waves 0.5–3.5)" in content
    # Cast entries point at their plates.
    assert "ref: `references/cast/cast_courier.png`" in content


def test_storyboard_pdf_generation(sample_project: Path) -> None:
    pdf_path = ensure_storyboard_pdf(sample_project)
    assert pdf_path is not None
    assert pdf_path.is_file()
    assert pdf_path.name == "storyboard.pdf"
    assert pdf_path.stat().st_size > 500


def test_prepare_project_context(sample_project: Path) -> None:
    # Add a chat message
    chat_dir = sample_project / "chat"
    chat_dir.mkdir(parents=True, exist_ok=True)
    msg = {"role": "user", "content": "I want a dark sci-fi action short film."}
    (chat_dir / "transcript.jsonl").write_text(json.dumps(msg) + "\n", encoding="utf-8")

    package = prepare_project_context(sample_project)
    assert package.agent_md_path.is_file()
    assert package.manifest_md_path.is_file()
    assert package.transcript_path.is_file()
    assert package.storyboard_pdf_path is not None
    assert "I want a dark sci-fi action short film." in package.priming_prompt
    assert "Neural Net Processor" in package.priming_prompt


def test_cli_session_entrypoint_routes_through_cli_route_without_provider_subprocess(
    sample_project: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace
    from pipeline import context_primer
    from pipeline.llm import cli_route_client

    package = SimpleNamespace(project_dir=sample_project, priming_prompt="primed context",
                              catalog_pdf_path=None, storyboard_pdf_path=None)
    monkeypatch.setattr(context_primer, "prepare_project_context", lambda _root: package)
    prompts: list[tuple[str, dict]] = []

    def routed(provider: str, prompt: str, **kwargs: object) -> dict[str, str]:
        prompts.append((provider, {"prompt": prompt, **kwargs}))
        return {"text": "routed reply"}

    monkeypatch.setattr(cli_route_client, "call", routed)
    monkeypatch.setattr("builtins.input", lambda _prompt: "/exit")
    monkeypatch.setattr(context_primer.subprocess, "run",
                        lambda *_a, **_kw: pytest.fail("provider subprocess must not execute"))

    assert context_primer.launch_cli_session(sample_project, engine="claude") == 0
    assert prompts == []

    inputs = iter(("hello", "/exit"))
    monkeypatch.setattr("builtins.input", lambda _prompt: next(inputs))
    assert context_primer.launch_cli_session(sample_project, engine="claude") == 0
    assert len(prompts) == 1
    assert prompts[0][0] == "claude"
    assert "User Prompt: hello" in prompts[0][1]["prompt"]
    assert "System Instruction: primed context" in prompts[0][1]["prompt"]
