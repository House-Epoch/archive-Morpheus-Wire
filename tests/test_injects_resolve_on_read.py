"""Readers resolve injects; writers do not. Both halves matter.

Readers must resolve, or an agent edit is invisible in the Studio and
unverifiable by the agent — the pairing that produced a fabricated "I read it
back and it's already there".

Writers must NOT resolve, or the next unrelated patch saves the override into
the authored node and it stops being an override: the base absorbs it and the
edit can no longer be undone, nor survive Story Atom re-authoring.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from web.workspace_graph_v5 import (
    load_graph_v5,
    load_graph_v5_authored,
    patch_direct_graph_node,
)


def _write(project: Path, injects: list[dict]) -> None:
    (project / "graph").mkdir(parents=True, exist_ok=True)
    (project / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "project": {
                    "project_id": "p",
                    "pipeline_engine": PIPELINE_ENGINE,
                    "gates": [
                        {"name": n, "status": "approved", "revision": 1}
                        for n in ("outline", "entity", "references", "script", "timeline", "video")
                    ],
                },
                "cast": [{"cast_id": "cast_ines", "name": "Ines Varo"}],
                "locations": [{"location_id": "loc_rig", "name": "Anvil Nine"}],
                "props": [],
                "scenes": [],
                "beats": [],
                "frames": [],
                "dialogue": [],
                "dirty": [],
                "injects": injects,
            }
        ),
        encoding="utf-8",
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    _write(
        root,
        [
            {
                "inject_id": "inj_1",
                "kind": "entity",
                "target_id": "loc_rig",
                "fields": {"name": "Deepwater Sixteen"},
                "status": "active",
            }
        ],
    )
    return root


def _location_name(payload: dict) -> str:
    return payload["locations"][0]["name"]


def test_readers_see_the_inject(project: Path) -> None:
    assert _location_name(load_graph_v5(project)) == "Deepwater Sixteen"


def test_the_authored_loader_does_not(project: Path) -> None:
    assert _location_name(load_graph_v5_authored(project)) == "Anvil Nine"


def test_a_withdrawn_inject_is_not_resolved(tmp_path: Path) -> None:
    root = tmp_path / "withdrawn"
    _write(
        root,
        [
            {
                "inject_id": "inj_1",
                "kind": "entity",
                "target_id": "loc_rig",
                "fields": {"name": "Deepwater Sixteen"},
                "status": "withdrawn",
            }
        ],
    )
    assert _location_name(load_graph_v5(root)) == "Anvil Nine"


def test_an_unrelated_patch_does_not_absorb_the_inject(project: Path) -> None:
    """The dangerous case: a writer that read resolved values would save them.

    Patching the CAST must leave the LOCATION's authored name alone. If it does
    not, the override has been folded into the base and can never be undone.
    """
    patch_direct_graph_node(
        project, "cast", "cast_ines", {"name": "Ines Varo-Kest"}, reason="test"
    )

    assert _location_name(load_graph_v5_authored(project)) == "Anvil Nine"
    assert _location_name(load_graph_v5(project)) == "Deepwater Sixteen"
    # The unrelated edit itself still landed.
    assert load_graph_v5_authored(project)["cast"][0]["name"] == "Ines Varo-Kest"


def test_a_graph_with_no_injects_is_returned_untouched(tmp_path: Path) -> None:
    """The common case must not pay to validate a whole graph for nothing."""
    root = tmp_path / "clean"
    _write(root, [])

    assert load_graph_v5(root) == load_graph_v5_authored(root)
