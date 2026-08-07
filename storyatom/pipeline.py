"""Six-phase agent cascade with sandbox file writes."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path
from typing import Any

from storyatom.agents.base import AgentBase
from storyatom.config import Config
from storyatom.graph.atmosphere import atmosphere_prompt_block, world_atmosphere
from storyatom.graph.coalesce import coalesce
from storyatom.graph.dialogue_coverage import (
    coverage_flags,
    coverage_report,
    route_unassigned_dialogue,
    unplaced_from_scene,
)
from storyatom.graph.knowledge import (
    knowledge_flags,
    knowledge_ledger,
    knowledge_summary,
    normalize_scene_knowledge,
)
from storyatom.graph.units import normalize_units, unit_flags
from storyatom.ingest.grid import SourceGrid
from storyatom.ingest.multi import load_grid
from storyatom.policy import RunPolicy, ScopePolicy, resolve_policy
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject
from storyatom.wiki.model import build_wiki_model
from storyatom.wiki.pdf_render import render_wiki_pdf

log = logging.getLogger("storyatom.pipeline")


class PipelineOrchestrator:
    """Completion budgets are intentionally large so agents are not silently truncated."""

    # Superset across every scope's phase_plan, in DAG order. `cut` is the
    # trailer's replacement for scenes+beats, so it sits where those would.
    PHASE_ORDER = (
        "world",
        "story",
        "enrich",
        "scenes",
        "cut",
        "beats",
        "pages",
        "frames",
        "package",
    )

    # Phase completion ceilings (tokens) — not scope soft-mass guides
    TOK_WORLD = 48_000
    TOK_STORY = 40_000
    TOK_ENRICH_CAST = 16_000
    TOK_ENRICH_LOC = 10_000
    TOK_ENRICH_PROP = 10_000
    TOK_SCENE = 65_536
    TOK_BEAT = 40_000
    TOK_FRAME = 8_192
    TOK_CUT = 48_000
    # One call authors every page of the issue, so this is the largest single
    # generation in the pipeline. Panels are concepts, not previz, which is what
    # keeps a whole issue inside one response.
    TOK_PAGES = 100_000

    # How many uploaded images ride along on a multimodal call. Every one is a
    # payload on every call that carries it, and the world phase reads them once
    # and turns them into `references` nodes — so the cap bounds cost, not how
    # much of a picture reaches the finished piece. Anything past it is reported
    # rather than dropped in silence.
    MAX_ATTACHED_IMAGES = 8

    def __init__(self, config: Config, project: SandboxProject):
        self.config = config
        self.project = project
        self.agents = AgentBase(config, project)
        self.sem = asyncio.Semaphore(config.max_concurrency)
        self.source_grid: SourceGrid | None = None
        self._policy: RunPolicy | None = None
        # World-level aesthetic register, kept hot so every downstream phase can
        # inherit it. Previously the world dossier stopped travelling after enrich.
        self._world_atmosphere: dict[str, Any] = {}
        # Separate flag: an empty atmosphere is a valid answer, not "unloaded".
        self._world_atmosphere_loaded = False
        # The dress idiom every wardrobe is cut in. None means "not yet read";
        # an empty list is a world that declared no cultures.
        self._world_cultures: list[dict[str, Any]] | None = None
        # Handle table per entity family, cached like the two above. None means
        # "not yet read"; an empty mapping is a world that declared nothing.
        self._naming_report: dict[str, list[dict[str, Any]]] | None = None
        # The story's own register — genre, which is a property of this telling
        # rather than of the world it happens in. None means "not yet read".
        self._story_atmosphere: dict[str, Any] | None = None
        self._references: dict[str, list[dict[str, Any]]] | None = None

    def _status(self) -> dict[str, Any]:
        return self.project.read_json(P.STATUS)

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

    def policy(self, story: dict[str, Any] | None = None) -> RunPolicy:
        """Resolve freedom + scope into the band and permissions for this run.

        Cached per run because it is read on every agent call. `story` only
        sharpens the scene floor once key events exist.
        """
        if self._policy is None or story is not None:
            freedom, scope = self._freedom_scope()
            self._policy = resolve_policy(
                freedom,
                scope,
                line_count=self._line_count(),
                key_event_count=len((story or {}).get("key_events") or []),
            )
        return self._policy

    def _atmosphere(self) -> dict[str, Any]:
        """World aesthetic register, loaded from disk on a partial phase plan."""
        if not self._world_atmosphere_loaded and self.project.exists(P.GRAPH_WORLD):
            try:
                self._world_atmosphere = world_atmosphere(self.project.read_json(P.GRAPH_WORLD))
            except Exception:
                log.warning("Could not load world atmosphere from %s", P.GRAPH_WORLD, exc_info=True)
                self._world_atmosphere = {}
            self._world_atmosphere_loaded = True
        return self._world_atmosphere

    def _cultures(self) -> list[dict[str, Any]]:
        """The world's cultures, cached like the atmosphere register.

        Wardrobe is cut from these, so a partial phase plan that starts at enrich
        has to be able to load them from disk rather than dressing everybody from
        era prose alone.
        """
        if self._world_cultures is None:
            from storyatom.graph.culture import world_cultures

            try:
                world = self.project.read_json(P.GRAPH_WORLD) if self.project.exists(P.GRAPH_WORLD) else {}
                self._world_cultures = world_cultures(world)
            except Exception:
                log.warning("Could not load world cultures from %s", P.GRAPH_WORLD, exc_info=True)
                self._world_cultures = []
        return self._world_cultures

    def _report_scoped_clashes(
        self,
        phase: str,
        world: dict[str, Any],
        entities: dict[str, Any] | None = None,
    ) -> int:
        """Log handle collisions inside an owner. Returns how many were found."""
        from storyatom.graph.naming import scoped_clashes

        found = scoped_clashes(world, entities)
        for clash in found:
            log.info(
                "%s naming.scoped_clash %s under %s: %r reaches %s — resolves to neither",
                phase, clash["family"], clash["owner"], clash["handle"], ", ".join(clash["ids"]),
            )
        return len(found)

    def _story_register(self) -> dict[str, Any]:
        """The telling's own register (currently `genre`), cached like the rest.

        Disk-backed for the same reason the atmosphere and culture caches are: a
        partial phase plan starting at beats or frames still has to resolve the
        genre the story declared, and the only place it survives is `story.json`.
        """
        if self._story_atmosphere is None:
            from storyatom.graph.atmosphere import story_atmosphere

            try:
                story = self.project.read_json(P.GRAPH_STORY) if self.project.exists(P.GRAPH_STORY) else {}
                self._story_atmosphere = story_atmosphere(story)
            except Exception:
                log.warning("Could not load the story register from %s", P.GRAPH_STORY, exc_info=True)
                self._story_atmosphere = {}
        return self._story_atmosphere

    @staticmethod
    def _image_directive(images: list[Any] | None, *, phase: str) -> str:
        """One line at the call tail, only when pictures were actually attached.

        The role prompt carries the full rule. This is the reminder in the last
        place the model reads, and it is conditional because a run with no
        images should not be told to consult them.
        """
        n = len(images or [])
        if not n:
            return ""
        if phase == "world":
            return (
                f" {n} REFERENCE IMAGE(S) are attached: read them for species, each character's "
                "permanent colouring and build, wardrobe idiom, what the places are made of, and "
                "the palette and light. Write what you see into the fields — no later phase "
                "receives the picture, only your text. An observed constant (a character's hair "
                "colour) outranks one the prose merely implies."
            )
        if phase == "cut":
            # The cut chooses what the piece looks like in twenty-odd images, so
            # the references bear on it directly. What they are *not* is a second
            # source of entities: the world phase already read them and wrote
            # what it saw into the graph, and a cut that shoots an object it can
            # see in a photograph and cannot find a `prop_id` for has invented
            # one from a picture instead of from nothing.
            return (
                f" {n} REFERENCE IMAGE(S) are attached: read them for the look of the piece — the "
                "register, the palette, the light, how these places and people carry themselves — "
                "and spend that on which images you choose and on atmosphere. They add no "
                "entities: everything you can point at is in the graph blocks, and something "
                "visible in a reference with no id in the graph is not a shot you can take. Note "
                "any disagreement between a reference and the graph in assumptions."
            )
        return (
            f" {n} REFERENCE IMAGE(S) are attached: use them for the overall sense of the piece — "
            "the world, the probable characters and their wardrobe, the register it is told in — "
            "and spend that on genre and narrative tone. Do not re-decide entities the world phase "
            "already declared; note any disagreement in assumptions."
        )

    def _declared_names_block(self) -> str:
        """Every word that reaches a minted id, as a prompt block.

        Cached and disk-backed like the atmosphere and culture registers, so a
        partial phase plan starting at scenes still receives it. Recomputed from
        `world.json` when the artifact is absent — a run made before this
        existed, or one whose world phase was skipped, should still get the
        table rather than silently dropping the block.
        """
        from storyatom.graph.naming import format_declared_names, world_naming_report

        if self._naming_report is None:
            try:
                if self.project.exists(P.GRAPH_NAMES):
                    self._naming_report = self.project.read_json(P.GRAPH_NAMES)
                elif self.project.exists(P.GRAPH_WORLD):
                    self._naming_report = world_naming_report(self.project.read_json(P.GRAPH_WORLD))
                else:
                    self._naming_report = {}
            except Exception:
                log.warning("Could not load the naming report", exc_info=True)
                self._naming_report = {}
        return format_declared_names(self._naming_report)

    def _culture_block(self, node: dict[str, Any] | None, *, dresses: bool = True) -> str:
        """The cultures this entity belongs to, as a prompt block."""
        from storyatom.graph.culture import culture_prompt_block, cultures_for

        return culture_prompt_block(cultures_for(self._cultures(), node), dresses=dresses)

    def _reference_index(self) -> dict[str, list[dict[str, Any]]]:
        """Entity id → the reference images that depict it.

        Loaded from the world doc so a partial phase plan still resolves, and
        cached because every downstream call asks for its own slice of it.
        """
        if self._references is None:
            from storyatom.graph.references import index_references

            try:
                world = (
                    self.project.read_json(P.GRAPH_WORLD)
                    if self.project.exists(P.GRAPH_WORLD)
                    else {}
                )
                self._references = index_references(world)
            except Exception:
                log.warning("Could not load references from %s", P.GRAPH_WORLD, exc_info=True)
                self._references = {}
        return self._references

    def _reference_block(self, *entity_ids: Any, include_style: bool = False) -> str:
        """References bearing on these entities, as a prompt block."""
        from storyatom.graph.references import reference_block

        ids = [str(x) for x in entity_ids if x]
        return reference_block(self._reference_index(), *ids, include_style=include_style)

    def _attached_assets(self, grid: SourceGrid) -> list[Any]:
        """The uploaded images that reach a call, in attachment order."""
        found: list[Any] = []
        for asset in grid.assets:
            try:
                if self.project.resolve(asset.path).is_file():
                    found.append(asset)
            except Exception:
                continue
        return found[: self.MAX_ATTACHED_IMAGES]

    def _supplied_assets(self) -> list[Any]:
        """The attached images for this run, or none when no grid can be read.

        A phase invoked directly — a partial plan, a test — has no ingest behind
        it, and an unreadable grid should cost the run its asset manifest, not
        the whole phase.
        """
        try:
            return self._attached_assets(self._grid())
        except Exception:
            log.warning("Could not read the supplied assets from the source grid", exc_info=True)
            return []

    def _asset_manifest_block(self) -> str:
        """Which attached picture is which, so a reference can name one.

        The images arrive on the call as an ordered run of unlabelled parts, and
        the world phase is asked to write an `asset` on every reference it
        returns. Without this block the only handle it has is a filename it has
        to guess at, and a guess there files one entity's description under
        another's picture.
        """
        assets = self._supplied_assets()
        if not assets:
            return ""
        rows = "\n".join(
            f"{position}. `{asset.id}` — {asset.source_file or asset.path}"
            for position, asset in enumerate(assets, start=1)
        )
        return (
            f"\n\n## SUPPLIED IMAGES ({len(assets)} attached, in this order)\n"
            "The images on this call arrive in the order below. Write the asset id as the "
            "`asset` field of the reference you author from that picture — it is the only "
            "thing that says which image an observation came from.\n"
            f"{rows}\n"
        )

    def _images(self, grid: SourceGrid) -> list[tuple[Path, str]]:
        attached = self._attached_assets(grid)
        dropped = [a for a in grid.assets if a not in attached]
        if dropped:
            # The cap used to be a bare slice, so a run that uploaded twelve
            # pictures read eight and the four that never arrived were, from
            # every artifact, indistinguishable from four never sent.
            log.info(
                "INGEST %s image(s) attached, %s beyond the cap of %s are never read: %s",
                len(attached),
                len(dropped),
                self.MAX_ATTACHED_IMAGES,
                ", ".join(a.source_file or a.id for a in dropped),
            )
        return [(self.project.resolve(a.path), a.mime) for a in attached]

    def _grid(self) -> SourceGrid:
        if self.source_grid is None:
            self.source_grid = load_grid(self.project)
        return self.source_grid

    def _source_excerpt_grid(self, *nodes: Any, pad: int | None = None) -> str:
        """Resolve only coordinate excerpts present in the supplied DAG slice.

        The window widens under STRICT freedom, where the source is law and the
        agent needs to see around what it was pointed at, and closes under
        CREATIVE, where the source is a seed.
        """
        if pad is None:
            pad = self.policy().excerpt_pad()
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

    def _dialogue_candidates(self) -> list[dict[str, Any]]:
        """Every spoken line the source holds, located mechanically.

        Computed once per run and written to `source/dialogue_index.json`, so the
        list every phase is routing against survives the run. A prompt block
        alone would mean the only record of what the pipeline believed the source
        said lived inside a call nobody kept.

        Read back from that file when it exists, so a resumed run routes against
        the same list the earlier phases did rather than a freshly derived one.
        """
        from storyatom.ingest.excerpts import dialogue_candidates

        cached = getattr(self, "_dialogue_index_cache", None)
        if cached is not None:
            return cached

        if self.project.exists(P.SOURCE_DIALOGUE_INDEX):
            found = self.project.read_json(P.SOURCE_DIALOGUE_INDEX).get("lines") or []
        else:
            grid = getattr(self, "source_grid", None)
            found = dialogue_candidates(grid) if grid is not None else []
            if found:
                self.project.write_json(
                    P.SOURCE_DIALOGUE_INDEX,
                    {"count": len(found), "lines": found},
                )
        self._dialogue_index_cache = found
        return found

    @staticmethod
    def _dialogue_to_place(container: dict[str, Any], *, unit: str) -> str:
        """The lines this container already owns, restated as a placement list.

        The container carries them anyway — a scene's `dialogue` array reaches the
        beat phase inside DIRECT TARGET, and a sequence's reaches the page phase.
        What that does not do is say how many there are or that all of them have
        to land, so they read as context rather than as work. Restating them as a
        numbered list with a count turns the handoff into something the agent can
        check itself against, which is the whole reason the index exists one level
        up.
        """
        lines = container.get("dialogue") or container.get("dialogue_block") or []
        rows: list[str] = []
        for entry in lines:
            if not isinstance(entry, dict):
                continue
            said = (entry.get("line") or "").strip()
            cas = entry.get("cast_age_state")
            speaker = entry.get("speaker_id") or (
                cas.get("cast_id") if isinstance(cas, dict) else None
            )
            excerpt = entry.get("excerpt") if isinstance(entry.get("excerpt"), dict) else {}
            at = excerpt.get("in")
            if not said and not at:
                continue
            dlg = entry.get("dlg_id") or (
                f"dlg_{at[0]:05d}" if isinstance(at, list) and at and isinstance(at[0], int) else None
            )
            rows.append(
                "%s | %s | %s"
                % (dlg or at or "-", speaker or "-", said[:160] or "(points at source)")
            )
        if not rows:
            return ""
        return (
            f"\n## DIALOGUE TO PLACE ({len(rows)} line(s))\n"
            f"Every one of these belongs on exactly one {unit}. They are already yours — the source "
            "supplied them and this container was given them. Each row is "
            "`dlg_id | speaker | the words`.\n"
            "**Return the `dlg_id` and nothing else** — `\"dlg_id\": \"dlg_00025\"` — and the "
            "pipeline fills in the words and the coordinates. Do not retype the text.\n"
            f"The count above is what you owe back. A line you leave off every {unit} is absent "
            "from the finished piece, and a silent moment looks exactly like one that lost its "
            "line.\n" + "\n".join(rows) + "\n"
        )

    def _dialogue_index_block(self, *, phase: str = "SCENES") -> str:
        """The index as a prompt block, or nothing when the source has no speech.

        Two phases read it now: the scene phase, and the cut phase that replaces
        the scene phase outright under the trailer scope. `phase` only names the
        caller in the log — the block itself is the same text either way, which
        is the point of it being one block.
        """
        from storyatom.ingest.excerpts import format_dialogue_index

        found = self._dialogue_candidates()
        if found:
            log.info("%s dialogue index: %s spoken line(s) located in source", phase, len(found))
        return format_dialogue_index(found)

    def _resolve_dialogue_text(self, doc: Any, *, phase: str) -> Any:
        """Fill spoken text from excerpt coordinates, for lines the source supplies.

        Runs on every phase that can carry dialogue, so an agent never has to
        retype a quoted line to have it survive. Silent when the run has no grid
        — a phase invoked directly in a test still behaves, it simply has nothing
        to resolve against.
        """
        from storyatom.ingest.excerpts import fill_dialogue_lines

        grid = getattr(self, "source_grid", None)
        if grid is None:
            return doc
        filled = fill_dialogue_lines(doc, grid)
        if filled:
            log.info("%s resolved %s line(s) from excerpt coordinates", phase.upper(), filled)
        return doc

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
        culture_ids: list[str] | None = None,
        enrichments: dict[str, Any] | None = None,
        # Whether the caller already ships the six directional views in its own
        # block. The beats call does — `## SUB_LOCATION GEOGRAPHY` carries the
        # same enriched location payload — so including it here sent it twice.
        # Measured on one live beat call: PE 28,724 chars, of which
        # `enrichments.locations` was 15,343, against a GEO block of 15,259
        # holding the same view prose. Across 14 beat calls that is ~214k chars
        # of the same text, in one prompt, under two headings.
        skip_location_enrichment: bool = False,
    ) -> dict[str, Any]:
        wanted = {
            "cast": set(cast_ids or []),
            "locations": set(location_ids or []),
            "props": set(prop_ids or []),
            "factions": set(faction_ids or []),
            "cultures": set(culture_ids or []),
        }
        sliced = {
            key: [node for node in (world.get(key) or []) if node.get("id") in ids]
            for key, ids in wanted.items()
        }
        if enrichments:
            families = ("cast", "props") if skip_location_enrichment else ("cast", "locations", "props")
            sliced["enrichments"] = {
                key: {node_id: value for node_id, value in (enrichments.get(key) or {}).items() if node_id in ids}
                for key, ids in wanted.items()
                if key in families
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

    # Remarks worth spending another generation on. A warning is a note for a
    # reader; an error is output the projection could not use, and asking again
    # is the only thing that fixes it without editing the model's work.
    # Codes whose remark list is the fix rather than an illustration of it. A
    # dropped line cannot be re-placed from a count; the agent needs the line.
    COVERAGE_CODES = frozenset({"dialogue_dropped", "dialogue_unplaced", "sequence_undrawn"})
    # Enough to carry a real backlog without displacing the work. At ~90 chars a
    # row this is ~27k characters, against page prompts that already run 200k+.
    COVERAGE_ITEM_LIMIT = 300

    REASK_SEVERITIES = ("error",)
    # Enough to be specific, few enough that the list does not swamp the issue it
    # is attached to. Codes are grouped first, so a systemic fault survives the
    # cut even when one page produced fifty instances of it.
    REASK_LIMIT = 25

    @staticmethod
    def _cast_pointer_block(entities: dict[str, Any]) -> str:
        """The cast/age/state pointer targets, with the rule that governs them.

        Every phase that emits `cast_age_state` gets the same block. It used to
        be three near-copies and only the comic's carried the ownership rule, so
        the scene and beat agents — which point at states just as often — were
        handed the ids with no statement that they are per-character.

        The collisions matter more than they look: states are named for moments,
        characters share moments, and a per-character listing does not reveal
        that two of those lists hold the same *name* under different ids. A live
        short film shot its lead in another character's `state_night_walk` across
        31 frames because that id described the scene better than her own did.
        """
        from storyatom.graph.slice import shared_state_names, thin_cast_states

        pointers = thin_cast_states(entities)
        collisions = shared_state_names(pointers)
        note = ""
        if collisions:
            rows = "\n".join(
                f'- "{name}": {", ".join(owners)}' for name, owners in sorted(collisions.items())
            )
            note = (
                "\nSTATES SHARING A NAME (different characters, different ids — do not swap "
                f"them):\n{rows}\n"
            )
        return (
            "\n## CAST AGE / STATE POINTERS (binding — point at these, do not mint)\n"
            "Each character owns its own states. A `state_id` listed under one character is not\n"
            "valid on any other, however well the name fits the moment you are writing.\n"
            + json.dumps(pointers, ensure_ascii=False)[:40_000]
            + note
        )

    @staticmethod
    def _prop_pointer_block(entities: dict[str, Any]) -> str:
        """The `prop_state` pointer targets, for the same reason the cast has one.

        `prop_state` is half of the entity contract every container emits, and
        the ids for it were shipped to nobody: `thin_prop_states` was written
        alongside `thin_cast_states` and then wired into no phase. A container
        told to point at a prop state and handed no prop states either omits the
        pointer or mints one, and a minted `state_id` is a broken edge that
        renders as the prop's default mode however specifically the moment was
        written.
        """
        from storyatom.graph.slice import thin_prop_states

        pointers = thin_prop_states(entities)
        if not pointers:
            return ""
        return (
            "\n## PROP STATE POINTERS (binding — point at these, do not mint)\n"
            "A prop is in one of its authored modes. A `state_id` that is not on this list does\n"
            "not exist, and the object arrives in whatever mode the enrichment called first.\n"
            + json.dumps(pointers, ensure_ascii=False)[:20_000]
        )

    @classmethod
    def remark_feedback(cls, remarks: list[dict[str, Any]], *, limit: int = REASK_LIMIT) -> str:
        """The deterministic checks, written back for the agent that caused them.

        These checks used to run *after* the revision loop closed, so the agent
        that drew a spread onto a recto, or left forty-three panels without a
        direction, never learned it had. The findings went to `synthesis_remarks`
        and were read by a human or by nobody. This is the same information,
        delivered while another pass can still act on it.

        Grouped by code and capped, because a single systemic fault can produce
        one remark per panel and an uncapped list would push the issue itself out
        of the window it is supposed to be revising.

        **Coverage faults are exempt from the cap**, because for those the list
        *is* the fix. Measured on a live comic: `dialogue_dropped` fired 445
        times, the cap showed the agent two of them, and four full revision
        passes moved 445 → 445 → 445 → 402. It was told the number and never the
        lines, so it could not place 443 items it had not seen. A count is
        actionable for "you drew a spread on a recto"; it is useless for "these
        specific lines are missing", where the only thing that helps is the
        outstanding list.
        """
        if not remarks:
            return ""
        by_code: dict[str, list[dict[str, Any]]] = {}
        for remark in remarks:
            by_code.setdefault(str(remark.get("code") or "?"), []).append(remark)

        lines: list[str] = []
        budget = limit
        for code, rows in sorted(by_code.items(), key=lambda kv: -len(kv[1])):
            if budget <= 0 and code not in cls.COVERAGE_CODES:
                break
            severity = str(rows[0].get("severity") or "warning")
            head = f"- **{code}** ({severity}) x{len(rows)}" if len(rows) > 1 else f"- **{code}** ({severity})"
            lines.append(head)
            if code in cls.COVERAGE_CODES:
                # Every outstanding item, up to a size that still leaves room for
                # the work itself. These are one short line each.
                shown = rows[: cls.COVERAGE_ITEM_LIMIT]
                for row in shown:
                    lines.append(f"  - {row.get('message')}")
                if len(rows) > len(shown):
                    lines.append(
                        f"  - …and {len(rows) - len(shown)} more — place these first, then re-count"
                    )
                continue
            for row in rows[:2]:
                lines.append(f"  - `{row.get('path')}` — {row.get('message')}")
                budget -= 1
            if len(rows) > 2:
                lines.append(f"  - …and {len(rows) - 2} more of the same")
        return (
            "\n## WHAT THE CHECKS FOUND IN THE VERSION ABOVE\n"
            "Deterministic checks, run on your own output. These are not opinions "
            "and not style notes — each one names a place the result could not be "
            "used as written. Fix them in the revision.\n" + "\n".join(lines) + "\n"
        )

    @classmethod
    def resume_plan(cls, from_phase: str, scope: ScopePolicy) -> list[str]:
        """The phases a resumed run should execute, inside this scope's pipeline.

        `PHASE_ORDER` is the superset across every scope, so a suffix of it is
        not a plan — `pages` replaces beats and frames, `cut` replaces scenes and
        beats, and all of them write the same graph paths. A comic resumed at
        `scenes` would therefore run beats and frames *after* pages and overwrite
        the issue it had just synthesised.
        """
        key = from_phase.strip().lower()
        if key not in cls.PHASE_ORDER:
            raise ValueError(f"Unknown phase: {from_phase}")
        plan = cls.normalize_phase_plan(list(scope.phase_plan))
        if key not in plan:
            # Silently resuming from the next phase this scope *does* run would
            # start somewhere the caller did not ask for. Asking a comic to
            # resume at `cut` is a mistake worth reporting, not interpreting.
            raise ValueError(
                f"Phase {key!r} is not part of scope {scope.key!r}: " + ", ".join(plan)
            )
        return [p for p in cls.PHASE_ORDER[cls.PHASE_ORDER.index(key):] if p in plan]

    async def run(
        self,
        *,
        from_phase: str | None = None,
        phases: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        if from_phase and phases:
            raise ValueError("Use either from_phase or phases, not both")
        if from_phase:
            selected = self.resume_plan(from_phase, self.policy().scope)
        elif phases:
            selected = self.normalize_phase_plan(phases)
        else:
            # Each scope declares the pipeline its form needs.
            selected = self.normalize_phase_plan(list(self.policy().scope.phase_plan))
        self.project.update_status(ordered_phases=selected)

        grid = load_grid(self.project)
        self.source_grid = grid
        grid_text = grid.format_for_prompt()
        images = self._images(grid)
        freedom, scope = self._freedom_scope()

        try:
            if "world" in selected:
                await self.phase_world(grid_text, images, freedom, scope)
            if "story" in selected:
                await self.phase_story(grid_text, images, freedom, scope)
            if "enrich" in selected:
                await self.phase_enrich(grid_text, freedom, scope)
            if "scenes" in selected:
                await self.phase_scenes(grid_text, images, freedom, scope)
            if "cut" in selected:
                await self.phase_cut(grid_text, images, freedom, scope)
            if "beats" in selected:
                await self.phase_beats(grid_text, freedom, scope)
            if "pages" in selected:
                await self.phase_pages(grid_text, images, freedom, scope)
            if "frames" in selected:
                await self.phase_frames(grid_text, freedom, scope)
            if "package" in selected:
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
            validate_as="world",
            source_grid=grid_text,
            freedom=freedom,
            scope=scope,
            max_tokens=self.TOK_WORLD,
            images=images or None,
            policy=self.policy(),
            phase_dir_rel=P.PHASE_DIRS["world"],
            schema_example="world_graph_example.json",
            extra_role_prompt=(
                self.agents.read_prompt("world_schema_directive.md")
                + "\n\n"
                + self.agents.read_prompt("species_enum.md")
                # Images are read here, once, and turned into graph nodes.
                # Attaching the file to every downstream call would cost an
                # image payload per call whether or not that call has anything
                # to do with the picture, and would not work at all on the
                # text-only provider that writes the shot descriptions.
                + (
                    self._asset_manifest_block()
                    + "\nREFERENCE IMAGES: images were supplied with the source and you are the "
                    "phase that reads them. Emit a top-level `references` array — one entry per "
                    "supplied image — and make each entry a NODE OF THIS GRAPH:\n"
                    '  {"id": "ref_001", "asset": "asset_001", "depicts": ["cast_*|loc_*|prop_*"],\n'
                    '   "kind": "cast|location|prop|style", "description": "…"}\n'
                    "- `asset` is the asset id from the list above, so the run can tell which "
                    "pictures were read from which were not.\n"
                    "- `depicts` names the entities the image is a picture OF, by the ids you "
                    "declared above. This is what routes the image: only the agents working on "
                    "those nodes will ever be handed this description, so an unassigned reference "
                    "reaches nobody. People edge to `cast_*` ids — one per person shown, and one "
                    "image may depict several; places to `loc_*` or `subloc_*`; objects to "
                    "`prop_*`.\n"
                    "- `description` is what is actually VISIBLE, in enough detail to draw from "
                    "without the picture: garment and its cut, colour, fabric, embroidery motif, "
                    "hair length and styling, build, fixtures, and the setting behind it. Name a "
                    "garment, fixture or object by its own name and culture — never a lookalike "
                    "from a neighbouring one.\n"
                    "- Use `kind: style` with an empty `depicts` for an image that sets the look "
                    "of the piece without picturing any one entity.\n"
                    "- Ignore screenshot furniture: app chrome, search bars, captions, like and "
                    "comment counters, watermarks and usernames are not part of the story.\n"
                    "- If an image depicts nothing in the graph, say so in `assumptions` rather "
                    "than forcing a match."
                    if images
                    else ""
                )
                + "\n\n"
                + self.agents.read_prompt("culture_contract.md")
                + "\n\nCULTURES (mandatory when people wear anything): emit a top-level `cultures` "
                "array — siblings of `world`, exactly like cast and factions. One entry per people "
                "whose look the piece will show, each with `dress` filled in the same four slots "
                "the wardrobe phase fills (headware/top/bottoms/footware) for the registers the "
                "story visits: everyday, labor, formal, ceremonial. Edge every cast member to "
                "theirs with `culture_ids` (or `members` on the culture). This is the only phase "
                "that declares them; Phase 3 dresses each character in the idiom you write here "
                "and can invent nothing to replace it. A world with one culture still declares it. "
                "Derive dress from the world you built — climate, what this people can make, what "
                "their work does to the body, what their principles forbid — not from a period "
                "label. Where a people wears little, the visual channel moves to aesthetic.ornament "
                "and aesthetic.grooming (paint, ink, beadwork, how hair is bound) and those must be "
                "written; 'none' in a slot with nothing standing in its place renders a blank "
                "figure. Registers must be tellable apart by silhouette alone."
                + "\n\nATMOSPHERE BASELINE (mandatory): fill world.atmosphere with genre, tone, "
                "register, palette, light_signature, sound_signature, weather_baseline, season, "
                "and sensory_motifs. This is the register the whole piece is shot in and every "
                "downstream phase inherits it. Keep it out of location view prose — views stay "
                "neutral base state. "
                "\n\nExhaust entities. Never omit a character presented or implied by source — name or assign names. "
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
                + self._image_directive(images, phase="world")
            ),
        )
        from storyatom.graph.normalize import normalize_world_doc

        data = normalize_world_doc(data)
        data = self._harvest_excerpts(data)
        self._world_atmosphere = world_atmosphere(data)
        self._world_atmosphere_loaded = True

        # Culture is the dress idiom the whole back half of the pipeline cuts
        # from, and this is the only phase that can author it. A culture with no
        # dress, or a character in no culture, is a wardrobe that will be written
        # from era prose alone — report it here where it is still fixable.
        from storyatom.graph.culture import culture_flags, culture_summary, world_cultures

        self._world_cultures = world_cultures(data)
        if self._world_cultures or data.get("cast"):
            summary = culture_summary(self._world_cultures, data.get("cast"))
            log.info(
                "WORLD cultures=%s dressed=%s worn=%s cast_placed=%s/%s",
                summary["cultures"],
                summary["dressed"],
                summary["worn"],
                summary["cast_placed"],
                summary["cast"],
            )
        for flag in culture_flags(self._world_cultures, data.get("cast")):
            log.info("WORLD %s: %s — %s", flag["code"], flag["path"], flag["message"])

        # A vehicle the story enters is two nodes. Measured on two live runs:
        # both declared `prop_shuttle` and no shuttle interior, and the finale —
        # seven frames written inside a cabin climbing past the atmosphere — was
        # staged against the forest, because that was the nearest location that
        # existed. Reported here, where the world can still gain the node.
        from storyatom.graph.naming import enterable_prop_flags

        for flag in enterable_prop_flags(data):
            log.info("WORLD %s: %s — %s", flag["code"], flag["path"], flag["message"])

        # A supplied image becomes a node here and travels as graph data from
        # now on, resolved per entity, so no later call needs to carry pixels.
        from storyatom.graph.references import normalize_references

        known_ids = {
            str(entity.get("id"))
            for group in ("cast", "locations", "props")
            for entity in (data.get(group) or [])
            if isinstance(entity, dict) and entity.get("id")
        }
        # Sub_locations live under `{zone: {"sub_locations": [...]}}`, not as a
        # bare list — iterating the zone directly yields the key string and
        # silently finds nothing, which would strip any reference depicting a
        # room as pointing at an unknown node.
        known_ids |= {
            str(sub.get("id"))
            for loc in (data.get("locations") or [])
            if isinstance(loc, dict)
            for _zone, sub in self._iter_location_sublocs(loc)
            if sub.get("id")
        }
        references, remarks = normalize_references(
            data.get("references"), known_ids, self._supplied_assets()
        )
        if references:
            data["references"] = references
            log.info(
                "WORLD references=%s depicting %s node(s)",
                len(references),
                len({rid for ref in references for rid in ref["depicts"]}),
            )
        elif "references" in data:
            data.pop("references")
        for remark in remarks:
            log.info("WORLD %s: %s", remark["code"], remark["message"])
        self._references = None

        # What each minted id can be reached by. This is the only phase that can
        # compute it — every phase after receives a slice, and a clash is a fact
        # about two entities at once. `canonical_report` existed and was called
        # by nothing, so the handle table its docstring promised "written into
        # the run" was neither on disk nor in any prompt.
        from storyatom.graph.naming import naming_clashes, world_naming_report

        self._naming_report = world_naming_report(data)
        self.project.write_json(P.GRAPH_NAMES, self._naming_report)
        for clash in naming_clashes(self._naming_report):
            log.info(
                "WORLD naming.clash %s %r reaches %s — resolves to neither",
                clash["family"], clash["handle"], ", ".join(clash["ids"]),
            )
        # `subloc_*` and `age_*` are scoped to an owner, so a global report says
        # nothing about them. Two locations may each hold a kitchen; one location
        # holding two is the collision, and it is invisible one level up.
        self._report_scoped_clashes("WORLD", data)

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
        # Story is the first phase to bind a spoken line to a cast member, so it
        # is the first that can attribute one to the wrong person — and it was
        # the one phase given the raw world dump with no statement of which
        # spellings reach which id, nor which reach two and therefore neither.
        ctx = (
            "## UPSTREAM WORLD\n"
            + json.dumps(world, ensure_ascii=False)[:120_000]
            + self._declared_names_block()
        )
        data = await self.agents.run_json(
            role="STORY",
            provider="xai",
            role_prompt_file="story_agent.md",
            validate_as="story",
            source_grid=grid_text,
            context_block=ctx,
            freedom=freedom,
            scope=scope,
            max_tokens=self.TOK_STORY,
            images=images or None,
            policy=self.policy(),
            phase_dir_rel=P.PHASE_DIRS["story"],
            schema_example="story_graph_example.json",
            extra_role_prompt=(
                "High key_event density. Multiple narratives. Stage dialogue thoroughly. "
                "Edge dialogue and narrative cast via cast_age_state pointers (age_id from world-declared ages). "
                "Narrative edges use main_locations, main_factions, and excerpt sides "
                "(dialogue/lore/scene/description) as coordinate objects or short tokens "
                "(dg:L12-L14, sn:L1-L40). "
                "Do not collapse acts into single events."
                + self._image_directive(images, phase="story")
            ),
        )
        from storyatom.graph.normalize import normalize_story_doc

        data = normalize_story_doc(data)
        data = self._harvest_excerpts(data)

        # `nar_*` and `ke_*` are minted here and are globally unique like the
        # world families, so the handle table is rewritten now that they exist.
        # A cut points every shot at a `ke_*` by exact string, so a key event id
        # colliding with another is a shot that traces to the wrong moment.
        from storyatom.graph.naming import naming_clashes, world_naming_report

        self._naming_report = world_naming_report(world, data)
        self.project.write_json(P.GRAPH_NAMES, self._naming_report)
        for clash in naming_clashes(self._naming_report):
            log.info(
                "STORY naming.clash %s %r reaches %s — resolves to neither",
                clash["family"], clash["handle"], ", ".join(clash["ids"]),
            )

        self.agents.dump_phase("story", data, P.GRAPH_STORY)
        self.project.update_status(progress_pct=38)
        return data

    async def phase_enrich(
        self,
        grid_text: str,
        freedom: str,
        scope: str,
    ) -> dict[str, Any]:
        self.project.update_status(status="running", phase="enrich", progress_pct=42)
        world = self.project.read_json(P.GRAPH_WORLD)
        cast = world.get("cast") or []
        locations = world.get("locations") or []
        props = world.get("props") or []

        entities: dict[str, Any] = {"cast": {}, "locations": {}, "props": {}}

        story = self.project.read_json(P.GRAPH_STORY) if self.project.exists(P.GRAPH_STORY) else {}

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
                    # The idiom this person's clothes are cut in. This is the
                    # call that writes wardrobe, so it is the call that needs it:
                    # without it three people from one village come back in three
                    # unrelated looks assembled from era prose.
                    + self._culture_block(c)
                    # Whatever a supplied image showed about THIS character,
                    # resolved from the reference nodes the world phase wrote.
                    # Enrich authors wardrobe and physiology, so this is the
                    # call the picture was taken for.
                    + self._reference_block(cid)
                )
                data = await self.agents.run_json(
                    role=f"CAST_ENRICH:{cid}",
                    provider="xai",
                    role_prompt_file="cast_agent.md",
                    validate_as="enrich",
                    source_grid=self._source_excerpt_grid(c, story),
                    source_is_call_scoped=True,
                    source_label="ORIGINAL SOURCE EXCERPT GRID",
                    context_block=ctx,
                    freedom=freedom,
                    scope=scope,
                    max_tokens=self.TOK_ENRICH_CAST,
                    policy=self.policy(),
                    phase_dir_rel=f"{P.PHASE_DIRS['enrich']}/cast",
                    schema_example="cast_graph_example.json",
                    extra_role_prompt=(
                        "BINDING: output ages[].age_id is a FK to world cast.ages[].id — "
                        "values MUST match world-declared age ids exactly (world uses field id; "
                        "you use field age_id). "
                        "For each declared age, add one or more states implied by the story "
                        "(on duty, at home, injured, formal, etc.). "
                        "Do not invent new ages unless a declared age list was empty. "
                        "Fully fill facial/voice/wardrobe prose for every state. "
                        "Each state uses id (state node); pointers use state_id. "
                        "The CULTURE block, when present, is INPUT to this call and is the "
                        "vocabulary every wardrobe slot is written in: the culture supplies what "
                        "the garment is (material, cut, closure, motif, colour), the moment "
                        "supplies its condition. A slot that could belong to any world has not "
                        "used it. Set wardrobe.culture_id (plus culture_register: everyday|labor|"
                        "formal|ceremonial) on each state — another culture's id only when the "
                        "story puts them in it."
                    ),
                )
                from storyatom.graph.normalize import normalize_cast_enrichment

                data = normalize_cast_enrichment(data)
                # A state has to earn its place: caused by a story moment, and
                # visibly different from the others. Neither is visible in a
                # count — inventing appearances the story never shows raises the
                # state total while describing less of the actual piece.
                from storyatom.graph.cast_states import (
                    settle_permanent_features,
                    state_flags,
                )

                # A face does not change between two moments. Permanent features
                # were being re-authored on every state and drifting as the
                # moment got appended to them, so the age's first value is held
                # and later disagreements are reported rather than shipped.
                for flag in settle_permanent_features(data):
                    log.info("CAST_ENRICH %s: %s", flag["code"], flag["path"])
                for flag in state_flags(data):
                    log.info("CAST_ENRICH %s: %s", flag["code"], flag["path"])
                # The culture was handed to this call; whether the clothes were
                # actually cut from it is what decides if the world's look
                # reaches the page.
                from storyatom.graph.culture import wardrobe_culture_flags

                for flag in wardrobe_culture_flags(
                    data, cultures=self._cultures(), cast_node=c
                ):
                    log.info("CAST_ENRICH %s: %s", flag["code"], flag["path"])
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
                    # Who built this place decides what it is made of and how it
                    # is ornamented. That is lasting fabric, so it belongs in a
                    # neutral view exactly as the architecture does.
                    + self._culture_block(loc, dresses=False)
                    + self._reference_block(sid, lid)
                )
                data = await self.agents.run_json(
                    role=f"LOC_SUBLOC:{lid}:{zone}:{sid}",
                    provider="xai",
                    role_prompt_file="location_agent.md",
                    source_grid=self._source_excerpt_grid(loc, sub),
                    source_is_call_scoped=True,
                    source_label="ORIGINAL SOURCE EXCERPT GRID",
                    context_block=ctx,
                    freedom=freedom,
                    scope=scope,
                    max_tokens=min(self.TOK_ENRICH_LOC, 6_000),
                    policy=self.policy(),
                    phase_dir_rel=f"{P.PHASE_DIRS['enrich']}/locations",
                    schema_example="location_graph_example.json",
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
                        + self._culture_block(loc, dresses=False)
                        + self._reference_block(lid)
                    )
                    data = await self.agents.run_json(
                        role=f"LOC_ENRICH:{lid}",
                        provider="xai",
                        role_prompt_file="location_agent.md",
                        source_grid=self._source_excerpt_grid(loc),
                        source_is_call_scoped=True,
                        source_label="ORIGINAL SOURCE EXCERPT GRID",
                        context_block=ctx,
                        freedom=freedom,
                        scope=scope,
                        max_tokens=self.TOK_ENRICH_LOC,
                        policy=self.policy(),
                    phase_dir_rel=f"{P.PHASE_DIRS['enrich']}/locations",
                        schema_example="location_graph_example.json",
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
                    # A made object carries the marks of whoever made it, so the
                    # craft and motifs travel here too — the dress does not.
                    + self._culture_block(p, dresses=False)
                    + self._reference_block(pid)
                )
                data = await self.agents.run_json(
                    role=f"PROP_ENRICH:{pid}",
                    provider="xai",
                    role_prompt_file="prop_agent.md",
                    validate_as="enrich",
                    source_grid=self._source_excerpt_grid(p),
                    source_is_call_scoped=True,
                    source_label="ORIGINAL SOURCE EXCERPT GRID",
                    context_block=ctx,
                    freedom=freedom,
                    scope=scope,
                    max_tokens=self.TOK_ENRICH_PROP,
                    policy=self.policy(),
                    phase_dir_rel=f"{P.PHASE_DIRS['enrich']}/props",
                    schema_example="prop_graph_example.json",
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

        # `state_*` is minted here, one list per cast age and one per prop, and
        # it is the id every later phase points at by hand. Two states under one
        # age answering to the same word is the collision that matters — and it
        # is invisible to the global report, because states are scoped to their
        # owner by design.
        self._report_scoped_clashes("ENRICH", world, entities)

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
        from storyatom.graph.normalize import normalize_scene_ids

        policy = self.policy(story)
        target = policy.scene_target()
        ceiling = policy.scene_ceiling()
        base_ctx = (
            atmosphere_prompt_block(world=self._atmosphere(), story=self._story_register())
            + "## WORLD (ids are binding)\n"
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
            # Which *words* reach those ids. The nodes above carry `aliases`
            # inside their JSON, but nothing says these are the spellings a
            # mechanical pass matches on, and nothing can say — from a single
            # node — that a handle is shared with a sibling and therefore
            # resolves to neither. Same argument as the pointer block below.
            + self._declared_names_block()
            + "\n## STORY\n"
            + json.dumps(story, ensure_ascii=False)[:80_000]
            # Cast age/state ids, not just enrichment key names. Scenes are required
            # to emit cast_age_state pointers, so they need the states to point at.
            + self._cast_pointer_block(entities)
            + "\n## ENRICHMENT KEYS\n"
            + json.dumps(
                {k: list(v.keys()) for k, v in entities.items() if isinstance(v, dict)},
                ensure_ascii=False,
            )
            + f"\n## DENSITY BAND (binding)\nThis manuscript takes **{target}–{ceiling} scenes** "
            f"(line_count={self._line_count()}, freedom={freedom}, scope={scope}). "
            "Segment to fill the band — neither mega-summarize below the floor nor run past "
            f"the ceiling, which would make this a different scope. Count your scenes before "
            f"closing the JSON; if you are over {ceiling}, merge the least distinct containers "
            "rather than handing back an over-long list.\n"
            # The dialogue, already located. This phase was being asked to
            # segment a long source *and* find several hundred spoken lines
            # inside it while doing so; measured, the second job lost — a comic
            # recorded 15 of 468 and another 39. Finding them is mechanical, so
            # it is done here and the agent is left with the part that is not:
            # deciding which scene each line belongs to.
            + self._dialogue_index_block()
        )

        collected: list[dict[str, Any]] = []
        assumptions: list[Any] = []
        max_passes = policy.scene_passes()
        pass_i = 0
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
                validate_as="scenes",
                source_grid=grid_text,
                context_block=ctx,
                freedom=freedom,
                scope=scope,
                max_tokens=self.TOK_SCENE,
                policy=self.policy(),
                phase_dir_rel=P.PHASE_DIRS["scenes"],
                schema_example="scene_graph_example.json",
                extra_role_prompt=(
                    "Full scene debriefs. "
                    # Segmentation is scope's call: "prefer over-segmentation" and
                    # "has_more until the source is covered" are right for a feature
                    # and wrong for a trailer, which selects rather than covers.
                    + policy.scope.segmentation_directive
                    + " If sn scene range is missing, create a summary. "
                    "If dialogue is missing and freedom allows, write dialogue edged to cast_age_state. "
                    "Set scene.atmosphere as an overlay on the world register — omit any field "
                    "that simply inherits. "
                    "Entities: cast_age_state + prop_state + main_locations + sub_locations "
                    "(main_location_id + zone + sub_location id/name). "
                    "Use excerpt tokens (sn:L1-L20, dg:L12) or coordinate objects."
                ),
            )
            for note in data.get("assumptions") or []:
                if note and note not in assumptions:
                    assumptions.append(note)
            # A malformed element used to kill the whole run here — and it kills
            # it *after* world, story and enrich have already been paid for.
            # Coerce a bare string into a titled scene and drop anything else.
            batch: list[dict[str, Any]] = []
            for raw in data.get("scenes") or []:
                if isinstance(raw, dict):
                    batch.append(raw)
                elif isinstance(raw, str) and raw.strip():
                    log.warning("SCENES coerced a bare string scene: %.80s", raw)
                    batch.append({"title": raw.strip(), "summary": raw.strip()})
                else:
                    log.warning("SCENES dropped a non-scene element: %r", type(raw).__name__)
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
                "SCENES pass=%s +%s total=%s has_more=%s band=%s-%s",
                pass_i, len(batch), len(collected), has_more, target, ceiling,
            )
            # The scope ceiling is the first real upper bound in this loop. Without
            # it, has_more kept a full-feature run going until the pass cap.
            if len(collected) >= ceiling:
                log.info("SCENES ceiling reached for scope=%s at %s", scope, len(collected))
                break
            if not has_more and len(collected) >= target:
                break
            if not has_more and pass_i >= 2 and len(collected) >= max(2, target // 2):
                break
            if len(batch) < 2 and pass_i > 0:
                break

        # No truncation here either — the loop simply stops asking. Overage is
        # reported by scope adherence at package time.
        collected = normalize_scene_ids(collected)
        # Before anything counts lines: a line given as coordinates has no text
        # yet, and every check downstream compares text.
        self._resolve_dialogue_text(collected, phase="scenes")

        # Units and knowledge are cleaned here, in the phase that authored them,
        # rather than in whichever phase later reads them.
        #
        # Both are optional declarations, so the only thing this can do is clean
        # what arrived and report what did not survive. Normalising downstream
        # instead would mean the comic path and the two film paths each did it
        # separately, which is how two copies of one rule drift apart — and the
        # remarks would surface against `pages` or `beats`, blaming the phase
        # that read the declaration rather than the one that wrote it.
        structure_remarks: list[dict[str, Any]] = []
        for scene in collected:
            scene_path = scene.get("id") or "scene"
            declared = normalize_units(
                scene.get("units"),
                remarks=structure_remarks,
                path=f"{scene_path}.units",
            )
            if declared:
                scene["units"] = declared
                structure_remarks.extend(
                    unit_flags(declared, container_id=scene_path, scope_key=scope)
                )
            else:
                # An absent declaration is not a defect — it is a scene authored
                # the way every scene was authored before this existed, and the
                # structural phase still derives its own atoms downstream. Drop
                # the empty key so nothing reads `units: []` as "declared none".
                scene.pop("units", None)

            block = normalize_scene_knowledge(
                scene.get("knowledge"),
                remarks=structure_remarks,
                path=f"{scene_path}.knowledge",
            )
            if block:
                scene["knowledge"] = block
            else:
                scene.pop("knowledge", None)

        ledger = knowledge_ledger(collected)
        structure_remarks.extend(knowledge_flags(collected, ledger))

        # Capture, measured against the index the phase was handed.
        #
        # Every other dialogue check in this pipeline looks at speech *after* it
        # enters the graph, so a phase that recorded three percent of the source
        # reported nothing wrong — the lines it did place travelled perfectly. A
        # comic issue read as a silent film with title cards and the fault was
        # attributed to the page phase, which could only letter what it was
        # given.
        candidates = self._dialogue_candidates()
        if candidates:
            declared_before = sum(
                len(scene.get("dialogue") or scene.get("dialogue_block") or [])
                for scene in collected
            )
            # Whatever the agent did not record is routed by range. Handing it the
            # located list made recording *worse* — 376 lines became 34, because
            # "already located for you" reads as "already handled". The
            # assignment was never a judgement call, so it stops being asked for.
            cast_by_name = {
                (c.get("name") or "").strip(): c.get("id")
                for c in (world.get("cast") or [])
                if c.get("id") and c.get("name")
            }
            routed, routing_remarks = route_unassigned_dialogue(
                collected, candidates, cast_by_name, cast_nodes=world.get("cast") or []
            )
            structure_remarks.extend(routing_remarks)
            if routed:
                self._resolve_dialogue_text(collected, phase="scenes")
                log.info(
                    "SCENES dialogue routed by range: %s line(s) the agent did not record",
                    routed,
                )
            declared = sum(
                len(scene.get("dialogue") or scene.get("dialogue_block") or [])
                for scene in collected
            )
            log.info(
                "SCENES dialogue authored=%s auto_routed=%s total=%s",
                declared_before, routed, declared,
            )
            rate = declared / len(candidates)
            log.info(
                "SCENES dialogue capture: %s of %s located lines routed (%.0f%%)",
                declared, len(candidates), rate * 100,
            )
            if rate < 0.75:
                structure_remarks.append(
                    {
                        "code": "dialogue_capture_low",
                        "path": "scenes",
                        "message": (
                            f"{declared} of {len(candidates)} spoken lines in the source were "
                            f"routed to a scene ({rate:.0%}). The index lists every one of them "
                            "with its coordinates; a line not routed here reaches no beat, no "
                            "panel and no frame, and is absent from the finished piece"
                        ),
                        "severity": "error",
                    }
                )

        out = {
            "scenes": collected,
            "assumptions": assumptions,
            "target_scenes": target,
            "scene_ceiling": ceiling,
            "passes": pass_i + 1,
        }
        if any(scene.get("knowledge") for scene in collected):
            # Only carried when something was declared. An empty ledger in the
            # graph would read as "no information moves in this story", which is
            # a claim about the story rather than about what was written down.
            out["knowledge_ledger"] = ledger
            out["knowledge_summary"] = knowledge_summary(ledger)
        if structure_remarks:
            out["structure_remarks"] = structure_remarks
            for remark in structure_remarks:
                log.info(
                    "SCENES structure %s %s: %s",
                    remark.get("severity", "info"),
                    remark.get("code", ""),
                    remark.get("message", ""),
                )
        out = self._harvest_excerpts(out)
        self.agents.dump_phase("scenes", out, P.GRAPH_SCENES)
        self.project.update_status(progress_pct=68)
        return out

    @staticmethod
    def _authored_structure_directive(scenes: list[dict[str, Any]], scope_key: str) -> str:
        """Tell a structural phase how to treat boundaries the author already set.

        The point of the declaration is that the phase reading it stops deciding
        where moments begin. Without this block the units arrive as one more
        field to weigh, and the phase re-segments anyway — which is the behaviour
        the declaration exists to replace, now costing an extra payload.

        Silent when nothing was declared, so a scope or a run that never used
        this reads exactly as it did before.
        """
        from storyatom.graph.units import unit_noun

        declared = [s for s in scenes if s.get("units")]
        if not declared:
            return ""

        noun = unit_noun(scope_key)
        plural = unit_noun(scope_key, plural=True)
        total = sum(len(s["units"]) for s in declared)
        block = (
            f"\n## AUTHORED MOMENTS ({total} across {len(declared)} sequences)\n"
            f"These sequences carry `units` — the moments their author already decided on, in "
            f"order. They are boundaries, not suggestions: one unit becomes one {noun}. Do not "
            f"merge two, split one, reorder them, or add a {noun} between them. The writing call "
            "held the source text when it drew these lines; you are reading a summary of that "
            "same material, so re-segmenting here can only lose what the summary dropped.\n"
            f"Your job on a declared unit is everything it did not fix: staging, framing, the "
            "state pointers, lighting, how it sits with its neighbours. Where a unit names a "
            "`view` or a `sub_location`, honour it.\n"
            f"Sequences with no `units` are undeclared — segment those yourself as you always "
            f"have, and keep your {plural} consistent in density with the declared ones.\n"
        )

        if any(s.get("knowledge") for s in scenes):
            block += (
                "`knowledge` states what each party understands at that sequence's edges, and "
                "'reader' is one of the parties. Where a sequence reveals something, the moment "
                "that delivers it is the one to give weight to — a reveal cut small reads as a "
                "restatement. Where the reader knows what a character does not, that gap is the "
                "point of the scene and the staging should let it show.\n"
            )
        return block

    @staticmethod
    def _cut_shape_brief(policy, key_events: int = 0) -> str:
        """State the cut's size in the unit the cut is actually authored in.

        The movement count is not a density knob — the act shape names every
        movement, so asking for "5-10 movements" against a four-name shape is a
        contradiction the agent has to resolve on its own. Density in a cut is
        carried by shots.
        """
        movement_floor, movement_ceiling = policy.movement_band()
        shot_floor, shot_ceiling = policy.shot_band()
        # A cut runs out of shots when the agent treats a key event as worth one
        # image. There are only ever a handful of key events, so one-each lands
        # far under the floor and the piece reads as a summary. Stating the ratio
        # makes the floor reachable without inventing story.
        per_event = ""
        if key_events:
            low = max(2, -(-shot_floor // key_events))
            high = max(low, shot_ceiling // key_events)
            per_event = (
                f" You have {key_events} key events, so that is roughly {low}–{high} images drawn "
                "from each one — a key event is a moment you take several fragments of, not a "
                "single picture."
            )
        return (
            "\n\n## SHAPE\n"
            f"Movements: {' → '.join(policy.scope.act_shape)}. Run each one at least once, in "
            f"that order, and repeat a movement when two consecutive runs share its job — "
            f"{movement_floor}–{movement_ceiling} movements in total.\n"
            f"Shots: {shot_floor}–{shot_ceiling} across the whole cut. This is where the size "
            "of the piece lives, so spend it on the escalation: a montage run is several shots, "
            "and a cut that holds one image per movement has no montage in it."
            + per_event
            + "\nChronology has no claim on the order.\n"
        )

    def _cut_context(
        self,
        world: dict[str, Any],
        story: dict[str, Any],
        entities: dict[str, Any],
        policy: RunPolicy,
    ) -> str:
        """Everything the cut agent is given, in one block.

        The cut stands in for BOTH the scene and beat phases, so it is given
        everything either of them receives. Choosing and ordering is a small
        job next to decomposing a story, but it is only small when the agent
        can see the whole graph — a cut starved of ids invents them, a cut
        starved of geography stages against fixtures that are not there, and
        a cut starved of the located speech writes its own.

        Assembled here rather than inline in the phase so that what the agent
        is handed can be asserted without a model call. Every block below was
        added because its absence had a name in a live run.
        """
        from storyatom.graph.slice import thin_location_enrichments

        location_ids = [loc.get("id") for loc in (world.get("locations") or []) if loc.get("id")]
        return (
            atmosphere_prompt_block(world=self._atmosphere(), story=self._story_register())
            + "## WORLD (ids are binding)\n"
            + json.dumps(
                {
                    "cast_ids": [c.get("id") for c in (world.get("cast") or [])],
                    "location_ids": location_ids,
                    "prop_ids": [c.get("id") for c in (world.get("props") or [])],
                    "cast": world.get("cast"),
                    "locations": world.get("locations"),
                    "props": world.get("props"),
                },
                ensure_ascii=False,
            )[:100_000]
            + self._declared_names_block()
            # The whole story doc, as the scene phase gets — not a hand-picked
            # subset. A cut that cannot see the time span or the themes is
            # choosing images without knowing what the piece is about.
            + "\n## STORY — select from any of it, in any order\n"
            + json.dumps(story, ensure_ascii=False)[:80_000]
            + self._cast_pointer_block(entities)
            + self._prop_pointer_block(entities)
            # The beat agent is handed `## PARTICIPATING ENTITIES` — the world
            # nodes for its scene *and the enrichment behind them*: a character's
            # states, an object's appearance and how it works. The cut was handed
            # that map's **keys**, a list of ids with nothing under them, so every
            # image it wrote about an object was written from the object's name.
            # That is the whole of "the cut invents": the detail existed, it was
            # one block away, and it was not in the prompt.
            #
            # Locations are left out on the same argument the beat phase uses —
            # `## SUB_LOCATION GEOGRAPHY` below carries the enriched locations,
            # so including them here would send the six views twice.
            + "\n## PARTICIPATING ENTITIES (the detail every image is built from)\n"
            + "Read this before you write a shot. What a character wears, what an object looks\n"
            "like and how it fails are answered here — you do not restate those answers in an\n"
            "`image`, you point at them and write what happens.\n"
            + json.dumps(
                {
                    family: entities.get(family)
                    for family in ("cast", "props")
                    if isinstance(entities.get(family), dict) and entities.get(family)
                },
                ensure_ascii=False,
            )[:60_000]
            # From the beat phase: the cut authors staging, so it needs the same
            # six-direction geography the beat agent stages against.
            + "\n## SUB_LOCATION GEOGRAPHY (stage against fixtures these views describe)\n"
            + json.dumps(thin_location_enrichments(entities, location_ids), ensure_ascii=False)[:40_000]
            + self._cut_shape_brief(policy, len(story.get("key_events") or []))
            # The cut chooses and describes images, so every reference bears
            # on it — including the style ones that picture no single node.
            + self._reference_block(
                *self._reference_index().keys(), include_style=True
            )
            # The located speech. Every other phase that can carry a spoken line
            # is handed the lines mechanically — the scene phase gets the index,
            # the beat and page phases get their container's worklist — and the
            # cut, which replaces the scene phase outright, was handed neither.
            # It had the raw grid and no `dlg_id` to point at, so a trailer's one
            # verbatim element was the one element it had to retype from memory.
            + self._dialogue_index_block(phase="CUT")
        )

    async def phase_cut(
        self,
        grid_text: str,
        images: list[tuple[Path, str]],
        freedom: str,
        scope: str,
    ) -> dict[str, Any]:
        """Build a trailer directly from the graph, skipping scenes and beats.

        The scene/beat cascade decomposes a story in order. A trailer is not a
        decomposition — it selects images from anywhere in the graph and orders
        them for effect. So this phase replaces both, then synthesises the scene
        and beat containers the rest of the pipeline reads, because frames
        inherit their location, dialogue, time of day, atmosphere and cast
        blocking from a beat.
        """
        self.project.update_status(status="running", phase="cut", progress_pct=60)
        world = self.project.read_json(P.GRAPH_WORLD)
        story = self.project.read_json(P.GRAPH_STORY)
        entities = self.project.read_json(P.GRAPH_ENTITIES) if self.project.exists(P.GRAPH_ENTITIES) else {}
        policy = self.policy(story)
        shot_floor, shot_ceiling = policy.shot_band()
        base_ctx = self._cut_context(world, story, entities, policy)
        extra = (
            policy.scope.segmentation_directive
            + " "
            + policy.scope.dialogue_directive
            + " Entities: cast_age_state + prop_state pointers, main_location_id and a "
            "sub_location the location's directional views actually describe. "
            "Use excerpt tokens (sn:L1-L20, dg:L12) or coordinate objects on a shot where the "
            "source carries the image, so the cut stays traceable to the manuscript. "
            # The cut selects and orders; it does not add to the world. Said here
            # as well as in the role prompt because this is the phase with the
            # most room to drift: it is handed the whole graph at once and asked
            # for images, and an image is the easiest place to quietly add an
            # object, a room or a line that no earlier phase authored.
            "INVENT NOTHING. Every person, place, object and spoken line in this cut already "
            "exists in the blocks above — you are choosing among them and ordering them, not "
            "adding to them. Build each image out of the detail PARTICIPATING ENTITIES and "
            "SUB_LOCATION GEOGRAPHY already state; where the graph is silent on something your "
            "image needs, either choose a different image or record the inference in "
            "`assumptions`. A shot naming a prop, a sub_location or a line the graph does not "
            "hold is a broken edge, not a flourish."
            + self._image_directive(images, phase="cut")
        )

        # The scene phase gets continuation passes to reach its floor, and
        # without one the cut had a single attempt and landed under the shot
        # floor on every live run.
        #
        # But a cut cannot be *continued* the way scenes can. Scenes continue
        # because there is always more source left to cover; a cut is a
        # selection, so "give me more" has nothing to point at and the agent
        # pads — the first attempt at this returned the whole escalation a
        # second time in reworded form and hit the band by duplication.
        #
        # So the second pass is a revision, not a continuation: it sees its own
        # cut and returns a replacement. Nothing accumulates, so nothing can
        # accumulate twice.
        from storyatom.graph.cut import (
            dedupe_shots,
            order_movements,
            pointer_only,
            synthesise_containers,
        )

        story_order = [
            ev.get("id")
            for ev in (story.get("key_events") or [])
            if isinstance(ev, dict) and ev.get("id")
        ]
        data: dict[str, Any] = {"movements": [], "assumptions": []}
        blocking: list[dict[str, Any]] = []
        for pass_i in range(max(1, policy.scene_passes())):
            shots = sum(
                len(m.get("shots") or []) for m in data["movements"] if isinstance(m, dict)
            )
            # Hitting the shot floor is not the only reason to stop asking: a cut
            # can sit inside the band and still carry shots the projection could
            # not use. Errors only — a warning does not earn another generation.
            if pass_i and shots >= shot_floor and not blocking:
                break
            ctx = base_ctx
            if pass_i:
                ctx += (
                    f"\n## YOUR OWN CUT, RETURNED TO YOU — {shots} shots against a floor of "
                    f"{shot_floor}\n"
                    # Echoed as pointers, not as resolved text. The resolver fills
                    # `line` in place, so this block used to hand the model the id
                    # *and* the words — the exact pair the prompt tells it never
                    # to send — and a reworded copy then survived, because
                    # `fill_dialogue_lines` only fills text that is missing.
                    + json.dumps(pointer_only(data), ensure_ascii=False)[:60_000]
                    + f"\n\nREVISION pass {pass_i}. This cut is thin: {shots} shots where the form "
                    f"needs {shot_floor}–{shot_ceiling}. Return the **complete cut again**, not a "
                    "list of additions — this response replaces the one above.\n"
                    "Keep what works and deepen the rest. Deepening means **new images of moments "
                    "you have shown only once** — the detail before the wide, the hand before the "
                    "face, the object as it fails. It does **not** mean restating a shot in "
                    "different words: two shots of the same thing are one shot and one wasted, and "
                    "a near-duplicate is dropped before the count is taken, so padding cannot "
                    "reach the floor.\n"
                    "Spend the new shots in the escalation, where a trailer spends them. The "
                    "button stays one image.\n"
                    + self.remark_feedback(blocking)
                )
            revised = await self.agents.run_json(
                role="CUT" if not pass_i else f"CUT:revise_{pass_i}",
                provider="xai",
                role_prompt_file="cut_agent.md",
                validate_as="cut",
                source_grid=grid_text,
                context_block=ctx,
                freedom=freedom,
                scope=scope,
                max_tokens=self.TOK_CUT,
                # The uploaded references reached this phase's signature and
                # went no further — `images` was accepted and never handed to
                # the call. The cut is the phase that decides what the piece
                # *looks like* in twenty-odd images, so it is the last one that
                # should be choosing them without seeing what was supplied. On
                # the first pass only, as the pages phase does: the revision
                # already carries its own cut and re-sending the attachments
                # costs the whole prefix behind them.
                images=(images or None) if pass_i == 0 else None,
                policy=policy,
                phase_dir_rel=P.PHASE_DIRS["cut"],
                schema_example="cut_graph_example.json",
                extra_role_prompt=extra,
            )
            # A `dlg_id` is a complete pointer and the words arrive from the
            # grid, so this runs before anything counts, dedupes or projects the
            # cut — a line still holding an id and no text reads as silence to
            # every one of them.
            #
            # `pointer_only` first, so the id is authoritative rather than merely
            # preferred: a response that sends the id *and* text has the text
            # dropped and re-derived here. Otherwise the resolver leaves whatever
            # was typed alone — it only fills a line that is missing — and a
            # stinger the viewer is promised verbatim ships as a paraphrase.
            revised = pointer_only(revised)
            self._resolve_dialogue_text(revised, phase="cut")
            revised, dropped = dedupe_shots(revised)
            if dropped:
                log.info("CUT dropped %s shot(s) that restated another", dropped)
            # A revision *replaces* the cut, so it only replaces it when it is
            # not thinner. Assigning first would let a short or empty response
            # delete a good cut and leave the run reporting `cut_empty`.
            revised_shots = sum(
                len(m.get("shots") or [])
                for m in (revised.get("movements") or [])
                if isinstance(m, dict)
            )
            if pass_i and revised_shots <= shots:
                log.info(
                    "CUT revision %s returned %s shots against %s — keeping the earlier cut",
                    pass_i, revised_shots, shots,
                )
                break
            data = revised
            if not (data.get("movements") or []):
                break
            # Project inside the loop so the checks reach the pass that can still
            # act on them. Story order is what lets the projection measure how far
            # the cut departed from it — a trailer that walks the key events top
            # to bottom passes every other check while being a synopsis.
            blocking = [
                r
                for r in synthesise_containers(
                    {**data, "movements": order_movements(data.get("movements") or [])},
                    policy,
                    story_order,
                )[2]
                if str(r.get("severity")) in self.REASK_SEVERITIES
            ]
            if blocking:
                log.info(
                    "CUT pass=%s %s blocking remark(s): %s",
                    pass_i, len(blocking), sorted({r["code"] for r in blocking}),
                )
        data["movements"] = order_movements(data.get("movements") or [])

        scenes_doc, beats_doc, remarks = synthesise_containers(data, policy, story_order)
        scenes_doc = self._harvest_excerpts(scenes_doc)
        if remarks:
            data["synthesis_remarks"] = remarks
        self.agents.dump_phase("cut", data)
        self.project.write_json(P.GRAPH_SCENES, scenes_doc)
        self.project.write_json(P.GRAPH_BEATS, beats_doc)
        for remark in remarks:
            log.info("CUT %s: %s", remark.get("code"), remark.get("message"))
        chronology = scenes_doc.get("chronology") or {}
        log.info(
            "CUT movements=%s shots=%s forward_ratio=%s hook_position=%s",
            len(scenes_doc.get("scenes") or []),
            sum(len(b.get("events") or []) for v in beats_doc.get("by_scene", {}).values() for b in v.get("beats") or []),
            chronology.get("forward_ratio"),
            chronology.get("hook_position"),
        )
        self.project.update_status(progress_pct=85)
        return {"scenes": scenes_doc, "beats": beats_doc, "remarks": remarks}

    @staticmethod
    def _page_position_block(beat: dict[str, Any], event: dict[str, Any]) -> str:
        """Where this panel prints, for formats laid out on physical pages.

        A panel is not composed in the abstract: the reader's eye enters a page
        from the outer edge, a panel on the last tier of a page carries the turn,
        and a panel that shares a spread with another is read beside it.
        `phase_pages` decided all of this over the whole issue and stamped it on
        `beat["layout"]`; this block carries it into `phase_frames`, without which
        the frame agent would compose every panel as if it were alone.
        """
        layout = beat.get("layout")
        if not isinstance(layout, dict) or not layout.get("page"):
            return ""
        events = [e for e in (beat.get("events") or []) if isinstance(e, dict)]
        position = next(
            (i + 1 for i, e in enumerate(events) if e.get("id") == event.get("id")), 0
        )
        panels = layout.get("panels") or len(events)
        last = position and position == panels
        lines = [
            "## PAGE POSITION (binding — this panel prints on a physical page)",
            f"- Page **{layout['page']}**, a **{layout.get('side')}**"
            + (f", read as part of the spread {tuple(layout['spread'])}" if layout.get("spread") else ", read alone")
            + ".",
            f"- Panel **{position} of {panels}** on that page.",
            "- The eye enters a recto from its left edge and a verso from the gutter; compose the "
            "first panel so it catches the eye where the eye arrives.",
        ]
        if last and layout.get("carries_turn"):
            lines.append(
                "- This is the **last panel of a sequence-ending page**: it carries the page turn. "
                + (
                    "The turn is protected here — the reader cannot see this until they commit, so "
                    "it can hold the reveal outright."
                    if layout.get("turn_protected")
                    else "The turn is spent here — this page faces its own setup, so the reader sees "
                    "both at once. Compose it to raise a question rather than to answer one."
                )
            )
        elif last:
            lines.append("- This is the last panel on the page; it sets up the page break.")
        return "\n".join(lines) + "\n\n"

    async def phase_pages(
        self,
        grid_text: str,
        images: list[tuple[Path, str]],
        freedom: str,
        scope: str,
    ) -> dict[str, Any]:
        """Lay out the whole comic issue in one pass, replacing beats and frames.

        A comic page is composed as a whole: panel count, panel size and the page
        turn are one decision. Deciding them per panel, in parallel, produced an
        issue that was 49% undrawable — 22 of 45 pages claimed a full-page panel
        beside other panels, one claiming three splashes across three panels.

        A page authors at *concept* level rather than previz, which is what lets
        a whole issue fit in one response and why no frame pass follows: the
        panel's own visual is the shot.
        """
        self.project.update_status(status="running", phase="pages", progress_pct=70)
        world = self.project.read_json(P.GRAPH_WORLD)
        story = self.project.read_json(P.GRAPH_STORY)
        entities = self.project.read_json(P.GRAPH_ENTITIES) if self.project.exists(P.GRAPH_ENTITIES) else {}
        scenes_doc = self.project.read_json(P.GRAPH_SCENES) if self.project.exists(P.GRAPH_SCENES) else {}
        scenes = scenes_doc.get("scenes") or []
        policy = self.policy(story)
        # A comic has no page band — see the note above `RunPolicy.shot_band`.
        # What bounds the issue is coverage: every sequence drawn and every
        # supplied line placed. The page count is whatever that costs.

        from storyatom.graph.slice import thin_location_enrichments

        location_ids = [loc.get("id") for loc in (world.get("locations") or []) if loc.get("id")]
        ctx = (
            atmosphere_prompt_block(world=self._atmosphere(), story=self._story_register())
            + "## WORLD (ids are binding)\n"
            + json.dumps(
                {
                    "cast_ids": [c.get("id") for c in (world.get("cast") or [])],
                    "location_ids": location_ids,
                    "prop_ids": [c.get("id") for c in (world.get("props") or [])],
                    "cast": world.get("cast"),
                    "locations": world.get("locations"),
                    "props": world.get("props"),
                },
                ensure_ascii=False,
            )[:100_000]
            + self._declared_names_block()
            + "\n## STORY\n"
            + json.dumps(story, ensure_ascii=False)[:80_000]
            + "\n## SEQUENCES (scene_id groups your pages; run them in this order)\n"
            + json.dumps(
                [
                    {
                        "id": s.get("id"),
                        "number": s.get("number"),
                        "title": s.get("title"),
                        "summary": s.get("summary"),
                        "atmosphere": s.get("atmosphere"),
                        "entities": s.get("entities"),
                        # Carried only when the sequence declared them. The keys
                        # are dropped rather than sent empty, because `units: []`
                        # would read as "this sequence contains no moments"
                        # instead of "nobody wrote any down".
                        **({"units": s.get("units")} if s.get("units") else {}),
                        **({"knowledge": s.get("knowledge")} if s.get("knowledge") else {}),
                    }
                    for s in scenes
                ],
                ensure_ascii=False,
            )[:90_000]
            + self._authored_structure_directive(scenes, policy.scope.key)
            # A comic runs no beat phase, so the page call is the only hop the
            # sequences' dialogue gets. Listed per sequence rather than as one
            # pile, because a line has to reach the panel of the sequence it
            # belongs to and a flat list loses that.
            + "".join(
                (
                    f"\n### {s.get('id')} — {s.get('title') or ''}"
                    + self._dialogue_to_place(s, unit="panel")
                )
                for s in scenes
                if (s.get("dialogue") or s.get("dialogue_block"))
            )
            + self._cast_pointer_block(entities)
            + "\n## SUB_LOCATION GEOGRAPHY (place panels against fixtures these views describe)\n"
            + json.dumps(thin_location_enrichments(entities, location_ids), ensure_ascii=False)[:40_000]
            + self._reference_block(*self._reference_index().keys(), include_style=True)
            + f"\n\n## THE ISSUE\n{len(scenes)} sequences, and no page count — the issue runs as "
            "long as the story does. Every sequence is drawn and every supplied line is placed; "
            "the page count is whatever that costs.\n"
            "Page 1 is a recto and is seen alone; every page after that "
            "sits in a spread, so an even page is only visible once the reader has turned.\n"
            "Vary panel count page to page — no two consecutive pages on the same count — and put "
            "each sequence's reveal on an even page, marked `carries_turn`.\n"
        )

        extra = (
            policy.scope.dialogue_directive
            + " You are the only phase that places dialogue and the only phase that describes a "
            "panel — there is no frame pass after you, so a line or an image you leave out is "
            "simply absent from the finished issue. "
            "CAST: declare `cast` on every page — who appears anywhere on it, in what state — "
            "drawn from the ids the sequence lists as present. Panels draw from that roster and "
            "never add to it. When the page changes someone's state, declare it in "
            "`state_changes` with the `during_panel` it lands on, otherwise the change is flagged "
            "as a continuity break on the panel."
        )

        # An issue is a selection like a cut, not a walk through source like a
        # scene list, so it cannot be *continued* — asking for more pages invites
        # padding. The second pass is a revision: it sees its own issue and
        # returns a replacement, so nothing accumulates twice.
        from storyatom.graph.pages import synthesise_containers

        data: dict[str, Any] = {"pages": []}
        blocking: list[dict[str, Any]] = []
        for pass_i in range(max(1, policy.scene_passes())):
            drawn = len([p for p in (data.get("pages") or []) if isinstance(p, dict)])
            covered = {
                str(p.get("scene_id") or "").strip()
                for p in (data.get("pages") or [])
                if isinstance(p, dict)
            }
            missing = [s.get("id") for s in scenes if s.get("id") and s.get("id") not in covered]
            # Coverage is not the only reason to ask again: an issue can draw
            # every sequence and still contain pages the projection cannot use.
            # Only errors are worth a pass — re-generating a whole issue to
            # clear a warning costs more than the warning does. A page *count*
            # is not on this list, because there is no band to be under.
            if pass_i and not missing and not blocking:
                break
            pass_ctx = ctx
            if pass_i:
                pass_ctx += (
                    f"\n## YOUR OWN ISSUE, RETURNED TO YOU — {drawn} pages\n"
                    + json.dumps(data, ensure_ascii=False)[:80_000]
                    + f"\n\nREVISION pass {pass_i}. Return the **complete issue again**, not extra "
                    "pages — this response replaces the one above.\n"
                    + (
                        f"These sequences have no pages at all and are therefore not in the issue: "
                        f"{missing}. Every sequence must be drawn.\n"
                        if missing
                        else ""
                    )
                    + "There is no page count to reach. Fix what the remarks below name and let the "
                    "issue be however many pages that takes — a sequence you rushed gets more room "
                    "**in place**, and a moment worth a page stops sharing one.\n"
                    "**Each sequence appears once, in order, and the issue ends where the story "
                    "ends.** Do not return to a sequence you have already left: that replays the "
                    "middle after the ending and is rejected.\n"
                    "Keep varying panel count page to page.\n"
                    + self.remark_feedback(blocking)
                )
            revised = await self.agents.run_json(
                role="PAGES" if not pass_i else f"PAGES:revise_{pass_i}",
                provider="xai",
                role_prompt_file="page_agent.md",
                source_grid=grid_text,
                context_block=pass_ctx,
                freedom=freedom,
                scope=scope,
                max_tokens=self.TOK_PAGES,
                images=(images or None) if pass_i == 0 else None,
                policy=policy,
                phase_dir_rel=P.PHASE_DIRS["pages"],
                schema_example="pages_graph_example.json",
                extra_role_prompt=extra,
            )
            # As with the cut: a revision replaces the issue, so it has to be at
            # least as complete as what it replaces. An empty or shorter response
            # would otherwise be written straight over the scenes, beats and
            # frames the previous pass produced.
            revised_pages = [p for p in (revised.get("pages") or []) if isinstance(p, dict)]
            revised_covered = {
                str(p.get("scene_id") or "").strip() for p in revised_pages
            }
            if pass_i and (
                len(revised_pages) < drawn or not revised_covered >= (covered - {""})
            ):
                log.info(
                    "PAGES revision %s returned %s pages over %s sequence(s) against %s/%s "
                    "— keeping the earlier issue",
                    pass_i, len(revised_pages), len(revised_covered), drawn, len(covered),
                )
                break
            data = revised
            if not revised_pages:
                break
            # Project now rather than only after the loop, so the checks are
            # available to the pass that could still act on them. Deterministic
            # and model-free, so the cost is arithmetic over the issue.
            self._resolve_dialogue_text(data, phase="pages")
            projected = synthesise_containers(
                data,
                scenes_doc,
                self._atmosphere(),
                entities.get("locations") or {},
                # Same arguments as the final projection below. Dropping
                # `entities` here made the in-loop check blind to every
                # enrichment-dependent remark, so the loop could stop on
                # `not blocking` while the final projection still reported
                # errors — and the revision pass never saw them.
                entities,
            )
            # Dialogue coverage is computed from the projection rather than
            # reported by it, so it has to be added here explicitly. Leaving it
            # out would repeat exactly the fault the comment above records: the
            # loop closing clean while the final pass reports a dropped line
            # that the revision could still have placed.
            candidates = list(projected[3]) + coverage_flags(
                coverage_report(
                    scenes=scenes,
                    pages=data.get("pages") or [],
                    frames=projected[2].get("frames") or [],
                    freedom=policy.freedom,
                )
            )
            blocking = [
                r for r in candidates if str(r.get("severity")) in self.REASK_SEVERITIES
            ]
            if blocking:
                log.info(
                    "PAGES pass=%s %s blocking remark(s): %s",
                    pass_i, len(blocking), sorted({r["code"] for r in blocking}),
                )

        # A comic runs one call over the whole issue, so this is the only place
        # its lettering is resolved before the projection counts it.
        self._resolve_dialogue_text(data, phase="pages")
        scenes_out, beats_doc, frames_doc, remarks = synthesise_containers(
            data, scenes_doc, self._atmosphere(), entities.get("locations") or {}, entities
        )
        scenes_out = self._harvest_excerpts(scenes_out)
        # A comic runs no frame pass, so the page phase is the last place a line
        # can be placed and the only place a loss can still be caught. Lines left
        # on a page rather than inside one of its panels are read by nothing at
        # all — the same silent drop as the beat one, with a different cause.
        coverage = coverage_report(
            scenes=scenes,
            pages=data.get("pages") or [],
            frames=frames_doc.get("frames") or [],
            freedom=policy.freedom,
        )
        remarks = list(remarks) + coverage_flags(coverage)
        data["dialogue_coverage"] = coverage
        log.info(
            "PAGES dialogue coverage: %s placed of %s lettered, %s stranded above a panel",
            coverage["stages"][-1]["lines"],
            coverage["stages"][0]["lines"],
            coverage["orphaned_above_container"],
        )
        if remarks:
            data["synthesis_remarks"] = remarks
        self.agents.dump_phase("pages", data)
        self.project.write_json(P.GRAPH_SCENES, scenes_out)
        self.project.write_json(P.GRAPH_BEATS, beats_doc)
        self.project.write_json(P.GRAPH_FRAMES, frames_doc)
        for remark in remarks:
            log.info("PAGES %s: %s", remark["code"], remark["message"])
        pages = sum(len(v.get("beats") or []) for v in beats_doc.get("by_scene", {}).values())
        log.info(
            "PAGES pages=%s panels=%s errors=%s",
            pages,
            len(frames_doc.get("frames") or []),
            sum(1 for r in remarks if r.get("severity") == "error"),
        )
        self.project.update_status(progress_pct=88)
        return {"pages": data, "remarks": remarks}

    async def phase_beats(self, grid_text: str, freedom: str, scope: str) -> dict[str, Any]:
        self.project.update_status(status="running", phase="beats", progress_pct=72)
        world = self.project.read_json(P.GRAPH_WORLD)
        story = self.project.read_json(P.GRAPH_STORY)
        scenes_doc = self.project.read_json(P.GRAPH_SCENES)
        scenes = scenes_doc.get("scenes") or []
        # Graph-level assumptions carry cross-phase declarations — short-film puts
        # the piece's single center here, and every beat is supposed to be tested
        # against it. Without this the declaration dies in the scenes doc.
        graph_assumptions = [a for a in (scenes_doc.get("assumptions") or []) if a]
        # Phase 3 geography: without this the Beat Agent sees only Phase 1
        # sub_location id/name scaffolds and assigns events to spaces blind.
        enrichments = self.project.read_json(P.GRAPH_ENTITIES) if self.project.exists(P.GRAPH_ENTITIES) else {}
        by_scene: dict[str, Any] = {}
        policy = self.policy(story)
        beat_ceiling = policy.beat_ceiling()
        event_floor, event_ceiling = policy.event_band()
        from storyatom.graph.normalize import normalize_beats_for_scene

        async def one_scene(sc: dict[str, Any]) -> None:
            sid = sc.get("id") or "scene_unknown"
            target_beats = policy.beat_target(sc.get("summary") or "")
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
            # Beats are required to pick the right cast_age_state and prop_state per
            # beat, so they need the enriched states — not just the world nodes.
            participants = self._world_participants(
                world,
                cast_ids=cast_ids,
                location_ids=edged_locations,
                prop_ids=prop_ids,
                enrichments=enrichments,
                # `## SUB_LOCATION GEOGRAPHY` below carries the same enriched
                # locations, so including them here put the six views in the
                # prompt twice.
                skip_location_enrichment=True,
            )
            # Six directional views for the edged locations — the geography the
            # beat must stage in. Trimmed to identity + views to bound tokens.
            geography = thin_location_enrichments(enrichments, edged_locations)
            narrative_slice = [
                n for n in (story.get("narratives") or []) if n.get("id") in narrative_ids
            ]
            async with self.sem:
                committed: list[dict[str, Any]] = []
                # What the previous batch got wrong, carried forward. Beats
                # continue rather than replace, so a fault cannot be revised out
                # — but it can stop being repeated in the next batch.
                carried_remarks: list[dict[str, Any]] = []
                max_passes = policy.beat_passes()
                pass_i = 0
                for pass_i in range(max_passes):
                    extra = (
                        f"parent_scene_id MUST be {sid}. Expand ONLY this scene. "
                        f"Beat ids MUST be beat_{sid}_001 form. "
                        "entities.present must use cast_age_state + prop_state pointers "
                        "({cast_id,age_id,state_id} / {prop_id,state_id}) — never mix prop ids into cast slots. "
                        "Each event sets interior OR exterior → sub_location under main_location_id. "
                        f"BAND (binding): this scene takes {target_beats}-{beat_ceiling} beats, "
                        f"and each beat carries {event_floor}-{event_ceiling} events — "
                        f"never more than {event_ceiling} events on any single beat. "
                        "Count both before closing the JSON. If a beat has more moments than "
                        "its event ceiling allows, split it into another beat rather than "
                        "overloading one; if that would break the beat ceiling, merge the "
                        "weakest moments instead. "
                        "ATMOSPHERE: set beat.atmosphere (light_state, weather, sound, mood_shift) "
                        "only where this moment bends the scene's register — omit a field to inherit it. "
                        "Declare state_changes[] when a cast member's wardrobe or condition changes "
                        "mid-scene, otherwise the change is flagged as a continuity break downstream; "
                        "name the event it lands on in during_event_id whenever the beat has more "
                        "than one event, since a declaration alone does not say where the change happens. "
                        # Dialogue coverage is scope's call too: blocking every spoken
                        # line is right for a feature and wrong for a trailer, where a
                        # line is a stinger.
                        "DIALOGUE: " + policy.scope.dialogue_directive + " "
                        "Any line you do write uses dialogue_block with order, speaker_id cast_*, "
                        "cast_age_state, speaker_name, and the full spoken text — never a paraphrase. "
                        # Placement, not just shape. A line on the beat names no
                        # moment, so the frame builder cannot tell which shot
                        # speaks it and has to guess; the beat's own block is a
                        # rollup this pipeline builds from the events, never an
                        # authoring slot.
                        "PLACE every line on the EVENT that speaks it — `events[].dialogue_block`. "
                        "Never write dialogue_block on the beat itself: that field is a rollup the "
                        "pipeline builds from your events, and a line left there names no shot. "
                        "Every line this scene supplies must land on exactly one event; a line you "
                        "do not place is absent from the finished piece."
                    )
                    if committed:
                        extra += (
                            f"\n{len(committed)} beats already committed — do not repeat. "
                            f"Return ONLY additional beats starting at order {len(committed) + 1}. "
                            f"Set has_more if still incomplete."
                            + self.remark_feedback(carried_remarks)
                        )
                    ctx = (
                        # Beats are written one scene per call, in parallel, so a
                        # call cannot see the piece's shape. Without its position
                        # every scene runs the same little arc and the whole thing
                        # comes out flat.
                        policy.position_brief(scene_index, len(scenes))
                        + atmosphere_prompt_block(world=self._atmosphere(), story=self._story_register(), scene=sc)
                        # Beats and frames are the two phases most warned about
                        # borrowing a `state_id` from the wrong character's
                        # sheet, and they were the two the block never reached —
                        # while `context_contract.md` and the output mandate
                        # both told every agent its context carries it.
                        + self._declared_names_block()
                        + f"\n## DIRECT TARGET\n{json.dumps(sc, ensure_ascii=False)}\n\n"
                        f"## ANCESTORS\n{json.dumps({'story': {'logline': story.get('logline'), 'time_span': story.get('time_span')}, 'narratives': narrative_slice, 'assumptions': graph_assumptions}, ensure_ascii=False)}\n\n"
                        f"## PARTICIPATING ENTITIES\n{json.dumps(participants, ensure_ascii=False)}\n\n"
                        + (
                            f"## SUB_LOCATION GEOGRAPHY (Phase 3 — binding)\n{json.dumps(geography, ensure_ascii=False)}\n"
                            "Assign each event to a sub_location whose views actually support the action. "
                            "Stage placements in the same six directions these views are named for.\n\n"
                            if geography
                            else ""
                        )
                        + f"## ADJACENT CONTINUITY\n{json.dumps(self._adjacent_scenes(scenes, scene_index), ensure_ascii=False)}\n"
                        # DIRECT TARGET already carries this scene's `units`, so
                        # the data is present either way. What it does not carry
                        # is that they bind — and a field the agent is left to
                        # weigh is a field it re-segments around.
                        + self._authored_structure_directive([sc], policy.scope.key)
                        # The same argument for the scene's dialogue: present in
                        # DIRECT TARGET, but as one field among many rather than
                        # as a list that has to be exhausted.
                        + self._dialogue_to_place(sc, unit="event")
                    )
                    # A scene's beats are written over several passes, and only
                    # this block changes between them — the source excerpt and
                    # the rest of the context are byte-identical on every pass.
                    # Left inside `ctx` it sat in front of both, so pass 2 paid
                    # full rate for an excerpt pass 1 had already cached. On the
                    # call side it is the last thing before the directive, which
                    # is where the only per-pass bytes belong.
                    committed_ctx = (
                        f"## COMMITTED BEAT IDS\n{[b.get('id') for b in committed]}\n"
                        if committed
                        else ""
                    )
                    data = await self.agents.run_json(
                        role=f"BEAT:{sid}:p{pass_i}",
                        provider="xai",
                        role_prompt_file="beat_agent.md",
                        validate_as="beats",
                        source_grid=self._source_excerpt_grid(sc),
                        source_is_call_scoped=True,
                        source_label="ORIGINAL SOURCE EXCERPT GRID",
                        context_block=ctx,
                        call_context=committed_ctx,
                        freedom=freedom,
                        scope=scope,
                        max_tokens=self.TOK_BEAT,
                        policy=self.policy(),
                        phase_dir_rel=P.PHASE_DIRS["beats"],
                        schema_example="beat_graph_example.json",
                        extra_role_prompt=extra,
                    )
                    remarks: list = []
                    # Temporarily assign orders relative to committed for normalize
                    # Same exposure as the scenes phase: one malformed element
                    # would take down this scene's whole beat list.
                    batch = []
                    for raw in data.get("beats") or []:
                        if isinstance(raw, dict):
                            batch.append(raw)
                        elif isinstance(raw, str) and raw.strip():
                            log.warning("BEATS coerced a bare string beat on %s: %.80s", sid, raw)
                            batch.append({"description": raw.strip(), "events": []})
                        else:
                            log.warning("BEATS dropped a non-beat element on %s", sid)
                    for i, b in enumerate(batch, start=1):
                        b["order"] = len(committed) + i
                    # Coordinates become text before normalisation, so the
                    # unassigned-dialogue and coverage checks below compare
                    # against the line the source actually holds.
                    self._resolve_dialogue_text(batch, phase="beats")
                    partial_doc = normalize_beats_for_scene(
                        sid, {"beats": batch, "parent_scene_id": sid}, remarks
                    )
                    new_beats = partial_doc.get("beats") or []
                    if not new_beats:
                        break
                    committed.extend(new_beats)
                    # `normalize_beats_for_scene` already reported what this batch
                    # got wrong; hand it to the next batch instead of only to the
                    # scene file nobody reads mid-run.
                    carried_remarks = [
                        r
                        for r in remarks
                        if str(r.get("severity")) in self.REASK_SEVERITIES
                    ]
                    # Dialogue the scene supplied and no event has taken. The
                    # source hands these over as `dg:` excerpts and the scene
                    # phase edges each to a speaker, so they are not this phase's
                    # to decline — an unplaced line is absent from the finished
                    # piece. Named here rather than counted at package time,
                    # because a pass is still open and an agent told *which*
                    # lines are missing can put them on an event.
                    missing = unplaced_from_scene(sc, committed, kind="beat")
                    if missing:
                        carried_remarks.append(
                            {
                                "code": "scene_dialogue_unplaced",
                                "path": sid,
                                "message": (
                                    f"{len(missing)} line(s) this scene supplies are on no event. "
                                    "Every supplied line belongs on the event that speaks it: "
                                    + "; ".join(repr(line[:60]) for line in missing[:6])
                                    + ("; …" if len(missing) > 6 else "")
                                ),
                                "severity": "error",
                            }
                        )
                    has_more = bool(data.get("has_more"))
                    log.info(
                        "BEATS scene=%s pass=%s +%s total=%s band=%s-%s has_more=%s",
                        sid, pass_i, len(new_beats), len(committed), target_beats, beat_ceiling, has_more,
                    )
                    if len(committed) >= beat_ceiling:
                        break
                    if not has_more and len(committed) >= target_beats:
                        break
                    if not has_more and pass_i >= 1 and len(committed) >= max(2, target_beats // 2):
                        break

                # The ceiling is held by not asking for more (the loop above) and
                # by the contract in the prompt — never by deleting what the agent
                # wrote. Overage is recorded so it shows up as scope drift instead
                # of quietly discarding story.
                band_remarks: list[dict[str, Any]] = []
                if len(committed) > beat_ceiling:
                    band_remarks.append(
                        {
                            "code": "beats_over_ceiling",
                            "path": sid,
                            "message": (
                                f"{len(committed)} beats against a scope ceiling of "
                                f"{beat_ceiling}"
                            ),
                            "severity": "warning",
                        }
                    )
                for beat in committed:
                    events = beat.get("events")
                    if isinstance(events, list) and len(events) > event_ceiling:
                        band_remarks.append(
                            {
                                "code": "events_over_ceiling",
                                "path": str(beat.get("id") or sid),
                                "message": (
                                    f"{len(events)} events against a scope ceiling of "
                                    f"{event_ceiling}; each becomes one frame call"
                                ),
                                "severity": "warning",
                            }
                        )
                if band_remarks:
                    log.info("BEATS scene=%s band drift: %s remarks", sid, len(band_remarks))

                # re-normalize whole scene once for clean sequential ids
                final_remarks: list = []
                for i, b in enumerate(committed, start=1):
                    b["order"] = i
                final = normalize_beats_for_scene(
                    sid, {"beats": committed, "parent_scene_id": sid}, final_remarks
                )
                final_remarks.extend(band_remarks)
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

        out = {"by_scene": by_scene}
        self.project.write_json(P.GRAPH_BEATS, out)
        self.project.write_json(P.phase_output("beats"), out)
        self.project.update_status(progress_pct=85)
        return out

    async def phase_frames(self, grid_text: str, freedom: str, scope: str) -> dict[str, Any]:
        self.project.update_status(status="running", phase="frames", progress_pct=88)
        world = self.project.read_json(P.GRAPH_WORLD)
        story = self.project.read_json(P.GRAPH_STORY)
        scenes_doc = self.project.read_json(P.GRAPH_SCENES)
        scenes = scenes_doc.get("scenes") or []
        scene_by_id = {scene.get("id"): scene for scene in scenes}
        enrichments = self.project.read_json(P.GRAPH_ENTITIES) if self.project.exists(P.GRAPH_ENTITIES) else {}
        beats_doc = self.project.read_json(P.GRAPH_BEATS)
        by_scene = beats_doc.get("by_scene") or {}
        frames: list[dict[str, Any]] = []

        # Collect events
        jobs: list[tuple[str, str, dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]] = []
        for sid, scene_beats in by_scene.items():
            ordered: list[tuple[dict[str, Any], dict[str, Any]]] = []
            for beat in scene_beats.get("beats") or []:
                for ev in beat.get("events") or []:
                    ordered.append((beat, ev))
            for index, (beat, ev) in enumerate(ordered):
                bid = beat.get("id") or ""
                jobs.append(
                    (
                        sid,
                        bid,
                        beat,
                        ev,
                        scene_by_id.get(sid) or {"id": sid},
                        ordered[index - 1][1] if index > 0 else None,
                        ordered[index + 1][1] if index + 1 < len(ordered) else None,
                    )
                )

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
                    jobs.append((sid, bid, beat, synthetic, scene_by_id.get(sid) or {"id": sid}, None, None))

        async def one_event(
            sid: str,
            bid: str,
            beat: dict[str, Any],
            ev: dict[str, Any],
            scene: dict[str, Any],
            previous_event: dict[str, Any] | None,
            next_event: dict[str, Any] | None,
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
                from storyatom.graph.staging import beat_coverage_brief, staging_preview

                beat_event_order = [
                    str(e.get("id"))
                    for e in (beat.get("events") or [])
                    if isinstance(e, dict) and e.get("id")
                ]
                staging_options = staging_preview(
                    staging=beat.get("staging"),
                    event_id=eid,
                    event_order=beat_event_order,
                    focal_length=None,
                    cast_ids=cast_ids or None,
                )
                # What this event's siblings are doing, which it otherwise could
                # never know: the whole beat is dispatched in one wave, so no
                # frame can see another's choice.
                #
                # It does not need to. The 180-degree line is a property of the
                # *staging*, which exists before any frame runs — so resolving it
                # once gives every sibling the same reference frame, and agreeing
                # on a shared reference is what waiting for each other would have
                # bought. Sequencing the beat would have cost wall-clock on the
                # phase with the most calls; this costs none, because nothing
                # waits. It is also byte-identical for every event of the beat,
                # so it rides the beat-stable tier the staged dispatch already
                # warms rather than adding a tier of its own.
                coverage = beat_coverage_brief(
                    staging=beat.get("staging"),
                    event_order=beat_event_order,
                    focal_length=None,
                    events=[e for e in (beat.get("events") or []) if isinstance(e, dict)],
                )
                # Split by how often each block changes, not by what it is about.
                # Every event under one beat receives the same atmosphere and the
                # same scene/beat ancestors — byte for byte — so those go in
                # front, where a provider's prefix cache can reach them once and
                # serve them to the rest of the beat. Everything keyed to the
                # event follows. Same blocks, same bytes, regrouped: a frames
                # call reads exactly what it read before.
                # `narratives` is resolved from the *event's* own edges first
                # (`ev.edges.narratives`), falling back to the scene's. Two
                # events under one beat can therefore resolve different lists,
                # so carrying it in ANCESTORS would make this block beat-stable
                # only when the data happened to cooperate — and when it did
                # not, the divergence would land inside the very block the
                # staged dispatch warms. It travels on the call side instead,
                # which keeps what each call reads identical and makes the
                # stable half stable by construction.
                stable_ctx = (
                    # Run-stable, so it goes in front of the atmosphere cascade,
                    # which varies per beat: every frame of every beat in the run
                    # shares these bytes, which is the longest common prefix this
                    # phase can have. Frames were promised this block by the
                    # context contract and never given it.
                    self._declared_names_block()
                    + atmosphere_prompt_block(world=self._atmosphere(), story=self._story_register(), scene=scene, beat=beat)
                    + f"\n## ANCESTORS\n{json.dumps({'scene': scene, 'beat': beat_parent}, ensure_ascii=False)}\n"
                    + (
                        "\n## BEAT COVERAGE (shared — every frame of this beat reads this same block)\n"
                        f"{json.dumps(coverage, ensure_ascii=False)}\n"
                        if coverage
                        else ""
                    )
                )
                call_ctx = (
                    f"## DIRECT TARGET\n{json.dumps(ev, ensure_ascii=False)}\n\n"
                    + (
                        f"## NARRATIVES FOR THIS EVENT\n{json.dumps(narratives, ensure_ascii=False)}\n\n"
                        if narratives
                        else ""
                    )
                    + f"## PARTICIPATING ENTITIES\n{json.dumps(self._world_participants(world, cast_ids=cast_ids, location_ids=[x for x in location_ids if x], prop_ids=prop_ids, enrichments=enrichments), ensure_ascii=False)}\n\n"
                    f"## ADJACENT CONTINUITY\n{json.dumps({'previous_event': previous_event, 'next_event': next_event}, ensure_ascii=False)}\n\n"
                    f"## ASSIGNED SUBLOCATION / STAGE SPACE\n{json.dumps(stage_space, ensure_ascii=False)}\n\n"
                    + (
                        f"## BEAT STAGING (binding — cast position is already decided)\n"
                        f"{json.dumps(staging_options, ensure_ascii=False)}\n\n"
                        if staging_options
                        else ""
                    )
                    + self._reference_block(
                        *cast_ids,
                        *[x for x in location_ids if x],
                        *prop_ids,
                        include_style=True,
                    )
                    + self._page_position_block(beat, ev)
                    # `## REQUIRED IDS` used to name parent_scene_id,
                    # parent_beat_id and event_id here. `normalize_frame` stamps
                    # all three unconditionally from the job tuple, so the model
                    # was reading ids it could not affect and writing them back
                    # at output rates. The pipeline knows which event it asked
                    # about; it does not need to be told.
                )
                source_excerpt = self._source_excerpt_grid(ev)
                if source_excerpt.startswith("(no coordinate excerpt"):
                    source_excerpt = self._source_excerpt_grid(scene)
                try:
                    data = await self.agents.run_json(
                        role=f"FRAME:{eid}",
                        provider="deepseek",
                        role_prompt_file="frame_agent.md",
                        validate_as="frames",
                        source_grid=source_excerpt,
                        source_is_call_scoped=True,
                        source_label="ORIGINAL SOURCE EXCERPT GRID",
                        context_block=stable_ctx,
                        call_context=call_ctx,
                        freedom=freedom,
                        scope=scope,
                        max_tokens=self.TOK_FRAME,
                        policy=self.policy(),
                            phase_dir_rel=P.PHASE_DIRS["frames"],
                        # The *response* shape, not the graph shape. The graph
                        # example demonstrates seventeen keys and the pipeline
                        # then authors or overwrites eleven of them — atmosphere,
                        # camera_facing_direction, edges, assigned_by_beat,
                        # dialogue_block, description_edges, the ids, and the
                        # entities_visible / props_visible mirrors. Measured, 61%
                        # of that example was shape the model must not author,
                        # and a model shown a shape returns it. On DeepSeek an
                        # output token costs a hundred cached input tokens, so
                        # demonstrating discarded fields is the most expensive
                        # thing this prompt could do. `normalize_frame` prefers
                        # `visible.{cast_age_state,prop_state}` and builds the
                        # mirrors itself, so nothing downstream notices.
                        schema_example="frames_response_example.json",
                        extra_role_prompt=(
                            "Author ONLY shot_description, camera and visible. The pipeline sets "
                            "the ids, atmosphere, camera_facing_direction, assigned_by_beat, "
                            "dialogue and description edges from the graph above — emitting them "
                            "is discarded work. "
                            "visible uses cast_age_state + prop_state pointers. "
                            + (
                                "Do NOT author position — cast blocking is inherited from the beat "
                                "staging placement supplied under BEAT STAGING. "
                                if staging_options
                                else
                                "No beat staging was supplied, so author position on each visible cast "
                                "as a fallback: position.depth one of foreground|mid-ground|background, "
                                "position.facing one of northwest|north|northeast|southeast|south|southwest, "
                                "and position.pose. The schema example omits position because the staged "
                                "case forbids it — this call is the exception. "
                            )
                            + "Describe the supplied atmosphere in the shot prose; never contradict "
                            "it, and never emit an atmosphere field. "
                            + "camera.facing_direction MUST be one of the six — the pipeline edges it "
                            "to camera_facing_direction selecting the assigned sub_location's matching "
                            "*_view field (description from location enrich). "
                            "shot_description is plain-text previz prose, full multi-sentence — it is "
                            "the one field worth spending length on, because it is the only one no "
                            "later pass can rebuild. "
                            "Do not invent dialogue; the lines are already placed on the event."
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
                        "camera": {
                            "angle": "eye level",
                            "focus": "primary action",
                            "facing_direction": "north",
                        },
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
                from storyatom.graph.slice import map_frame_from_parents

                remarks: list = []
                data = normalize_frame(
                    data,
                    parent_scene_id=sid,
                    parent_beat_id=bid,
                    event_id_str=eid,
                    remarks=remarks,
                )
                # Hybrid: DeepSeek visual fields + deterministic parent dialogue / tod / space / camera edge
                data = map_frame_from_parents(
                    data,
                    event=ev,
                    beat=beat,
                    parent_scene_id=sid,
                    parent_beat_id=bid,
                    event_id=eid,
                    location_enrichment=loc_enrich if isinstance(loc_enrich, dict) else None,
                )
                # Atmosphere is inherited the same way camera facing is: resolved from
                # the graph, not re-decided per shot. That is what keeps a scene's
                # light, weather and time of day agreeing across its cuts.
                from storyatom.graph.atmosphere import resolve_frame_atmosphere

                data = resolve_frame_atmosphere(
                    data,
                    beat=beat,
                    scene=scene,
                    story=self._story_register(),
                    world=self._atmosphere(),
                )
                if remarks:
                    data["normalize_remarks"] = remarks
                safe = eid.replace("/", "_").replace("\\", "_")
                self.project.write_json(f"{P.PHASE_DIRS['frames']}/by_event/{safe}.json", data)
                return data

        # Warm each prefix before fanning out behind it.
        #
        # A prompt cache is *written* by the first request that misses it, so N
        # concurrent siblings all start before any of them has landed and all N
        # miss. Firing every event at once therefore pays the full input rate on
        # the entire first wave and repeats that per wave — a stampede, and the
        # more parallel the phase, the worse it gets.
        #
        # There are two prefixes to warm, because the prompt has two stable
        # tiers. The run-stable head — system stack, role prompt, schema example,
        # and the source excerpt's leading blocks — is shared by every frame call
        # in the piece. The beat-stable block (atmosphere + scene/beat ancestors)
        # is shared only by the events of one beat. So the dispatch is three
        # stages: one call, then one per remaining beat, then everything else.
        # Jobs are already collected beat-major, so a beat's lead event is simply
        # its first.
        #
        # Ordering is free here: `frames` is sorted by (scene, beat, event)
        # immediately below, so nothing downstream can tell what order the calls
        # returned in.
        jobs_by_beat: dict[str, list[tuple]] = {}
        for job in jobs:
            jobs_by_beat.setdefault(str(job[1]), []).append(job)
        leads = [group[0] for group in jobs_by_beat.values()]
        followers = [job for group in jobs_by_beat.values() for job in group[1:]]

        async def _wave(batch: list[tuple]) -> list[Any]:
            if not batch:
                return []
            return await asyncio.gather(
                *[one_event(*job) for job in batch], return_exceptions=True
            )

        results: list[Any] = []
        if leads:
            # One call alone, to write the head every other call will match.
            try:
                results.append(await one_event(*leads[0]))
            except Exception as exc:  # a lead failing must not cancel the phase
                results.append(exc)
            results.extend(await _wave(leads[1:]))
        results.extend(await _wave(followers))
        for r in results:
            if isinstance(r, dict):
                frames.append(r)
            elif isinstance(r, Exception):
                log.warning("Frame gather error: %s", r)

        # Both continuity sweeps need frames in order, so they run here rather than
        # inside the per-event resolve. Geometry checks per beat; the pictorial
        # checks (appearance, props, atmosphere) run per scene, which is the window
        # over which a look is expected to hold.
        from storyatom.graph.continuity import visual_continuity_flags
        from storyatom.graph.staging import axis_flags

        frames.sort(key=lambda f: (str(f.get("parent_scene_id")), str(f.get("parent_beat_id")), str(f.get("event_id"))))
        flags_by_event: dict[str, list[dict[str, Any]]] = {}
        by_beat: dict[str, list[dict[str, Any]]] = {}
        beats_by_id: dict[str, dict[str, Any]] = {}
        for scene_beats in by_scene.values():
            for beat in scene_beats.get("beats") or []:
                if isinstance(beat, dict) and beat.get("id"):
                    beats_by_id[str(beat["id"])] = beat
        for frame in frames:
            by_beat.setdefault(str(frame.get("parent_beat_id")), []).append(frame)
        for beat_frames in by_beat.values():
            for flag in axis_flags(beat_frames):
                if flag.get("path"):
                    flags_by_event.setdefault(str(flag["path"]), []).append(flag)
        for event_id, visual_flags in visual_continuity_flags(
            frames, beats_by_id=beats_by_id, enrichments=enrichments
        ).items():
            flags_by_event.setdefault(event_id, []).extend(visual_flags)

        for frame in frames:
            flags = flags_by_event.get(str(frame.get("event_id")))
            if flags:
                frame["continuity_flags"] = list(frame.get("continuity_flags") or []) + flags
                safe = str(frame.get("event_id") or "").replace("/", "_").replace("\\", "_")
                self.project.write_json(f"{P.PHASE_DIRS['frames']}/by_event/{safe}.json", frame)
        flag_total = sum(len(v) for v in flags_by_event.values())
        if flag_total:
            log.info("FRAMES continuity flags: %s across %s frames", flag_total, len(flags_by_event))

        # Nothing else can see a dropped line. A frame that lost its dialogue and
        # a frame that never had any are the same object, so the run completes and
        # the piece is simply quieter than it was written to be. Counted here,
        # against the two stages upstream, so the loss is a number instead.
        coverage = coverage_report(
            scenes=scenes, by_scene=by_scene, frames=frames, freedom=self.policy().freedom
        )
        coverage_remarks = coverage_flags(coverage)
        out = {"frames": frames, "dialogue_coverage": coverage}
        if coverage_remarks:
            out["dialogue_remarks"] = coverage_remarks
            for remark in coverage_remarks:
                log.warning(
                    "FRAMES dialogue %s %s: %s",
                    remark["severity"], remark["code"], remark["message"],
                )
        log.info(
            "FRAMES dialogue coverage: %s placed of %s authored across %s frames",
            coverage["stages"][-1]["lines"], coverage["stages"][0]["lines"], len(frames),
        )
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

        # Scope stops being a claim and becomes a measurement.
        from storyatom.graph.adherence import (
            continuity_summary,
            format_adherence_lines,
            scope_adherence,
        )

        story = self.project.read_json(P.GRAPH_STORY) if self.project.exists(P.GRAPH_STORY) else {}
        policy = self.policy(story)
        scenes_doc = self.project.read_json(P.GRAPH_SCENES) if self.project.exists(P.GRAPH_SCENES) else {}
        adherence = scope_adherence(graph, policy, chronology=scenes_doc.get("chronology"))
        raw_frames = (
            self.project.read_json(P.GRAPH_FRAMES).get("frames") or []
            if self.project.exists(P.GRAPH_FRAMES)
            else []
        )
        continuity = continuity_summary(raw_frames)

        # Rhythm is independent of density: a run can sit inside every band and
        # still be a flat line, so measure it separately.
        from storyatom.graph.pacing import pacing_flags, pacing_profile

        beats_doc = self.project.read_json(P.GRAPH_BEATS) if self.project.exists(P.GRAPH_BEATS) else {}
        pacing = pacing_profile(scenes_doc.get("scenes") or [], beats_doc)
        pacing["flags"] = pacing_flags(pacing, policy.scope.key)
        graph["meta"]["scope_adherence"] = adherence
        graph["meta"]["continuity"] = continuity
        graph["meta"]["pacing"] = pacing
        # How many appearance states the cast carries, and how many of them name
        # the story moment that produces them. The bare count is not a quality
        # signal on its own — a run can raise it by inventing appearances the
        # story never shows — so `caused` is reported beside it.
        from storyatom.graph.cast_states import state_summary

        enriched = (
            self.project.read_json(P.GRAPH_ENTITIES).get("cast") or {}
            if self.project.exists(P.GRAPH_ENTITIES)
            else {}
        )
        graph["meta"]["cast_states"] = state_summary(enriched)
        # Page layout is a property of formats with a physical extent. The pages
        # phase stamps it per beat, so it is summarised from there rather than
        # from a separate pagination pass.
        page_layouts = [
            b["layout"]
            for v in (beats_doc.get("by_scene") or {}).values()
            for b in (v.get("beats") or [])
            if isinstance(b.get("layout"), dict) and b["layout"].get("page")
        ]
        if page_layouts:
            turns = [p for p in page_layouts if p.get("carries_turn")]
            graph["meta"]["layout"] = {
                "pages": len(page_layouts),
                "panels": sum(p.get("panels") or 0 for p in page_layouts),
                "spreads": sum(1 for p in page_layouts if (p.get("spans") or 1) > 1),
                "turns": len(turns),
                "turns_protected": sum(1 for p in turns if p.get("turn_protected")),
            }
        self.project.write_json(P.PROJECT_GRAPH, graph)
        self.project.write_json(P.STORY_ATOM, graph)
        self.project.update_status(
            scope_adherence=adherence,
            continuity=continuity,
            pacing=pacing,
            layout=graph["meta"].get("layout"),
        )

        report_lines = [
            f"# Story Atom Report — {self.project.project_id}",
            "",
            f"- Graph: `{P.PROJECT_GRAPH}`",
            f"- Story atom (plan alias): `{P.STORY_ATOM}`",
            f"- Wiki PDF: `{P.PROJECT_WIKI_PDF}`",
            f"- Usage: `{P.USAGE}`",
            f"- Stats: {json.dumps(stats)}",
            "",
            "Packaging is deterministic from phase artifacts; wiki uses no LLM.",
            "",
            *format_adherence_lines(adherence, continuity),
            "",
            "## Pacing",
            "",
            f"- Shape expected: {policy.scope.pacing_shape}",
            f"- Beats: {pacing.get('beats', 0)} · events/beat variance "
            f"{(pacing.get('events_per_beat') or {}).get('variance')} · pace variance "
            f"{(pacing.get('pace') or {}).get('variance')}",
            f"- Flat line: **{'yes' if pacing.get('flatline') else 'no'}**",
            *[f"  - `{f['code']}` ({f['severity']}): {f['message']}" for f in pacing.get("flags") or []],
            "",
            *format_usage_summary(usage_report),
        ]
        self.project.write_report(report_lines)
        return graph
