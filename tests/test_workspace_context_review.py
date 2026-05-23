from __future__ import annotations

import json
from pathlib import Path

import web.workspace_api as workspace_api
import web.workspace_context_review as workspace_context_review


def test_write_context_review_from_graph_mirrors_entities(tmp_path: Path) -> None:
    source_dir = tmp_path / "source_files"
    source_dir.mkdir()
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({
            "extraDetails": "Start | idea",
            "visualReferences": [
                {"path": "source_files/mood.png", "label": "subway tone", "type": "aesthetic"}
            ],
        }),
        encoding="utf-8",
    )
    (source_dir / "mood.png").write_bytes(b"image")
    graph_path = tmp_path / "graph" / "narrative_graph.json"
    graph_path.parent.mkdir()
    graph_path.write_text(
        json.dumps(
            {
                "cast": {
                    "cast_nova": {
                        "name": "Nova",
                        "story_summary": "Lead | pilot",
                        "identity": {"head": "round", "eyes": "bright"},
                        "composite_path": "cast/composites/cast_nova_ref.png",
                        "state_variants": {"storm": {"name": "Storm", "description": "Rain soaked"}},
                    }
                },
                "locations": {
                    "loc_rooftop": {
                        "name": "Rooftop",
                        "story_summary": "Antenna perch",
                        "primary_image_path": "locations/primary/loc_rooftop_ref.png",
                    }
                },
                "props": {
                    "prop_pager": {
                        "name": "Pager",
                        "description": "Signal device",
                        "image_path": "props/generated/prop_pager_ref.png",
                        "state_variants": {"lit": {"name": "Lit", "operation": "glowing"}},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    output = workspace_context_review.write_context_review_from_graph(tmp_path)
    text = output.read_text(encoding="utf-8")

    assert output == source_dir / "context_review.md"
    assert "Start / idea" in text
    assert "///VisualReferenceSeed" in text
    assert "/:namebox=subway tone" in text
    assert "///Cast" in text
    assert "/:description=Lead / pilot" in text
    assert "/:reference_image_path=cast/composites/cast_nova_ref.png" in text
    assert "///Locations" in text
    assert "///Props" in text
    assert "//:State" in text


def test_workspace_api_reexports_context_review_helpers() -> None:
    assert workspace_api._context_review_field is workspace_context_review._context_review_field
    assert workspace_api._context_review_entity_image is workspace_context_review._context_review_entity_image
    assert workspace_api.write_context_review_from_graph is workspace_context_review.write_context_review_from_graph
