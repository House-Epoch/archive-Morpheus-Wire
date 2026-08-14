from __future__ import annotations

import json
from pathlib import Path

from web.workspace_graph import resolve_story_atom_state_upload


def _write_sa_project(root: Path) -> Path:
    sandbox = root / "story_atom" / "sandbox"
    graph_dir = sandbox / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {"cid": "cast_lyra", "type": "cast", "fields": {"name": "Lyra"}},
                    {
                        "cid": "state_lyra_departure_travel",
                        "type": "state",
                        "fields": {
                            "name": "Departure travel",
                            "age_id": "age_lyra_adult",
                            "cast_id": "cast_lyra",
                        },
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    return root


def test_sa_state_resolve_accepts_bare_and_age_prefixed_tags(tmp_path: Path) -> None:
    project = _write_sa_project(tmp_path)
    expected = "cast/variants/cast_lyra_age_lyra_adult_state_lyra_departure_travel.png"

    bare = resolve_story_atom_state_upload(
        project, "cast", "cast_lyra", "state_lyra_departure_travel"
    )
    assert bare is not None
    assert bare[0] == expected

    prefixed = resolve_story_atom_state_upload(
        project, "cast", "cast_lyra", "age_lyra_adult:state_lyra_departure_travel"
    )
    assert prefixed is not None
    assert prefixed[0] == expected


def test_sa_state_resolve_returns_none_for_unknown_state(tmp_path: Path) -> None:
    project = _write_sa_project(tmp_path)
    assert (
        resolve_story_atom_state_upload(project, "cast", "cast_lyra", "state_missing")
        is None
    )
