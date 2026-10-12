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
    POWER_WORDS_DOCTRINE,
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
    assert "Morpheus Wire: Autonomous Creative Co-Director Contract" in content
    assert "free co-director" in content
    assert "The 4 Discovery Questions" in content
    assert "The Mold Rule" in content
    assert "Mandatory Power Words Doctrine" in content
    assert "live action" in content
    assert "unreal video game asset render" in content
    assert "anime" in content
    assert "2D animation" in content
    assert "claymation" in content
    assert "Deterministic Reference Generation" in content
    assert "ChatRight Directing Reference" in content
    assert (sample_project / "agent.md").is_file()


def test_generate_project_manifest_md(sample_project: Path) -> None:
    content = generate_project_manifest_md(sample_project)
    assert "# Project Manifest: Primer Test Story" in content
    assert "**Scope**: `film`" in content
    assert "Sarah Connor" in content
    assert "Steel Foundry" in content
    assert "Neural Net Processor" in content
    assert (sample_project / "project_manifest.md").is_file()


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
