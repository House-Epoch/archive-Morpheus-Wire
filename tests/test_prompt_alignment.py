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
        """Agent prompts must match Story Atom.mmap SYSTEM PROMPT topics (installed verbatim)."""
        root = Path(__file__).resolve().parents[1]
        prompts = root / "agent_prompts"
        self.assertTrue((prompts / "location_agent.md").is_file())
        self.assertTrue((prompts / "location_prompt.md").is_file())
        # location_agent and location_prompt are aliases of the same map topic
        self.assertEqual(
            (prompts / "location_agent.md").read_text(encoding="utf-8"),
            (prompts / "location_prompt.md").read_text(encoding="utf-8"),
        )
        story_prompt = (prompts / "story_agent.md").read_text(encoding="utf-8")
        self.assertIn("SYSTEM PROMPT — STORY AGENT", story_prompt)
        self.assertIn("source-explicit dialogue turn exactly", story_prompt)
        self.assertIn("story.v2.schema", story_prompt)
        scene_prompt = (prompts / "scene_agent.md").read_text(encoding="utf-8")
        self.assertIn("SYSTEM PROMPT — SCENE AGENT", scene_prompt)
        self.assertIn("dialogue_turn_ids", scene_prompt)
        frame_prompt = (prompts / "frame_agent.md").read_text(encoding="utf-8")
        self.assertIn("SYSTEM PROMPT — FRAME DRAFT AGENT", frame_prompt)
        self.assertIn("coverage_slot", frame_prompt)
        self.assertIn("sensitivities", frame_prompt)
        cast_prompt = (prompts / "cast_agent.md").read_text(encoding="utf-8")
        self.assertIn("SYSTEM PROMPT — CAST ENRICHMENT AGENT", cast_prompt)
        prop_prompt = (prompts / "prop_agent.md").read_text(encoding="utf-8")
        self.assertIn("SYSTEM PROMPT — PROP ENRICHMENT AGENT", prop_prompt)
        world_prompt = (prompts / "world_prompt.md").read_text(encoding="utf-8")
        self.assertIn("SYSTEM PROMPT — WORLD AGENT", world_prompt)
        self.assertIn("root siblings", world_prompt)
        self.assertIn("Do not author directional sector views", world_prompt)
        mandate = (prompts / "output_mandate.md").read_text(encoding="utf-8")
        self.assertIn("GLOBAL OUTPUT AND AUTHORITY MANDATE", mandate)
        self.assertIn("creative_policy", mandate)
        # Schema examples remain map-aligned shapes for wire contracts
        story_example = (root / "schemas" / "story_graph_example.json").read_text(encoding="utf-8")
        self.assertIn("main_factions", story_example)

    def test_supported_inputs_match_directive(self) -> None:
        self.assertEqual(
            SUPPORTED_SUFFIXES,
            {".txt", ".md", ".markdown", ".json", ".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"},
        )

    def test_ordered_full_and_partial_phase_plans(self) -> None:
        self.assertEqual(
            PipelineOrchestrator.normalize_phase_plan(["full"]),
            ["world", "story", "enrich", "scenes", "beats", "frames", "package"],
        )
        self.assertEqual(
            PipelineOrchestrator.normalize_phase_plan(["world", "story", "scenes"]),
            ["world", "story", "scenes"],
        )
        with self.assertRaisesRegex(ValueError, "DAG order"):
            PipelineOrchestrator.normalize_phase_plan(["story", "world"])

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
