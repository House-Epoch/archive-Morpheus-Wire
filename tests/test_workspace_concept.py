from __future__ import annotations

from pathlib import Path

import web.workspace_api as workspace_api
import web.workspace_concept as workspace_concept


def test_build_creative_concept_uses_onboarding_details_and_sources(tmp_path: Path) -> None:
    source_dir = tmp_path / "source_files"
    source_dir.mkdir()
    (source_dir / "notes.md").write_text("Source notes", encoding="utf-8")
    (source_dir / "mood.png").write_bytes(b"image")

    concept = workspace_concept._build_creative_concept(
        tmp_path,
        {"projectName": "Signal Film"},
        {
            "extraDetails": "A rooftop signal.\nSecond line.",
            "genre": ["thriller", "sci-fi"],
            "mood": "tense",
            "visualReferences": [
                {"path": "source_files/mood.png", "label": "storm mood", "type": "aesthetic"}
            ],
        },
    )

    assert concept["title"] == "Signal Film"
    assert concept["logline"] == "A rooftop signal."
    assert concept["synopsis"] == "A rooftop signal.\nSecond line."
    assert concept["genre"] == "thriller, sci-fi"
    assert concept["tone"] == "tense"
    assert concept["sourceDocuments"][0]["name"] == "notes.md"
    assert concept["visualReferences"][0]["label"] == "storm mood"
    assert concept["visualReferences"][0]["imageUrl"].startswith("/api/projects/")


def test_build_creative_concept_falls_back_to_pitch(tmp_path: Path) -> None:
    source_dir = tmp_path / "source_files"
    source_dir.mkdir()
    (source_dir / "pitch.md").write_text("Pitch logline.", encoding="utf-8")

    concept = workspace_concept._build_creative_concept(tmp_path, {}, {"projectName": "Pitch Project"})

    assert concept["title"] == "Pitch Project"
    assert concept["logline"] == "Pitch logline."
    assert concept["sourceText"] == "Pitch logline."


def test_build_creative_concept_coerces_powershell_dict_extra_details(tmp_path: Path) -> None:
    """PowerShell ConvertTo-Json can store Get-Content strings as objects with value."""
    concept = workspace_concept._build_creative_concept(
        tmp_path,
        {"projectName": "Orchid"},
        {
            "extraDetails": {
                "value": "A stone waits under glass.\nSecond line.",
                "PSPath": "C:\\fake\\pitch.md",
                "PSChildName": "pitch.md",
            }
        },
    )
    assert concept["logline"] == "A stone waits under glass."
    assert "stone waits" in concept["synopsis"]


def test_workspace_api_reexports_creative_concept_helper() -> None:
    assert workspace_api._build_creative_concept is workspace_concept._build_creative_concept
