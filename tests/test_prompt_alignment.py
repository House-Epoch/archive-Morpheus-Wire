from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pypdf import PdfReader

from storyatom.config import Config
from storyatom.ingest.grid import SourceGrid
from storyatom.ingest.multi import SUPPORTED_SUFFIXES, ingest_files
from storyatom.pipeline import PipelineOrchestrator
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject
from storyatom.wiki.model import build_wiki_model
from storyatom.wiki.pdf_render import render_wiki_pdf


class PromptAlignmentTests(unittest.TestCase):
    def _orchestrator(self, root: Path) -> tuple[PipelineOrchestrator, SandboxProject]:
        project = SandboxProject.create(root / "sandboxes", "alignment", project_id="alignment")
        cfg = Config(
            xai_api_key="test",
            xai_base_url="https://example.invalid/v1",
            xai_model="grok-latest",
            xai_service_tier="standard",
            deepseek_api="test",
            deepseek_base_url="https://example.invalid/v1",
            deepseek_model="deepseek-v4-flash",
            host="127.0.0.1",
            port=8787,
            sandbox_root=root / "sandboxes",
            creative_freedom="balanced",
            scope="full-feature",
            max_concurrency=2,
            max_upload_mb=25,
            prompts_dir=Path(__file__).resolve().parents[1] / "agent_prompts",
            workspace_root=Path(__file__).resolve().parents[1],
        )
        return PipelineOrchestrator(cfg, project), project

    def test_excerpt_slice_excludes_unedged_source(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            orch, project = self._orchestrator(Path(td))
            grid = SourceGrid()
            grid.add_text("story.txt", "alpha\nbravo\nTARGET\ndelta\nsecret-tail")
            project.write_json(P.SOURCE_GRID_JSON, grid.to_dict())

            sliced = orch._source_excerpt_grid(
                {"source_excerpt": {"in": [3, 0], "out": [3, 6]}}, pad=0
            )

            self.assertIn("TARGET", sliced)
            self.assertNotIn("alpha", sliced)
            self.assertNotIn("secret-tail", sliced)

    def test_input_contract_is_in_every_system_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            orch, _ = self._orchestrator(Path(td))
            system = orch.agents.build_system("ROLE", "strict", "short-film")
            self.assertIn(
                "Give each model call only its node, ancestors, participating entities, adjacent continuity, and original source excerpt.",
                system,
            )
            for label in (
                "DIRECT TARGET",
                "ANCESTORS",
                "PARTICIPATING ENTITIES",
                "ADJACENT CONTINUITY",
                "ORIGINAL SOURCE EXCERPT GRID",
            ):
                self.assertIn(label, system)

    def test_schema_examples_exist_and_load(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            orch, _ = self._orchestrator(Path(td))
            for name in (
                "world_graph_example.json",
                "cast_graph_example.json",
                "location_graph_example.json",
                "prop_graph_example.json",
                "story_graph_example.json",
                "scene_graph_example.json",
                "beat_graph_example.json",
                "frames_graph_example.json",
            ):
                body = orch.agents.read_schema_example(name)
                self.assertTrue(body.strip().startswith("{"), msg=name)
                self.assertIn("SCHEMA EXAMPLE", f"SCHEMA EXAMPLE ({name})")

    def test_location_agent_prompt_alias_and_northstar_fields(self) -> None:
        root = Path(__file__).resolve().parents[1]
        prompts = root / "agent_prompts"
        self.assertTrue((prompts / "location_agent.md").is_file())
        self.assertTrue((prompts / "location_prompt.md").is_file())
        story_prompt = (prompts / "story_agent.md").read_text(encoding="utf-8")
        self.assertIn("main_factions", story_prompt)
        scene_prompt = (prompts / "scene_agent.md").read_text(encoding="utf-8")
        self.assertIn("If no sn range is supplied", scene_prompt)
        self.assertIn("write compelling dialogue", scene_prompt)
        self.assertIn("sub_locations", scene_prompt)
        frame_prompt = (prompts / "frame_agent.md").read_text(encoding="utf-8")
        self.assertIn("interaction_with", frame_prompt)
        self.assertIn("focal_length", frame_prompt)
        story_example = (root / "schemas" / "story_graph_example.json").read_text(encoding="utf-8")
        self.assertIn("main_factions", story_example)
        cast_prompt = (prompts / "cast_agent.md").read_text(encoding="utf-8")
        self.assertIn("declared age", cast_prompt.lower())
        prop_prompt = (prompts / "prop_agent.md").read_text(encoding="utf-8")
        self.assertIn("prop_state", prop_prompt)
        self.assertNotIn("need help", prop_prompt.lower())
        world_prompt = (prompts / "world_prompt.md").read_text(encoding="utf-8")
        self.assertIn("declared age", world_prompt.lower())
        self.assertIn("only `name` and `id`", world_prompt)
        self.assertIn("Do NOT write", world_prompt)
        plan = (root / "Story Atom.md").read_text(encoding="utf-8")
        self.assertIn("per sub_location", plan)
        self.assertIn("listing only a name and id", plan)

    def test_supported_inputs_match_directive(self) -> None:
        self.assertEqual(
            SUPPORTED_SUFFIXES,
            {".txt", ".md", ".markdown", ".json", ".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"},
        )

    def test_ordered_full_and_partial_phase_plans(self) -> None:
        # `normalize_phase_plan` is a scope-blind validator, so "full" can only
        # mean the superset across scopes. That plan is not runnable by anyone —
        # it holds `cut` beside the cascade `cut` replaces — so no caller may
        # hand it to the orchestrator. The two that used to are covered below.
        self.assertEqual(
            PipelineOrchestrator.normalize_phase_plan(["full"]),
            list(PipelineOrchestrator.PHASE_ORDER),
        )
        self.assertEqual(
            PipelineOrchestrator.normalize_phase_plan(["world", "story", "scenes"]),
            ["world", "story", "scenes"],
        )
        with self.assertRaisesRegex(ValueError, "DAG order"):
            PipelineOrchestrator.normalize_phase_plan(["story", "world"])

    def test_a_new_project_is_stamped_with_its_own_scope_pipeline(self) -> None:
        """Intake used to stamp the film plan on every scope.

        `status.json` is what the UI reads before a run starts, so a comic
        advertised `scenes>beats>frames` — a pipeline it would never execute.
        """
        from storyatom.policy import resolve_policy
        from storyatom.sandbox.project import SandboxProject

        expected = {
            "comic": ["world", "story", "enrich", "scenes", "pages", "package"],
            "trailer": ["world", "story", "enrich", "cut", "frames", "package"],
            "full-feature": ["world", "story", "enrich", "scenes", "beats", "frames", "package"],
        }
        with tempfile.TemporaryDirectory() as td:
            for scope, plan in expected.items():
                project = SandboxProject.create(Path(td), f"p-{scope}", scope=scope)
                self.assertEqual(project.read_json(P.STATUS)["ordered_phases"], plan)
                # and the stamped plan is exactly what the scope declares
                self.assertEqual(list(resolve_policy(None, scope).scope.phase_plan), plan)

    def test_no_scope_plan_mixes_mutually_exclusive_phases(self) -> None:
        """`cut` replaces the scenes/beats cascade; `pages` replaces `frames`.

        Any plan holding both sides pays for two pipelines and lets the second
        overwrite the first, which is what "full" did on every served project.
        """
        from storyatom.policy import SCOPE_KEYS, resolve_policy

        for scope in SCOPE_KEYS:
            plan = set(resolve_policy(None, scope).scope.phase_plan)
            self.assertFalse(plan & {"cut"} and plan & {"beats"}, f"{scope}: cut beside beats")
            self.assertFalse(plan & {"pages"} and plan & {"frames"}, f"{scope}: pages beside frames")

    def test_unsupported_input_is_rejected_before_copy(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _, project = self._orchestrator(root)
            bad = root / "story.csv"
            bad.write_text("not supported", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unsupported source type"):
                ingest_files(project, [bad], max_bytes=1024)
            self.assertEqual(list(project.resolve(P.INTAKE_RAW).iterdir()), [])

    def test_pdf_renders_species_and_top_dashboard(self) -> None:
        graph = {
            "meta": {"name": "Species Story", "project_id": "species-story"},
            "world": {
                "era": "mythic",
                "advancements": "bronze craft",
                "principles": [{"tag": "flight", "description": "Sky law"}],
                "species": {
                    "enum": ["Human"],
                    "custom": [
                        {
                            "name": "Dragonkin",
                            "description": "Scaled mountain people.",
                            "anatomy": "Winged shoulders and heatproof scales.",
                        }
                    ],
                },
                "cast": [{"id": "cast_1", "name": "Ari", "genotype": {}}],
                "locations": [{"id": "loc_1", "name": "Peak", "description": "High ridge"}],
                "props": [],
                "factions": [],
            },
            "story": {"logline": "Ari climbs.", "time_span": "one day", "narratives": []},
            "scenes": [],
            "stats": {"scenes": 0, "beats": 0, "frames": 0},
        }
        wiki = build_wiki_model(graph)
        section_ids = [section.get("id") for section in wiki["sections"]]
        self.assertEqual(section_ids[:4], ["title", "dashboard", "world_dossier", "world"])
        self.assertIn("species", section_ids)
        self.assertIn("story_cells", section_ids)
        self.assertNotIn("stats", section_ids)

        with tempfile.TemporaryDirectory() as td:
            pdf = render_wiki_pdf(wiki, Path(td) / "wiki.pdf")
            text = "\n".join(page.extract_text() or "" for page in PdfReader(str(pdf)).pages)
        self.assertIn("Dragonkin", text)
        self.assertIn("Winged shoulders", text)
        self.assertIn("Dashboard", text)
        self.assertIn("CAST", text)


if __name__ == "__main__":
    unittest.main()
