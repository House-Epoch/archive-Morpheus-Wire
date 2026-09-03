"""Build one small, unmistakably test-only Story Atom project.

The rebuild suites use this instead of inventing subtly different graph
shapes in every test.  Authored facts live in the Story Atom graph; rendered
facts live only in Morpheus production state.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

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
    picture_count = max(frames, pages if app_scope == "comic" else 0)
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

    for index in range(1, pages + 1):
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
    known_cids = {str(node["cid"]) for node in nodes}
    for cid in sorted({str(value) for value in rendered}):
        if cid not in known_cids:
            raise ValueError(f"rendered cid is not in fixture graph: {cid}")
        is_video = cid.startswith("video_")
        suffix = ".mp4" if is_video else ".png"
        folder = "video/clips" if is_video else "frames"
        artifact_id = f"{folder}/{cid}{suffix}"
        artifact_path = project / artifact_id
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_bytes(b"test fixture artifact")
        stamp_artifact(
            state,
            cid,
            kind="video" if is_video else "image",
            status="complete",
            **({"video_artifact_id": artifact_id} if is_video else {"image_artifact_id": artifact_id}),
        )
    production_path = project / "graph" / "production_state.json"
    production_path.parent.mkdir(parents=True, exist_ok=True)
    production_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return project
