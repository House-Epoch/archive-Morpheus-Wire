from copy import deepcopy
import json
from pathlib import Path
import unittest

from storyatom.contracts import ContractError, canonical_bytes, cloud_location, digest, validate, validator
from storyatom.contracts.allocation import Candidate, allocate, frame_band
from storyatom.contracts.direction import validate_direction
from storyatom.context.closure import resolve_required
from storyatom.contracts.look import resolve_look
from storyatom.waves.spec import AGENTS
from storyatom.agents.roles import _patch_target_prefixes
from storyatom.agents.runner import _patch_targets
from storyatom import canon

FIXTURES = Path(__file__).parent / "fixtures" / "ms_handoff"


def fixture(name):
    return json.loads((FIXTURES / (name + ".json")).read_text(encoding="utf-8"))


class HandoffTests(unittest.TestCase):
    def test_shape_examples(self):
        cases = {"valid-frame-intent": "FrameIntent", "valid-clip-intent": "ClipIntent", "valid-context": "ContextManifest", "valid-look-snapshot": "LookSnapshot", "valid-catalog": "EntityCatalog", "valid-budget": "BudgetPlan", "valid-agent-envelope": "AgentEnvelope", "valid-observation": "ArtifactObservation"}
        for file, kind in cases.items():
            with self.subTest(file=file):
                validate(kind, fixture(file), cloud=False)  # supplied fictional URIs

    def test_durable_identity_rejects_access_urls_and_paths(self):
        for value in ("file:///tmp/x", "blob:https://host/x", "http://localhost/a", "https://bucket/a?token=secret", "C:/Users/a.png", "supabase://bucket/p/../a", "supabase://bucket/p/%2e%2e/a", "supabase://bucket/p/a?token=x"):
            with self.subTest(value=value), self.assertRaises((ContractError, ValueError)):
                cloud_location(value)
        self.assertEqual(cloud_location("supabase://project-assets/test-project/objects/hash"), ("project-assets", "test-project/objects/hash"))

    def test_digest_preserves_unicode_array_order_and_rejects_nan(self):
        self.assertEqual(digest({"b": 2, "a": "é"}), digest({"a": "é", "b": 2}))
        self.assertNotEqual(digest([1, 2]), digest([2, 1]))
        with self.assertRaises(ValueError):
            canonical_bytes({"bad": float("nan")})

    def test_frame_bands_and_allocation(self):
        for n, lower in ((1, 1), (6, 6), (24, 22), (60, 54)):
            self.assertEqual(frame_band(n), (lower, n))
        candidates = [Candidate(f"frame_{i}", "scene_a", 0, i, i, i < 3) for i in range(24)]
        selected, reserve = allocate(24, candidates)
        self.assertEqual((len(selected), reserve), (22, 2))
        with self.assertRaisesRegex(ContractError, "COVERAGE_BUDGET_CONFLICT"):
            allocate(1, candidates)
        self.assertEqual(allocate(24, candidates, "exact")[1], 0)
        with self.assertRaises(ContractError):
            frame_band(True)

    def test_closure_deep_cycle_missing_and_revision(self):
        records = {str(i): {"next": [str(i + 1)]} for i in range(9)}
        records["9"] = {"next": ["0", "missing"]}
        seen_revisions = []
        def lookup(identity, revision):
            seen_revisions.append(revision)
            return records.get(identity)
        result = resolve_required(["0"], revision="story_v1", lookup=lookup, dependencies=lambda r: r["next"])
        self.assertEqual(len(result.records), 10)
        self.assertEqual(result.unresolved_ids, ("missing",))
        self.assertEqual(set(seen_revisions), {"story_v1"})
        with self.assertRaisesRegex(ContractError, "CONTEXT_OVERFLOW"):
            resolve_required(["0"], revision="story_v1", lookup=lookup, dependencies=lambda r: r["next"], max_objects=3)

    def test_context_cannot_conceal_missing_required_objects(self):
        value = fixture("valid-context")
        value["loaded_ids"].pop()
        with self.assertRaises(ContractError):
            validate("ContextManifest", value)

    def test_presence_uses_one_runtime_and_prompt_target_contract(self):
        spec = AGENTS["presence_agent"]
        self.assertEqual(_patch_target_prefixes(spec), ("xtr_", "crd_"))
        self.assertEqual(_patch_targets(spec), spec.patch_targets)
        for prefix in ("xtr_", "crd_"):
            self.assertEqual(canon.NAMESPACES[prefix].agent, "body_roster_agent")

    def test_director_rejects_changed_locked_action(self):
        envelope = fixture("valid-agent-envelope")
        intent, context = fixture("valid-frame-intent"), fixture("valid-context")
        result = envelope["result"]
        envelope["decision_summary"] = result["decision_summary"]
        context["context_manifest_id"] = result["context_manifest_id"]
        context["target_id"] = intent["frame_id"]
        context["revision"] = result["revision"]
        args = dict(intent=intent, context=context, decision_id=result["decision_id"], binding_ids=[r["binding_id"] for r in result["references"]])
        validate_direction(envelope, **args)
        changed = deepcopy(envelope)
        changed["result"]["shot"]["action"] = "Conceal the key before the authored moment"
        with self.assertRaisesRegex(ContractError, "LOCKED_FIELD"):
            validate_direction(changed, **args)

    def test_unknown_fields_and_incomplete_ready_envelope_rejected(self):
        for name in ("invalid-unknown-field", "invalid-ready-missing-context"):
            self.assertTrue(list(validator("AgentEnvelope").iter_errors(fixture(name))))

    def test_look_inheritance_preserves_material_and_records_scene_origin(self):
        bible = fixture("valid-visual-bible")
        bible["overrides"] = [{"scope_id": "scene_01", "pointer": "/values/lighting_grammar", "operation": "replace", "value": ["Motivated cool dawn light"], "reason": "Authored transition"}]
        resolved = resolve_look(bible, scene_id="scene_01", snapshot_id="look_scene")
        self.assertEqual(resolved["values"]["shape_material_grammar"], bible["values"]["shape_material_grammar"])
        self.assertEqual(resolved["values"]["lighting_grammar"], ["Motivated cool dawn light"])
        self.assertEqual(next(x for x in resolved["field_origins"] if x["pointer"] == "/values/lighting_grammar")["source_id"], "scene_01")
        bible["locks"] = [{"pointer": "/values/lighting_grammar", "source_id": "vis_01", "reason": "User lock"}]
        with self.assertRaisesRegex(ContractError, "LOOK_LOCKED"):
            resolve_look(bible, scene_id="scene_01", snapshot_id="look_scene")

    def test_look_override_types_and_permissions_fail_closed(self):
        bible = fixture("valid-visual-bible")
        override = {"scope_id": "frame_1", "pointer": "/values/medium", "operation": "replace", "value": ["wrong type"], "reason": "test"}
        with self.assertRaisesRegex(ContractError, "LOOK_PERMISSION"):
            resolve_look(bible, scene_id="scene_01", snapshot_id="look_scene", shot_id="frame_1", shot_overrides=[override])
        with self.assertRaisesRegex(ContractError, "INVALID_SHAPE"):
            resolve_look(bible, scene_id="scene_01", snapshot_id="look_scene", shot_id="frame_1", shot_overrides=[override], allowed_shot_pointers=("/values/medium",))


if __name__ == "__main__":
    unittest.main()
