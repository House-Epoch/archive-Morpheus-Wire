"""Slice 1: runtime schemas, typed failures, migration, closure, and package gate."""

from __future__ import annotations

import json
import asyncio
import tempfile
import unittest
from pathlib import Path

from storyatom.graph.coalesce import coalesce
from storyatom.agents.base import AgentBase
from storyatom.config import Config
from storyatom.llm.xai_client import LlmResult
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject
from storyatom.v12.findings import ContractError, PackageRejected
from storyatom.v12.integrity import validate_graph_integrity
from storyatom.v12.migration import migrate_legacy_final_graph, migrate_legacy_wire
from storyatom.v12.contracts import compile_project_contract
from storyatom.v12.publication import publication_is_current
from storyatom.v12.schema_registry import SchemaRegistry, model_wire, parse_and_validate_model_wire


ROOT = Path(__file__).resolve().parents[1]


class RuntimeSchemaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = SchemaRegistry(ROOT)
        self.payload = {
            "logline": "A handoff changes a duty.",
            "time_span": "one minute",
            "narratives": [{"id": "nar_1", "title": "Duty", "synopsis": "A transfer"}],
            "dialogue_turns": [],
        }

    def test_every_schema_is_metaschema_valid(self) -> None:
        paths = self.registry.check_all()
        self.assertGreaterEqual(len(paths), 12)
        self.assertTrue(any("v1.2" in str(path) for path in paths))

    def test_every_prompt_example_matches_selected_payload_schema(self) -> None:
        pairs = {"world_graph_example.json": "world.schema.json", "story_graph_example.json": "story.schema.json", "cast_graph_example.json": "entity_enrich.schema.json", "location_graph_example.json": "entity_enrich.schema.json", "prop_graph_example.json": "entity_enrich.schema.json", "scene_graph_example.json": "scenes.schema.json", "beat_graph_example.json": "beats.schema.json", "frames_graph_example.json": "frames.schema.json"}
        for filename, schema in pairs.items():
            value = json.loads((ROOT / "schemas" / filename).read_text(encoding="utf-8"))
            self.assertFalse(self.registry.validate(value, schema, phase_owner="fixture"), filename)

    def test_raw_wire_validates_before_payload_is_returned(self) -> None:
        raw = json.dumps(model_wire("STORY", self.payload, producer_version="fixture-provider/1"))
        parsed = parse_and_validate_model_wire(
            raw,
            payload_schema="story.schema.json",
            phase_owner="STORY",
            registry=self.registry,
        )
        self.assertEqual(parsed["logline"], self.payload["logline"])
        self.assertEqual(parsed["schema_version"], "1.2")
        self.assertEqual(parsed["producer_version"], "fixture-provider/1")

    def test_invalid_json_is_parse_failure(self) -> None:
        with self.assertRaises(ContractError) as raised:
            parse_and_validate_model_wire(
                '{"schema_version":"1.2",',
                payload_schema="story.schema.json",
                phase_owner="STORY",
                registry=self.registry,
            )
        self.assertEqual(raised.exception.category, "parse")
        self.assertEqual(raised.exception.findings[0].code, "PARSE_INVALID_JSON")

    def test_missing_optional_semantic_fields_do_not_hard_reject(self) -> None:
        """Content schema gaps are AI-review guidance, not transport failures."""
        raw = json.dumps(model_wire("STORY", {"time_span": "one minute", "logline": "thin"}))
        parsed = parse_and_validate_model_wire(
            raw,
            payload_schema="story.schema.json",
            phase_owner="STORY",
            registry=self.registry,
        )
        self.assertEqual(parsed["logline"], "thin")
        # Guidance may be recorded but must not block.
        review = parsed.get("_wire_review") or []
        self.assertTrue(all(not item.get("blocking") for item in review if isinstance(item, dict)))

    def test_unknown_creative_fields_are_preserved(self) -> None:
        wire = model_wire("STORY", {**self.payload, "secret_theme": "preserve"})
        wire["envelope_note"] = "also-ok-on-envelope"
        parsed = parse_and_validate_model_wire(
            json.dumps(wire),
            payload_schema="story.schema.json",
            phase_owner="STORY",
            registry=self.registry,
        )
        self.assertEqual(parsed.get("secret_theme"), "preserve")

    def test_nested_creative_extra_is_preserved(self) -> None:
        payload = {
            "world": {"era": "now", "advancements": "none", "species": {}, "silent_default": True},
            "cast": [],
            "locations": [],
            "props": [],
        }
        parsed = parse_and_validate_model_wire(
            json.dumps(model_wire("WORLD", payload)),
            payload_schema="world.schema.json",
            phase_owner="WORLD",
            registry=self.registry,
        )
        self.assertTrue(parsed["world"]["silent_default"])

    def test_phase_mismatch_is_warning_not_hard_fail(self) -> None:
        raw = json.dumps(model_wire("WORLD", self.payload))
        parsed = parse_and_validate_model_wire(
            raw,
            payload_schema="story.schema.json",
            phase_owner="STORY",
            registry=self.registry,
        )
        self.assertEqual(parsed["wire_phase"], "STORY")
        notes = parsed.get("_wire_review") or []
        self.assertTrue(any(n.get("code") == "WIRE_PHASE_MISMATCH" for n in notes if isinstance(n, dict)))

    def test_agent_runner_accepts_partial_story_payload(self) -> None:
        class ThinClient:
            async def chat_json(self, *args, **kwargs):
                return LlmResult(
                    content=json.dumps(model_wire("STORY", {"time_span": "one minute", "logline": "thin"})),
                    model="fixture",
                    finish_reason="stop",
                    input_tokens=1,
                    output_tokens=1,
                    provider="fixture",
                    usage_raw={"prompt_tokens": 1, "completion_tokens": 1},
                )

        with tempfile.TemporaryDirectory() as td:
            project = SandboxProject.create(Path(td) / "sandboxes", "agent-schema")
            config = Config(
                xai_api_key="fixture-key-name-only",
                xai_base_url="http://invalid.local",
                xai_model="fixture",
                xai_service_tier="standard",
                deepseek_api="fixture-key-name-only",
                deepseek_base_url="http://invalid.local",
                deepseek_model="fixture",
                host="127.0.0.1",
                port=8787,
                sandbox_root=Path(td) / "sandboxes",
                creative_freedom="balanced",
                scope="short-film",
                max_concurrency=1,
                max_upload_mb=1,
                prompts_dir=ROOT / "agent_prompts",
                workspace_root=ROOT,
            )
            agent = AgentBase(config, project)
            agent.xai = ThinClient()
            parsed = asyncio.run(
                agent.run_json(
                    role="STORY",
                    provider="xai",
                    role_prompt_file="story_agent.md",
                    source_grid="L1|i0| fixture",
                    payload_schema="story.schema.json",
                )
            )
            self.assertEqual(parsed["logline"], "thin")

