"""Test DropBox ingestion and name tagging in Morpheus Wire."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.visual_references import (
    find_system_font,
    ingest_user_reference,
    normalize_visual_references,
    render_name_label,
    tag_reference,
)
from media.ffmpeg_runner import run_ffmpeg


def _make_dummy_image(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Generate a solid 200x200 PNG using ffmpeg lavfi
    run_ffmpeg(["-y", "-f", "lavfi", "-i", "color=c=blue:s=200x200:d=1", "-frames:v", "1", str(path)])
    return path


def test_find_system_font() -> None:
    font = find_system_font()
    assert font is not None
    assert Path(font).is_file()


def test_render_name_label(tmp_path: Path) -> None:
    src = _make_dummy_image(tmp_path / "person.png")
    out = tmp_path / "person.tag-arthur.png"
    result = render_name_label(src, "Arthur Pendelton", out)
    assert Path(result).is_file()
    assert Path(result).stat().st_size > 0


def test_tag_reference(tmp_path: Path) -> None:
    # Set up project structure
    project_dir = tmp_path / "project"
    source_files = project_dir / "source_files"
    source_files.mkdir(parents=True)
    
    src = _make_dummy_image(source_files / "captain.png")
    onboarding_path = source_files / "onboarding_config.json"
    onboarding_data = {
        "visualReferences": [
            {
                "id": "cast_captain",
                "path": "source_files/captain.png",
                "label": "The Captain",
                "type": "cast",
            }
        ],
        "sourceFiles": ["source_files/captain.png"],
    }
    onboarding_path.write_text(json.dumps(onboarding_data, indent=2), encoding="utf-8")
    
    res = tag_reference(project_dir, "cast_captain", "Captain John")
    assert res["characterLabel"] == "Captain John"
    assert "source_files/captain.tag-captain-john.png" in res["labeledPath"]
    assert (project_dir / res["labeledPath"]).is_file()
    
    # Check onboarding_config.json updated
    saved_onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
    saved_ref = saved_onboarding["visualReferences"][0]
    assert saved_ref["characterLabel"] == "Captain John"
    assert saved_ref["labeledPath"] == res["labeledPath"]
    
    # Check visual_references.md updated
    manifest_path = source_files / "visual_references.md"
    assert manifest_path.is_file()
    content = manifest_path.read_text(encoding="utf-8")
    assert "Captain John" in content
    assert "labeled_path" in content


def test_ingest_user_reference(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj2"
    user_upload = _make_dummy_image(tmp_path / "raw_uploads" / "my_hero.png")
    
    ref = ingest_user_reference(
        project_dir,
        user_upload,
        name="Elena Croft",
        ref_type="cast",
        target_node_id="cast_elena",
    )
    
    assert ref["bypass_generation"] is True
    assert ref["characterLabel"] == "Elena Croft"
    assert "tag-elena-croft.png" in ref["labeledPath"]
    assert (project_dir / ref["labeledPath"]).is_file()
    assert (project_dir / ref["path"]).is_file()
    
    manifest_text = (project_dir / "source_files" / "visual_references.md").read_text(encoding="utf-8")
    assert "Elena Croft" in manifest_text
    assert "bypass_generation: true" in manifest_text
    assert "target_node_id: cast_elena" in manifest_text
