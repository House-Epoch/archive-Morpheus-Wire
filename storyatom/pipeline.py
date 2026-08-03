"""Six-phase agent cascade with sandbox file writes."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from storyatom.agents.base import AgentBase
from storyatom.config import Config
from storyatom.graph.coalesce import coalesce
from storyatom.ingest.grid import SourceGrid
from storyatom.ingest.multi import load_grid
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject
from storyatom.wiki.model import build_wiki_model
from storyatom.wiki.pdf_render import render_wiki_pdf

log = logging.getLogger("storyatom.pipeline")


class PipelineOrchestrator:
    """Completion budgets are intentionally large so agents are not silently truncated."""

    PHASE_ORDER = ("world", "story", "enrich", "scenes", "beats", "frames", "package")

    # Phase completion ceilings (tokens) — not scope soft-mass guides
    TOK_WORLD = 48_000
    TOK_STORY = 40_000
    TOK_ENRICH_CAST = 16_000
    TOK_ENRICH_LOC = 10_000
    TOK_ENRICH_PROP = 10_000
    TOK_SCENE = 65_536
    TOK_BEAT = 40_000
    TOK_FRAME = 8_192

    def __init__(self, config: Config, project: SandboxProject):
        self.config = config
        self.project = project
        self.agents = AgentBase(config, project)
        self.sem = asyncio.Semaphore(config.max_concurrency)
        self.source_grid: SourceGrid | None = None

    def _status(self) -> dict[str, Any]:
        return self.project.read_json(P.STATUS)

    def _stamp_artifact(self, data: dict[str, Any], phase: str) -> dict[str, Any]:
        stamped = dict(data)
        stamped["schema_version"] = "1.2"
        stamped["producer_version"] = "storyatom-v1.2"
        stamped["wire_phase"] = phase
        if phase in {"enrich", "scenes", "beats", "frames"} and self.project.exists("graph/canon.json"):
            stamped["canon_hash"] = self.project.read_json("graph/canon.json")["canon_hash"]
        return stamped

    def _freedom_scope(self) -> tuple[str, str]:
        st = self._status()
        return (
            st.get("creative_freedom") or self.config.creative_freedom,
            st.get("scope") or self.config.scope,
        )

    def _line_count(self) -> int:
        try:
            grid = self.project.read_json(P.SOURCE_GRID_JSON)
            return int(grid.get("line_count") or len(grid.get("lines") or []))
        except Exception:
            return 0

    def _route_project_mode(self, source_text: str = "") -> dict[str, Any]:
        from storyatom.v12.canon import make_evidence, route_project_mode

        contract = self.project.read_json("graph/project_contract.json")
        manifest = self.project.read_json(P.INTAKE_MANIFEST) if self.project.exists(P.INTAKE_MANIFEST) else {}
        source_rows = [item for item in (manifest.get("files") or []) if item]
        source_ids = [str(item.get("sha256") or item.get("source_id") or item.get("original_name")) for item in source_rows]
        route = route_project_mode(contract["project_mode"], source_ids=source_ids, original_brief=(self._status().get("original_brief") or None))
        evidence_content = source_text or (self._status().get("original_brief") or "Authoritative project source")
        route["evidence"] = [make_evidence(source_id, "project_source", {"source_id": source_id, "file": row.get("original_name")}, evidence_content) for source_id, row in zip(source_ids, source_rows)]
        if route["project_mode"] in {"adaptation", "original_authoring"}:
            route["routed_delta_id"] = "delta_adaptation_001" if route["project_mode"] == "adaptation" else "delta_original_brief_001"
        self.project.write_json("graph/mode_route.json", route)
        return route

    def _reserve_phase_budget(self, phase: str, amount: int = 1) -> None:
        from storyatom.v12.budget import reserve

        owner = {"world": "evidence", "story": "canon", "enrich": "canon", "scenes": "scene", "beats": "state", "frames": "frame", "package": "package"}[phase]
        ledger = self.project.read_json("graph/budget_ledger.json")
        self.project.write_json("graph/budget_ledger.json", reserve(ledger, owner, amount))

    def _compile_scope_selection(self, story: dict[str, Any]) -> None:
        from storyatom.v12.scope import compile_narrative_selection, require_selected_entity_fidelity

        contract = self.project.read_json("graph/project_contract.json")
        rows = []
        for index, item in enumerate((story.get("narratives") or []) + (story.get("key_events") or [])):
            if isinstance(item, dict) and item.get("id"):
                rows.append({"id": item["id"], "order": item.get("order", index), "priority": item.get("priority", 0), "entity_ids": item.get("entity_ids") or [], "is_resolution": bool(item.get("is_resolution")), "structural_role": item.get("structural_role")})
        plan = compile_narrative_selection(contract["scope_contract"], rows, mandatory_anchor_ids=contract.get("mandatory_anchor_ids"))
        selected_rows = [row for row in rows if row["id"] in set(plan["selected_moment_ids"])]
        world = self.project.read_json(P.GRAPH_WORLD)
        entity_bible = {item["id"]: item for key in ("cast", "locations", "props", "factions") for item in (world.get(key) or []) if isinstance(item, dict) and item.get("id")}
        require_selected_entity_fidelity(selected_rows, entity_bible)
        self.project.write_json("graph/scope_plan.json", plan)
        selected = set(plan["selected_moment_ids"])
        selected_story = dict(story)
        selected_story["narratives"] = [item for item in (story.get("narratives") or []) if item.get("id") in selected]
        selected_story["key_events"] = [item for item in (story.get("key_events") or []) if item.get("id") in selected]
        self.project.write_json("graph/selected_story.json", selected_story)

    def _freeze_pipeline_canon(self) -> None:
        from storyatom.v12.canon import freeze_pipeline_canon, install_frozen_canon

        route = self.project.read_json("graph/mode_route.json")
        contract = self.project.read_json("graph/project_contract.json")
        previous = self.project.read_json("graph/canon.json") if self.project.exists("graph/canon.json") else {}
        story = self.project.read_json("graph/selected_story.json") if self.project.exists("graph/selected_story.json") else self.project.read_json(P.GRAPH_STORY)
        canon = freeze_pipeline_canon(
            route,
            self.project.read_json(P.GRAPH_WORLD),
            story,
            creative_policy=contract["creative_policy"],
            prior_version=int(previous.get("canon_version", 0)),
        )
        install_frozen_canon(self.project, canon, self._canon_dependency_index())

    def _canon_dependency_index(self) -> dict[str, list[str]]:
        """Build target-id → dependent-node edges from persisted phase artifacts."""
        documents = []
        for path in (P.GRAPH_SCENES, P.GRAPH_BEATS, "graph/coverage.json", P.GRAPH_FRAMES, "graph/prompt_projections.json"):
            if self.project.exists(path):
                documents.append(self.project.read_json(path))
        index: dict[str, set[str]] = {}

        def visit(value: Any, owner_id: str | None = None) -> None:
            if isinstance(value, dict):
                current = value.get("id") if isinstance(value.get("id"), str) else owner_id
                for key, child in value.items():
                    if current and key.endswith("_id") and isinstance(child, str):
                        index.setdefault(child, set()).add(current)
                    elif current and key.endswith("_ids") and isinstance(child, list):
                        for target in child:
                            if isinstance(target, str):
                                index.setdefault(target, set()).add(current)
                    visit(child, current)
            elif isinstance(value, list):
                for child in value:
                    visit(child, owner_id)

        for document in documents:
            visit(document)
        index.setdefault("canon", set()).update({"scenes", "beats", "state", "coverage", "frames", "rep", "prompts", "package"})
        return {key: sorted(values) for key, values in index.items()}

    def _frozen_world_story(self) -> tuple[dict[str, Any], dict[str, Any]]:
        from storyatom.v12.canon import verify_frozen_canon

        if not self.project.exists("graph/canon.json"):
            raise ValueError("Downstream phase requires frozen canon; rerun through story/canon")
        canon = self.project.read_json("graph/canon.json")
        verify_frozen_canon(canon)
        return deepcopy(canon["world"]), deepcopy(canon["story"])

    def _validate_scope_output(self) -> None:
        from storyatom.v12.scope import estimate_scope, reconcile_scope, validate_scope_estimate

        full_contract = self.project.read_json("graph/project_contract.json")
        contract = full_contract["scope_contract"]
        frames = self.project.read_json(P.GRAPH_FRAMES).get("frames", []) if self.project.exists(P.GRAPH_FRAMES) else []
        story = self.project.read_json(P.GRAPH_STORY) if self.project.exists(P.GRAPH_STORY) else {}
        turn_by_id = {row["id"]: row for row in (story.get("dialogue_turns") or []) if isinstance(row, dict) and row.get("id")}
        dialogue_words = 0
        for frame in frames:
            turn = turn_by_id.get(frame.get("dialogue_turn_id"))
            if turn and frame.get("dialogue_role") == "speaker":
                dialogue_words += len(str(turn.get("text") or "").split())
        reaction_ids = [frame["id"] for frame in frames if frame.get("dialogue_role") == "listener"]
        transition_ids = [frame["id"] for frame in frames if "transition" in str(frame.get("coverage_slot_id") or "")]
        if self.project.exists("graph/coverage.json"):
            slots = {row["id"]: row for row in self.project.read_json("graph/coverage.json").get("coverage_slots") or []}
            transition_ids = [frame["id"] for frame in frames if (slots.get(frame.get("coverage_slot_id")) or {}).get("slot_type") == "transition"]
            reaction_ids = [frame["id"] for frame in frames if (slots.get(frame.get("coverage_slot_id")) or {}).get("slot_type") == "listener_reaction"]
        estimate = estimate_scope(
            contract,
            counts={
                "action_units": len(frames),
                "dialogue_words": dialogue_words,
                "panels": len(frames),
                "words": sum(len(str(frame.get("shot_description", "")).split()) for frame in frames),
                "transitions": len(transition_ids),
                "holds": 0,
                "titles": 0,
            },
        )
        findings = validate_scope_estimate(contract, estimate)
        reconciliation = reconcile_scope(
            contract,
            estimate,
            removable={
                "redundant_frames": [frame["id"] for frame in frames if frame.get("decision_confidence", 1) < 0.4],
                "compatible_slots": [],
                "nonessential_reactions": reaction_ids,
                "minor_events": [],
                "low_priority_beats": [],
                "low_priority_scenes": [],
            },
            restorable={
                "required_moments": list(full_contract.get("mandatory_anchor_ids") or []),
                "causes_reactions_consequences": [],
                "geography_transitions": [],
                "dialogue_coverage": [turn_id for turn_id in turn_by_id if not any(frame.get("dialogue_turn_id") == turn_id and frame.get("dialogue_role") == "speaker" for frame in frames)],
                "purposeful_atmosphere": [],
            },
        )
        # Scope density/length is AI judgment. Persist estimate + reconciliation as
        # review metadata; never fail the pipeline for artistic scope deviation.
        for item in findings:
            if getattr(item, "domain", None) != "semantic":
                # Re-tag legacy hard scope findings as semantic warnings.
                pass
        self.project.write_json(
            "graph/scope_reconciliation.json",
            {
                **reconciliation,
                "authority": "ai_scope_reconciler",
                "runtime_note": "Actions are AI guidance; runtime does not auto-cut for density taste.",
            },
        )
        self.project.write_json(
            "graph/scope_estimate.json",
            {
                "schema_version": "1.2",
                **estimate,
                "findings": [item.to_dict() for item in findings],
                "reconciliation_action_count": len(reconciliation.get("actions") or []),
                "blocking": False,
            },
        )

    async def _compile_cinematic_plans(self, beats_doc: dict[str, Any], grid_text: str, freedom: str, scope: str) -> None:
        """State / director / coverage under AI authority (Story Atom 4 mmap).

        Soft scaffolds assign IDs only; AI roles may replace checkpoints/slots/plans.
        """
        from storyatom.v12.ai_orchestration import compile_ai_cinematic, merge_ai_role_payload
        from storyatom.v12.ai_roles import load_role, materialize_phase_roles

        world, _ = self._frozen_world_story()
        scenes = self.project.read_json(P.GRAPH_SCENES).get("scenes", [])
        contract = self.project.read_json("graph/project_contract.json")["scope_contract"]
        use_live = bool(self.config.xai_api_key) and not getattr(self.config, "offline_ai_roles", False)

        await materialize_phase_roles(
            self.agents,
            self.project,
            phase="beats",
            freedom=freedom,
            scope=scope,
            source_grid=grid_text,
            use_live=use_live,
            extra_context={"beats": beats_doc, "scenes": scenes},
        )
        ai_state = merge_ai_role_payload(load_role(self.project, "event_state_inference_agent"))
        ai_director = merge_ai_role_payload(load_role(self.project, "scene_cinematography_director"))
        ai_coverage = merge_ai_role_payload(load_role(self.project, "coverage_planner"))

        compiled = compile_ai_cinematic(
            world=world,
            scenes=scenes,
            beats_doc=beats_doc,
            dialogue_coverage=str(contract.get("dialogue_coverage") or "speaker_and_reaction"),
            ai_state=ai_state,
            ai_director=ai_director,
            ai_coverage=ai_coverage,
        )
        canon_hash = self.project.read_json("graph/canon.json")["canon_hash"]
        timeline = {
            "schema_version": "1.2",
            "timeline_id": "main",
            "story_time_id": "story_time_main",
            "sequence": len(compiled["checkpoints"]),
            "cast": compiled.get("cast") or {},
            "props": compiled.get("props") or {},
            "authority": "ai_state_inference",
            "canon_hash": canon_hash,
        }
        self.project.write_json("graph/state_timeline.json", timeline)
        self.project.write_json(
            "graph/state_checkpoints.json",
            {
                "schema_version": "1.2",
                "canon_hash": canon_hash,
                "checkpoints": compiled["checkpoints"],
                "authority": "ai",
            },
        )
        self.project.write_json(
            "graph/scene_shot_plans.json",
            {
                "schema_version": "1.2",
                "canon_hash": canon_hash,
                "scene_shot_plans": compiled["scene_shot_plans"],
                "authority": "ai",
            },
        )
        self.project.write_json(
            "graph/coverage.json",
            {
                "schema_version": "1.2",
                "canon_hash": canon_hash,
                "sealed": True,
                "coverage_slots": compiled["coverage_slots"],
                "obligations": compiled["obligations"],
                "waivers": compiled["waivers"],
                "authority": "ai",
            },
        )
        # Budget ledger remains structural accounting only
        if self.project.exists("graph/budget_ledger.json"):
            ledger = self.project.read_json("graph/budget_ledger.json")
            ledger["last_coverage_slot_count"] = len(compiled["coverage_slots"])
            self.project.write_json("graph/budget_ledger.json", ledger)

    def _coordinate_and_project(self, frames: list[dict[str, Any]], world: dict[str, Any], story: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        from storyatom.v12.contracts import stable_hash
        from storyatom.v12.prompts import canonical_prompt_input, project_prompt, validate_prompt_projection
        from storyatom.v12.rep import PATCH_ALLOWLIST, build_coordination_graph, coordinate, rep_message
        from storyatom.v12.ai_roles import load_role
        from storyatom.v12.ai_orchestration import merge_ai_role_payload

        adjacency = build_coordination_graph(frames)

        def message_builder(frame: dict[str, Any], neighbors: list[dict[str, Any]], round_number: int) -> dict[str, Any]:
            sensitivities = []
            for row in frame.get("sensitivities") or []:
                if isinstance(row, dict) and row.get("coordination_variable") in PATCH_ALLOWLIST and "preferred_adjustment" in row:
                    sensitivities.append(
                        {
                            **row,
                            "affected_neighbor_ids": row.get("affected_neighbor_ids")
                            or [item["id"] for item in neighbors],
                        }
                    )
            return rep_message(
                frame["id"],
                {"summary": frame.get("decision_summary", "")},
                sensitivities,
                confidence=float(frame.get("decision_confidence", 0) or 0),
            )

        locks = self.project.read_json("graph/project_contract.json").get("locks", {})
        # AI REP role supplies explicit patches (no majority creative authority)
        rep_role = merge_ai_role_payload(load_role(self.project, "rep_textual_aggregator"))
        ai_patches = list(rep_role.get("patches") or [])
        continuity = merge_ai_role_payload(load_role(self.project, "continuity_repair_agent"))
        for rev in continuity.get("revisions") or []:
            if isinstance(rev, dict) and rev.get("path") and rev.get("frame_id"):
                ai_patches.append(
                    {
                        "frame_id": rev["frame_id"],
                        "path": rev["path"],
                        "value": rev.get("value"),
                        "authority": "ai_continuity_repair",
                    }
                )

        if frames:
            rep_state = coordinate(
                frames,
                adjacency,
                message_builder,
                locks_by_frame={frame["id"]: locks for frame in frames},
                max_rounds=4,
                ai_patches=ai_patches,
            )
            frames[:] = [rep_state["state"][frame["id"]] for frame in frames]
            from storyatom.v12.validation import repair_soft_sequence, soft_cinematic_findings

            before_repairs = soft_cinematic_findings(frames)
            repaired, repair_lineage, remaining_soft = repair_soft_sequence(frames)
            frames[:] = repaired
            self.project.write_json(
                "graph/validation_repairs.json",
                {
                    "schema_version": "1.2",
                    "canon_hash": self.project.read_json("graph/canon.json")["canon_hash"],
                    "before": [row.to_dict() for row in before_repairs],
                    "repairs": repair_lineage,
                    "remaining": [row.to_dict() for row in remaining_soft],
                    "authority": "ai_continuity_review",
                },
            )
            # Persist AI review aggregate
            self.project.write_json(
                "graph/ai_review.json",
                {
                    "status": "reviewed",
                    "findings": [row.to_dict() for row in remaining_soft],
                    "revisions": repair_lineage + (continuity.get("revisions") or []),
                    "unresolved_questions": list(continuity.get("unresolved_questions") or []),
                    "confidence": continuity.get("confidence"),
                    "rounds": rep_state.get("rounds") or 0,
                    "authority": "ai",
                },
            )
        else:
            rep_state = {
                "schema_version": "1.2",
                "state": {},
                "lineage": [],
                "rounds": 0,
                "exit_reason": "converged",
                "converged": True,
                "coordination_hash": "empty",
                "authority": "ai",
            }
        cast_by_id = {row["id"]: row for row in world.get("cast", [])}
        prop_by_id = {row["id"]: row for row in world.get("props", [])}
        dialogue_by_id = {row["id"]: row for row in story.get("dialogue_turns", []) if row.get("id")}
        locations = world.get("locations", [])
        scope = self.project.read_json("graph/project_contract.json")["scope_contract"]
        canon = self.project.read_json("graph/canon.json")
        coverage = self.project.read_json("graph/coverage.json")
        slot_by_id = {row["id"]: row for row in coverage.get("coverage_slots") or []}
        projections = []
        sector_by_name = {"north": 0, "northeast": 60, "southeast": 120, "south": 180, "southwest": 240, "northwest": 300}
        for frame in frames:
            camera = frame.get("camera") or {}
            sector = camera.get("view_sector")
            if sector is None:
                sector = sector_by_name.get(camera.get("facing_direction"))
            if sector is None:
                # Do not invent north. Project with AI-review flag; geometry is AI-owned.
                sector = camera.get("view_sector")
                frame.setdefault("_ai_review_notes", []).append(
                    {
                        "code": "FRAME_CAMERA_SECTOR_UNRESOLVED",
                        "message": "Prompt projection without resolved six-sector camera",
                    }
                )
                sector = sector if sector is not None else "unspecified"

            visible = frame.get("visible") or {}
            cast_rows = []
            for pointer in visible.get("cast_age_state") or []:
                identity = cast_by_id[pointer["cast_id"]]
                cast_rows.append({"name": identity.get("name") or identity["id"], "appearance": f"identity={identity.get('genotype')}; age={pointer.get('age_id')}; wardrobe={pointer.get('wardrobe_state_id')}; condition={pointer.get('condition_state_id')}; grooming={pointer.get('grooming_state_id')}; transformation={pointer.get('transformation_state_id')}"})
            prop_rows = []
            for pointer in visible.get("prop_state") or []:
                identity = prop_by_id[pointer["prop_id"]]
                prop_rows.append({"name": identity.get("name") or identity["id"], "state": pointer.get("condition_state_id"), "holder_id": pointer.get("holder_id"), "location_id": pointer.get("location_id"), "container_id": pointer.get("container_id")})
            event_location = None
            beats_doc = self.project.read_json(P.GRAPH_BEATS)
            for scene_doc in (beats_doc.get("by_scene") or {}).values():
                for beat in scene_doc.get("beats") or []:
                    for event in beat.get("events") or []:
                        if event.get("id") == frame.get("event_id"):
                            event_location = event.get("location_id")
            location = next((row for row in locations if row.get("id") == event_location), None)
            if not location:
                # Semantic gap — AI projector still writes a usable prompt with review note
                frame.setdefault("_ai_review_notes", []).append(
                    {
                        "code": "AI_REVIEW_WARNING",
                        "message": f"Unresolved event location for {frame.get('id')}",
                    }
                )
                location = {
                    "id": event_location or "loc_unspecified",
                    "name": event_location or "unspecified",
                    "view_sector": sector,
                }
            slot = slot_by_id.get(frame.get("coverage_slot_id")) or {}
            context_path = f"agents/frames/context/{frame['coverage_slot_id']}.json"
            context_packet = self.project.read_json(context_path)
            lineage = {"canon_hash": canon["canon_hash"], "evidence_ids": canon.get("evidence_ids") or [], "coverage_slot_id": slot["id"], "checkpoint_before_id": slot["checkpoint_before_id"], "checkpoint_after_id": slot["checkpoint_after_id"], "context_packet_hash": context_packet["packet_hash"], "rep_coordination_hash": rep_state["coordination_hash"], "validation_repairs_hash": stable_hash(self.project.read_json("graph/validation_repairs.json")) if self.project.exists("graph/validation_repairs.json") else None}
            canonical = canonical_prompt_input(frame, medium=scope["medium"], style="source-authorized", location={"name": location.get("name") or location.get("id"), "view_sector": sector, "view_description": (frame.get("camera_facing_direction") or {}).get("description") or "declared six-sector view"}, time_weather_light={"time": frame.get("time_of_day"), "weather": frame.get("weather"), "light": frame.get("lighting")}, cast=cast_rows, props=prop_rows, continuity_carry=frame.get("continuity_carry") or [], current_delta=[frame.get("shot_description")], asset_refs=frame.get("asset_refs") or [], dialogue_turn=dialogue_by_id.get(frame.get("dialogue_turn_id")), lineage=lineage)
            projection = project_prompt(canonical)
            validate_prompt_projection(projection, canonical)
            projections.append(projection)
        return rep_state, projections

    def _scene_target(self, freedom: str, scope: str, story: dict[str, Any]) -> int:
        """Minimum scenes before we stop continuation (outside optional scope soft mass)."""
        lines = self._line_count()
        key_events = len(story.get("key_events") or [])
        base = max(key_events, max(1, lines // 50), 8)
        scope_l = (scope or "").lower()
        if "trailer" in scope_l:
            base = max(4, min(base, 12))
        elif "short" in scope_l:
            base = max(8, min(base, 40))
        elif "comic" in scope_l:
            base = max(12, base)
        else:
            # full-feature / feature-length: push high coverage
            base = max(base, 16 if lines >= 200 else 10)
            if lines >= 1500:
                base = max(base, 40)
            if lines >= 4000:
                base = max(base, 80)
        free = (freedom or "").lower()
        if free == "creative":
            base = int(base * 1.25)
        elif free == "strict":
            base = max(key_events, max(1, lines // 80), 6)
        return base

    def _beat_target(self, scene: dict[str, Any], freedom: str) -> int:
        summary = scene.get("summary") or ""
        floor = 5 if (freedom or "").lower() != "strict" else 3
        by_len = max(floor, len(summary) // 120)
        return min(max(by_len, floor), 40)

    def _images(self, grid: SourceGrid) -> list[tuple[Path, str]]:
        out: list[tuple[Path, str]] = []
        for a in grid.assets[:8]:  # cap multimodal attach
            try:
                path = self.project.resolve(a.path)
                if path.is_file():
                    out.append((path, a.mime))
            except Exception:
                continue
        return out

    def _grid(self) -> SourceGrid:
        if self.source_grid is None:
            self.source_grid = load_grid(self.project)
        return self.source_grid

    def _source_excerpt_grid(self, *nodes: Any, pad: int = 1) -> str:
        """Resolve only coordinate excerpts present in the supplied DAG slice."""
        grid = self._grid()
        bounds: list[tuple[int, int]] = []

        def walk(value: Any) -> None:
            if isinstance(value, dict):
                parsed = SourceGrid.excerpt_line_bounds(value)
                if parsed:
                    bounds.append(parsed)
                    return
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)
            elif isinstance(value, str):
                parsed = SourceGrid.excerpt_line_bounds(value)
                if parsed:
                    bounds.append(parsed)

        for node in nodes:
            walk(node)
        if not bounds:
            return "(no coordinate excerpt is edged to this target; use graph context and contextual gap-fill only)"

        merged: list[list[int]] = []
        for start, end in sorted(set(bounds)):
            if merged and start <= merged[-1][1] + (pad * 2) + 1:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        return "\n\n".join(
            grid.format_slice(start, end, pad=pad, header=f"## excerpt_{i:02d}")
            for i, (start, end) in enumerate(merged, start=1)
        )

    def _load_excerpt_registry(self):
        from storyatom.ingest.excerpts import ExcerptRegistry

        if self.project.exists(P.SOURCE_EXCERPTS):
            return ExcerptRegistry.from_dict(self.project.read_json(P.SOURCE_EXCERPTS))
        return ExcerptRegistry()

    def _save_excerpt_registry(self, registry) -> None:
        registry.fill_texts(self._grid())
        self.project.write_json(P.SOURCE_EXCERPTS, registry.to_dict())

    def _harvest_excerpts(self, *blobs: Any):
        """Register short tokens and stamp coords — do not expand to prose mid-pipeline.

        Expansion happens at package/coalesce so later phases still receive coordinate edges.
        """
        from storyatom.ingest.excerpts import harvest_and_stamp

        reg = self._load_excerpt_registry()
        out: list[Any] = []
        for blob in blobs:
            stamped, reg = harvest_and_stamp(blob, reg)
            out.append(stamped)
        # Persist registry without requiring resolved text yet
        self.project.write_json(P.SOURCE_EXCERPTS, reg.to_dict())
        return out[0] if len(out) == 1 else out

    @staticmethod
    def _iter_location_sublocs(loc: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
        """Yield (zone, sub_location_dict) scaffolds from a main location."""
        found: list[tuple[str, dict[str, Any]]] = []
        for zone in ("interior", "exterior"):
            z = loc.get(zone)
            if not isinstance(z, dict):
                continue
            subs = z.get("sub_locations") or z.get("sub_location") or []
            if isinstance(subs, dict):
                subs = [subs]
            if not isinstance(subs, list):
                continue
            for sub in subs:
                if isinstance(sub, dict) and (sub.get("name") or sub.get("id")):
                    found.append((zone, dict(sub)))
                elif isinstance(sub, str) and sub.strip():
                    found.append((zone, {"name": sub.strip()}))
        return found

    @staticmethod
    def _world_participants(
        world: dict[str, Any],
        *,
        cast_ids: list[str] | None = None,
        location_ids: list[str] | None = None,
        prop_ids: list[str] | None = None,
        faction_ids: list[str] | None = None,
        enrichments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        wanted = {
            "cast": set(cast_ids or []),
            "locations": set(location_ids or []),
            "props": set(prop_ids or []),
            "factions": set(faction_ids or []),
        }
        sliced = {
            key: [node for node in (world.get(key) or []) if node.get("id") in ids]
            for key, ids in wanted.items()
        }
        if enrichments:
            sliced["enrichments"] = {
                key: {node_id: value for node_id, value in (enrichments.get(key) or {}).items() if node_id in ids}
                for key, ids in wanted.items()
                if key in ("cast", "locations", "props")
            }
        return sliced

    @staticmethod
    def _adjacent_scenes(scenes: list[dict[str, Any]], index: int) -> dict[str, Any]:
        def compact(scene: dict[str, Any] | None) -> dict[str, Any] | None:
            if not scene:
                return None
            return {k: scene.get(k) for k in ("id", "number", "title", "summary", "entities")}

        return {
            "previous": compact(scenes[index - 1]) if index > 0 else None,
            "next": compact(scenes[index + 1]) if index + 1 < len(scenes) else None,
        }

    @classmethod
    def normalize_phase_plan(cls, phases: list[str] | tuple[str, ...] | None) -> list[str]:
        if not phases or list(phases) == ["full"]:
            return list(cls.PHASE_ORDER)
        plan = [str(phase).strip().lower() for phase in phases if str(phase).strip()]
        invalid = [phase for phase in plan if phase not in cls.PHASE_ORDER]
        if invalid:
            raise ValueError(f"Unknown phase(s): {', '.join(invalid)}")
        if len(set(plan)) != len(plan):
            raise ValueError("Phase plan cannot contain duplicates")
        indexes = [cls.PHASE_ORDER.index(phase) for phase in plan]
        if indexes != sorted(indexes):
            raise ValueError("Phase plan must follow DAG order: " + ", ".join(cls.PHASE_ORDER))
        return plan

    async def run(
        self,
        *,
        from_phase: str | None = None,
        phases: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        if from_phase and phases:
            raise ValueError("Use either from_phase or phases, not both")
        if from_phase:
            key = from_phase.strip().lower()
            if key not in self.PHASE_ORDER:
                raise ValueError(f"Unknown phase: {from_phase}")
            selected = list(self.PHASE_ORDER[self.PHASE_ORDER.index(key):])
        else:
            selected = self.normalize_phase_plan(phases)
        self.project.update_status(ordered_phases=selected)
        grid = load_grid(self.project)
        self.source_grid = grid
        grid_text = grid.format_for_prompt()
        self._route_project_mode(grid_text)
        images = self._images(grid)
        freedom, scope = self._freedom_scope()

        try:
            from storyatom.v12.ai_roles import materialize_phase_roles

            use_live = bool(self.config.xai_api_key) and not getattr(self.config, "offline_ai_roles", False)

            # Phase 0 — Project Intent Resolver (AI resolves ambiguity)
            await materialize_phase_roles(
                self.agents,
                self.project,
                phase="intent",
                freedom=freedom,
                scope=scope,
                source_grid=grid_text,
                use_live=use_live,
            )

            if "world" in selected:
                await materialize_phase_roles(
                    self.agents,
                    self.project,
                    phase="world",
                    freedom=freedom,
                    scope=scope,
                    source_grid=grid_text,
                    use_live=use_live,
                )
                world_doc = await self.phase_world(grid_text, images, freedom, scope)
                self._reserve_phase_budget("world", max(1, len(world_doc.get("cast", [])) + len(world_doc.get("locations", [])) + len(world_doc.get("props", []))))
            if "story" in selected:
                story_doc = await self.phase_story(grid_text, images, freedom, scope)
                await materialize_phase_roles(
                    self.agents,
                    self.project,
                    phase="story",
                    freedom=freedom,
                    scope=scope,
                    source_grid=grid_text,
                    use_live=use_live,
                    extra_context={"story": story_doc},
                )
                try:
                    self._compile_scope_selection(story_doc)
                except ValueError as exc:
                    # Scope selection taste/anchors → AI review, not hard kill
                    log.warning("Scope selection soft-fail (AI scope_planner owns judgment): %s", exc)
                    self.project.write_json(
                        "graph/scope_selection_review.json",
                        {
                            "status": "reviewed",
                            "findings": [{"code": "SCOPE_DEVIATION", "message": str(exc), "domain": "semantic", "blocking": False}],
                            "authority": "ai_scope_planner",
                        },
                    )
                self._reserve_phase_budget("story", max(1, len(story_doc.get("narratives", [])) + len(story_doc.get("key_events", []))))
                self._freeze_pipeline_canon()
            if "enrich" in selected:
                enrich_doc = await self.phase_enrich(grid_text, freedom, scope)
                self._reserve_phase_budget("enrich", max(1, sum(len(enrich_doc.get(key, {})) for key in ("cast", "locations", "props"))))
            if "scenes" in selected:
                scene_doc = await self.phase_scenes(grid_text, images, freedom, scope)
                self._reserve_phase_budget("scenes", max(1, len(scene_doc.get("scenes", []))))
            if "beats" in selected:
                beat_doc = await self.phase_beats(grid_text, freedom, scope)
                self._reserve_phase_budget("beats", max(1, sum(len(row.get("beats", [])) for row in beat_doc.get("by_scene", {}).values())))
                await self._compile_cinematic_plans(beat_doc, grid_text, freedom, scope)
            if "frames" in selected:
                # Materialize frame-phase AI roles before coordinate (REP/continuity/prompt)
                await materialize_phase_roles(
                    self.agents,
                    self.project,
                    phase="frames",
                    freedom=freedom,
                    scope=scope,
                    source_grid=grid_text,
                    use_live=use_live,
                )
                frame_doc = await self.phase_frames(grid_text, freedom, scope)
                reserved = len(
                    (self.project.read_json("graph/coverage.json") if self.project.exists("graph/coverage.json") else {}).get(
                        "coverage_slots"
                    )
                    or []
                )
                generated = len(frame_doc.get("frames") or [])
                if reserved and generated != reserved:
                    log.error(
                        "Scheduled frame jobs %s vs results %s — missing scheduled frame output",
                        reserved,
                        generated,
                    )
                    raise ValueError(
                        f"MISSING_SCHEDULED_FRAME_OUTPUT: scheduled {reserved} frame jobs, got {generated}"
                    )
                self._validate_scope_output()
            if "package" in selected:
                self._reserve_phase_budget("package", 1)
                self.package()
            self.project.update_status(status="completed", phase=selected[-1], progress_pct=100, error=None)
            return self.project.read_json(P.STATUS)
        except Exception as e:
            log.exception("Pipeline failed")
            self.project.update_status(status="failed", error=str(e)[:2000])
            raise

    async def phase_world(
        self,
        grid_text: str,
        images: list[tuple[Path, str]],
        freedom: str,
        scope: str,
    ) -> dict[str, Any]:
        self.project.update_status(status="running", phase="world", progress_pct=12)
        data = await self.agents.run_json(
            role="WORLD",
            provider="xai",
            role_prompt_file="world_prompt.md",
            source_grid=grid_text,
            freedom=freedom,
            scope=scope,
            max_tokens=self.TOK_WORLD,
            images=images or None,
            phase_dir_rel=P.PHASE_DIRS["world"],
            schema_example="world_graph_example.json",
            payload_schema="world.schema.json",
            extra_role_prompt=(
                self.agents.read_prompt("world_schema_directive.md")
                + "\n\n"
                + self.agents.read_prompt("species_enum.md")
                + "\n\nExhaust entities. Never omit a character presented or implied by source — name or assign names. "
                "Main locations: multi-sentence grounding description + scale. "
                "Interior/exterior boolean: yes → sub_locations with **name and id only** "
                "(listing only a name and id); no → null. "
                "Decompose each main location into story-contacted/common sub_locations. "
                "FORBIDDEN in Phase 1: northwest_view/north_view/northeast_view/"
                "southeast_view/south_view/southwest_view (and legacy west_view/east_view) "
                "(Phase 3 Location Agent fills six directional views **per sub_location**). "
                "Genotype uses color.eyes/hair/skin. "
                "CAST AGES: declare every age (id, label, years/approx) — permanent only; "
                "Phase 3 expands ages → states. "
                "Species: prefer common enum single-words; custom only when not covered. "
                "Props: declare appearance states for physical mode changes; fill function/operation. "
                "Use excerpt coordinate objects or short tokens (dg:L12-L14) for source pointers."
            ),
        )
        from storyatom.graph.normalize import normalize_world_doc

        data = self._stamp_artifact(normalize_world_doc(data), "world")
        data = self._harvest_excerpts(data)
        self.agents.dump_phase("world", data, P.GRAPH_WORLD)
        self.project.update_status(progress_pct=22)
        return data

    async def phase_story(
        self,
        grid_text: str,
        images: list[tuple[Path, str]],
        freedom: str,
        scope: str,
    ) -> dict[str, Any]:
        self.project.update_status(status="running", phase="story", progress_pct=28)
        world = self.project.read_json(P.GRAPH_WORLD)
        route = self.project.read_json("graph/mode_route.json")
        ctx = (
            "## UPSTREAM WORLD\n" + json.dumps(world, ensure_ascii=False)[:120_000]
            + "\n\n## EVIDENCE REGISTRY (binding ids)\n" + json.dumps(route.get("evidence") or [], ensure_ascii=False)
            + "\n\n## ROUTED AUTHORED DIALOGUE DELTA\n" + json.dumps({"creative_delta_id": route.get("routed_delta_id")}, ensure_ascii=False)
        )
        data = await self.agents.run_json(
            role="STORY",
            provider="xai",
            role_prompt_file="story_agent.md",
            source_grid=grid_text,
            context_block=ctx,
            freedom=freedom,
            scope=scope,
            max_tokens=self.TOK_STORY,
            images=images or None,
            phase_dir_rel=P.PHASE_DIRS["story"],
            schema_example="story_graph_example.json",
            payload_schema="story.schema.json",
            extra_role_prompt=(
                "High key_event density. Multiple narratives. Stage dialogue thoroughly. "
                "Edge dialogue and narrative cast via cast_age_state pointers (age_id from world-declared ages). "
                "Narrative edges use main_locations, main_factions, and excerpt sides "
                "(dialogue/lore/scene/description) as coordinate objects or short tokens "
                "(dg:L12-L14, sn:L1-L40). "
                "Do not collapse acts into single events. "
                "dialogue_turns: schema_version '1.2', stable dlg_* ids, speaker_cast_id, listeners, text."
            ),
        )
        from storyatom.graph.normalize import normalize_story_doc
        from storyatom.v12.canon import make_evidence
        from storyatom.v12.dialogue import normalize_dialogue_orthography, validate_dialogue

        # Agents own dialogue wording. No mechanical source-substring / span-text gates.
        cast_ids = {row["id"] for row in world.get("cast", []) if isinstance(row, dict) and row.get("id")}
        turns = data.get("dialogue_turns") or []
        for turn in turns:
            if isinstance(turn.get("text"), str):
                turn["text"] = normalize_dialogue_orthography(turn["text"]).strip()
        validate_dialogue(turns, cast_ids=cast_ids)
        evidence_by_id = {row["id"]: row for row in route.get("evidence") or []}
        dialogue_evidence = []
        if self.source_grid is None:
            raise ValueError("Dialogue evidence binding requires the loaded source grid")
        for turn in turns:
            if turn.get("origin") != "source":
                continue
            # Prefer agent-cited evidence when present and resolvable; otherwise mint a turn-bound record.
            cited = [evidence_by_id.get(evidence_id) for evidence_id in (turn.get("evidence_ids") or [])]
            cited = [row for row in cited if row is not None]
            span = turn.get("source_span") if isinstance(turn.get("source_span"), dict) else {"line_start": 1, "line_end": 1}
            source_id = (cited[0].get("source_id") if cited else None) or "source_dialogue"
            quote_evidence = make_evidence(source_id, "dialogue", span, turn["text"])
            dialogue_evidence.append(quote_evidence)
            turn["evidence_ids"] = [quote_evidence["id"]]
        route["evidence"] = list(evidence_by_id.values()) + dialogue_evidence
        self.project.write_json("graph/mode_route.json", route)
        self.project.write_json("graph/dialogue_evidence.json", {"schema_version": "1.2", "evidence": dialogue_evidence})

        data = self._stamp_artifact(normalize_story_doc(data), "story")
        data = self._harvest_excerpts(data)
        self.agents.dump_phase("story", data, P.GRAPH_STORY)
        self.project.update_status(progress_pct=38)
        return data

    async def phase_enrich(self, grid_text: str, freedom: str, scope: str) -> dict[str, Any]:
        self.project.update_status(status="running", phase="enrich", progress_pct=42)
        world, story = self._frozen_world_story()
        cast = world.get("cast") or []
        locations = world.get("locations") or []
        props = world.get("props") or []

        entities: dict[str, Any] = self._stamp_artifact(
            {"cast": {}, "locations": {}, "props": {}},
            "enrich",
        )

        async def one_cast(c: dict[str, Any]) -> None:
            cid = c.get("id") or "cast_unknown"
            declared_ages = c.get("ages") or []
            async with self.sem:
                relation_ids = [str(r.get("entity_id")) for r in (c.get("relations") or []) if r.get("entity_id")]
                ctx = (
                    f"## DIRECT TARGET\n{json.dumps(c, ensure_ascii=False)}\n\n"
                    f"## DECLARED AGES (binding — expand each; do not drop)\n"
                    f"{json.dumps(declared_ages, ensure_ascii=False)}\n\n"
                    f"## ANCESTORS\n{json.dumps({'world': world.get('world') or {}, 'story_logline': story.get('logline')}, ensure_ascii=False)}\n\n"
                    f"## PARTICIPATING ENTITIES\n{json.dumps(self._world_participants(world, cast_ids=[x for x in relation_ids if x.startswith('cast_')], location_ids=[x for x in relation_ids if x.startswith('loc_')], prop_ids=[x for x in relation_ids if x.startswith('prop_')], faction_ids=[x for x in relation_ids if x.startswith('fac_')]), ensure_ascii=False)}\n\n"
                    "## ADJACENT CONTINUITY\nWorld-declared ages and relations are binding. "
                    "Invent wardrobe/condition **states** implied by the story for each declared age only."
                )
                data = await self.agents.run_json(
                    role=f"CAST_ENRICH:{cid}",
                    provider="deepseek",
                    role_prompt_file="cast_agent.md",
                    source_grid=self._source_excerpt_grid(c, story),
                    source_label="ORIGINAL SOURCE EXCERPT GRID",
                    context_block=ctx,
                    freedom=freedom,
                    scope=scope,
                    max_tokens=self.TOK_ENRICH_CAST,
                    phase_dir_rel=f"{P.PHASE_DIRS['enrich']}/cast",
                    schema_example="cast_graph_example.json",
                    payload_schema="entity_enrich.schema.json",
                    extra_role_prompt=(
                        "BINDING: output ages[].age_id is a FK to world cast.ages[].id — "
                        "values MUST match world-declared age ids exactly (world uses field id; "
                        "you use field age_id). "
                        "For each declared age, add one or more states implied by the story "
                        "(on duty, at home, injured, formal, etc.). "
                        "Do not invent new ages unless a declared age list was empty. "
                        "Fully fill facial/voice/wardrobe prose for every state. "
                        "Each state uses id (state node); pointers use state_id."
                    ),
                )
                from storyatom.graph.normalize import normalize_cast_enrichment

                data = normalize_cast_enrichment(data)
                self.project.write_json(f"{P.PHASE_DIRS['enrich']}/cast/{cid}.json", data)
                entities["cast"][cid] = data

        def _zone_block(subs: list[dict[str, Any]]) -> dict[str, Any] | None:
            """Assemble interior/exterior zone: visual overview + per-sub_location views."""
            if not subs:
                return None
            # Zone-level visual objective description (northstar) — brief overview from sub names
            names = [str(s.get("name") or s.get("id") or "space") for s in subs]
            description = "Visual set: " + ", ".join(names) + "."
            return {"description": description, "sub_locations": subs}

        async def one_subloc(
            loc: dict[str, Any],
            zone: str,
            sub: dict[str, Any],
        ) -> tuple[str, str, dict[str, Any]]:
            """Phase 3 primary unit: one sub_location → N/S/W/E visual objective views."""
            lid = loc.get("id") or "loc_unknown"
            sid = sub.get("id") or sub.get("name") or "subloc"
            async with self.sem:
                target = {
                    "location_id": lid,
                    "location_name": loc.get("name"),
                    "location_description": loc.get("description"),
                    "zone": zone,
                    "zone_applicable": True,
                    "sub_location": {
                        "id": sub.get("id"),
                        "name": sub.get("name"),
                    },
                    "scale": loc.get("scale"),
                    "required_views": [
                        "northwest_view",
                        "north_view",
                        "northeast_view",
                        "southeast_view",
                        "south_view",
                        "southwest_view",
                    ],
                }
                ctx = (
                    f"## DIRECT TARGET (Phase 3 — single sub_location)\n{json.dumps(target, ensure_ascii=False)}\n\n"
                    f"## ANCESTORS\n{json.dumps({'world': world.get('world') or {}, 'main_location': {'id': lid, 'name': loc.get('name'), 'description': loc.get('description'), 'scale': loc.get('scale')}}, ensure_ascii=False)}\n\n"
                    "## PARTICIPATING ENTITIES\nNone — pure set dressing.\n\n"
                    "## ADJACENT CONTINUITY\nWorld scaffolded this sub_location name/id. "
                    "Zone is applicable (boolean yes). Fill six directional visual objective views "
                    "(NW/N/NE/SE/S/SW). Neutral base state only — no cast, temporary props, or story events."
                )
                data = await self.agents.run_json(
                    role=f"LOC_SUBLOC:{lid}:{zone}:{sid}",
                    provider="deepseek",
                    role_prompt_file="location_agent.md",
                    source_grid=self._source_excerpt_grid(loc, sub),
                    source_label="ORIGINAL SOURCE EXCERPT GRID",
                    context_block=ctx,
                    freedom=freedom,
                    scope=scope,
                    max_tokens=min(self.TOK_ENRICH_LOC, 6_000),
                    phase_dir_rel=f"{P.PHASE_DIRS['enrich']}/locations",
                    schema_example="location_graph_example.json",
                    payload_schema="entity_enrich.schema.json",
                    extra_role_prompt=(
                        "PRIMARY PATH — ONE SUB_LOCATION ONLY (northstar Phase 3). "
                        "Zone boolean is YES for this zone. Return JSON:\n"
                        "{\"location_id\",\"zone\",\"sub_location\":{"
                        "\"id\",\"name\","
                        "\"northwest_view\",\"north_view\",\"northeast_view\","
                        "\"southeast_view\",\"south_view\",\"southwest_view\"}}\n"
                        "Each view = multi-sentence visual objective description. "
                        "Preserve World id/name. Neutral base state. No cast/temporary props/story events."
                    ),
                )
                # Accept nested sub_location, flat, or zone-wrapped payloads
                sub_out = data.get("sub_location") if isinstance(data.get("sub_location"), dict) else None
                if sub_out is None and isinstance(data.get(zone), dict):
                    zone_blob = data.get(zone) or {}
                    sl = zone_blob.get("sub_locations") or zone_blob.get("sub_location")
                    if isinstance(sl, list) and sl and isinstance(sl[0], dict):
                        sub_out = sl[0]
                    elif isinstance(sl, dict):
                        sub_out = sl
                if sub_out is None and isinstance(data, dict):
                    sub_out = data
                if not isinstance(sub_out, dict):
                    sub_out = dict(sub)
                merged = dict(sub)
                view_keys = (
                    "id",
                    "name",
                    "northwest_view",
                    "north_view",
                    "northeast_view",
                    "southeast_view",
                    "south_view",
                    "southwest_view",
                    # legacy accepted; normalize later
                    "west_view",
                    "east_view",
                )
                for k in view_keys:
                    if sub_out.get(k):
                        merged[k] = sub_out.get(k)
                # Alias order variants some models emit
                aliases = {
                    "northwest": "northwest_view",
                    "north": "north_view",
                    "northeast": "northeast_view",
                    "southeast": "southeast_view",
                    "south": "south_view",
                    "southwest": "southwest_view",
                    "nw": "northwest_view",
                    "n": "north_view",
                    "ne": "northeast_view",
                    "se": "southeast_view",
                    "s": "south_view",
                    "sw": "southwest_view",
                    "west": "west_view",
                    "east": "east_view",
                    "w": "west_view",
                    "e": "east_view",
                }
                for src, dst in aliases.items():
                    if not merged.get(dst) and sub_out.get(src):
                        merged[dst] = sub_out.get(src)
                if not merged.get("id"):
                    slug = re.sub(r"[^a-z0-9]+", "_", str(merged.get("name") or "space").lower()).strip("_") or "space"
                    merged["id"] = f"subloc_{zone}_{slug}"
                # Persist per-sub_location artifact for DAG inspection
                safe_sid = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(merged.get("id") or sid))
                self.project.write_json(
                    f"{P.PHASE_DIRS['enrich']}/locations/{lid}/{zone}_{safe_sid}.json",
                    {
                        "location_id": lid,
                        "zone": zone,
                        "sub_location": merged,
                    },
                )
                return zone, str(merged.get("id") or sid), merged

        async def one_loc(loc: dict[str, Any]) -> None:
            lid = loc.get("id") or "loc_unknown"
            scaffolds = self._iter_location_sublocs(loc)
            from storyatom.graph.normalize import normalize_location_enrichment

            if scaffolds:
                # Seed from World scaffolds so failed enrich calls still retain id/name
                by_key: dict[tuple[str, str], dict[str, Any]] = {}
                for zone, sub in scaffolds:
                    key_id = str(sub.get("id") or sub.get("name") or "")
                    by_key[(zone, key_id)] = {
                        "id": sub.get("id"),
                        "name": sub.get("name"),
                    }

                # Northstar: parallel fan-out per World-declared sub_location
                sub_results = await asyncio.gather(
                    *[one_subloc(loc, zone, sub) for zone, sub in scaffolds],
                    return_exceptions=True,
                )
                for idx, item in enumerate(sub_results):
                    zone, sub = scaffolds[idx]
                    key_id = str(sub.get("id") or sub.get("name") or "")
                    if isinstance(item, Exception):
                        log.warning("Sub-location enrich failure for %s/%s: %s", lid, key_id, item)
                        # keep scaffold entry already seeded
                        continue
                    z, _sid, merged = item
                    by_key[(z, str(merged.get("id") or key_id))] = merged

                interior_subs = [v for (z, _), v in by_key.items() if z == "interior"]
                exterior_subs = [v for (z, _), v in by_key.items() if z == "exterior"]
                data = {
                    "location_id": lid,
                    "scale": loc.get("scale") or {"enum": None, "custom": None},
                    "interior": _zone_block(interior_subs),
                    "exterior": _zone_block(exterior_subs),
                    "notes": "Phase 3 per-sub_location enrichment (northstar)",
                }
                # Boolean no from World: keep null
                if loc.get("interior") is None:
                    data["interior"] = None
                if loc.get("exterior") is None:
                    data["exterior"] = None
                data = normalize_location_enrichment(data, loc)
            else:
                # Fallback — invent hierarchy + complete every sub_location's four views
                async with self.sem:
                    ctx = (
                        f"## DIRECT TARGET (full main_location — no World sub_location scaffolds)\n"
                        f"{json.dumps(loc, ensure_ascii=False)}\n\n"
                        f"## ANCESTORS\n{json.dumps({'world': world.get('world') or {}}, ensure_ascii=False)}\n\n"
                        "## PARTICIPATING ENTITIES\nNo entity edges on this location node.\n\n"
                        "## ADJACENT CONTINUITY\nInvent rational sub_locations; complete six "
                        "directional visual objective views (NW/N/NE/SE/S/SW). Zone boolean no → null."
                    )
                    data = await self.agents.run_json(
                        role=f"LOC_ENRICH:{lid}",
                        provider="deepseek",
                        role_prompt_file="location_agent.md",
                        source_grid=self._source_excerpt_grid(loc),
                        source_label="ORIGINAL SOURCE EXCERPT GRID",
                        context_block=ctx,
                        freedom=freedom,
                        scope=scope,
                        max_tokens=self.TOK_ENRICH_LOC,
                        phase_dir_rel=f"{P.PHASE_DIRS['enrich']}/locations",
                        schema_example="location_graph_example.json",
                        payload_schema="entity_enrich.schema.json",
                        extra_role_prompt=(
                            "FALLBACK full main_location. Return hierarchical geography:\n"
                            "scale + interior/exterior null OR "
                            "{description?, sub_locations:[{id,name,"
                            "northwest_view,north_view,northeast_view,"
                            "southeast_view,south_view,southwest_view}]}.\n"
                            "Every sub_location needs all six directional visual objective views. "
                            "Outdoor: interior=null. Indoor-only: exterior=null. "
                            "When scale.enum is set, scale.custom=null. Neutral base state only."
                        ),
                    )
                    data = normalize_location_enrichment(data, loc)

            self.project.write_json(f"{P.PHASE_DIRS['enrich']}/locations/{lid}.json", data)
            entities["locations"][lid] = data

        async def one_prop(p: dict[str, Any]) -> None:
            pid = p.get("id") or "prop_unknown"
            async with self.sem:
                ctx = (
                    f"## DIRECT TARGET\n{json.dumps(p, ensure_ascii=False)}\n\n"
                    f"## ANCESTORS\n{json.dumps({'world': world.get('world') or {}}, ensure_ascii=False)}\n\n"
                    "## PARTICIPATING ENTITIES\nUse only entity ids already present in the target state/function context.\n\n"
                    "## ADJACENT CONTINUITY\nTreat existing appearance states as the ordered physical continuity."
                )
                data = await self.agents.run_json(
                    role=f"PROP_ENRICH:{pid}",
                    provider="deepseek",
                    role_prompt_file="prop_agent.md",
                    source_grid=self._source_excerpt_grid(p),
                    source_label="ORIGINAL SOURCE EXCERPT GRID",
                    context_block=ctx,
                    freedom=freedom,
                    scope=scope,
                    max_tokens=self.TOK_ENRICH_PROP,
                    phase_dir_rel=f"{P.PHASE_DIRS['enrich']}/props",
                    schema_example="prop_graph_example.json",
                    payload_schema="entity_enrich.schema.json",
                    extra_role_prompt=(
                        "Expand every prop appearance state. If world listed draft states, keep their ids "
                        "and deepen appearance/operation/function. Add states only when the story needs "
                        "a distinct physical mode (open/closed, active/idle, damaged)."
                    ),
                )
                self.project.write_json(f"{P.PHASE_DIRS['enrich']}/props/{pid}.json", data)
                entities["props"][pid] = data

        tasks = (
            [one_cast(c) for c in cast]
            + [one_loc(loc) for loc in locations]
            + [one_prop(p) for p in props]
        )
        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            failures = [r for r in results if isinstance(r, Exception)]
            if failures and len(failures) == len(results):
                raise failures[0]
            for f in failures:
                log.warning("Enrich partial failure: %s", f)

        self.project.write_json(P.GRAPH_ENTITIES, entities)
        self.project.write_json(P.phase_output("enrich"), entities)
        self.project.update_status(progress_pct=55)
        return entities

    async def phase_scenes(
        self,
        grid_text: str,
        images: list[tuple[Path, str]],
        freedom: str,
        scope: str,
    ) -> dict[str, Any]:
        self.project.update_status(status="running", phase="scenes", progress_pct=58)
        world, story = self._frozen_world_story()
        entities = self.project.read_json(P.GRAPH_ENTITIES) if self.project.exists(P.GRAPH_ENTITIES) else {}
        from storyatom.graph.normalize import normalize_scene_ids

        target = self._scene_target(freedom, scope, story)
        base_ctx = (
            "## WORLD (ids are binding)\n"
            + json.dumps(
                {
                    "cast_ids": [c.get("id") for c in (world.get("cast") or [])],
                    "location_ids": [c.get("id") for c in (world.get("locations") or [])],
                    "prop_ids": [c.get("id") for c in (world.get("props") or [])],
                    "cast": world.get("cast"),
                    "locations": world.get("locations"),
                    "props": world.get("props"),
                },
                ensure_ascii=False,
            )[:100_000]
            + "\n## STORY\n"
            + json.dumps(story, ensure_ascii=False)[:80_000]
            + "\n## ENRICHMENT KEYS\n"
            + json.dumps(
                {k: list(v.keys()) for k, v in entities.items() if isinstance(v, dict)},
                ensure_ascii=False,
            )
            + f"\n## DENSITY TARGET\nPrefer at least ~{target} scenes for this manuscript "
            f"(line_count={self._line_count()}, freedom={freedom}, scope={scope}). "
            "Over-segment rather than mega-summarize.\n"
        )

        collected: list[dict[str, Any]] = []
        max_passes = 10
        for pass_i in range(max_passes):
            prior = "\n".join(
                f"- {s.get('id')} #{s.get('number')} {s.get('title')}" for s in collected
            )
            ctx = base_ctx
            if collected:
                ctx += (
                    f"\n## ALREADY CAPTURED SCENES ({len(collected)}) — do not duplicate\n"
                    f"{prior}\n"
                    f"CONTINUATION pass {pass_i}: continue AFTER the last scene only. "
                    f"Start numbering at {len(collected) + 1}.\n"
                )
            wave = "section_scenes" if pass_i == 0 else f"section_scenes_continue_{pass_i}"
            data = await self.agents.run_json(
                role=f"SCENE:{wave}",
                provider="xai",
                role_prompt_file="scene_agent.md",
                source_grid=grid_text,
                context_block=ctx,
                freedom=freedom,
                scope=scope,
                max_tokens=self.TOK_SCENE,
                images=images or None if pass_i == 0 else None,
                phase_dir_rel=P.PHASE_DIRS["scenes"],
                schema_example="scene_graph_example.json",
                payload_schema="scenes.schema.json",
                extra_role_prompt=(
                    "Full scene debriefs. Prefer over-segmentation. "
                    "If sn scene range is missing, create a summary. "
                    "If dialogue is missing and freedom allows, write dialogue edged to cast_age_state. "
                    "Entities: cast_age_state + prop_state + main_locations + sub_locations "
                    "(main_location_id + zone + sub_location id/name). "
                    "Use excerpt tokens (sn:L1-L20, dg:L12) or coordinate objects. "
                    "Set has_more=true if the source is not fully covered."
                ),
            )
            batch = list(data.get("scenes") or [])
            if not batch:
                break
            # renumber continuously
            for j, sc in enumerate(batch):
                num = len(collected) + j + 1
                sc["number"] = num
                sc["id"] = f"scene_{num:03d}"
            collected.extend(batch)
            has_more = bool(data.get("has_more"))
            log.info(
                "SCENES pass=%s +%s total=%s has_more=%s target=%s",
                pass_i, len(batch), len(collected), has_more, target,
            )
            if not has_more and len(collected) >= target:
                break
            if not has_more and pass_i >= 2 and len(collected) >= max(8, target // 2):
                break
            if len(batch) < 2 and pass_i > 0:
                break

        collected = normalize_scene_ids(collected)
        out = self._stamp_artifact(
            {"scenes": collected, "assumptions": [], "target_scenes": target, "passes": pass_i + 1},
            "scenes",
        )
        out = self._harvest_excerpts(out)
        self.agents.dump_phase("scenes", out, P.GRAPH_SCENES)
        self.project.update_status(progress_pct=68)
        return out

    async def phase_beats(self, grid_text: str, freedom: str, scope: str) -> dict[str, Any]:
        self.project.update_status(status="running", phase="beats", progress_pct=72)
        world, story = self._frozen_world_story()
        scenes_doc = self.project.read_json(P.GRAPH_SCENES)
        scenes = scenes_doc.get("scenes") or []
        # Phase 3 geography: without this the Beat Agent sees only Phase 1
        # sub_location id/name scaffolds and assigns events to spaces blind.
        enrichments = self.project.read_json(P.GRAPH_ENTITIES) if self.project.exists(P.GRAPH_ENTITIES) else {}
        by_scene: dict[str, Any] = {}
        from storyatom.graph.normalize import normalize_beats_for_scene

        async def one_scene(sc: dict[str, Any]) -> None:
            sid = sc.get("id") or "scene_unknown"
            target_beats = self._beat_target(sc, freedom)
            scene_index = next((i for i, item in enumerate(scenes) if item.get("id") == sid), 0)
            entity_edges = sc.get("entities") or {}
            narrative_ids = set(sc.get("narrative_edges") or [])
            from storyatom.graph.normalize import extract_cast_ids, extract_prop_ids

            cast_ids = extract_cast_ids(
                entity_edges.get("cast_age_state")
                if entity_edges.get("cast_age_state") is not None
                else entity_edges.get("cast")
            )
            prop_ids = extract_prop_ids(
                entity_edges.get("prop_state")
                if entity_edges.get("prop_state") is not None
                else entity_edges.get("props")
            )
            loc_ids = list(
                entity_edges.get("main_locations")
                or entity_edges.get("locations")
                or entity_edges.get("location")
                or []
            )
            if isinstance(loc_ids, str):
                loc_ids = [loc_ids]
            from storyatom.graph.slice import thin_location_enrichments

            edged_locations = [x for x in loc_ids if isinstance(x, str)]
            participants = self._world_participants(
                world,
                cast_ids=cast_ids,
                location_ids=edged_locations,
                prop_ids=prop_ids,
            )
            # Six directional views for the edged locations — the geography the
            # beat must stage in. Trimmed to identity + views to bound tokens.
            geography = thin_location_enrichments(enrichments, edged_locations)
            narrative_slice = [
                n for n in (story.get("narratives") or []) if n.get("id") in narrative_ids
            ]
            async with self.sem:
                committed: list[dict[str, Any]] = []
                max_passes = 4
                for pass_i in range(max_passes):
                    extra = (
                        f"parent_scene_id MUST be {sid}. Expand ONLY this scene. "
                        f"Beat ids MUST be beat_{sid}_001 form. "
                        "entities.present must use cast_age_state + prop_state pointers "
                        "({cast_id,age_id,state_id} / {prop_id,state_id}) — never mix prop ids into cast slots. "
                        "Each event sets interior OR exterior → sub_location under main_location_id. "
                        f"Target at least ~{target_beats} beats for this scene with dense events. "
                        "Prefer over-segmentation of moments. "
                        "MANDATORY: assign every applicable canonical dialogue_turn_id to its exact event. "
                        "Never copy dialogue wording and never emit dialogue_block or dialogue fields."
                    )
                    if committed:
                        extra += (
                            f"\n{len(committed)} beats already committed — do not repeat. "
                            f"Return ONLY additional beats starting at order {len(committed) + 1}. "
                            f"Set has_more if still incomplete."
                        )
                    ctx = (
                        f"## DIRECT TARGET\n{json.dumps(sc, ensure_ascii=False)}\n\n"
                        f"## ANCESTORS\n{json.dumps({'story': {'logline': story.get('logline'), 'time_span': story.get('time_span')}, 'narratives': narrative_slice}, ensure_ascii=False)}\n\n"
                        f"## PARTICIPATING ENTITIES\n{json.dumps(participants, ensure_ascii=False)}\n\n"
                        + (
                            f"## SUB_LOCATION GEOGRAPHY (Phase 3 — binding)\n{json.dumps(geography, ensure_ascii=False)}\n"
                            "Assign each event to a sub_location whose views actually support the action. "
                            "Stage placements in the same six directions these views are named for.\n\n"
                            if geography
                            else ""
                        )
                        + f"## ADJACENT CONTINUITY\n{json.dumps(self._adjacent_scenes(scenes, scene_index), ensure_ascii=False)}\n"
                        + (f"\n## COMMITTED BEAT IDS\n{[b.get('id') for b in committed]}\n" if committed else "")
                    )
                    data = await self.agents.run_json(
                        role=f"BEAT:{sid}:p{pass_i}",
                        provider="xai",
                        role_prompt_file="beat_agent.md",
                        source_grid=self._source_excerpt_grid(sc),
                        source_label="ORIGINAL SOURCE EXCERPT GRID",
                        context_block=ctx,
                        freedom=freedom,
                        scope=scope,
                        max_tokens=self.TOK_BEAT,
                        phase_dir_rel=P.PHASE_DIRS["beats"],
                        schema_example="beat_graph_example.json",
                        payload_schema="beats.schema.json",
                        extra_role_prompt=extra,
                    )
                    remarks: list = []
                    # Temporarily assign orders relative to committed for normalize
                    batch = list(data.get("beats") or [])
                    for i, b in enumerate(batch, start=1):
                        b["order"] = len(committed) + i
                    partial_doc = normalize_beats_for_scene(
                        sid, {"beats": batch, "parent_scene_id": sid}, remarks
                    )
                    new_beats = partial_doc.get("beats") or []
                    if not new_beats:
                        break
                    committed.extend(new_beats)
                    has_more = bool(data.get("has_more"))
                    log.info(
                        "BEATS scene=%s pass=%s +%s total=%s target=%s has_more=%s",
                        sid, pass_i, len(new_beats), len(committed), target_beats, has_more,
                    )
                    if not has_more and len(committed) >= target_beats:
                        break
                    if not has_more and pass_i >= 1 and len(committed) >= max(3, target_beats // 2):
                        break

                # re-normalize whole scene once for clean sequential ids
                final_remarks: list = []
                for i, b in enumerate(committed, start=1):
                    b["order"] = i
                final = normalize_beats_for_scene(
                    sid, {"beats": committed, "parent_scene_id": sid}, final_remarks
                )
                final = self._stamp_artifact(final, "beats")
                if final_remarks:
                    final["normalize_remarks"] = final_remarks
                self.project.write_json(f"{P.PHASE_DIRS['beats']}/by_scene/{sid}.json", final)
                by_scene[sid] = final

        if scenes:
            results = await asyncio.gather(*[one_scene(sc) for sc in scenes], return_exceptions=True)
            for r in results:
                if isinstance(r, Exception):
                    log.warning("Beat scene failure: %s", r)
            if not by_scene and results:
                first_err = next((r for r in results if isinstance(r, Exception)), None)
                if first_err:
                    raise first_err

        out = self._stamp_artifact({"by_scene": by_scene}, "beats")
        self.project.write_json(P.GRAPH_BEATS, out)
        self.project.write_json(P.phase_output("beats"), out)
        self.project.update_status(progress_pct=85)
        return out

    async def phase_frames(self, grid_text: str, freedom: str, scope: str) -> dict[str, Any]:
        self.project.update_status(status="running", phase="frames", progress_pct=88)
        world, story = self._frozen_world_story()
        scenes_doc = self.project.read_json(P.GRAPH_SCENES)
        scenes = scenes_doc.get("scenes") or []
        scene_by_id = {scene.get("id"): scene for scene in scenes}
        enrichments = self.project.read_json(P.GRAPH_ENTITIES) if self.project.exists(P.GRAPH_ENTITIES) else {}
        beats_doc = self.project.read_json(P.GRAPH_BEATS)
        by_scene = beats_doc.get("by_scene") or {}
        frames: list[dict[str, Any]] = []
        if not self.project.exists("graph/coverage.json"):
            raise ValueError("Frame generation requires sealed coverage")
        coverage_doc = self.project.read_json("graph/coverage.json")
        if not coverage_doc.get("sealed"):
            raise ValueError("Coverage is not sealed")
        slots_by_event: dict[str, list[dict[str, Any]]] = {}
        for slot in coverage_doc.get("coverage_slots") or []:
            slots_by_event.setdefault(str(slot.get("event_id")), []).append(slot)
        ordered_slots = list(coverage_doc.get("coverage_slots") or [])
        checkpoint_by_id = {row["id"]: row for row in self.project.read_json("graph/state_checkpoints.json").get("checkpoints", [])}
        scene_plan_by_scene = {row["scene_id"]: row for row in self.project.read_json("graph/scene_shot_plans.json").get("scene_shot_plans", [])}
        dialogue_by_id = {row["id"]: row for row in story.get("dialogue_turns", []) if isinstance(row, dict) and row.get("id")}

        # Collect events
        jobs: list[tuple[str, str, dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any] | None, dict[str, Any] | None, dict[str, Any]]] = []
        for sid, scene_beats in by_scene.items():
            ordered: list[tuple[dict[str, Any], dict[str, Any]]] = []
            for beat in scene_beats.get("beats") or []:
                for ev in beat.get("events") or []:
                    ordered.append((beat, ev))
            for index, (beat, ev) in enumerate(ordered):
                bid = beat.get("id") or ""
                for slot in sorted(slots_by_event.get(str(ev.get("id")), []), key=lambda row: row.get("order", 0)):
                    jobs.append((sid, bid, beat, ev, scene_by_id.get(sid) or {"id": sid}, ordered[index - 1][1] if index > 0 else None, ordered[index + 1][1] if index + 1 < len(ordered) else None, slot))

        async def one_event(
            sid: str,
            bid: str,
            beat: dict[str, Any],
            ev: dict[str, Any],
            scene: dict[str, Any],
            previous_event: dict[str, Any] | None,
            next_event: dict[str, Any] | None,
            coverage_slot: dict[str, Any],
        ) -> dict[str, Any] | None:
            eid = ev.get("id") or f"evt_{bid}_001"
            async with self.sem:
                from storyatom.graph.normalize import extract_cast_ids, extract_prop_ids

                ev_entities = ev.get("entities") or {}
                scene_entities = scene.get("entities") or {}
                present = ev_entities.get("present")
                if isinstance(present, dict):
                    cast_src = present.get("cast_age_state") or present.get("cast")
                    prop_src = present.get("prop_state") or present.get("props")
                else:
                    cast_src = (
                        ev_entities.get("cast_age_state")
                        or present
                        or scene_entities.get("cast_age_state")
                        or scene_entities.get("cast")
                    )
                    prop_src = (
                        ev_entities.get("prop_state")
                        or ev_entities.get("props_present")
                        or scene_entities.get("prop_state")
                        or scene_entities.get("props")
                    )
                cast_ids = extract_cast_ids(cast_src)
                prop_ids = extract_prop_ids(prop_src)
                location_ids = (
                    [beat.get("main_location_id") or beat.get("location_id")]
                    if (beat.get("main_location_id") or beat.get("location_id"))
                    else list(
                        scene_entities.get("main_locations")
                        or scene_entities.get("locations")
                        or scene_entities.get("location")
                        or []
                    )
                )
                loc_id = next((x for x in location_ids if x), None)
                loc_enrich = None
                if loc_id and isinstance(enrichments, dict):
                    loc_map = enrichments.get("locations") or {}
                    if isinstance(loc_map, dict):
                        loc_enrich = loc_map.get(loc_id)
                # Staging context: event-assigned sub_location + its six directional views
                from storyatom.graph.normalize import normalize_event_space

                spaced = normalize_event_space(ev)
                stage_space = {
                    "main_location_id": loc_id,
                    "interior": spaced.get("interior"),
                    "exterior": spaced.get("exterior"),
                    "directional_views": [
                        "northwest_view",
                        "north_view",
                        "northeast_view",
                        "southeast_view",
                        "south_view",
                        "southwest_view",
                    ],
                }
                narrative_ids = set(((ev.get("edges") or {}).get("narratives") or scene.get("narrative_edges") or []))
                narratives = [n for n in (story.get("narratives") or []) if n.get("id") in narrative_ids]
                beat_parent = {key: value for key, value in beat.items() if key != "events"}
                # Every camera facing resolved up front so the model reads geometry
                # off a row instead of inventing blocking that contradicts the graph.
                from storyatom.graph.staging import staging_preview

                staging_options = staging_preview(
                    staging=beat.get("staging"),
                    event_id=eid,
                    event_order=[
                        str(e.get("id"))
                        for e in (beat.get("events") or [])
                        if isinstance(e, dict) and e.get("id")
                    ],
                    focal_length=None,
                    cast_ids=cast_ids or None,
                )
                from storyatom.v12.context import compile_frame_context

                before = checkpoint_by_id[coverage_slot["checkpoint_before_id"]]
                after = checkpoint_by_id[coverage_slot["checkpoint_after_id"]]
                transition_ids = set(coverage_slot.get("transition_ids") or [])
                during = next((row for row in checkpoint_by_id.values() if row.get("event_id") == eid and row.get("moment") == "during" and (not transition_ids or transition_ids.intersection(row.get("transition_ids") or []))), None)
                state_checkpoint = before if before["id"] == after["id"] or coverage_slot.get("moment_within_event") == "before" else after if coverage_slot.get("moment_within_event") == "after" else (during or before)
                shot_plan = scene_plan_by_scene[sid]
                from storyatom.v12.dialogue import frame_dialogue_binding

                turn_id = coverage_slot.get("dialogue_turn_id")
                canonical_turn = dialogue_by_id.get(turn_id) if turn_id else None
                role = coverage_slot.get("dialogue_role") or "none"
                phase = "speaking" if role in {"speaker", "shared"} else "response" if role == "listener" else "aftermath"
                expected_dialogue = frame_dialogue_binding(canonical_turn, role, phase)
                target_ids = {"scene_id": sid, "beat_id": bid, "event_id": eid}
                registry = {sid: scene, bid: beat, eid: ev, coverage_slot["id"]: coverage_slot, before["id"]: before, after["id"]: after, shot_plan["id"]: shot_plan}
                if canonical_turn:
                    registry[canonical_turn["id"]] = canonical_turn
                from storyatom.v12.state import resolve_frame_state

                resolved = resolve_frame_state(state_checkpoint, visible_cast_ids=[cast_id for cast_id in cast_ids if cast_id in state_checkpoint.get("cast", {})], visible_prop_ids=[prop_id for prop_id in prop_ids if prop_id in state_checkpoint.get("props", {})])
                frame_packet = compile_frame_context(
                    target_ids=target_ids, ancestry={"scene": scene, "beat": beat_parent, "narratives": narratives},
                    evidence_excerpt={"text": self._source_excerpt_grid(ev)}, coverage_slot=coverage_slot,
                    checkpoint_before=before, checkpoint_after=after, resolved_appearances=resolved,
                    prop_ledger_state=before.get("props", {}), location_view={"view_sector": coverage_slot["view_sector"], "view_description": stage_space},
                    staging_preview=staging_options or {}, scene_shot_plan=shot_plan, previous_frames=frames[-2:],
                    next_slots=ordered_slots[ordered_slots.index(coverage_slot) + 1:ordered_slots.index(coverage_slot) + 3], shot_signature_history=[str(item.get("shot_signature")) for item in frames if item.get("shot_signature")], locks=self.project.read_json("graph/project_contract.json").get("locks", {}),
                    writable_fields=["shot_description", "camera", "staging", "performance", "pose", "decision_summary", "decision_confidence", "sensitivities", "prose_entity_ids"],
                    scope_obligation={"ids": coverage_slot.get("obligation_ids") or []}, validation_findings=[], immutable_registry=registry,
                )
                self.project.write_json(f"agents/frames/context/{coverage_slot['id']}.json", frame_packet)
                ctx = (
                    f"## DIRECT TARGET\n{json.dumps(ev, ensure_ascii=False)}\n\n"
                    f"## SEALED COVERAGE SLOT\n{json.dumps(coverage_slot, ensure_ascii=False)}\n\n"
                    f"## FRAME CONTEXT PACKET (binding)\n{json.dumps(frame_packet, ensure_ascii=False)}\n\n"
                    f"## CANONICAL DIALOGUE BINDING (copy references exactly; never include text)\n{json.dumps(expected_dialogue, ensure_ascii=False)}\n\n"
                    f"## ANCESTORS\n{json.dumps({'scene': scene, 'beat': beat_parent, 'narratives': narratives}, ensure_ascii=False)}\n\n"
                    f"## PARTICIPATING ENTITIES\n{json.dumps(self._world_participants(world, cast_ids=cast_ids, location_ids=[x for x in location_ids if x], prop_ids=prop_ids, enrichments=enrichments), ensure_ascii=False)}\n\n"
                    f"## ADJACENT CONTINUITY\n{json.dumps({'previous_event': previous_event, 'next_event': next_event}, ensure_ascii=False)}\n\n"
                    f"## ASSIGNED SUBLOCATION / STAGE SPACE\n{json.dumps(stage_space, ensure_ascii=False)}\n\n"
                    + (
                        f"## BEAT STAGING (binding — cast position is already decided)\n"
                        f"{json.dumps(staging_options, ensure_ascii=False)}\n\n"
                        if staging_options
                        else ""
                    )
                    + f"## REQUIRED IDS\nparent_scene_id={sid}\nparent_beat_id={bid}\nevent_id={eid}\ncoverage_slot_id={coverage_slot['id']}\n"
                )
                source_excerpt = self._source_excerpt_grid(ev)
                if source_excerpt.startswith("(no coordinate excerpt"):
                    source_excerpt = self._source_excerpt_grid(scene)
                try:
                    data = await self.agents.run_json(
                        role=f"FRAME:{coverage_slot['id']}",
                        provider="deepseek",
                        role_prompt_file="frame_agent.md",
                        source_grid=source_excerpt,
                        source_label="ORIGINAL SOURCE EXCERPT GRID",
                        context_block=ctx,
                        freedom=freedom,
                        scope=scope,
                        max_tokens=self.TOK_FRAME,
                        phase_dir_rel=P.PHASE_DIRS["frames"],
                        schema_example="frames_graph_example.json",
                        payload_schema="frames.schema.json",
                        extra_role_prompt=(
                            f"You MUST set event_id={eid}, parent_beat_id={bid}, parent_scene_id={sid}, coverage_slot_id={coverage_slot['id']}. "
                            f"You MUST copy the supplied canonical dialogue binding fields exactly. Never emit dialogue text. "
                            "visible uses cast_age_state + prop_state pointers "
                            "(entities_visible cast-only; props_visible as prop_state). "
                            + (
                                "Do NOT author position — cast blocking is inherited from the beat "
                                "staging placement supplied under BEAT STAGING. "
                                if staging_options
                                else
                                "No beat staging was supplied, so author position.depth (ground depth), "
                                "position.facing one of northwest|north|northeast|southeast|south|southwest, "
                                "and position.pose as a fallback. "
                            )
                            + "camera.facing_direction MUST be one of the six — the pipeline edges it "
                            "to camera_facing_direction selecting the assigned sub_location's matching "
                            "*_view field (description from location enrich). "
                            "shot_description is DeepSeek plain-text previz prose (full multi-sentence). "
                            "Do not invent dialogue; the pipeline maps dialogue/time_of_day/"
                            "atmosphere/assigned_by_beat and resolves camera_facing_direction "
                            "from location enrich. Weave beat atmosphere living-world detail into "
                            "shot_description when it belongs in frame."
                        ),
                    )
                except Exception:
                    log.exception("Frame failed %s; no fallback frame will be fabricated", eid)
                    raise
                # Semantic drift (dialogue/camera/cast/prop interpretation) is AI
                # review metadata — not a hard pipeline kill.
                semantic_notes: list[dict[str, Any]] = []
                for field, expected in expected_dialogue.items():
                    if field.startswith("_"):
                        continue
                    if data.get(field) != expected:
                        semantic_notes.append(
                            {
                                "code": "FRAME_DIALOGUE_SLOT_DRIFT",
                                "field": field,
                                "expected": expected,
                                "actual": data.get(field),
                            }
                        )
                if coverage_slot.get("view_sector") is not None and (data.get("camera") or {}).get(
                    "view_sector"
                ) != coverage_slot.get("view_sector"):
                    semantic_notes.append(
                        {
                            "code": "CINEMATIC_DISAGREEMENT",
                            "field": "camera.view_sector",
                            "expected": coverage_slot.get("view_sector"),
                            "actual": (data.get("camera") or {}).get("view_sector"),
                        }
                    )
                actual_cast = {
                    row.get("cast_id"): row
                    for row in (data.get("visible") or {}).get("cast_age_state") or []
                }
                actual_props = {
                    row.get("prop_id"): row
                    for row in (data.get("visible") or {}).get("prop_state") or []
                }
                for expected in resolved["cast"]:
                    actual = actual_cast.get(expected["cast_id"])
                    for key in (
                        "age_id",
                        "wardrobe_state_id",
                        "condition_state_id",
                        "grooming_state_id",
                        "transformation_state_id",
                    ):
                        if not actual or actual.get(key) != expected.get(key):
                            semantic_notes.append(
                                {
                                    "code": "FRAME_CAST_CHECKPOINT_DRIFT",
                                    "cast_id": expected["cast_id"],
                                    "field": key,
                                }
                            )
                for expected in resolved["props"]:
                    actual = actual_props.get(expected["prop_id"])
                    for key in ("holder_id", "condition_state_id", "location_id", "container_id", "visible"):
                        if not actual or actual.get(key) != expected.get(key):
                            semantic_notes.append(
                                {
                                    "code": "FRAME_PROP_CHECKPOINT_DRIFT",
                                    "prop_id": expected["prop_id"],
                                    "field": key,
                                }
                            )
                data = dict(data)
                data["coverage_slot_id"] = coverage_slot["id"]
                data["id"] = f"frame_{coverage_slot['id']}"
                if semantic_notes:
                    data["_ai_review_notes"] = semantic_notes
                safe = str(coverage_slot["id"]).replace("/", "_").replace("\\", "_")
                self.project.write_json(f"{P.PHASE_DIRS['frames']}/by_event/{safe}.json", data)
                return data

        for sid, bid, beat, ev, scene, previous_event, next_event, coverage_slot in jobs:
            result = await one_event(sid, bid, beat, ev, scene, previous_event, next_event, coverage_slot)
            if isinstance(result, dict):
                frames.append(result)

        # 180-degree axis is only checkable once a beat's frames exist in order,
        # so it runs here rather than inside the per-event resolve.
        from storyatom.graph.staging import axis_flags

        frames.sort(key=lambda f: (str(f.get("parent_scene_id")), str(f.get("parent_beat_id")), str(f.get("event_id"))))
        axis_by_event: dict[str, list[dict[str, Any]]] = {}
        by_beat: dict[str, list[dict[str, Any]]] = {}
        for frame in frames:
            by_beat.setdefault(str(frame.get("parent_beat_id")), []).append(frame)
        for beat_frames in by_beat.values():
            for flag in axis_flags(beat_frames):
                if flag.get("path"):
                    axis_by_event.setdefault(str(flag["path"]), []).append(flag)
        for frame in frames:
            flags = axis_by_event.get(str(frame.get("event_id")))
            if flags:
                frame["continuity_flags"] = list(frame.get("continuity_flags") or []) + flags
                safe = str(frame.get("event_id") or "").replace("/", "_").replace("\\", "_")
                self.project.write_json(f"{P.PHASE_DIRS['frames']}/by_event/{safe}.json", frame)
        axis_total = sum(len(v) for v in axis_by_event.values())
        if axis_total:
            log.info("FRAMES axis continuity flags: %s across %s frames", axis_total, len(axis_by_event))

        rep_state, projections = self._coordinate_and_project(frames, world, story)
        canon_hash = self.project.read_json("graph/canon.json")["canon_hash"]
        self.project.write_json("graph/rep_state.json", {**rep_state, "canon_hash": canon_hash})
        self.project.write_json("graph/prompt_projections.json", {"schema_version": "1.2", "canon_hash": canon_hash, "prompt_projections": projections})
        out = self._stamp_artifact({"frames": frames, "coverage_slots": coverage_doc.get("coverage_slots") or [], "scene_shot_plans": self.project.read_json("graph/scene_shot_plans.json").get("scene_shot_plans", []), "rep_states": [rep_state], "prompt_projections": projections}, "frames")
        self.project.write_json(P.GRAPH_FRAMES, out)
        self.project.write_json(P.phase_output("frames"), out)
        self.project.update_status(progress_pct=94)
        return out

    async def _materialize_ai_support_roles(
        self,
        grid_text: str,
        freedom: str,
        scope: str,
    ) -> None:
        """Ensure every mmap support role is invoked and persisted.

        Live LLM when keys allow; otherwise offline stubs still record the
        ordered invocation so roles are not documentation-only.
        """
        from storyatom.v12.ai_roles import ROLE_ORDER, offline_role_stub, record_role_invocation
        from storyatom.v12.contracts import stable_hash

        context = {
            "project_id": self.project.project_id,
            "has_coverage": self.project.exists("graph/coverage.json"),
            "has_frames": self.project.exists(P.GRAPH_FRAMES),
            "has_scope_plan": self.project.exists("graph/scope_plan.json"),
        }
        context_hash = stable_hash(context)
        use_live = bool(self.config.xai_api_key) and not getattr(self.config, "offline_ai_roles", False)
        for role_id in ROLE_ORDER:
            out_path = f"graph/ai_roles/{role_id}.json"
            if use_live:
                try:
                    from storyatom.v12.ai_roles import invoke_support_role

                    await invoke_support_role(
                        self.agents,
                        self.project,
                        role_id=role_id,
                        context_block=json.dumps(context, ensure_ascii=False)
                        + "\n## SOURCE HEAD\n"
                        + (grid_text[:8000] if grid_text else ""),
                        freedom=freedom,
                        scope=scope,
                        source_grid=grid_text[:12000] if grid_text else "(empty)",
                        payload_schema="story.schema.json",
                        provider="xai",
                        max_tokens=6000,
                    )
                    continue
                except Exception as exc:  # noqa: BLE001
                    log.warning("AI role %s live invoke failed; stubbing: %s", role_id, exc)
            stub = offline_role_stub(role_id, context)
            self.project.write_json(out_path, stub)
            record_role_invocation(
                self.project,
                role_id,
                status="materialized_stub" if not use_live else "stub_after_live_fail",
                context_hash=context_hash,
                output_path=out_path,
            )

    def package(self) -> dict[str, Any]:
        """Graph coalesce + wiki PDF. Atomic: any write failure keeps publication rejected."""
        from storyatom.v12.publication import reject_publication

        self.project.update_status(status="running", phase="package", progress_pct=96)
        try:
            graph = coalesce(self.project)
            wiki_model = build_wiki_model(graph)
            self.project.write_json(P.WIKI_MODEL, wiki_model)
            pdf_path = self.project.resolve(P.PROJECT_WIKI_PDF)
            render_wiki_pdf(wiki_model, pdf_path)
        except Exception as exc:
            reject_publication(
                self.project,
                [
                    {
                        "severity": "error",
                        "code": "PERSISTENCE_FAILURE",
                        "domain": "technical",
                        "blocking": True,
                        "message": str(exc)[:2000],
                    }
                ],
            )
            raise

        # Rebuild cost report from provider token counts stored on each call
        usage_report = self.project.recompute_usage()
        from storyatom.usage.calculator import format_usage_summary

        stats = graph.get("stats") or {}
        pub = (self.project.read_json(P.STATUS) if self.project.exists(P.STATUS) else {}).get(
            "package_publication"
        ) or {}
        report_lines = [
            f"# Story Atom Report — {self.project.project_id}",
            "",
            f"- Graph: `{P.PROJECT_GRAPH}`",
            f"- Story atom (plan alias): `{P.STORY_ATOM}`",
            f"- Wiki PDF: `{P.PROJECT_WIKI_PDF}`",
            f"- Usage: `{P.USAGE}`",
            f"- Stats: {json.dumps(stats)}",
            f"- technical_status: {pub.get('technical_status')}",
            f"- ai_review.status: {(pub.get('ai_review') or {}).get('status')}",
            "",
            "Packaging is fail-closed only for technical corruption; AI review may warn.",
            "",
            *format_usage_summary(usage_report),
        ]
        self.project.write_report(report_lines)
        return graph
