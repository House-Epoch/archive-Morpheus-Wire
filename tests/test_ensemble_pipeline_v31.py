from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from pipeline.ensemble.runner import EnsemblePipeline, allocate_scene_beat_counts
from pipeline.ensemble.contracts import validate_contract
from pipeline.ensemble.cli import main as ensemble_cli_main
from pipeline.graph.v5.models import NarrativeGraphV5
from pipeline.source_normalization import read_source_document_text
from pipeline.spatial.spatiallang.compiler import (
    SpatialLangCompileError,
    compile_acts,
    compile_build,
)


@pytest.fixture(autouse=True)
def _enable_spatial_for_ensemble_contract_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensemble FakeClient lane still exercises SpatialLang six-camera previz.

    Product default is spatial off (single SA frames). These retained ensemble
    tests intentionally enable preferred spatial so BUILD/ACTS + six cameras
    remain covered.
    """
    monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "1")
    monkeypatch.setenv("MORPHEUSWIRE_NATIVE3D_REQUIRED", "0")
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE", "0")


SOURCE = (
    "Mara enters the observatory carrying a lantern. "
    "She lights it beside the brass telescope."
)


RESPONSES = {
    "world_schema": {
        "world": {
            "era": "near future",
            "advancements": "precision astronomy",
            "principles": [{"tag": "principle_observation", "description": "Measure before acting."}],
            "species_records": [{"species_id": "species_human", "description": "Human"}],
        },
        "locations": [
            {
                "id": "loc_observatory",
                "name": "Observatory",
                "classification": "named",
                "description": "A brass-telescope observatory.",
                "evidence": [{"document_id": "DOC", "excerpt": "observatory"}],
                "inferred": False,
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["world and location coverage"],
        "logic_checks": ["world/location handoff is coherent"],
    },
    "story_schema": {
        "synopsis": "Mara lights a lantern at an observatory.",
        "key_events": [
            {
                "id": "evt_mara_lights_lantern",
                "summary": "Mara enters and lights the lantern.",
                "evidence": [{"document_id": "DOC", "excerpt": SOURCE}],
            }
        ],
        "narratives": [
            {
                "id": "nar_main",
                "description": "Arrival and illumination",
                "events": ["evt_mara_lights_lantern"],
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["ordered event and narrative coverage"],
        "logic_checks": ["event order and narrative references are coherent"],
    },
    "scene_schema": {
        "scenes": [
            {
                "id": "scene_observatory_arrival",
                "number": 1,
                "title": "Arrival",
                "start": "Mara enters carrying an unlit lantern.",
                "events": ["evt_mara_lights_lantern"],
                "end_fulfillment": "The lantern is lit beside the telescope.",
                "cast_present": ["cast_mara"],
                "locations": ["loc_observatory"],
                "sublocations": [],
                "props_present": ["prop_lantern"],
                "dialogue": [],
                "narrative": "nar_main",
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["scene dependency coverage"],
        "logic_checks": ["scene references are coherent"],
    },
    "cast_schema": {
        "cast": [
            {
                "id": "cast_mara",
                "name": "Mara",
                "tier": "key",
                "genotype": {
                    "gender": "woman",
                    "hair_color": "dark",
                    "eye_color": "brown",
                    "species": "human",
                },
                "age": "adult",
                "phenotype": {"hair_length": "shoulder", "height": "average", "stature": "lean"},
                "states": [
                    {
                        "tag": "base",
                        "trigger": "scene start",
                        "wardrobe": {
                            "headwear": "none",
                            "top": "work coat",
                            "bottom": "trousers",
                            "footwear": "boots",
                            "accessories": "none",
                            "hair_style": "loose",
                        },
                        "description": "Mara's base appearance.",
                    }
                ],
                "evidence": [{"document_id": "DOC", "excerpt": "Mara"}],
                "inferred": False,
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["cast identity and state coverage"],
        "logic_checks": ["cast states are bindable"],
    },
    "prop_schema": {
        "props": [
            {
                "id": "prop_lantern",
                "name": "Lantern",
                "appearance": "A practical lantern.",
                "function": "Provides light.",
                "states": [{"tag": "base", "appearance_delta": "unlit", "trigger": "scene start"}],
                "evidence": [{"document_id": "DOC", "excerpt": "lantern"}],
                "inferred": False,
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["required prop and state coverage"],
        "logic_checks": ["props are placeable and stateful"],
    },
    "spatial_3d_location_schema": {
        "locations_3d": [
            {
                "location_id": "loc_observatory",
                "build_source": "W seed=7 u=m tod=night\nP bx prop_lantern @0,0,0\nC Mara @prop_lantern\n",
                "map": {"structures": [], "navigable_areas": ["main floor"]},
                "prop_placements": [{"prop_id": "prop_lantern", "entity_path": "prop_lantern"}],
                "camera_anchors": [{"name": "center", "entity_path": "prop_lantern"}],
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["location build coverage"],
        "logic_checks": ["spatial source is registry-valid"],
    },
    "beat_schema": {
        "scene_id": "scene_observatory_arrival",
        "beats": [
            {
                "id": "beat_light_lantern",
                "order": 1,
                "location_id": "loc_observatory",
                "sublocation_id": "",
                "time_of_day": "night",
                "initial_action": "Mara stands beside the unlit lantern.",
                "resolving_action": "Mara lights the lantern.",
                "performance": [{"cast_id": "cast_mara", "note": "Careful and deliberate."}],
                "dialogue_ids": [],
                "cast_states": [{"entity_id": "cast_mara", "state_tag": "base", "base_reset": False}],
                "prop_states": [{"entity_id": "prop_lantern", "state_tag": "base", "base_reset": False}],
                "duration_target": 5.0,
                "narration": "",
                "act": {
                    "t": 0.0,
                    "lines": [
                        "A @t=0 Mara pose=idle",
                        "A @t=2 Mara pose=idle",
                    ],
                },
            }
        ],
        "assumptions": [],
        "missing_dependencies": [],
        "coverage": ["scene progression coverage"],
        "logic_checks": ["beat act is compilable"],
    },
}


def _context_json(prompt: str) -> dict:
    match = re.search(r"<context_json>\s*(.*?)\s*</context_json>", prompt, re.DOTALL)
    assert match is not None
    return json.loads(match.group(1))


def test_targeted_repair_changes_only_allowlisted_field() -> None:
    original = {
        "props": [
            {"id": "prop_lantern", "name": "Lantern", "states": []},
        ],
        "assumptions": ["keep this"],
    }
    repair = validate_contract(
        "targeted_repair_schema",
        {
            "patches": [
                {
                    "path": "/props/0/states",
                    "operation": "replace",
                    "value": [{"tag": "base", "appearance_delta": "intact", "trigger": "scene_start"}],
                }
            ],
            "coverage": ["added the required base prop state"],
            "logic_checks": ["left the approved prop identity unchanged"],
        },
    )

    patched = EnsemblePipeline._apply_targeted_repair_patches(
        original,
        repair,
        [{"path": "/props/0/states", "problem": "missing state"}],
    )

    assert patched["props"][0]["states"][0]["tag"] == "base"
    assert patched["props"][0]["id"] == "prop_lantern"
    assert patched["assumptions"] == ["keep this"]
    with pytest.raises(ValueError, match="was not listed"):
        invalid = validate_contract(
            "targeted_repair_schema",
            {
                "patches": [{"path": "/assumptions", "operation": "replace", "value": []}],
                "coverage": ["bad"],
                "logic_checks": ["bad"],
            },
        )
        EnsemblePipeline._apply_targeted_repair_patches(
            original,
            invalid,
            [{"path": "/props/0/states", "problem": "missing state"}],
        )


def test_finite_beat_budget_expands_to_cover_every_scene() -> None:
    assert allocate_scene_beat_counts(2, 4) == [1, 1, 1, 1]
    assert allocate_scene_beat_counts(4, 2) == [2, 2]
    assert allocate_scene_beat_counts(None, 4) == []


class FakeClient:
    def __init__(self, document_id: str):
        self.document_id = document_id
        self.calls: list[str] = []

    def generate_json(self, **kwargs):
        schema_name = kwargs["schema_name"]
        self.calls.append(schema_name)
        usage_callback = kwargs.get("usage_callback")
        if usage_callback:
            usage_callback(
                {
                    "provider": "xai",
                    "model": kwargs.get("model", "grok-4.3"),
                    "response_id": f"test-{len(self.calls)}",
                    "input_tokens": 100,
                    "output_tokens": 25,
                    "reasoning_tokens": 5,
                    "cached_input_tokens": 10,
                    "total_tokens": 125,
                    "estimated_cost_usd": 0.000188,
                    "provider_reported_cost_usd": None,
                    "cost_source": "rate_card_estimate",
                }
            )
        payload = copy.deepcopy(RESPONSES[schema_name])
        serialized = json.dumps(payload).replace("DOC", self.document_id)
        return json.loads(serialized)


class EvidenceRepairClient(FakeClient):
    def __init__(self, document_id: str):
        super().__init__(document_id)
        self.story_attempts = 0

    def generate_json(self, **kwargs):
        if kwargs["schema_name"] != "story_schema":
            return super().generate_json(**kwargs)
        self.story_attempts += 1
        payload = copy.deepcopy(RESPONSES["story_schema"])
        serialized = json.dumps(payload).replace("DOC", self.document_id)
        payload = json.loads(serialized)
        payload["coverage"] = ["ordered event and narrative coverage"]
        payload["logic_checks"] = ["event order and narrative references are coherent"]
        if self.story_attempts == 1:
            payload["key_events"][0]["evidence"][0]["excerpt"] = "a paraphrase"
        else:
            repair = _context_json(kwargs["prompt"])
            assert repair["rejected_output"]["key_events"][0]["evidence"][0]["excerpt"] == "a paraphrase"
        return payload


class InvalidCollectionRepairClient:
    """Provider accepts repair schema but proposes an invalid null collection."""

    def __init__(self, document_id: str):
        self.document_id = document_id
        self.calls: list[str] = []

    def generate_json(self, **kwargs):
        schema_name = kwargs["schema_name"]
        self.calls.append(schema_name)
        if schema_name == "targeted_repair_schema":
            return {
                "patches": [
                    {"path": "/beats", "operation": "replace", "value": None}
                ],
                "coverage": ["attempted requested beat collection repair"],
                "logic_checks": ["limited the patch to the requested path"],
                "assumptions": [],
                "missing_dependencies": [],
            }
        assert schema_name == "beat_schema"
        context = _context_json(kwargs["prompt"])
        assert context["contract_repair"]["failed_paths"] == ["/beats"]
        payload = copy.deepcopy(RESPONSES["beat_schema"])
        return json.loads(json.dumps(payload).replace("DOC", self.document_id))


class BeatBindingRepairClient(FakeClient):
    def __init__(self, document_id: str):
        super().__init__(document_id)
        self.beat_attempts = 0

    def generate_json(self, **kwargs):
        if kwargs["schema_name"] == "targeted_repair_schema":
            repair = _context_json(kwargs["prompt"])
            assert repair["targeted_repair"]["repair_sheet"][0]["path"] == (
                "/beats/0/cast_states"
            )
            return {
                "patches": [
                    {
                        "path": "/beats/0/cast_states",
                        "operation": "replace",
                        "value": [
                            {
                                "entity_id": "cast_mara",
                                "state_tag": "base_reset",
                                "base_reset": True,
                            }
                        ],
                    }
                ],
                "coverage": ["repaired the flagged cast state binding"],
                "logic_checks": ["binding uses the approved base reset state"],
                "assumptions": [],
                "missing_dependencies": [],
            }
        payload = super().generate_json(**kwargs)
        if kwargs["schema_name"] != "beat_schema":
            return payload
        self.beat_attempts += 1
        if self.beat_attempts == 1:
            payload["beats"][0]["cast_states"][0]["state_tag"] = "standing"
        else:
            repair = _context_json(kwargs["prompt"])
            assert (
                repair["targeted_repair"]["repair_sheet"][0]["current_value"]
                == [
                    {
                        "entity_id": "cast_mara",
                        "state_tag": "standing",
                        "base_reset": False,
                    }
                ]
            )
        return payload


def _project(tmp_path: Path) -> tuple[Path, str]:
    project = tmp_path / "project"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    source = source_dir / "pitch.md"
    source.write_text(SOURCE, encoding="utf-8")
    (source_dir / "onboarding_config.json").write_text(
        json.dumps(
            {
                "projectName": "Lantern Test",
                "projectId": "project_lantern_test",
                "creativeFreedom": "strict",
                "projectScope": "film",
                "frameBudget": "auto",
                "mediaStyle": "live_clear",
                "mediaStylePrefix": "cinematic live action",
                # FakeClient exercises the retained in-process ensemble author.
                # Production/new projects default to storyatom (Morpheuswire.io).
                "storyEngine": "ensemble",
                "aspectRatio": "16:9",
                "sourceFiles": ["source_files/pitch.md"],
            }
        ),
        encoding="utf-8",
    )
    document_id = "source_" + __import__("hashlib").sha256(
        b"source_files/pitch.md"
    ).hexdigest()[:16]
    return project, document_id


def test_invalid_targeted_collection_patch_falls_back_to_full_contract(
    tmp_path: Path,
) -> None:
    project, document_id = _project(tmp_path)
    client = InvalidCollectionRepairClient(document_id)
    pipeline = EnsemblePipeline(project, client=client, model="grok-4.3")
    pipeline.phase0_freeze_sources()
    original = validate_contract(
        "beat_schema",
        json.loads(
            json.dumps(RESPONSES["beat_schema"]).replace("DOC", document_id)
        ),
    )

    repaired = pipeline._call_targeted_repair(
        "beat",
        {"scene": {"scene_id": "scene_observatory_arrival"}},
        original,
        [
            {
                "path": "/beats",
                "problem": "beat count does not match the finite budget",
                "expected": "A list containing the allocated number of beats.",
            }
        ],
        attempt=1,
        directive_path="shared/G_directives/beat_repair.md",
    )

    assert repaired.beats[0].id == "beat_light_lantern"
    assert client.calls == ["targeted_repair_schema", "beat_schema"]
    targeted_call, full_call = pipeline.agent_calls
    assert targeted_call.schema == "targeted_repair_schema"
    assert targeted_call.contract_accepted is False
    assert targeted_call.downstream_validation == "failed"
    assert full_call.schema == "beat_schema"
    assert full_call.contract_accepted is True


def test_phase0_freezes_pdf_sources_via_document_extraction(tmp_path: Path) -> None:
    project, _ = _project(tmp_path)
    pdf_path = project / "source_files" / "story.pdf"
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    with pdf_path.open("wb") as handle:
        writer.write(handle)

    config_path = project / "source_files" / "onboarding_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["sourceFiles"] = ["source_files/story.pdf"]
    config_path.write_text(json.dumps(config), encoding="utf-8")

    pipeline = EnsemblePipeline(project)
    pipeline.phase0_freeze_sources()

    extracted = read_source_document_text(pdf_path)
    freeze = json.loads(
        (project / "source_files" / "source_freeze.v1.json").read_text(encoding="utf-8")
    )
    record = freeze["sources"][0]
    assert extracted == ""
    assert record["sourcePath"] == "source_files/story.pdf"
    index = json.loads(
        (project / "source_files" / "source_index.json").read_text(encoding="utf-8")
    )
    normalized_path = index["documents"][record["document_id"]]["normalized_path"]
    assert (project / normalized_path).is_file()


def test_v31_runner_builds_direct_graph_and_stops_before_paid_media(tmp_path: Path):
    project, document_id = _project(tmp_path)
    client = FakeClient(document_id)
    result = EnsemblePipeline(project, client=client, model="grok-4.3").run(
        through_phase=5,
        auto_approve=True,
        approval_actor="test",
    )

    graph = NarrativeGraphV5.model_validate_json(Path(result.graph_path).read_text(encoding="utf-8"))
    assert result.completed_phases == (0, 1, 2, 3, 4, 5)
    assert graph.schema_version == 5
    assert graph.events[0].event_id == "evt_mara_lights_lantern"
    assert graph.scenes[0].event_ids == ["evt_mara_lights_lantern"]
    assert graph.beats[0].act.status == "compiled"
    assert all(not line.startswith("K ") for line in graph.beats[0].act.lines)
    assert len(graph.frames) == 6
    assert len(graph.locations[0].camera_views) == 9
    assert "media generation awaits explicit cost confirmation" in result.phase5_blockers
    assert client.calls.count("beat_schema") == 1
    assert "act_schema" not in client.calls

    report = json.loads(Path(result.report_path).read_text(encoding="utf-8"))
    assert report["schemaVersion"] == 2
    assert report["usage"]["tokens"]["total"] == len(result.agent_calls) * 125
    assert report["usage"]["estimatedCalls"] == len(result.agent_calls)
    assert report["promptInventory"]["root"] == "agent_prompts"
    assert any(
        item[0] == "phase3/act_override.md"
        for item in report["promptInventory"]["modules"]
    )

    artifact_index = json.loads(Path(result.artifact_index_path).read_text(encoding="utf-8"))
    assert artifact_index["artifactCount"] >= len(result.agent_calls) + 2
    llm_artifacts = [
        item for item in artifact_index["artifacts"] if item["kind"] == "llm_output"
    ]
    assert len(llm_artifacts) == len(result.agent_calls)
    envelope = json.loads(
        (project / result.agent_calls[0].output_artifact_path).read_text(encoding="utf-8")
    )
    assert envelope["validation"]["contractAccepted"] is True
    assert envelope["call"]["contract_accepted"] is True
    assert envelope["call"]["output_sha256"]
    assert envelope["promptModules"]
    assert envelope["outputRetention"] == "content_free_metrics"
    assert envelope["outputMetrics"]["sha256"] == envelope["call"]["output_sha256"]
    assert envelope["outputMetrics"]["serializedBytes"] > 0
    assert "output" not in envelope
    spatial_envelope = json.loads(
        (
            project
            / next(
                item.output_artifact_path
                for item in result.agent_calls
                if item.role == "spatial"
            )
        ).read_text(encoding="utf-8")
    )
    assert spatial_envelope["validation"]["downstream"]["status"] == "passed"


def test_spatiallang_mw_profile_rejects_camera_statements():
    world = compile_build("W seed=7 u=m tod=night\nP bx prop_lantern @0,0,0\n")
    with pytest.raises(SpatialLangCompileError, match="K is forbidden"):
        compile_acts(
            "A prop_lantern pose=lit @t=0\nK auto shot_1 target=prop_lantern\n",
            canonical_world=world.canonical_source,
        )


def test_invalid_evidence_is_sanitized_without_contract_retry(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    client = EvidenceRepairClient(document_id)
    result = EnsemblePipeline(project, client=client, model="grok-4.3").run(through_phase=1)
    assert client.story_attempts == 1
    report = json.loads(Path(result.report_path).read_text(encoding="utf-8"))
    assert report["sourceEvidenceSanitized"] == 1


def test_scene_reference_validation_requires_sublocation_parent() -> None:
    scene_payload = copy.deepcopy(RESPONSES["scene_schema"])
    scene_payload["scenes"][0]["locations"] = []
    scene_payload["scenes"][0]["sublocations"] = ["subloc_dome"]

    errors = EnsemblePipeline._phase1_scene_reference_errors(
        scene_payload,
        RESPONSES["cast_schema"],
        RESPONSES["world_schema"],
        RESPONSES["story_schema"],
    )

    assert "scene_observatory_arrival sublocations require at least one parent location" in errors


def test_scene_reference_validation_requires_event_coverage() -> None:
    story_payload = copy.deepcopy(RESPONSES["story_schema"])
    story_payload["key_events"].append(
        {
            "id": "evt_uncovered",
            "summary": "A second approved event.",
            "evidence": [{"document_id": "DOC", "excerpt": "lantern"}],
        }
    )

    errors = EnsemblePipeline._phase1_scene_reference_errors(
        RESPONSES["scene_schema"],
        RESPONSES["cast_schema"],
        RESPONSES["world_schema"],
        story_payload,
    )

    assert "scene coverage missing approved events: evt_uncovered" in errors


def test_beat_reference_validation_requires_order_and_dialogue_coverage(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    pipeline = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    result = pipeline.run(through_phase=2, auto_approve=True, approval_actor="test")
    graph = NarrativeGraphV5.model_validate_json(
        Path(result.graph_path).read_text(encoding="utf-8")
    )
    scene = graph.scenes[0].model_copy(update={"dialogue_ids": ["dlg_missing"]})
    graph = graph.model_copy(update={"scenes": [scene]})
    beat_payload = copy.deepcopy(RESPONSES["beat_schema"])
    beat_payload["beats"][0]["order"] = 2
    output = validate_contract("beat_schema", beat_payload)

    errors = EnsemblePipeline._beat_output_reference_errors(output, graph)

    assert "scene scene_observatory_arrival beat orders must be contiguous from 1; received [2]" in errors
    assert "scene scene_observatory_arrival beat coverage missing dialogue: dlg_missing" in errors


def test_evidence_whitespace_is_mapped_back_to_exact_frozen_source(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    exact_source = SOURCE.replace(" lantern. ", " lantern.\n")
    (project / "source_files" / "pitch.md").write_text(exact_source, encoding="utf-8")
    pipeline = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    pipeline.phase0_freeze_sources()
    evidence = {"document_id": document_id, "excerpt": SOURCE}

    pipeline._repair_source_evidence_whitespace(evidence)

    assert evidence["excerpt"] == exact_source
    pipeline._validate_source_evidence(evidence)


def test_evidence_mojibake_is_mapped_back_to_exact_frozen_source(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    exact_source = "The observatory is in Hokkaidō."
    (project / "source_files" / "pitch.md").write_text(exact_source, encoding="utf-8")
    pipeline = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    pipeline.phase0_freeze_sources()
    evidence = {
        "document_id": document_id,
        "excerpt": "The observatory is in HokkaidÅ.",
    }

    pipeline._repair_source_evidence_whitespace(evidence)

    assert evidence["excerpt"] == exact_source
    pipeline._validate_source_evidence(evidence)


def test_evidence_case_variant_is_mapped_back_to_exact_frozen_source(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    exact_source = "Her golden fur was unmistakable."
    (project / "source_files" / "pitch.md").write_text(exact_source, encoding="utf-8")
    pipeline = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    pipeline.phase0_freeze_sources()
    evidence = {
        "document_id": document_id,
        "excerpt": "her golden fur was unmistakable.",
    }

    pipeline._repair_source_evidence_whitespace(evidence)

    assert evidence["excerpt"] == exact_source
    pipeline._validate_source_evidence(evidence)


def test_evidence_ellipsis_keeps_longest_exact_source_segment(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    exact_source = (
        "A small red light began blinking insistently on Ssiwo's console. "
        "The ship remained quiet."
    )
    (project / "source_files" / "pitch.md").write_text(exact_source, encoding="utf-8")
    pipeline = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    pipeline.phase0_freeze_sources()
    evidence = {
        "document_id": document_id,
        "excerpt": "A small red light began blinking insistently on Ssiwo's console. ... Lyra.",
    }

    pipeline._repair_source_evidence_whitespace(evidence)

    assert evidence["excerpt"] == "A small red light began blinking insistently on Ssiwo's console."
    pipeline._validate_source_evidence(evidence)


def test_beat_binding_repair_uses_declared_state_catalog(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    client = BeatBindingRepairClient(document_id)

    result = EnsemblePipeline(project, client=client, model="grok-4.3").run(
        through_phase=3,
        auto_approve=True,
        approval_actor="test",
    )

    assert client.beat_attempts == 1
    assert result.completed_phases == (0, 1, 2, 3)
    beat_calls = [item for item in result.agent_calls if item.role == "beat"]
    assert [item.schema for item in beat_calls] == ["beat_schema", "targeted_repair_schema"]
    assert [item.downstream_validation for item in beat_calls] == ["failed", "passed"]
    assert beat_calls[-1].downstream_validation == "passed"
    report = json.loads(Path(result.report_path).read_text(encoding="utf-8"))
    assert any(
        item[0] == "shared/G_directives/beat_repair.md"
        for item in report["promptInventory"]["modules"]
    )


def test_single_call_quality_check_stops_before_beat_repair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project, document_id = _project(tmp_path)
    monkeypatch.setenv("MORPHEUSWIRE_SINGLE_CALL_QC", "1")
    client = BeatBindingRepairClient(document_id)
    pipeline = EnsemblePipeline(project, client=client, model="grok-4.3")

    with pytest.raises(ValueError, match="Beat Agent contract repair failed"):
        pipeline.run(
            through_phase=3,
            auto_approve=True,
            approval_actor="test",
        )

    assert client.beat_attempts == 1


def test_resume_rejects_changes_to_the_frozen_source(tmp_path: Path):
    project, document_id = _project(tmp_path)
    EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3").run(
        through_phase=1,
        auto_approve=True,
        approval_actor="test",
    )

    (project / "source_files" / "pitch.md").write_text(
        SOURCE + " This sentence was added after initialization.",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="frozen source changed"):
        EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3").run(
            from_phase=2,
            through_phase=2,
        )


def test_cli_can_approve_an_existing_gate(tmp_path: Path, capsys):
    project, document_id = _project(tmp_path)
    EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3").run(
        through_phase=1,
    )

    assert ensemble_cli_main(
        [
            "--project-dir",
            str(project),
            "--approve-gate",
            "outline",
            "--approval-actor",
            "test-operator",
        ]
    ) == 0

    response = json.loads(capsys.readouterr().out)
    graph = NarrativeGraphV5.model_validate_json(
        (project / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")
    )
    assert response["approvedGate"] == "outline"
    # After outline the ladder advances to the entity rung — the
    # reference-upload park where the operator can drop their own references.
    assert graph.project.current_gate == "entity"


def test_ui_approval_ladder_is_mirrored_before_resume(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    initial = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3").run(
        through_phase=1,
    )
    state_path = project / "logs" / "ui_workspace_state.json"
    state_path.parent.mkdir(parents=True)
    state_path.write_text(
        json.dumps({"approvals": {"skeletonApprovedAt": "2026-07-14T00:00:00Z"}}),
        encoding="utf-8",
    )
    pipeline = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    resumed = pipeline.run(
        from_phase=2,
        through_phase=2,
        sync_ui_approvals=True,
        approval_actor="studio-test",
    )
    graph = NarrativeGraphV5.model_validate_json(
        (project / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")
    )
    outline = next(item for item in graph.project.gates if item.name == "outline")
    assert outline.status == "approved"
    assert outline.approved_by == "studio-test"
    assert len(resumed.agent_calls) > len(initial.agent_calls)
    assert [item.sequence for item in resumed.agent_calls] == list(
        range(1, len(resumed.agent_calls) + 1)
    )


def test_missing_ui_workspace_state_preserves_persisted_approval(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    pipeline = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    pipeline.run(through_phase=1)
    pipeline.approve_gate("outline", "studio-test")

    resumed = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    resumed.run(
        from_phase=2,
        through_phase=2,
        sync_ui_approvals=True,
        approval_actor="studio-test",
    )

    graph = NarrativeGraphV5.model_validate_json(
        (project / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")
    )
    outline = next(item for item in graph.project.gates if item.name == "outline")
    assert outline.status == "approved"


def test_spatial_spawn_token_flattens_names_to_one_token() -> None:
    from pipeline.ensemble.runner import spatial_spawn_token

    assert spatial_spawn_token("Mara") == "Mara"
    assert spatial_spawn_token("Maren Voss") == "Maren_Voss"
    assert spatial_spawn_token('Soledad "Sol" Vega') == "Soledad_Sol_Vega"
    assert spatial_spawn_token("Dante Okafor-Reyes") == "Dante_Okafor_Reyes"
    with pytest.raises(ValueError):
        spatial_spawn_token("--")


def test_spatial_inputs_are_ordered_world_graph_then_story(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    result = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3").run(
        through_phase=1,
        auto_approve=True,
        approval_actor="test",
    )
    graph = NarrativeGraphV5.model_validate_json(
        Path(result.graph_path).read_text(encoding="utf-8")
    )

    inputs = EnsemblePipeline._spatial_input_files(graph)

    assert [item["name"] for item in inputs] == [
        "world_location_props_graph.json",
        "story.json",
    ]
    graph_input = inputs[0]["content"]
    location_slice = graph_input["location_slices"][0]
    assert graph_input["world"]["era"] == "near future"
    assert location_slice["location"]["location_id"] == "loc_observatory"
    assert location_slice["scene_requirements"] == [
        {
            "scene_id": "scene_observatory_arrival",
            "cast_ids": ["cast_mara"],
            "prop_ids": ["prop_lantern"],
        }
    ]
    assert [item["prop_id"] for item in location_slice["props"]] == ["prop_lantern"]
    assert [item["cast_id"] for item in location_slice["visible_cast"]] == ["cast_mara"]
    assert inputs[1]["content"]["synopsis"] == "Mara lights a lantern at an observatory."


class MultiWordCastClient(FakeClient):
    """Fixture cast is renamed 'Maren Voss'; spatial and beats use the spawn token."""

    def generate_json(self, **kwargs):
        payload = super().generate_json(**kwargs)
        schema_name = kwargs["schema_name"]
        if schema_name == "cast_schema":
            payload["cast"][0]["name"] = "Maren Voss"
        elif schema_name == "spatial_3d_location_schema":
            record = payload["locations_3d"][0]
            record["build_source"] = record["build_source"].replace(
                "C Mara ", "C Maren_Voss "
            )
        elif schema_name == "beat_schema":
            context = _context_json(kwargs["prompt"])
            assert context["cast_spawn_map"] == {"cast_mara": "Maren_Voss"}
            assert context["world_graph"]["mode"] == "existing_build_cast_only_acts"
            world_location = context["world_graph"]["locations"][0]
            assert world_location["location"]["location_id"] == "loc_observatory"
            assert "prop_lantern" in {
                item["id"] for item in world_location["entities"]
            }
            assert "Maren_Voss" in {
                item["name"] for item in world_location["cast_spawns"]
            }
            for beat in payload["beats"]:
                beat["act"]["lines"] = [
                    line.replace(" Mara ", " Maren_Voss ") for line in beat["act"]["lines"]
                ]
        return payload


def test_multi_word_cast_names_pass_spatial_and_act_validation(tmp_path: Path) -> None:
    project, document_id = _project(tmp_path)
    client = MultiWordCastClient(document_id)
    result = EnsemblePipeline(project, client=client, model="grok-4.3").run(
        through_phase=3,
        auto_approve=True,
        approval_actor="test",
    )
    graph = NarrativeGraphV5.model_validate_json(
        Path(result.graph_path).read_text(encoding="utf-8")
    )
    assert set(result.completed_phases) >= {0, 1, 2, 3}
    assert graph.cast[0].name == "Maren Voss"
    build_source = graph.locations[0].spatial.build_source
    assert "C Maren_Voss" in build_source
    assert all(item.act.status == "compiled" for item in graph.beats)
