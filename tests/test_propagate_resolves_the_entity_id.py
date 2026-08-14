"""A name the model rebuilt must not become a filename nobody owns.

`_locate_forgiving` exists because the model reconstructs ids out of display
names — "Julie Rivera" becomes `julie` or `cast_julie_rivera` — even on the turn
straight after resolve_reference handed it `cast_julie`. Its docstring records
that this was seen "on every single live run of the Phycho Cheer hair edit, on
the read AND then again on the write".

The inject door tolerates it. `update_entity_reference_and_propagate` did not,
and its failure was worse than a clean miss: an unknown id fell through to
`cast_composite_path(target)`, which fabricated a path for a character that does
not exist under that id. Live, that surfaced as

    update_entity_reference_and_propagate: FileNotFoundError: reference image
    cast/composites/julie_ref.png is not on local disk and could not be
    hydrated from storage

naming a file nobody should ever have looked for, while the real reference sat
at cast/composites/cast_julie_ref.png. A wrong name has to be reported as a
wrong name.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.llm import project_tools
from pipeline.llm.project_tools import make_project_tool_executor

REF_REL = "cast/composites/cast_julie_ref.png"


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
                        for n in ("outline", "entity", "references", "script", "timeline", "video")
                    ],
                },
                "cast": [{"cast_id": "cast_julie", "name": "Julie Rivera"}],
                "locations": [], "props": [], "scenes": [], "beats": [],
                "frames": [], "dialogue": [], "dirty": [], "injects": [],
            }
        ),
        encoding="utf-8",
    )
    local = project / REF_REL
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_bytes(b"\x89PNG local-copy")
    return project


@pytest.fixture
def edit_calls(monkeypatch):
    seen: list[dict] = []

    class _Response:
        @staticmethod
        def raise_for_status() -> None:
            return None

        @staticmethod
        def json() -> dict:
            return {"ok": True, "prediction_id": "pred_1"}

    def _post(url: str, json: dict | None = None, **kwargs) -> _Response:
        payload = json or {}
        seen.append({"url": url, **payload})
        out = Path(payload["output_path"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x89PNG edited")
        return _Response()

    monkeypatch.setattr(project_tools.httpx, "post", _post)
    return seen


def _run(project: Path, entity_id: str) -> dict:
    execute = make_project_tool_executor(
        project_root=project, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )
    return json.loads(
        execute(
            "update_entity_reference_and_propagate",
            json.dumps({
                "entity_kind": "cast",
                "entity_id": entity_id,
                "reference_edit_prompt": "blunt platinum bob, chin-length",
                "propagate": False,
            }),
        )
    )


@pytest.mark.parametrize("guessed", ["julie", "cast_julie_rivera", "cast_julie"])
def test_an_id_rebuilt_from_the_name_still_finds_the_character(
    tmp_path: Path, guessed: str, edit_calls
) -> None:
    project = _project(tmp_path)

    report = _run(project, guessed)

    assert report["entity_id"] == "cast_julie", (
        f"{guessed!r} was not corrected to the canonical id"
    )
    assert edit_calls, "no image edit ran"
    assert Path(edit_calls[0]["input_path"]).read_bytes() == b"\x89PNG local-copy", (
        "the edit ran against a fabricated path, not the real reference"
    )


def test_an_unknown_character_is_named_as_such(tmp_path: Path, edit_calls) -> None:
    """Not 'missing image' three layers away — 'no such entity', with the ids."""
    project = _project(tmp_path)

    with pytest.raises(ValueError) as excinfo:
        _run(project, "cast_moriarty")

    message = str(excinfo.value)
    assert "cast_moriarty" in message
    assert "cast_julie" in message, "the real ids were not offered"
    assert "composites" not in message, "a path was fabricated for an unknown id"
    assert not edit_calls, "an image edit ran for a character that does not exist"
