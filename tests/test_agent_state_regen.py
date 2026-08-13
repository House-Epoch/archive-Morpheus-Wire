"""Regenerating one empty state must not redraw the cast base."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.llm.project_tools import make_project_tool_executor


def _project(tmp_path: Path) -> Path:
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
                        for n in (
                            "outline",
                            "entity",
                            "references",
                            "script",
                            "timeline",
                            "video",
                        )
                    ],
                },
                "cast": [
                    {
                        "cast_id": "cast_mei",
                        "name": "Mei",
                        "states": [
                            {
                                "state_id": "state_mei_bridal_flowering",
                                "age_id": "age_mei_adolescent",
                                "label": "bridal red",
                            }
                        ],
                    }
                ],
                "ages": [
                    {
                        "age_id": "age_mei_adolescent",
                        "cast_id": "cast_mei",
                        "source_age_id": "age_mei_adolescent",
                        "label": "adolescent",
                        "states": [
                            {
                                "state_id": "state_mei_bridal_flowering",
                                "age_id": "age_mei_adolescent",
                                "label": "bridal red",
                            }
                        ],
                    }
                ],
                "locations": [],
                "props": [],
                "scenes": [],
                "beats": [],
                "frames": [],
                "dialogue": [],
                "dirty": [],
                "injects": [],
            }
        ),
        encoding="utf-8",
    )
    base = project / "cast" / "composites" / "cast_mei_ref.png"
    base.parent.mkdir(parents=True, exist_ok=True)
    base.write_bytes(b"\x89PNG base")
    return project


def test_propagate_regen_with_state_tag_calls_state_renderer(
    tmp_path: Path, monkeypatch
) -> None:
    seen: list[str] = []

    def _fake_state(root, state_id, **kwargs):
        seen.append(state_id)
        return {
            "ok": True,
            "graph_image_path": (
                "cast/variants/cast_mei_age_mei_adolescent_state_mei_bridal_flowering.png"
            ),
        }

    monkeypatch.setattr("pipeline.agent.render_v5.render_cast_state", _fake_state)
    execute = make_project_tool_executor(
        project_root=_project(tmp_path),
        repo_root=Path.cwd(),
        skills_dir=Path.cwd(),
    )
    out = json.loads(
        execute(
            "update_entity_reference_and_propagate",
            json.dumps(
                {
                    "entity_kind": "cast",
                    "entity_id": "cast_mei",
                    "state_tag": "state_mei_bridal_flowering",
                    "regenerate_reference": True,
                    "propagate": False,
                }
            ),
        )
    )
    assert seen == ["state_mei_bridal_flowering"]
    assert out["ok"] is True
    steps = [step["step"] for step in out["steps"]]
    assert "regenerate_state_reference" in steps
    assert "regenerate_reference" not in steps