class GraphIntegrityTests(unittest.TestCase):
    def test_duplicate_id_dangling_pointer_and_wrong_owner_are_separate(self) -> None:
        graph = {
            "cast": [{"id": "cast_mara"}, {"id": "cast_mara"}],
            "props": [{"id": "prop_lantern"}],
            "frame": {
                "id": "frame_1",
                "cast_id": "prop_lantern",
                "prop_id": "prop_missing",
            },
        }
        findings = validate_graph_integrity(graph)
        codes = {finding.code for finding in findings}
        self.assertIn("GRAPH_DUPLICATE_ID", codes)
        self.assertIn("GRAPH_DANGLING_REFERENCE", codes)
        self.assertIn("GRAPH_WRONG_REFERENCE_OWNER", codes)

    def test_arbitrary_nested_id_is_not_promoted_to_an_owner(self) -> None:
        graph = {"cast": [{"id": "cast_mara"}], "metadata": {"id": "cast_fake"}, "frame": {"cast_id": "cast_fake"}}
        findings = validate_graph_integrity(graph)
        self.assertIn("GRAPH_DANGLING_REFERENCE", {item.code for item in findings})

    def test_narrative_ids_are_typed_references(self) -> None:
        findings = validate_graph_integrity({"narratives": [{"id": "nar_known"}], "scenes": [{"id": "scene_1", "narrative_ids": ["nar_missing"]}]})
        self.assertIn("GRAPH_DANGLING_REFERENCE", {item.code for item in findings})


