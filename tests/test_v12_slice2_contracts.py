"""Slice 2 acceptance: immutable project policy, scope, and budgets."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.agents.base import AgentBase
from storyatom.config import Config
from storyatom.sandbox.project import SandboxProject
from storyatom.v12.budget import approve_expansion, request_expansion, reserve, transfer
from storyatom.v12.contracts import CREATIVE_BUNDLES, authorize_creative_change, compile_creative_policy, compile_project_contract, invalidation_for_change, revise_project_contract
from storyatom.v12.scope import DELIVERABLES, compile_narrative_selection, compile_scope, require_selected_entity_fidelity
from storyatom.v12.canon import freeze_pipeline_canon, route_project_mode
from storyatom.pipeline import PipelineOrchestrator


ROOT = Path(__file__).resolve().parents[1]


class CreativePolicyTests(unittest.TestCase):
    def test_all_presets_are_exact_and_repeatable(self) -> None:
        self.assertEqual(set(CREATIVE_BUNDLES), {"strict", "balanced", "creative"})
        for preset in CREATIVE_BUNDLES:
            self.assertEqual(compile_creative_policy(preset), compile_creative_policy(preset))
        self.assertEqual(CREATIVE_BUNDLES["strict"]["dialogue_invention"], "forbidden")
        self.assertEqual(CREATIVE_BUNDLES["balanced"]["new_characters"], "forbidden")
        self.assertEqual(CREATIVE_BUNDLES["creative"]["plot_outcome_changes"], "allowed")
        expected = {
            "strict": ("limited", "limited", "limited", "forbidden", "forbidden", "limited", "forbidden", "forbidden", "forbidden", "forbidden", "limited", "forbidden", "source_faithful"),
            "balanced": ("allowed", "allowed", "allowed", "allowed", "limited", "allowed", "limited", "forbidden", "limited", "limited", "allowed", "forbidden", "interpretive"),
            "creative": ("allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "allowed", "transformative"),
        }
        for preset, values in expected.items():
            self.assertEqual(tuple(CREATIVE_BUNDLES[preset].values()), values)

    def test_override_retains_preset_and_sets_customized(self) -> None:
        policy = compile_creative_policy("balanced", overrides={"dialogue_invention": "forbidden"})
        self.assertEqual(policy["preset"], "balanced")
        self.assertTrue(policy["customized"])
        self.assertFalse(compile_creative_policy("balanced", overrides={"dialogue_invention": "limited"})["customized"])

    def test_anchor_and_lock_override_creative(self) -> None:
        policy = compile_creative_policy("creative", mandatory_anchor_ids=["event_dawn"], locks={"dialogue.dlg_1.text": "verbatim"})
        self.assertFalse(authorize_creative_change(policy, "plot_outcome_changes", affected_ids=["event_dawn"])["allowed"])
        self.assertEqual(authorize_creative_change(policy, "dialogue_invention", lock_paths=["dialogue.dlg_1.text"])["reason"], "explicit_lock")


class ScopeCompilerTests(unittest.TestCase):
    def test_all_required_deliverables_compile(self) -> None:
        self.assertEqual(set(DELIVERABLES), {"trailer", "cinematic_sequence", "short_film", "episode", "feature_film", "comic_issue", "short_story"})
        for deliverable in set(DELIVERABLES) - {"cinematic_sequence"}:
            contract, plan, _ = compile_scope({"deliverable": deliverable})
            self.assertEqual(contract["deliverable"], deliverable)
            self.assertTrue(plan["structural_sections"])
        contract, _, _ = compile_scope({"deliverable": "cinematic_sequence", "target_length": {"value": 150, "unit": "seconds"}})
        self.assertEqual(contract["target_length"]["value"], 150)

    def test_complete_source_trailer_is_not_feature_film(self) -> None:
        trailer, trailer_plan, _ = compile_scope({"narrative_span": "complete_source", "deliverable": "trailer"})
        feature, feature_plan, _ = compile_scope({"narrative_span": "complete_source", "deliverable": "feature_film"})
        self.assertEqual(trailer["narrative_span"], "complete_source")
        self.assertNotEqual(trailer["deliverable"], feature["deliverable"])
        self.assertNotEqual(trailer_plan["structural_sections"], feature_plan["structural_sections"])

    def test_deliverable_grammars_and_units_are_binding(self) -> None:
        trailer, trailer_plan, _ = compile_scope({"deliverable": "trailer"})
        self.assertEqual(trailer_plan["structural_sections"], ["hook", "world_character_promise", "escalation", "climax_montage", "final_button_title"])
        self.assertTrue(trailer_plan["withhold_resolution"])
        comic, _, _ = compile_scope({"deliverable": "comic_issue"})
        self.assertEqual(comic["target_length"]["unit"], "pages")
        self.assertTrue(comic["grammar"]["exact_balloon_metadata"])
        short, _, _ = compile_scope({"deliverable": "short_film"})
        self.assertTrue(short["grammar"]["complete_central_arc"])
        prose, plan, _ = compile_scope({"deliverable": "short_story"})
        self.assertEqual(prose["target_length"]["unit"], "words")
        self.assertEqual(plan["planning_targets"]["words"], 5000)
        with self.assertRaisesRegex(ValueError, "unit must be"):
            compile_scope({"deliverable": "comic_issue", "target_length": {"value": 24, "unit": "minutes"}})

    def test_same_source_has_different_preframe_plans(self) -> None:
        plans = [compile_scope({"deliverable": value})[1] for value in ("trailer", "short_film", "comic_issue")]
        self.assertEqual(len({tuple(plan["structural_sections"]) for plan in plans}), 3)
        self.assertEqual(len({str(plan["planning_targets"]) for plan in plans}), 3)
        ledgers = [compile_scope({"deliverable": value})[2] for value in ("trailer", "short_film", "comic_issue")]
        self.assertNotEqual(ledgers[0]["allocations"], ledgers[2]["allocations"])

    def test_selection_records_omissions_and_preserves_anchors_and_entity_fidelity(self) -> None:
        contract, _, _ = compile_scope({"deliverable": "trailer"})
        candidates = [{"id": f"moment_{i:02d}", "order": i, "priority": i, "entity_ids": ["cast_mara"]} for i in range(20)]
        plan = compile_narrative_selection(contract, candidates, mandatory_anchor_ids=["moment_00"])
        self.assertIn("moment_00", plan["selected_moment_ids"])
        self.assertTrue(plan["omitted_content"])
        self.assertTrue(all(row["reason"] for row in plan["omitted_content"]))
        require_selected_entity_fidelity(candidates[:1], {"cast_mara": {"id": "cast_mara"}})
        with self.assertRaises(ValueError):
            require_selected_entity_fidelity(candidates[:1], {})
        with self.assertRaisesRegex(ValueError, "do not resolve"):
            compile_narrative_selection(contract, candidates, mandatory_anchor_ids=["missing_anchor"])
        too_many = [{"id": f"a{i}", "order": i} for i in range(20)]
        with self.assertRaisesRegex(ValueError, "exceed the selection allocation"):
            compile_narrative_selection(contract, too_many, mandatory_anchor_ids=[row["id"] for row in too_many])

    def test_episode_rejects_non_preset_runtime(self) -> None:
        with self.assertRaisesRegex(ValueError, "episode target"):
            compile_scope({"deliverable": "episode", "target_length": {"value": 31, "unit": "minutes"}})


class BudgetAndContractTests(unittest.TestCase):
    def test_reservation_transfer_and_expansion_are_atomic(self) -> None:
        _, _, ledger = compile_scope({"deliverable": "trailer", "generation_budget": {"nodes": 90, "renders": 30, "cost_usd": 5}})
        used = reserve(ledger, "frame", 5)
        with self.assertRaises(ValueError):
            reserve(used, "frame", 100)
        moved = transfer(used, "evidence", "frame", 2, approved=True, approval_id="approval_1")
        self.assertEqual(sum(row["allocated"] for row in moved["allocations"].values()), moved["total"])
        with self.assertRaises(ValueError):
            transfer(moved, "evidence", "frame", 1, approved=False)
        pending = request_expansion(moved, "frame", 10, "mandatory coverage")
        self.assertEqual(pending["expansion_requests"][0]["status"], "pending")
        approved = approve_expansion(pending, 0, approval_id="approval_2")
        self.assertEqual(approved["total"], moved["total"] + 10)
        with self.assertRaisesRegex(ValueError, "pending approval"):
            reserve(pending, "frame", 1)
        with self.assertRaises(ValueError):
            request_expansion(moved, "unknown", 1, "no")

    def test_contract_hash_and_selective_invalidation(self) -> None:
        first = compile_project_contract("p1", scope={"deliverable": "trailer"})
        same = compile_project_contract("p1", scope={"deliverable": "trailer"})
        changed = compile_project_contract("p1", scope={"deliverable": "comic_issue"})
        self.assertEqual(first["contract_hash"], same["contract_hash"])
        self.assertNotEqual(first["contract_hash"], changed["contract_hash"])
        self.assertNotIn("canon", invalidation_for_change(first, changed))
        self.assertIn("frame", invalidation_for_change(first, changed))
        combined = compile_project_contract("p1", project_mode="adaptation", creative_freedom="creative", scope={"deliverable": "comic_issue"})
        self.assertIn("scope", invalidation_for_change(first, combined))

    def test_project_creation_persists_summary_and_agents_receive_full_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project = SandboxProject.create(root / "sandboxes", "contract", creative_freedom="balanced", scope="trailer", project_mode="adaptation", advanced={"creative_overrides": {"dialogue_invention": "forbidden"}})
            status = project.read_json("status.json")
            self.assertTrue(status["compiled_contract_summary"]["creative_policy"]["customized"])
            config = Config(xai_api_key="fixture-key-name-only", xai_base_url="http://invalid", xai_model="fixture", xai_service_tier="standard", deepseek_api="fixture-key-name-only", deepseek_base_url="http://invalid", deepseek_model="fixture", host="127.0.0.1", port=8787, sandbox_root=root / "sandboxes", creative_freedom="balanced", scope="trailer", max_concurrency=1, max_upload_mb=1, prompts_dir=ROOT / "agent_prompts", workspace_root=ROOT)
            system = AgentBase(config, project).build_system("ROLE", "balanced", "trailer")
            self.assertIn("COMPILED IMMUTABLE PROJECT CONTRACT", system)
            self.assertIn(project.read_json("graph/project_contract.json")["contract_hash"], system)

    def test_mode_routes_converge_and_runtime_budget_is_persisted(self) -> None:
        routes = [route_project_mode(mode, source_ids=["source_1"] if mode != "original_authoring" else [], original_brief="A brief" if mode == "original_authoring" else None) for mode in ("extraction", "adaptation", "original_authoring")]
        self.assertEqual({row["downstream_boundary"] for row in routes}, {"frozen_canon.v1.2"})
        policy = compile_creative_policy("balanced")
        actual = [freeze_pipeline_canon(route, {"world": mode}, {"story": mode}, creative_policy=policy) for route, mode in zip(routes, ("extraction", "adaptation", "original_authoring"))]
        self.assertTrue(all(row["frozen"] for row in actual))
        self.assertEqual({row["schema_version"] for row in actual}, {"1.2"})
        self.assertEqual(len({row["upstream_route"] for row in actual}), 3)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project = SandboxProject.create(root / "sandboxes", "budget", scope="trailer")
            config = Config(xai_api_key="fixture-key-name-only", xai_base_url="http://invalid", xai_model="fixture", xai_service_tier="standard", deepseek_api="fixture-key-name-only", deepseek_base_url="http://invalid", deepseek_model="fixture", host="127.0.0.1", port=8787, sandbox_root=root / "sandboxes", creative_freedom="balanced", scope="trailer", max_concurrency=1, max_upload_mb=1, prompts_dir=ROOT / "agent_prompts", workspace_root=ROOT)
            orchestrator = PipelineOrchestrator(config, project)
            before = project.read_json("graph/budget_ledger.json")["allocations"]["scene"]["consumed"]
            orchestrator._reserve_phase_budget("scenes")
            after = project.read_json("graph/budget_ledger.json")["allocations"]["scene"]["consumed"]
            self.assertEqual(after, before + 1)
            project.write_json("graph/frames.json", {"frames": []})
            # Scope density is AI review / guidance — never a hard pipeline ValueError.
            orchestrator._validate_scope_output()
            estimate = project.read_json("graph/scope_estimate.json")
            self.assertFalse(estimate.get("blocking", True) is True and estimate.get("blocking") is True)
            self.assertIn("findings", estimate)

    def test_contract_revision_persists_targeted_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            project = SandboxProject.create(Path(td) / "sandboxes", "revise", scope="trailer")
            new = compile_project_contract(project.project_id, scope={"deliverable": "comic_issue"})
            affected = revise_project_contract(project, new)
            self.assertIn("scope", affected)
            self.assertFalse(project.read_json("status.json")["package_publication"]["allowed"])
            self.assertEqual(project.read_json("graph/invalidation.json")["invalidated_phases"], affected)
            same = compile_project_contract(project.project_id, scope={"deliverable": "comic_issue"})
            current_status = project.read_json("status.json")
            self.assertEqual(revise_project_contract(project, same), [])
            self.assertEqual(project.read_json("status.json"), current_status)

    def test_frontend_and_cli_expose_advanced_contract_inputs(self) -> None:
        index = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
        project = (ROOT / "templates" / "project.html").read_text(encoding="utf-8")
        cli = (ROOT / "storyatom" / "cli.py").read_text(encoding="utf-8")
        for field in ("project_mode", "target_length", "target_unit", "density", "advanced_json", "original_brief"):
            self.assertIn(field, index)
        self.assertIn("compiled_contract_summary", project)
        self.assertIn("--advanced-json", cli)
        serve = (ROOT / "storyatom" / "serve.py").read_text(encoding="utf-8")
        self.assertIn("awaiting_confirmation", serve)
        self.assertIn("Confirm compiled project contract", serve)


if __name__ == "__main__":
    unittest.main()
