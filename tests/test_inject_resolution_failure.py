"""A projection failure must not look like "no edit was ever made".

`_resolved_payload` caught every exception and returned the AUTHORED payload —
which its own docstring calls the exact pairing that produced a fabricated "I
read it back and it's already there". Serving pre-edit values as current is the
worst available outcome: the user sees their change missing, the agent verifies
against the same wrong read, and nothing records that resolution failed.

It stays non-fatal — a malformed inject must not brick a workspace — but it is
now loud and labelled.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from web import workspace_graph_v5


def _project(tmp_path: Path, injects: list[dict]) -> Path:
    project = tmp_path / "proj"
    (project / "graph").mkdir(parents=True)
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
                "cast": [{"cast_id": "cast_julie", "name": "Julie Rivera",
                          "phenotype": {"hair": "loose waves"}}],
                "locations": [], "props": [], "scenes": [], "beats": [],
                "frames": [], "dialogue": [], "dirty": [],
                "injects": injects,
            }
        ),
        encoding="utf-8",
    )
    return project


_GOOD_INJECT = {
    "inject_id": "inj_1", "kind": "entity", "target_id": "cast_julie",
    "fields": {"phenotype": {"hair": "blunt platinum bob"}},
    "reason": "morpheus_edit", "actor": "morpheus", "status": "active",
}


def test_a_healthy_inject_still_resolves(tmp_path: Path) -> None:
    payload = workspace_graph_v5.load_graph_v5(_project(tmp_path, [_GOOD_INJECT]))

    assert payload["cast"][0]["phenotype"]["hair"] == "blunt platinum bob"
    assert "inject_resolution_error" not in payload


def test_a_failure_is_labelled_rather_than_silently_authored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    project = _project(tmp_path, [_GOOD_INJECT])

    def _boom(_graph):
        raise RuntimeError("projection exploded")

    monkeypatch.setattr("pipeline.agent.graph_sdk.resolve_injects", _boom)

    with caplog.at_level(logging.ERROR):
        payload = workspace_graph_v5.load_graph_v5(project)

    # Non-fatal: the workspace still loads.
    assert payload["cast"][0]["name"] == "Julie Rivera"
    # But a reader can tell "no override applies" from "it could not be applied".
    assert "projection exploded" in payload["inject_resolution_error"]
    assert any("inject_resolution_failed" in r.message for r in caplog.records)


def test_a_project_with_no_injects_is_untouched(tmp_path: Path) -> None:
    """The hot path must not pay to discover there was nothing to apply."""
    payload = workspace_graph_v5.load_graph_v5(_project(tmp_path, []))

    assert payload["cast"][0]["phenotype"]["hair"] == "loose waves"
    assert "inject_resolution_error" not in payload
