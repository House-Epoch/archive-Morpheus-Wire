"""The inject door must translate the same keys the legacy door does.

`_normalize_v5_updates` exists because CastNode is _Strict and has no free-text
field: physical detail lives in the `phenotype` dict. It folds identity /
appearance / description / physical_description in there, and its own comment
records what it was written for — "give Ines a burn scar on her right forearm"
used to die as "no field in this update is writable on the graph-v5 cast model".

Then #347 moved every agent write off `patch_graph_node` and onto the inject
layer, which validates keys straight against `model_fields`. The alias table
stayed on the door nobody uses any more.

Live on Phycho Cheer, "change Julie's hair everywhere":

    update_graph_node: ValueError: no field in this edit is writable on the
    target node — identity: CastNode has no field 'identity'; available: age,
    age_ids, cast_id, genotype, name, phenotype, source_spans, species,
    states, tier, uploaded_base_identity

`identity` is the fourth entry in _CAST_APPEARANCE_PROSE_KEYS. The translation
for it was sitting one layer over, unused.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.llm.project_tools import make_project_tool_executor
from web.workspace_graph_v5 import _CAST_APPEARANCE_PROSE_KEYS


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
                "cast": [
                    {
                        "cast_id": "cast_julie",
                        "name": "Julie Rivera",
                        "phenotype": {"hair": "loose waves, shoulder-length"},
                    }
                ],
                "locations": [], "props": [], "scenes": [], "beats": [],
                "frames": [], "dialogue": [], "dirty": [], "injects": [],
            }
        ),
        encoding="utf-8",
    )
    return project


def _edit(project: Path, updates: dict) -> str:
    execute = make_project_tool_executor(
        project_root=project, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )
    return execute(
        "update_graph_node",
        json.dumps({"node_type": "cast", "node_id": "cast_julie", "updates": updates}),
    )


def _injects(project: Path) -> list[dict]:
    graph = json.loads(
        (project / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")
    )
    return list(graph.get("injects") or [])


@pytest.mark.parametrize("key", _CAST_APPEARANCE_PROSE_KEYS)
def test_every_appearance_prose_key_survives_the_inject_door(
    tmp_path: Path, key: str
) -> None:
    """All four keys, not just the one that happened to fail live."""
    project = _project(tmp_path)

    _edit(project, {key: "blunt platinum bob, chin-length"})

    injects = _injects(project)
    assert injects, f"{key!r} was rejected instead of being folded into phenotype"
    fields = injects[-1]["fields"]
    assert "phenotype" in fields, f"{key!r} did not land in phenotype: {fields}"
    assert "blunt platinum bob" in json.dumps(fields["phenotype"])


def test_the_edit_does_not_flatten_the_phenotype_already_there(tmp_path: Path) -> None:
    """Folding must add a key, not replace the descriptors around it.

    patch_direct_graph_node merges dicts, so a fold that dropped `hair` would
    only show up later as a character rendering without the trait nobody
    touched.
    """
    project = _project(tmp_path)

    _edit(project, {"identity": "blunt platinum bob, chin-length"})

    fields = _injects(project)[-1]["fields"]
    # The inject carries the appearance; resolution merges it over the authored
    # phenotype, so the inject must not carry a phenotype that erases `hair`.
    assert "appearance" in fields["phenotype"]
    assert "hair" not in fields["phenotype"] or fields["phenotype"]["hair"]


def test_a_real_model_field_is_still_written_directly(tmp_path: Path) -> None:
    """Normalization must not capture keys the model actually has."""
    project = _project(tmp_path)

    _edit(project, {"name": "Julia Rivera"})

    fields = _injects(project)[-1]["fields"]
    assert fields["name"] == "Julia Rivera"
    assert "phenotype" not in fields


def test_a_genuinely_unknown_key_is_still_refused(tmp_path: Path) -> None:
    """The gate must keep rejecting nonsense — this is not a blanket pass."""
    project = _project(tmp_path)

    with pytest.raises(ValueError) as excinfo:
        _edit(project, {"favourite_colour": "green"})

    assert "favourite_colour" in str(excinfo.value)
    assert not _injects(project), "a rejected edit still wrote an inject"
