"""Lucid export adapter + correction schema + skill CLI smoke."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.graph.claim_pipeline import build_from_source_and_claims
from pipeline.graph.lucid_export import (
    adapt_lucid_export,
    import_lucid_export_to_project,
    load_lucid_export,
)
from pipeline.graph.schema import NarrativeGraph, ProjectNode
from pipeline.graph.sketch_correct_schemas import (
    correction_batch_json_schema,
    parse_correction_batch,
)
from pipeline.graph.store import GraphStore

FIXTURE = Path(__file__).parent / "fixtures" / "lucid_export_sample.json"

BIBLE = {
    "entities": [
        {"id": "cast_mei", "kind": "cast", "display_name": "Mei"},
        {"id": "cast_jon", "kind": "cast", "display_name": "Jon"},
        {"id": "loc_cafe", "kind": "location", "display_name": "Cafe"},
    ],
    "world_rules": {},
    "arbitration": [],
    "meta": {},
}
STORY = {
    "story_spine": {"logline": "Return.", "arc": ["a", "b"], "throughline": "q"},
    "beats": [
        {
            "beat_id": "beat_001",
            "cast_present": ["cast_mei", "cast_jon"],
            "primary_location": "loc_cafe",
            "beat_intent": "reunion",
            "entry_state": "alone",
            "exit_state": "together",
            "what_happens": "Mei waits; Jon returns.",
            "frame_bullets": [
                {"local_index": 1, "kind_hint": "dialogue", "line": "They speak", "cast_hint": ["cast_mei", "cast_jon"]}
            ],
        }
    ],
    "continuity_chain": {},
    "narrative_threads": [],
    "meta": {},
}


def test_adapt_lucid_export_fixture() -> None:
    raw = load_lucid_export(FIXTURE)
    adapted = adapt_lucid_export(raw)
    census = adapted["census"]
    extract = adapted["extract"]
    assert census["candidates"]
    ids = {c["id"] for c in census["candidates"]}
    assert any(i.startswith("cast_") for i in ids)
    assert any(i.startswith("loc_") for i in ids)
    assert extract["scenes"]
    assert extract["beats"]
    assert extract["dialogue"]
    assert adapted["culled_items"]
    assert adapted["culled_items"][0].name == "Rain"
    assert adapted["source_text"]
    assert adapted["sketch_meta"].source == "lucid_bootstrap"
    assert "uuid-mei" in adapted["id_map"]


def test_import_lucid_writes_sidecars(tmp_path: Path) -> None:
    report = import_lucid_export_to_project(tmp_path, FIXTURE, apply_to_graph=False)
    assert report["ok"]
    assert (tmp_path / "creative_output" / "census_proposal.json").is_file()
    assert (tmp_path / "creative_output" / "det_extract_proposal.json").is_file()
    assert (tmp_path / "creative_output" / "culled_items.json").is_file()
    assert (tmp_path / "creative_output" / "det_active_schema.json").is_file()


def test_import_lucid_apply_sketch_on_graph(tmp_path: Path) -> None:
    # Seed a claim graph first
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    pkg = build_from_source_and_claims(
        raw["source_text"], BIBLE, STORY, project_id="lucid_imp", run_enrichment=False
    )
    store = GraphStore(str(tmp_path))
    store.ensure_dirs()
    store.save(pkg["graph"])

    report = import_lucid_export_to_project(tmp_path, FIXTURE, apply_to_graph=True)
    assert report.get("graph_path")
    g = store.load()
    assert g.sketch_meta.source in {"lucid_bootstrap", "o2_extract+claim", "o2_extract"}
    # Attachments or presence should exist after sketch apply
    assert any(b.attachments or b.shorthand_line for b in g.beats.values()) or g.entity_presence


def test_correction_batch_schema_and_parse() -> None:
    schema = correction_batch_json_schema()
    assert "properties" in schema
    assert "ops" in schema["properties"]
    batch = parse_correction_batch(
        {
            "ops": [
                {
                    "op": "patch",
                    "target_kind": "beat",
                    "target_id": "beat_001",
                    "fields": {"entry_state": "x"},
                },
                {"op": "confirm", "target_kind": "cast", "target_id": "cast_mei"},
            ],
            "notes": "ok",
        }
    )
    ops = batch.to_ops()
    assert len(ops) == 2
    assert ops[0].fields["entry_state"] == "x"


def _load_skill_main():
    """Load extensionless skill file as a module."""
    import importlib.util
    import types

    skill_path = (
        Path(__file__).resolve().parents[1]
        / "pipeline"
        / "agent"
        / "skills"
        / "graph_sketch_correct"
    )
    # Some platforms need a .py suffix for spec_from_file_location
    code = skill_path.read_text(encoding="utf-8")
    mod = types.ModuleType("graph_sketch_correct_skill")
    mod.__file__ = str(skill_path)
    exec(compile(code, str(skill_path), "exec"), mod.__dict__)  # noqa: S102
    return mod


def test_cli_packet_only(tmp_path: Path) -> None:
    # Minimal project with census only
    creative = tmp_path / "creative_output"
    creative.mkdir(parents=True)
    adapted = adapt_lucid_export(load_lucid_export(FIXTURE))
    (creative / "census_proposal.json").write_text(
        json.dumps(adapted["census"], indent=2), encoding="utf-8"
    )
    mod = _load_skill_main()
    rc = mod.main(["--project-dir", str(tmp_path), "--packet-only"])
    assert rc == 0
    assert (creative / "det_active_schema.json").is_file()


def test_cli_ops_file_apply(tmp_path: Path) -> None:
    raw = load_lucid_export(FIXTURE)
    pkg = build_from_source_and_claims(
        raw["source_text"], BIBLE, STORY, project_id="cli_ops", run_enrichment=False
    )
    store = GraphStore(str(tmp_path))
    store.ensure_dirs()
    store.save(pkg["graph"])
    creative = tmp_path / "creative_output"
    creative.mkdir(exist_ok=True)
    (creative / "census_proposal.json").write_text(
        json.dumps(pkg["census"], indent=2, default=str), encoding="utf-8"
    )
    ops_path = tmp_path / "ops.json"
    ops_path.write_text(
        json.dumps(
            {
                "ops": [
                    {
                        "op": "patch",
                        "target_kind": "beat",
                        "target_id": "beat_001",
                        "fields": {"entry_state": "CLI patched"},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    mod = _load_skill_main()
    rc = mod.main(["--project-dir", str(tmp_path), "--ops-file", str(ops_path)])
    assert rc in {0, 2}
    g = store.load()
    assert g.beats["beat_001"].entry_state == "CLI patched"
