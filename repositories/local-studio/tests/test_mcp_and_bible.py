"""Test Story Atom MCP toolset, Story Bible generation, and dynamic scope."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from core.local_project import LocalProject
from mcp.morpheus_mcp_server import MorpheusMCPServer


@pytest.fixture
def project(tmp_path: Path) -> LocalProject:
    proj_dir = tmp_path / "test_story_project"
    return LocalProject.initialize(target_dir=proj_dir, name="MCP Story Test")


def test_project_default_scope_is_agnostic(project: LocalProject) -> None:
    assert project.manifest.scope == "agnostic"
    project.update_scope("comic")
    assert project.manifest.scope == "comic"
    # Check onboarding file
    onboarding = json.loads(project.config_path.read_text(encoding="utf-8"))
    assert onboarding["projectScope"] == "comic"


@pytest.mark.asyncio
async def test_mcp_generate_story_bible(project: LocalProject) -> None:
    server = MorpheusMCPServer()
    # Mock story node in project
    res = await server._tool_generate_story_bible({"project_path_or_id": str(project.root)})
    assert res.get("status") == "bible_generated"
    assert (project.root / "creative_output" / "atom_outline.md").is_file()
    assert (project.root / "bible" / "bible_cast.json").is_file()
    assert (project.root / "bible" / "bible_locations.json").is_file()
    assert (project.root / "bible" / "bible_props.json").is_file()
    assert (project.root / "bible" / "bible_summary.json").is_file()


@pytest.mark.asyncio
async def test_mcp_ingest_dropbox_reference(project: LocalProject, tmp_path: Path) -> None:
    server = MorpheusMCPServer()
    
    # Create fake image
    img = tmp_path / "avatar.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    
    res = await server._tool_ingest_dropbox_reference({
        "project_path_or_id": str(project.root),
        "file_path": str(img),
        "name": "Commander Vane",
        "ref_type": "cast",
        "target_node_id": "cast_vane",
    })
    
    assert res.get("status") == "ingested"
    assert res.get("bypass_generation") is True
    ref = res["reference"]
    assert ref["characterLabel"] == "Commander Vane"
    assert ref["bypass_generation"] is True
    assert (project.root / ref["path"]).is_file()


@pytest.mark.asyncio
async def test_mcp_tag_character_reference(project: LocalProject) -> None:
    server = MorpheusMCPServer()
    
    # Ingest first
    img = project.root / "source_files" / "pilot.png"
    img.parent.mkdir(parents=True, exist_ok=True)
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    
    onboarding_data = {
        "visualReferences": [
            {
                "id": "cast_pilot",
                "path": "source_files/pilot.png",
                "label": "The Pilot",
                "type": "cast",
            }
        ],
        "sourceFiles": ["source_files/pilot.png"],
    }
    project.config_path.write_text(json.dumps(onboarding_data, indent=2), encoding="utf-8")
    
    res = await server._tool_tag_character_reference({
        "project_path_or_id": str(project.root),
        "ref_id_or_path": "cast_pilot",
        "name": "Ace Cooper",
    })
    
    assert res.get("status") == "tagged"
    assert res["reference"]["characterLabel"] == "Ace Cooper"
    assert "source_files/pilot.tag-ace-cooper.png" in res["labeled_path"]