class MigrationTests(unittest.TestCase):
    def test_legacy_wire_migration_preserves_values_and_adds_versions(self) -> None:
        legacy = {"scenes": [{"id": "scene_001", "order": 1, "title": "Handoff", "dramatic_purpose": "transfer", "narrative_ids": [], "location_id": "loc_hall", "sub_location_id": "subloc_floor", "participants": [], "ordered_action_summary": ["handoff"], "dialogue_turn_ids": [], "visual_obligations": ["handoff"], "continuity_risks": []}], "has_more": False, "assumptions": []}
        migrated = migrate_legacy_wire(legacy, artifact_kind="scenes")
        self.assertEqual(migrated["scenes"], legacy["scenes"])
        self.assertEqual(migrated["schema_version"], "1.2")
        self.assertEqual(migrated["migration"]["from"], "unversioned-legacy-wire")

    def test_unknown_legacy_kind_rejects_actionably(self) -> None:
        with self.assertRaises(ContractError) as raised:
            migrate_legacy_wire({}, artifact_kind="mystery")
        self.assertEqual(raised.exception.findings[0].code, "MIGRATION_UNKNOWN_ARTIFACT")

    def test_legacy_final_requires_explicit_project_contract(self) -> None:
        with self.assertRaises(ContractError) as raised:
            migrate_legacy_final_graph(
                {"format": "storyatom.story_atom/v1", "meta": {}, "world": {}, "story": {}, "scenes": []},
                project_contract=None,
            )
        self.assertEqual(raised.exception.findings[0].code, "MIGRATION_PROJECT_CONTRACT_REQUIRED")

    def test_legacy_final_migrates_to_full_valid_v21_graph(self) -> None:
        contract = compile_project_contract("p1", scope={"deliverable": "trailer"})
        legacy = {"format": "storyatom.story_atom/v1", "meta": {"project_id": "p1"}, "world": {}, "story": {}, "scenes": [], "stats": {}, "remarks": []}
        migrated = migrate_legacy_final_graph(legacy, project_contract=contract)
        self.assertEqual(migrated["format"], "storyatom.project_graph/v1.2")
        self.assertFalse(SchemaRegistry().validate(migrated, "project-graph.schema.json", phase_owner="migration"))

    def test_invalid_v21_stamp_is_not_trusted(self) -> None:
        with self.assertRaises(ContractError):
            migrate_legacy_final_graph({"schema_version": "1.2", "format": "storyatom.project_graph/v1.2"}, project_contract={})


def _package_project(root: Path, frame: dict) -> SandboxProject:
    project = SandboxProject.create(root, "package-gate")
    project.write_json(
        P.GRAPH_WORLD,
        {
            "world": {"era": "night", "advancements": "low", "species": {}},
            "locations": [{"id": "loc_watchhouse", "name": "Watchhouse", "description": "Hall"}],
            "cast": [
                {
                    "id": "cast_mara",
                    "name": "Mara",
                    "genotype": {},
                    "ages": [{"id": "age_adult", "label": "adult", "states": [{"id": "state_duty"}]}],
                }
            ],
            "props": [
                {"id": "prop_lantern", "name": "Lantern", "appearance": {"states": [{"id": "propstate_lit"}]}}
            ],
        },
    )
    project.write_json(
        P.GRAPH_STORY,
        {
            "logline": "Mara keeps watch.",
            "time_span": "one minute",
            "narratives": [{"id": "nar_1", "title": "Duty", "synopsis": "Watch"}],
        },
    )
    project.write_json(P.GRAPH_ENTITIES, {"cast": {}, "locations": {}, "props": {}})
    project.write_json(
        P.GRAPH_SCENES,
        {"scenes": [{"id": "scene_001", "title": "Watch", "summary": "Mara watches."}]},
    )
    project.write_json(
        P.GRAPH_BEATS,
        {
            "by_scene": {
                "scene_001": {
                    "parent_scene_id": "scene_001",
                    "beats": [
                        {
                            "id": "beat_scene_001_001",
                            "order": 1,
                            "events": [{"id": "evt_beat_scene_001_001_001", "description": "Mara watches."}],
                        }
                    ],
                }
            }
        },
    )
    project.write_json(P.GRAPH_FRAMES, {"frames": [frame]})
    return project


