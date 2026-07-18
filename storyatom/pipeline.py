"""Six-phase agent cascade with sandbox file writes."""

from __future__ import annotations

import asyncio
import json
import logging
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
    def __init__(self, config: Config, project: SandboxProject):
        self.config = config
        self.project = project
        self.agents = AgentBase(config, project)
        self.sem = asyncio.Semaphore(config.max_concurrency)

    def _status(self) -> dict[str, Any]:
        return self.project.read_json(P.STATUS)

    def _freedom_scope(self) -> tuple[str, str]:
        st = self._status()
        return (
            st.get("creative_freedom") or self.config.creative_freedom,
            st.get("scope") or self.config.scope,
        )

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

    async def run(self, *, from_phase: str | None = None) -> dict[str, Any]:
        order = ["world", "story", "enrich", "scenes", "beats", "frames", "package"]
        start = 0
        if from_phase:
            key = from_phase.strip().lower()
            if key not in order:
                raise ValueError(f"Unknown phase: {from_phase}")
            start = order.index(key)

        grid = load_grid(self.project)
        grid_text = grid.format_for_prompt()
        images = self._images(grid)
        freedom, scope = self._freedom_scope()

        try:
            if start <= 0:
                await self.phase_world(grid_text, images, freedom, scope)
            if start <= 1:
                await self.phase_story(grid_text, images, freedom, scope)
            if start <= 2:
                await self.phase_enrich(grid_text, freedom, scope)
            if start <= 3:
                await self.phase_scenes(grid_text, images, freedom, scope)
            if start <= 4:
                await self.phase_beats(grid_text, freedom, scope)
            if start <= 5:
                await self.phase_frames(grid_text, freedom, scope)
            if start <= 6:
                self.package()

            self.project.update_status(status="completed", phase="done", progress_pct=100, error=None)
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
            max_tokens=16000,
            images=images or None,
            phase_dir_rel=P.PHASE_DIRS["world"],
        )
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
        ctx = "## UPSTREAM WORLD\n" + json.dumps(world, ensure_ascii=False)[:80000]
        data = await self.agents.run_json(
            role="STORY",
            provider="xai",
            role_prompt_file="story_agent.md",
            source_grid=grid_text,
            context_block=ctx,
            freedom=freedom,
            scope=scope,
            max_tokens=12000,
            images=images or None,
            phase_dir_rel=P.PHASE_DIRS["story"],
        )
        self.agents.dump_phase("story", data, P.GRAPH_STORY)
        self.project.update_status(progress_pct=38)
        return data

    async def phase_enrich(self, grid_text: str, freedom: str, scope: str) -> dict[str, Any]:
        self.project.update_status(status="running", phase="enrich", progress_pct=42)
        world = self.project.read_json(P.GRAPH_WORLD)
        cast = world.get("cast") or []
        locations = world.get("locations") or []
        props = world.get("props") or []

        entities: dict[str, Any] = {"cast": {}, "locations": {}, "props": {}}

        async def one_cast(c: dict[str, Any]) -> None:
            cid = c.get("id") or "cast_unknown"
            async with self.sem:
                ctx = (
                    f"## TARGET CAST\n{json.dumps(c, ensure_ascii=False)}\n\n"
                    f"## WORLD SLICE\n{json.dumps({'era': (world.get('world') or {}).get('era'), 'advancements': (world.get('world') or {}).get('advancements')}, ensure_ascii=False)}"
                )
                data = await self.agents.run_json(
                    role=f"CAST_ENRICH:{cid}",
                    provider="deepseek",
                    role_prompt_file="cast_agent.md",
                    source_grid=grid_text,
                    context_block=ctx,
                    freedom=freedom,
                    scope=scope,
                    max_tokens=6000,
                    temperature=0.4,
                    phase_dir_rel=f"{P.PHASE_DIRS['enrich']}/cast",
                )
                self.project.write_json(f"{P.PHASE_DIRS['enrich']}/cast/{cid}.json", data)
                entities["cast"][cid] = data

        async def one_loc(loc: dict[str, Any]) -> None:
            lid = loc.get("id") or "loc_unknown"
            async with self.sem:
                ctx = f"## TARGET LOCATION\n{json.dumps(loc, ensure_ascii=False)}"
                data = await self.agents.run_json(
                    role=f"LOC_ENRICH:{lid}",
                    provider="deepseek",
                    role_prompt_file="location_prompt.md",
                    source_grid=grid_text,
                    context_block=ctx,
                    freedom=freedom,
                    scope=scope,
                    max_tokens=4000,
                    temperature=0.4,
                    phase_dir_rel=f"{P.PHASE_DIRS['enrich']}/locations",
                    extra_role_prompt=(
                        "Set space_kind exterior_only|interior_only|mixed. "
                        "Outdoor places: interior=null. When scale.enum is set, scale.custom=null."
                    ),
                )
                from storyatom.graph.normalize import normalize_location_enrichment

                data = normalize_location_enrichment(data, loc)
                self.project.write_json(f"{P.PHASE_DIRS['enrich']}/locations/{lid}.json", data)
                entities["locations"][lid] = data

        async def one_prop(p: dict[str, Any]) -> None:
            pid = p.get("id") or "prop_unknown"
            async with self.sem:
                ctx = f"## TARGET PROP\n{json.dumps(p, ensure_ascii=False)}"
                data = await self.agents.run_json(
                    role=f"PROP_ENRICH:{pid}",
                    provider="deepseek",
                    role_prompt_file="prop_agent.md",
                    source_grid=grid_text,
                    context_block=ctx,
                    freedom=freedom,
                    scope=scope,
                    max_tokens=4000,
                    temperature=0.4,
                    phase_dir_rel=f"{P.PHASE_DIRS['enrich']}/props",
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
        world = self.project.read_json(P.GRAPH_WORLD)
        story = self.project.read_json(P.GRAPH_STORY)
        entities = self.project.read_json(P.GRAPH_ENTITIES) if self.project.exists(P.GRAPH_ENTITIES) else {}
        ctx = (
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
            )[:60000]
            + "\n## STORY\n"
            + json.dumps(story, ensure_ascii=False)[:40000]
            + "\n## ENRICHMENT KEYS\n"
            + json.dumps({k: list(v.keys()) for k, v in entities.items() if isinstance(v, dict)}, ensure_ascii=False)
        )
        data = await self.agents.run_json(
            role="SCENE",
            provider="xai",
            role_prompt_file="scene_agent.md",
            source_grid=grid_text,
            context_block=ctx,
            freedom=freedom,
            scope=scope,
            max_tokens=20000,
            images=images or None,
            phase_dir_rel=P.PHASE_DIRS["scenes"],
        )
        from storyatom.graph.normalize import normalize_scene_ids

        scenes = normalize_scene_ids(list(data.get("scenes") or []))
        data["scenes"] = scenes
        self.agents.dump_phase("scenes", data, P.GRAPH_SCENES)
        self.project.update_status(progress_pct=68)
        return data

    async def phase_beats(self, grid_text: str, freedom: str, scope: str) -> dict[str, Any]:
        self.project.update_status(status="running", phase="beats", progress_pct=72)
        world = self.project.read_json(P.GRAPH_WORLD)
        story = self.project.read_json(P.GRAPH_STORY)
        scenes_doc = self.project.read_json(P.GRAPH_SCENES)
        scenes = scenes_doc.get("scenes") or []
        by_scene: dict[str, Any] = {}

        base_ctx = (
            "## GRAPH CONTEXT\n"
            + json.dumps(
                {
                    "cast": world.get("cast"),
                    "locations": world.get("locations"),
                    "props": world.get("props"),
                    "narratives": story.get("narratives"),
                },
                ensure_ascii=False,
            )[:50000]
        )

        async def one_scene(sc: dict[str, Any]) -> None:
            sid = sc.get("id") or "scene_unknown"
            async with self.sem:
                ctx = base_ctx + f"\n## TARGET SCENE\n{json.dumps(sc, ensure_ascii=False)}"
                data = await self.agents.run_json(
                    role=f"BEAT:{sid}",
                    provider="xai",
                    role_prompt_file="beat_agent.md",
                    source_grid=grid_text,
                    context_block=ctx,
                    freedom=freedom,
                    scope=scope,
                    max_tokens=12000,
                    phase_dir_rel=P.PHASE_DIRS["beats"],
                    extra_role_prompt=(
                        f"parent_scene_id MUST be {sid}. Expand ONLY this scene. "
                        f"Beat ids MUST be beat_{sid}_001, beat_{sid}_002, … "
                        f"Event ids MUST be evt_beat_{sid}_001_01, … "
                        "Cast-only in entities.present; props go in entities.props_present."
                    ),
                )
                from storyatom.graph.normalize import normalize_beats_for_scene

                remarks: list = []
                data = normalize_beats_for_scene(sid, data, remarks)
                if remarks:
                    data["normalize_remarks"] = remarks
                self.project.write_json(f"{P.PHASE_DIRS['beats']}/by_scene/{sid}.json", data)
                by_scene[sid] = data

        if scenes:
            results = await asyncio.gather(*[one_scene(sc) for sc in scenes], return_exceptions=True)
            for r in results:
                if isinstance(r, Exception):
                    log.warning("Beat scene failure: %s", r)
                    # re-raise if nothing succeeded
            if not by_scene and results:
                first_err = next((r for r in results if isinstance(r, Exception)), None)
                if first_err:
                    raise first_err

        out = {"by_scene": by_scene}
        self.project.write_json(P.GRAPH_BEATS, out)
        self.project.write_json(P.phase_output("beats"), out)
        self.project.update_status(progress_pct=85)
        return out

    async def phase_frames(self, grid_text: str, freedom: str, scope: str) -> dict[str, Any]:
        self.project.update_status(status="running", phase="frames", progress_pct=88)
        world = self.project.read_json(P.GRAPH_WORLD)
        beats_doc = self.project.read_json(P.GRAPH_BEATS)
        by_scene = beats_doc.get("by_scene") or {}
        frames: list[dict[str, Any]] = []

        # Collect events
        jobs: list[tuple[str, str, dict[str, Any], dict[str, Any]]] = []
        for sid, scene_beats in by_scene.items():
            for beat in scene_beats.get("beats") or []:
                bid = beat.get("id") or ""
                for ev in beat.get("events") or []:
                    jobs.append((sid, bid, beat, ev))

        # If no structured events, synthesize one event per beat
        if not jobs:
            for sid, scene_beats in by_scene.items():
                for beat in scene_beats.get("beats") or []:
                    bid = beat.get("id") or ""
                    synthetic = {
                        "id": f"evt_{bid}_01",
                        "description": f"Visual moment for {bid}",
                        "entities": {},
                        "edges": {},
                    }
                    jobs.append((sid, bid, beat, synthetic))

        async def one_event(
            sid: str,
            bid: str,
            beat: dict[str, Any],
            ev: dict[str, Any],
        ) -> dict[str, Any] | None:
            eid = ev.get("id") or f"evt_{bid}_001"
            async with self.sem:
                ctx = (
                    f"## PARENT BEAT\n{json.dumps(beat, ensure_ascii=False)[:20000]}\n"
                    f"## TARGET EVENT\n{json.dumps(ev, ensure_ascii=False)}\n"
                    f"## REQUIRED IDS\nparent_scene_id={sid}\nparent_beat_id={bid}\nevent_id={eid}\n"
                    f"## CAST/LOC REFS\n{json.dumps({'cast': world.get('cast'), 'locations': world.get('locations'), 'props': world.get('props')}, ensure_ascii=False)[:30000]}"
                )
                try:
                    data = await self.agents.run_json(
                        role=f"FRAME:{eid}",
                        provider="deepseek",
                        role_prompt_file="frame_agent.md",
                        source_grid=grid_text,
                        context_block=ctx,
                        freedom=freedom,
                        scope=scope,
                        max_tokens=4000,
                        temperature=0.45,
                        phase_dir_rel=P.PHASE_DIRS["frames"],
                        extra_role_prompt=(
                            f"You MUST set event_id={eid}, parent_beat_id={bid}, parent_scene_id={sid}. "
                            "entities_visible is cast-only; props go in props_visible."
                        ),
                    )
                except Exception as e:
                    log.warning("Frame failed %s: %s", eid, e)
                    data = {
                        "event_id": eid,
                        "parent_beat_id": bid,
                        "parent_scene_id": sid,
                        "shot_description": ev.get("description") or f"Shot for {eid}",
                        "entities_visible": [],
                        "props_visible": [],
                        "camera": {"angle": "eye level", "focus": "primary action"},
                        "time_of_day": beat.get("time_of_day") or "day",
                        "dialogue_edges": list((ev.get("edges") or {}).get("dialogue") or []),
                        "description_edges": (
                            [(ev.get("edges") or {}).get("description")]
                            if (ev.get("edges") or {}).get("description")
                            else []
                        ),
                        "error": str(e)[:500],
                    }
                from storyatom.graph.normalize import normalize_frame

                remarks: list = []
                data = normalize_frame(
                    data,
                    parent_scene_id=sid,
                    parent_beat_id=bid,
                    event_id_str=eid,
                    remarks=remarks,
                )
                # Copy event edges when model left them empty
                edges = ev.get("edges") or {}
                if not data.get("dialogue_edges") and edges.get("dialogue"):
                    data["dialogue_edges"] = edges.get("dialogue")
                if not data.get("description_edges") and edges.get("description"):
                    data["description_edges"] = [edges["description"]]
                data.setdefault("time_of_day", beat.get("time_of_day") or "day")
                if remarks:
                    data["normalize_remarks"] = remarks
                safe = eid.replace("/", "_").replace("\\", "_")
                self.project.write_json(f"{P.PHASE_DIRS['frames']}/by_event/{safe}.json", data)
                return data

        results = await asyncio.gather(
            *[one_event(sid, bid, beat, ev) for sid, bid, beat, ev in jobs],
            return_exceptions=True,
        )
        for r in results:
            if isinstance(r, dict):
                frames.append(r)
            elif isinstance(r, Exception):
                log.warning("Frame gather error: %s", r)

        out = {"frames": frames}
        self.project.write_json(P.GRAPH_FRAMES, out)
        self.project.write_json(P.phase_output("frames"), out)
        self.project.update_status(progress_pct=94)
        return out

    def package(self) -> dict[str, Any]:
        """Deterministic graph + wiki PDF (no LLM)."""
        self.project.update_status(status="running", phase="package", progress_pct=96)
        graph = coalesce(self.project)
        wiki_model = build_wiki_model(graph)
        self.project.write_json(P.WIKI_MODEL, wiki_model)
        pdf_path = self.project.resolve(P.PROJECT_WIKI_PDF)
        render_wiki_pdf(wiki_model, pdf_path)

        # Rebuild cost report from provider token counts stored on each call
        usage_report = self.project.recompute_usage()
        from storyatom.usage.calculator import format_usage_summary

        stats = graph.get("stats") or {}
        report_lines = [
            f"# Story Atom Report — {self.project.project_id}",
            "",
            f"- Graph: `{P.PROJECT_GRAPH}`",
            f"- Wiki PDF: `{P.PROJECT_WIKI_PDF}`",
            f"- Usage: `{P.USAGE}`",
            f"- Stats: {json.dumps(stats)}",
            "",
            "Packaging is deterministic from phase artifacts; wiki uses no LLM.",
            "",
            *format_usage_summary(usage_report),
        ]
        self.project.write_report(report_lines)
        return graph
