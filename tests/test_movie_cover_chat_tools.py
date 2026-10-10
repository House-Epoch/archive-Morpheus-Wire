from __future__ import annotations

import json
from pathlib import Path
from PIL import Image

import pytest

from pipeline.llm.project_tools import make_project_tool_executor
from pipeline.project_cover import (
    check_cover_ingredients,
    generate_theatrical_movie_cover,
    write_project_cover_fallback,
)
from tests.support.storyatom_project import make_project


def test_check_cover_ingredients_detects_ready_story(tmp_path: Path) -> None:
    project = make_project(
        tmp_path,
        frames=2,
        rendered={"frame_0001", "cast_ada"},
    )
    # Check ingredients on project
    res = check_cover_ingredients(project)
    assert isinstance(res, dict)
    assert res["theatrical_aspect_ratio"] == "2:3"
    assert "ingredients" in res
    assert "score" in res
    assert res["score"] > 0.0
    # Make sure cast member Ada is detected
    assert "Ada" in res["ingredients"]["lead_cast"]


def test_generate_theatrical_movie_cover_creates_2_3_poster(tmp_path: Path) -> None:
    project = make_project(
        tmp_path,
        frames=2,
        rendered={"frame_0001", "cast_ada"},
    )
    res = generate_theatrical_movie_cover(
        project,
        title="The Glass Lighthouse",
        tagline="In the storm, every light is a beacon",
        aspect_ratio="2:3",
        force_regenerate=True,
    )
    assert res["status"] == "succeeded"
    assert res["aspect_ratio"] == "2:3"
    assert res["title"] == "The Glass Lighthouse"
    assert res["tagline"] == "In the storm, every light is a beacon"

    cover_file = project / "reports" / "project_cover.png"
    assert cover_file.is_file()
    assert cover_file.stat().st_size > 1000

    # Verify aspect ratio of generated image is 2:3 (width=1024, height=1536)
    with Image.open(cover_file) as img:
        w, h = img.size
        assert w == 1024
        assert h == 1536
        assert round(w / h, 2) == round(2 / 3, 2)

    # Verify summary and metadata files
    summary_file = project / "reports" / "project_cover_summary.md"
    assert summary_file.is_file()
    summary_text = summary_file.read_text(encoding="utf-8")
    assert "The Glass Lighthouse" in summary_text
    assert "In the storm, every light is a beacon" in summary_text

    meta_file = project / "reports" / "project_cover_meta.json"
    assert meta_file.is_file()
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    assert meta["aspectRatio"] == "2:3"
    assert meta["imagePath"] == "reports/project_cover.png"
    assert meta["generationStatus"] == "generated"

    # Verify manifest was updated
    manifest = json.loads((project / "project_manifest.json").read_text(encoding="utf-8"))
    project_sec = manifest.get("project") or manifest
    assert project_sec.get("coverImagePath") == "reports/project_cover.png"
    assert project_sec.get("aspectRatio") == "2:3"


def test_morpheus_chat_executor_cover_tools(tmp_path: Path) -> None:
    project = make_project(
        tmp_path,
        frames=2,
        rendered={"frame_0001", "cast_ada"},
    )
    execute = make_project_tool_executor(
        project_root=project,
        repo_root=Path(__file__).resolve().parents[1],
        skills_dir=tmp_path / "skills",
    )

    # 1. Test check_cover_ingredients
    check_raw = execute("check_cover_ingredients", "{}")
    check_data = json.loads(check_raw)
    assert "ingredients" in check_data
    assert check_data["theatrical_aspect_ratio"] == "2:3"

    # 2. Test generate_project_cover
    gen_raw = execute(
        "generate_project_cover",
        json.dumps({
            "title": "Chrono Matrix",
            "tagline": "Beyond the timeline",
            "aspect_ratio": "2:3",
            "force_regenerate": True,
        }),
    )
    gen_data = json.loads(gen_raw)
    assert gen_data["status"] == "succeeded"
    assert gen_data["aspect_ratio"] == "2:3"
    assert gen_data["title"] == "Chrono Matrix"

    # Confirm cover file exists and is valid 2:3
    cover_png = project / "reports" / "project_cover.png"
    assert cover_png.is_file()
    with Image.open(cover_png) as img:
        assert img.size == (1024, 1536)