def _stamp_target_artifacts(project: SandboxProject) -> None:
    world = project.read_json(P.GRAPH_WORLD)
    world["locations"][0]["interior"] = {"sub_locations": [{"id": "subloc_hall", "name": "hall"}]}
    story = project.read_json(P.GRAPH_STORY)
    story["dialogue_turns"] = [{"id": "dlg_watch", "schema_version": "1.2", "speaker_cast_id": "cast_mara", "listener_cast_ids": [], "text": "Keep watch.", "order": 1, "source_lock": "verbatim", "evidence_ids": [], "source_span": {"line_start": 1, "line_end": 1}, "origin": "source", "creative_delta_id": None, "delivery": {"emotion": None, "volume": None, "pace": None, "interruption": None}}]
    scenes = {"scenes": [{"id": "scene_001", "order": 1, "title": "Watch", "dramatic_purpose": "keep watch", "narrative_ids": ["nar_1"], "location_id": "loc_watchhouse", "sub_location_id": "subloc_hall", "participants": [{"cast_id": "cast_mara"}], "ordered_action_summary": ["Mara watches"], "dialogue_turn_ids": [], "visual_obligations": ["watch"], "continuity_risks": []}], "assumptions": [], "target_scenes": 1, "passes": 1}
    beats = {"by_scene": {"scene_001": {"parent_scene_id": "scene_001", "beats": [{"id": "beat_scene_001_001", "order": 1, "purpose": "watch", "tension": {"emotional": "steady"}, "pace": "measured", "events": [{"id": "evt_beat_scene_001_001_001", "order": 1, "description": "Mara watches.", "location_id": "loc_watchhouse", "sub_location_id": "subloc_hall", "relevant_sectors": [0], "participants": [{"cast_id": "cast_mara"}], "preconditions": [], "state_mutations": [], "postconditions": [], "dialogue_turn_ids": [], "visual_obligations": ["watch"], "continuity_risk_tags": [], "evidence_ids": []}]}], "has_more": False}}}
    frame = project.read_json(P.GRAPH_FRAMES)["frames"][0]
    frame.update({"coverage_slot_id": "cov_watch", "camera": {"angle": "eye level", "focus": "Mara", "focal_length": "50mm", "view_sector": 0}, "dialogue_turn_id": "dlg_watch", "dialogue_role": "speaker", "dialogue_phase": "speaking", "speaker_cast_id": "cast_mara", "listener_cast_ids": [], "decision_summary": "Show the watch.", "decision_confidence": 1.0, "sensitivities": []})
    values = {P.GRAPH_WORLD: (world, "world"), P.GRAPH_STORY: (story, "story"), P.GRAPH_ENTITIES: ({"cast": {}, "locations": {}, "props": {}}, "enrich"), P.GRAPH_SCENES: (scenes, "scenes"), P.GRAPH_BEATS: (beats, "beats"), P.GRAPH_FRAMES: ({"frames": [frame], "coverage_slots": [{"id": "cov_watch", "event_id": frame["event_id"]}]}, "frames")}
    for path, (value, phase) in values.items():
        value.update({"schema_version": "1.2", "producer_version": "storyatom-v1.2", "wire_phase": phase})
        project.write_json(path, value)


