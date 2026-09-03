"""Build one small, unmistakably test-only Story Atom project.

The rebuild suites use this instead of inventing subtly different graph
shapes in every test.  Authored facts live in the Story Atom graph; rendered
facts live only in Morpheus production state.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from media.paths import (
    cast_age_identity_path,
    cast_composite_path,
    cast_state_variant_rel,
    frame_image_path,
    frame_video_path,
    location_primary_path,
    prop_image_path,
    prop_variant_path,
)
from pipeline.storyatom.production_state import empty_state, stamp_artifact


def make_project(
    tmp_path: Path,
    *,
    scope: str = "short-film",
    frames: int = 2,
    pages: int = 0,
    rendered: Iterable[str] = frozenset(),
) -> Path:
    """Write a minimal v1.5 graph and production overlay.

    ``rendered`` contains authored cids.  Picture, video-leaf, entity-leaf,
    and page cids are all accepted; matching durable placeholder files are
    created so availability checks exercise the real filesystem contract.
    """
    project = tmp_path / f"test_fixture_storyatom_{scope.replace('-', '_')}"
    graph_dir = project / "story_atom" / "test_fixture_storyatom" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)

    app_scope = {
        "short-film": "short_story",
        "feature-length": "film",
    }.get(scope, scope)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps(
            {
                "projectId": f"test_fixture_storyatom_{scope.replace('-', '_')}",
                "projectName": "Test Fixture Story Atom",
                "projectScope": app_scope,
                "projectScopes": [app_scope],
                "mediaStyle": "live_clear",
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    nodes: list[dict[str, object]] = [
        {"cid": "cast_ada", "fields": {"name": "Ada"}},
        {
            "cid": "age_ada_adult",
            "fields": {"cast_id": "cast_ada", "band": "adult"},
        },
        {
            "cid": "state_ada_ready",
            "fields": {
                "cast_id": "cast_ada",
                "age_id": "age_ada_adult",
                "name": "ready",
            },
        },
        {"cid": "loc_workshop", "fields": {"name": "Workshop"}},
        {
            "cid": "subloc_workbench",
            "fields": {"location_id": "loc_workshop", "name": "Workbench"},
        },
        {
            "cid": "prop_key",
            "fields": {"name": "Brass key", "modes": ["mode_key_held"]},
        },
        {
            "cid": "mode_key_held",
            "fields": {"prop_id": "prop_key", "name": "held"},
        },
        {"cid": "scene_0001", "fields": {"number": 1, "title": "Arrival"}},
        {
            "cid": "beat_0001",
            "fields": {"scene_id": "scene_0001", "ordinal": 1, "summary": "Ada arrives."},
        },
    ]

    picture_prefix = "panel" if app_scope == "comic" else "frame"
    # A comic panel must always point at an authored page. ``pages`` is the
    # explicit comic count; ``frames`` remains a convenient fallback for calls
    # that only override the scope.
    page_count = max(0, pages if pages > 0 else frames) if app_scope == "comic" else max(0, pages)
    picture_count = page_count if app_scope == "comic" else max(0, frames)
    for index in range(1, picture_count + 1):
        picture_cid = f"{picture_prefix}_{index:04d}"
        fields: dict[str, object] = {
            "scene_id": "scene_0001",
            "beat_id": "beat_0001",
            "delivery_order": index,
            "composition": f"Ada crosses the workshop, shot {index}.",
            "subjects": ["cast_ada"],
            "location": "loc_workshop",
        }
        if app_scope == "comic":
            fields["page_id"] = f"page_{index:04d}"
        nodes.extend(
            [
                {"cid": picture_cid, "fields": fields},
                {
                    "cid": f"image_{picture_cid}",
                    "fields": {"of": picture_cid, "prompt": f"Draw {picture_cid}."},
                },
                {
                    "cid": f"video_{picture_cid}",
                    "fields": {"of": picture_cid, "prompt": f"Animate {picture_cid}."},
                },
            ]
        )

    for index in range(1, page_count + 1):
        nodes.append(
            {
                "cid": f"page_{index:04d}",
                "fields": {"number": index, "scene_id": "scene_0001"},
            }
        )

    (graph_dir / "project_graph.json").write_text(
        json.dumps({"schema": "storyatom.graph/v1.5", "nodes": nodes}, indent=2),
        encoding="utf-8",
    )

    state = empty_state()
    node_by_cid = {str(node["cid"]): node for node in nodes}
    known_cids = set(node_by_cid)
    for cid in sorted({str(value) for value in rendered}):
        if cid not in known_cids:
            raise ValueError(f"rendered cid is not in fixture graph: {cid}")
        node = node_by_cid[cid]
        fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
        stamped_cid = cid
        kind = "image"
        pointer = "image_artifact_id"
        if cid.startswith("video_"):
            picture_id = str(fields.get("of") or cid.removeprefix("video_"))
            artifact_id = frame_video_path(picture_id)
            kind = "video"
            pointer = "video_artifact_id"
        elif cid.startswith("image_"):
            stamped_cid = str(fields.get("of") or cid.removeprefix("image_"))
            artifact_id = frame_image_path(stamped_cid)
        elif cid.startswith(("frame_", "panel_")):
            artifact_id = frame_image_path(cid)
        elif cid.startswith("page_"):
            artifact_id = f"comic/pages/{cid}.png"
            kind = "comic_page"
        elif cid.startswith("cast_"):
            artifact_id = cast_composite_path(cid)
            kind = "cast_base"
        elif cid.startswith("age_"):
            artifact_id = cast_age_identity_path(str(fields.get("cast_id") or ""), cid)
            kind = "cast_age"
        elif cid.startswith("state_"):
            artifact_id = cast_state_variant_rel(
                str(fields.get("cast_id") or ""),
                state_id=cid,
                age_id=str(fields.get("age_id") or ""),
            )
            kind = "cast_state"
        elif cid.startswith(("loc_", "subloc_")):
            artifact_id = location_primary_path(cid)
            kind = "location_base" if cid.startswith("loc_") else "location_variant"
        elif cid.startswith("prop_"):
            artifact_id = prop_image_path(cid)
            kind = "prop_base"
        elif cid.startswith("mode_"):
            artifact_id = prop_variant_path(str(fields.get("prop_id") or ""), cid)
            kind = "prop_state"
        else:
            raise ValueError(f"rendered cid has no canonical fixture media path: {cid}")
        artifact_path = project / artifact_id
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_bytes(b"test fixture artifact")
        stamp_artifact(
            state,
            stamped_cid,
            kind=kind,
            status="complete",
            **{pointer: artifact_id},
        )
    production_path = project / "graph" / "production_state.json"
    production_path.parent.mkdir(parents=True, exist_ok=True)
    production_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return project
