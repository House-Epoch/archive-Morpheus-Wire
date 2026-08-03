"""Authority boundary: technical fail-closed vs semantic AI-review."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from storyatom.v12.ai_roles import ROLE_ORDER, offline_role_stub, record_role_invocation, role_manifest
from storyatom.v12.findings import (
    Finding,
    hard_findings,
    make_finding,
    semantic_findings,
)
from storyatom.v12.package_validation import build_package_review, validate_v12_package
from storyatom.v12.schema_registry import SchemaRegistry, model_wire, parse_and_validate_model_wire
from storyatom.v12.wire_coerce import coerce_payload


ROOT = Path(__file__).resolve().parents[1]


class FindingClassificationTests(unittest.TestCase):
    def test_semantic_codes_never_hard(self) -> None:
        f = make_finding(
            code="FRAME_DIALOGUE_PARTICIPANT_DRIFT",
            phase_owner="dialogue",
            path="$.frame",
            message="drift",
            severity="error",
        )
        self.assertEqual(f.domain, "semantic")
        self.assertFalse(f.blocking)
        self.assertFalse(f.is_hard)
        self.assertEqual(hard_findings([f]), [])

    def test_technical_duplicate_id_is_hard(self) -> None:
        f = make_finding(
            code="GRAPH_DUPLICATE_ID",
            phase_owner="package",
            path="$.id",
            message="dup",
            severity="error",
            domain="technical",
            blocking=True,
        )
        self.assertTrue(f.is_hard)
        self.assertEqual(len(hard_findings([f])), 1)

    def test_scope_deviation_is_semantic(self) -> None:
        f = Finding(
            severity="error",
            code="SCOPE_OVER_MAXIMUM",
            phase_owner="scope",
            path="$.scope",
            evidence={},
            repair_route="scope",
            message="over",
        )
        self.assertFalse(f.is_hard)
        self.assertEqual(f.domain, "semantic")


class WireTransportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = SchemaRegistry(ROOT)

    def test_invalid_json_rejects(self) -> None:
        with self.assertRaises(Exception) as raised:
            parse_and_validate_model_wire(
                "{not json",
                payload_schema="scenes.schema.json",
                phase_owner="SCENE",
                registry=self.registry,
            )
        self.assertEqual(raised.exception.category, "parse")

    def test_bare_object_accepted(self) -> None:
        raw = json.dumps(
            {
                "scenes": [
                    {
                        "id": "scene_001",
                        "order": 1,
                        "title": "T",
                        "dramatic_purpose": "p",
                        "narrative_ids": [],
                        "location_id": "loc_a",
                        "sub_location_id": "sub_a",
                        "participants": [],
                        "ordered_action_summary": ["a"],
                        "dialogue_turn_ids": [],
                        "visual_obligations": [],
                        "continuity_risks": [],
                        "relevant_props": ["prop_1"],
                        "information_change": "none",
                        "interior": False,
                        "exterior": True,
                        "creative_color_note": "keep me",
                    }
                ],
                "has_more": False,
                "assumptions": [],
            }
        )
        payload = parse_and_validate_model_wire(
            raw,
            payload_schema="scenes.schema.json",
            phase_owner="SCENE",
            registry=self.registry,
        )
        self.assertEqual(payload["scenes"][0]["prop_ids"], ["prop_1"])
        self.assertEqual(payload["scenes"][0]["creative_color_note"], "keep me")
        self.assertIn("relevant_props", payload["scenes"][0])
        self.assertEqual(payload["scenes"][0].get("interior_exterior"), "exterior")

    def test_extra_creative_fields_not_hard_reject(self) -> None:
        raw = json.dumps(
            model_wire(
                "STORY",
                {
                    "logline": "L",
                    "narratives": [{"id": "nar_1", "summary": "s"}],
                    "dialogue_turns": [],
                    "key_events": [],
                    "assumptions": [],
                    "secret_theme": "preserve",
                },
            )
        )
        payload = parse_and_validate_model_wire(
            raw,
            payload_schema="story.schema.json",
            phase_owner="STORY",
            registry=self.registry,
        )
        self.assertEqual(payload.get("secret_theme"), "preserve")

    def test_lossless_coerce_keeps_aliases(self) -> None:
        body = coerce_payload(
            "scenes.schema.json",
            {
                "scenes": [
                    {
                        "id": "scene_001",
                        "order": 1,
                        "title": "T",
                        "dramatic_purpose": "p",
                        "narrative_ids": [],
                        "location_id": "loc_a",
                        "sub_location_id": "sub_a",
                        "participants": [],
                        "ordered_action_summary": [],
                        "dialogue_turn_ids": [],
                        "visual_obligations": [],
                        "continuity_risks": [],
                        "relevant_props": [{"prop_id": "prop_x"}],
                        "information_change": "reveal",
                    }
                ],
                "has_more": False,
                "assumptions": [],
            },
        )
        sc = body["scenes"][0]
        self.assertEqual(sc["prop_ids"], ["prop_x"])
        self.assertIn("relevant_props", sc)
        self.assertEqual(sc["information_delta"], "reveal")
        self.assertIn("information_change", sc)


class PackageReviewSplitTests(unittest.TestCase):
    def test_semantic_warnings_package_allowed(self) -> None:
        findings = [
            make_finding(
                code="STATE_REPLAY_MISMATCH",
                phase_owner="state",
                path="$.ckpt",
                message="interp",
            ),
            make_finding(
                code="SCOPE_UNDER_MINIMUM",
                phase_owner="scope",
                path="$.scope",
                message="short",
            ),
        ]
        review = build_package_review(findings)
        self.assertEqual(review["technical_status"], "accepted")
        self.assertTrue(review["package_allowed"])
        self.assertEqual(review["ai_review"]["status"], "warnings")
        self.assertGreater(len(review["ai_review"]["findings"]), 0)

    def test_missing_scheduled_frame_blocks(self) -> None:
        findings = [
            make_finding(
                code="COVERAGE_SLOT_FRAME_COUNT",
                phase_owner="coverage",
                path="$.slots[0]",
                message="no frame",
                domain="technical",
                blocking=True,
                severity="error",
            )
        ]
        review = build_package_review(findings)
        self.assertEqual(review["technical_status"], "rejected")
        self.assertFalse(review["package_allowed"])


class AiRoleOrderTests(unittest.TestCase):
    def test_role_manifest_contains_required_roles(self) -> None:
        ids = {row["id"] for row in role_manifest()}
        for required in (
            "project_contract_resolver",
            "source_evidence_agent",
            "scope_planner",
            "scope_reconciler",
            "event_state_inference_agent",
            "scene_cinematography_director",
            "coverage_planner",
            "rep_textual_aggregator",
            "continuity_repair_agent",
            "prompt_projector",
        ):
            self.assertIn(required, ids)
        self.assertEqual(ROLE_ORDER, [row["id"] for row in role_manifest()])

    def test_soft_coverage_zero_to_many(self) -> None:
        from storyatom.v12.ai_orchestration import soft_coverage_for_event, soft_checkpoints_for_event

        nonvisual = {"id": "event_nv", "nonvisual": True, "visual_obligations": [], "dialogue_turn_ids": []}
        self.assertEqual(soft_coverage_for_event(nonvisual, []), [])
        visual = {
            "id": "event_v",
            "visual_obligations": ["show handoff"],
            "dialogue_turn_ids": ["dlg_1"],
            "relevant_sectors": [0],
            "state_mutations": [{"id": "mut_1", "kind": "prop_transfer", "prop_id": "prop_x", "to_holder_id": "cast_a"}],
        }
        ck = soft_checkpoints_for_event(visual, sequence=1, cast={}, props={})
        slots = soft_coverage_for_event(visual, ck, dialogue_coverage="speaker_and_reaction")
        self.assertGreaterEqual(len(slots), 2)
        self.assertTrue(all(s.get("authority") == "ai_coverage_planner" for s in slots))

    def test_offline_stub_shape(self) -> None:
        stub = offline_role_stub("coverage_planner", {"k": 1})
        self.assertEqual(stub["role_id"], "coverage_planner")
        self.assertEqual(stub["authority"], "ai")


class LegacyContractDefaultsTests(unittest.TestCase):
    def test_open_backfills_compiled_contract_summary(self) -> None:
        import tempfile
        from storyatom.sandbox.project import SandboxProject

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pid = "legacy-proj-001"
            proj_dir = root / pid
            proj_dir.mkdir()
            (proj_dir / "status.json").write_text(
                json.dumps(
                    {
                        "project_id": pid,
                        "name": "legacy",
                        "status": "failed",
                        "phase": "story",
                        "creative_freedom": "balanced",
                        "scope": "feature_film",
                    }
                ),
                encoding="utf-8",
            )
            (proj_dir / "graph").mkdir()
            project = SandboxProject.open(root, pid)
            summary = project.read_json("status.json")["compiled_contract_summary"]
            self.assertEqual(summary["cost_model"], "llm_usage_only")
            self.assertEqual(summary["creative_policy"]["preset"], "balanced")


if __name__ == "__main__":
    unittest.main()