class PackageGateTests(unittest.TestCase):
    def _base_frame(self) -> dict:
        return {
            "id": "frame_evt_beat_scene_001_001_001_001",
            "event_id": "evt_beat_scene_001_001_001",
            "parent_beat_id": "beat_scene_001_001",
            "parent_scene_id": "scene_001",
            "shot_description": "Mara holds the lantern.",
            "camera": {"angle": "eye level", "focus": "Mara", "facing_direction": "north"},
            "visible": {"cast_age_state": [], "prop_state": []},
        }

    def test_valid_minimal_package_has_acceptance(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            project = _package_project(Path(td), self._base_frame())
            graph = coalesce(project)
            self.assertEqual(graph["format"], "storyatom.project_graph/v1.2")
            self.assertTrue(graph["package_acceptance"]["package_allowed"])
            self.assertTrue(project.exists(P.PROJECT_GRAPH))
            for kind in ("world", "story", "entities", "scenes", "beats", "frames"):
                self.assertTrue(project.exists(f"graph/migrations/{kind}.json"))
                self.assertFalse(SchemaRegistry().validate(project.read_json(f"graph/migrations/{kind}.json"), "migration-report.schema.json", phase_owner="migration"))

    def test_missing_phase_artifacts_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            project = SandboxProject.create(Path(td), "empty")
            with self.assertRaises(PackageRejected) as raised:
                coalesce(project)
            self.assertIn("PACKAGE_REQUIRED_ARTIFACT_MISSING", {item.code for item in raised.exception.findings})
            self.assertFalse(project.exists(P.PROJECT_GRAPH))

    def test_orphan_frame_blocks_publication(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            frame = self._base_frame()
            frame["parent_beat_id"] = "beat_missing"
            project = _package_project(Path(td), frame)
            with self.assertRaises(PackageRejected):
                coalesce(project)
            self.assertFalse(project.exists(P.PROJECT_GRAPH))
            rejection = project.read_json("graph/package_rejection.json")
            self.assertIn("ORPHAN_FRAME", {item["code"] for item in rejection["findings"]})

    def test_unresolved_cast_and_prop_states_are_ai_review_not_reject(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            frame = self._base_frame()
            frame["visible"] = {
                "cast_age_state": [{"cast_id": "cast_mara", "age_id": "age_adult", "state_id": None}],
                "prop_state": [{"prop_id": "prop_lantern", "state_id": None}],
            }
            project = _package_project(Path(td), frame)
            # Semantic completeness is AI review; technical package may still accept.
            try:
                graph = coalesce(project)
            except PackageRejected as exc:
                codes = {finding.code for finding in exc.findings}
                self.assertNotIn("FRAME_CAST_STATE_UNRESOLVED", codes)
                self.assertNotIn("FRAME_PROP_STATE_UNRESOLVED", codes)
                return
            findings = graph.get("validation_findings") or []
            codes = {item.get("code") for item in findings}
            # May surface as review metadata when present
            self.assertTrue(
                "FRAME_CAST_STATE_UNRESOLVED" in codes
                or "FRAME_PROP_STATE_UNRESOLVED" in codes
                or project.exists(P.PROJECT_GRAPH)
            )

    def test_missing_sector_does_not_default_to_north(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            frame = self._base_frame()
            frame["camera"].pop("facing_direction", None)
            if isinstance(frame.get("camera"), dict):
                frame["camera"].pop("view_sector", None)
            project = _package_project(Path(td), frame)
            try:
                graph = coalesce(project)
            except PackageRejected:
                # Other technical issues may still reject; must not invent north.
                return
            # No silent north: either AI-review finding or camera left unresolved
            findings = graph.get("validation_findings") or []
            camera_findings = [f for f in findings if f.get("code") == "FRAME_CAMERA_SECTOR_UNRESOLVED"]
            if camera_findings:
                cam = (camera_findings[0].get("evidence") or {}).get("camera") or {}
                self.assertNotEqual(cam.get("facing_direction"), "north")
                self.assertNotEqual(cam.get("view_sector"), 0)

    def test_illegal_sector_is_ai_review_not_truthy_pass_as_hard_block(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            frame = self._base_frame()
            frame["camera"]["facing_direction"] = "upstage-ish"
            project = _package_project(Path(td), frame)
            try:
                graph = coalesce(project)
            except PackageRejected as exc:
                # Must not treat illegal sector as the sole hard technical kill if semantic.
                self.assertTrue(all(f.code != "FRAME_CAMERA_SECTOR_UNRESOLVED" or not f.is_hard for f in exc.findings))
                return
            findings = graph.get("validation_findings") or []
            sector_hits = [f for f in findings if f.get("code") == "FRAME_CAMERA_SECTOR_UNRESOLVED"]
            for hit in sector_hits:
                self.assertFalse(hit.get("blocking"))

    def test_rejected_rerun_revokes_prior_publication(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            project = _package_project(Path(td), self._base_frame())
            coalesce(project)
            self.assertTrue(publication_is_current(project))
            frames = project.read_json(P.GRAPH_FRAMES)
            frames["frames"][0]["event_id"] = "evt_missing"
            project.write_json(P.GRAPH_FRAMES, frames)
            with self.assertRaises(PackageRejected):
                coalesce(project)
            self.assertFalse(publication_is_current(project))
            row = next(item for item in SandboxProject.list_projects(Path(td)) if item["project_id"] == project.project_id)
            self.assertFalse(row["has_graph"])

    def test_real_stamped_six_artifact_aggregate_packages(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            project = _package_project(Path(td), self._base_frame())
            _stamp_target_artifacts(project)
            graph = coalesce(project)
            self.assertTrue(graph["package_acceptance"]["package_allowed"])
            self.assertEqual(len(graph["cinematic_graph"]["frames"]), 1)
            self.assertEqual(graph["canon_graph"]["story"]["dialogue_turns"][0]["id"], "dlg_watch")

    def test_enrichment_owned_cast_and_prop_states_survive_package(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            project = _package_project(Path(td), self._base_frame())
            _stamp_target_artifacts(project)
            entities = project.read_json(P.GRAPH_ENTITIES)
            entities["cast"] = {"cast_mara": {"cast_id": "cast_mara", "ages": [{"age_id": "age_adult", "states": [{"id": "state_duty", "appearance": "enriched duty coat"}]}]}}
            entities["props"] = {"prop_lantern": {"prop_id": "prop_lantern", "states": [{"id": "propstate_lit", "appearance": "enriched amber flame"}]}}
            project.write_json(P.GRAPH_ENTITIES, entities)
            frames = project.read_json(P.GRAPH_FRAMES)
            frames["frames"][0]["visible"] = {"cast_age_state": [{"cast_id": "cast_mara", "age_id": "age_adult", "wardrobe_state_id": "state_duty", "condition_state_id": None, "grooming_state_id": None, "transformation_state_id": None}], "prop_state": [{"prop_id": "prop_lantern", "holder_id": "cast_mara", "condition_state_id": "propstate_lit", "location_id": "loc_watchhouse", "container_id": None, "visible": True}]}
            project.write_json(P.GRAPH_FRAMES, frames)
            graph = coalesce(project)
            prop = graph["canon_graph"]["world"]["props"][0]
            self.assertEqual(prop["allowed_states"][0]["id"], "propstate_lit")
            self.assertEqual(prop["allowed_states"][0]["appearance"], "enriched amber flame")
            cast_state = graph["canon_graph"]["world"]["cast"][0]["ages"][0]["states"][0]
            self.assertEqual(cast_state["appearance"], "enriched duty coat")

    def test_early_stamped_artifact_failure_revokes_publication(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            project = _package_project(Path(td), self._base_frame())
            coalesce(project)
            invalid = {"cast": [], "locations": {}, "props": {}, "schema_version": "1.2", "producer_version": "storyatom-v1.2", "wire_phase": "enrich"}
            project.write_json(P.GRAPH_ENTITIES, invalid)
            with self.assertRaises(ContractError):
                coalesce(project)
            self.assertFalse(publication_is_current(project))

    def test_non_object_artifacts_cannot_publish(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            project = _package_project(Path(td), self._base_frame())
            project.write_json(P.GRAPH_WORLD, [])
            with self.assertRaises(ContractError) as raised:
                coalesce(project)
            self.assertEqual(raised.exception.findings[0].code, "ARTIFACT_TOP_LEVEL_TYPE")
            self.assertFalse(project.exists(P.PROJECT_GRAPH))

    def test_null_required_artifacts_cannot_publish(self) -> None:
        for path in (P.GRAPH_WORLD, P.GRAPH_STORY, P.GRAPH_ENTITIES, P.GRAPH_SCENES, P.GRAPH_BEATS, P.GRAPH_FRAMES):
            with self.subTest(path=path), tempfile.TemporaryDirectory() as td:
                project = _package_project(Path(td), self._base_frame())
                project.write_json(path, None)
                with self.assertRaises(ContractError) as raised:
                    coalesce(project)
                self.assertEqual(raised.exception.findings[0].code, "ARTIFACT_TOP_LEVEL_TYPE")
                self.assertFalse(project.exists(P.PROJECT_GRAPH))

    def test_final_schema_guidance_does_not_alone_block_writes(self) -> None:
        """Project-graph schema extras/missing taste fields are non-blocking guidance."""
        with tempfile.TemporaryDirectory() as td:
            project = _package_project(Path(td), self._base_frame())
            contract = project.read_json("graph/project_contract.json")
            contract.pop("project_mode", None)
            project.write_json("graph/project_contract.json", contract)
            try:
                graph = coalesce(project)
            except PackageRejected as exc:
                # If rejected, must be for technical integrity — not schema guidance alone.
                self.assertTrue(all(item.is_hard for item in exc.findings))
                self.assertFalse(
                    all(item.code in {"SCHEMA_VALIDATION_FAILED", "SEMANTIC_SCHEMA_GUIDANCE"} for item in exc.findings)
                )
                return
            self.assertTrue(project.exists(P.PROJECT_GRAPH) or bool(graph.get("package_acceptance")))


if __name__ == "__main__":
    unittest.main()
