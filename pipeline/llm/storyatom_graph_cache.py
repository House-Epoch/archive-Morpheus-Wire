"""Story Atom Graph Cache and Context Delivery.

Points to existing Story Atom operations to cache the full output graph for
conversation, inquiry, and editing of the graph per call:
  - Scoped graph reads via `pipeline.storyatom.v15_graph.story_atom_graph_read_scope`
  - Reusable operational handles via `pipeline.storyatom.graph_handle.open_story_atom_graph`
  - Safe graph edits with kept backups and redraw impact prediction via `pipeline.storyatom.agent_edit.edit_node`
  - Presentation document and package loading via `pipeline.storyatom.presentation`
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from pipeline.storyatom.agent_edit import (
    EditImpact,
    edit_impact,
    edit_node,
    find_nodes,
    is_story_atom_project,
)
from pipeline.storyatom.graph_handle import (
    PictureUnit,
    StoryAtomGraph,
    open_story_atom_graph,
)
from pipeline.storyatom.v15_graph import (
    find_sandbox_dir,
    story_atom_graph_read_scope,
)

logger = logging.getLogger("morpheus.llm.storyatom_graph_cache")


class StoryAtomGraphCacheManager:
    """Manages cached Story Atom output graph context, inquiries, and edits per call."""

    def __init__(self, default_max_chars: int = 12000):
        self.default_max_chars = default_max_chars

    def is_available(self, project_dir: Path | str) -> bool:
        """True if the project contains a readable Story Atom sandbox or is a sandbox directory."""
        p = Path(project_dir).resolve()
        if (p / "graph" / "project_graph.json").is_file():
            return True
        return is_story_atom_project(p)

    def get_graph(self, project_dir: Path | str) -> Optional[StoryAtomGraph]:
        """Retrieve the cached or opened Story Atom graph handle within a read scope."""
        p = Path(project_dir).resolve()
        if not self.is_available(p):
            return None
        with story_atom_graph_read_scope():
            if (p / "graph" / "project_graph.json").is_file():
                from pipeline.storyatom.graph_handle import _resolve_style
                from pipeline.storyatom.production_state import load_production_state
                from pipeline.storyatom.v15_graph import load_project_graph
                graph = load_project_graph(p) or {"nodes": []}
                production = load_production_state(p.parent)
                style, prefix = _resolve_style(p.parent, production)
                return StoryAtomGraph(
                    project_dir=p.parent,
                    sandbox_dir=p,
                    graph=graph,
                    production=production,
                    media_style=style,
                    media_style_prefix=prefix,
                )
            return open_story_atom_graph(p)

    def get_graph_cache_key(self, project_dir: Path | str) -> str:
        """Return a deterministic cache key per call reflecting the project and graph revision."""
        p = Path(project_dir).resolve()
        sa = self.get_graph(p)
        if not sa:
            return f"storyatom-graph:{p.name}:empty"
        try:
            revision = sa.authoring_hash("outline")
        except Exception:
            revision = "unhashed"
        return f"storyatom-graph:{p.name}:{revision[:16]}"

    def build_graph_snapshot(
        self,
        project_dir: Path | str,
        max_chars: Optional[int] = None,
        include_dialogue: bool = True,
        include_frames: bool = True,
    ) -> Dict[str, Any]:
        """Extract a structured summary of the full output graph."""
        p = Path(project_dir).resolve()
        sa = self.get_graph(p)
        if not sa:
            return {
                "project_name": p.name,
                "available": False,
                "counts": {},
                "cast": [],
                "locations": [],
                "props": [],
                "scenes": [],
                "moments": [],
                "dialogue": [],
                "frames": [],
                "revision": "",
            }

        counts = sa.counts()
        revision = ""
        try:
            revision = sa.authoring_hash("outline")
        except Exception:
            pass

        # Characters with wardrobe and physiology
        cast_items: List[Dict[str, Any]] = []
        for c in sa.cast():
            cid = c.get("cid", "")
            base_age = sa.base_age_for_cast(cid) or {}
            cast_items.append({
                "cid": cid,
                "name": c.get("name", ""),
                "description": c.get("description", ""),
                "appearance": base_age.get("appearance", c.get("appearance", "")),
                "clothing": c.get("wardrobe", c.get("clothing", "")),
            })

        # Locations
        loc_items: List[Dict[str, Any]] = []
        for loc in sa.locations():
            loc_items.append({
                "cid": loc.get("cid", ""),
                "name": loc.get("name", ""),
                "description": loc.get("description", ""),
            })

        # Props
        prop_items: List[Dict[str, Any]] = []
        for prop in sa.props():
            prop_items.append({
                "cid": prop.get("cid", ""),
                "name": prop.get("name", ""),
                "description": prop.get("description", ""),
            })

        # Scenes & Beats
        scenes: List[Dict[str, Any]] = []
        for sc in sa.scenes():
            scenes.append({
                "cid": sc.get("cid", ""),
                "name": sc.get("name", ""),
                "description": sc.get("description", ""),
                "setting": sc.get("setting", ""),
            })

        # Dialogue
        dialogue_items: List[Dict[str, Any]] = []
        if include_dialogue:
            for dlg in sa.dialogue()[:50]:
                dialogue_items.append({
                    "cid": dlg.get("cid", ""),
                    "speaker": dlg.get("speaker", dlg.get("character", "")),
                    "line": dlg.get("line", dlg.get("text", "")),
                    "delivery": dlg.get("delivery", dlg.get("performance", "")),
                })

        # Frames/Visual Units
        frame_items: List[Dict[str, Any]] = []
        if include_frames:
            for pic in sa.pictures()[:40]:
                prompt_text = pic.image_prompt or pic.video_prompt or ""
                frame_items.append({
                    "cid": pic.cid,
                    "kind": pic.kind,
                    "prompt": prompt_text[:160] if prompt_text else "",
                    "has_image": sa.image_available(pic.cid),
                    "has_video": sa.video_available(pic.cid),
                })

        return {
            "project_name": p.name,
            "available": True,
            "revision": revision,
            "counts": counts,
            "cast": cast_items,
            "locations": loc_items,
            "props": prop_items,
            "scenes": scenes,
            "dialogue": dialogue_items,
            "frames": frame_items,
        }

    def format_context_prompt(
        self,
        project_dir: Path | str,
        max_chars: Optional[int] = None,
    ) -> str:
        """Format the cached graph snapshot into a context block for LLM prompts."""
        snap = self.build_graph_snapshot(project_dir, max_chars=max_chars)
        if not snap.get("available"):
            return ""

        limit = max_chars or self.default_max_chars
        cache_key = self.get_graph_cache_key(project_dir)

        lines: List[str] = [
            f"[STORY ATOM GRAPH CACHE CONTEXT | Key: {cache_key}]",
            f"Project: {snap.get('project_name')} (Revision: {snap.get('revision', 'current')[:16]})",
            f"Counts: {json.dumps(snap.get('counts', {}))}",
        ]

        if snap.get("cast"):
            lines.append("\n### Characters (Cast):")
            for c in snap["cast"]:
                desc = f": {c['description']}" if c.get("description") else ""
                lines.append(f"- **{c['name']}** (`{c['cid']}`){desc}")
                if c.get("appearance"):
                    lines.append(f"  Appearance: {c['appearance']}")
                if c.get("clothing"):
                    lines.append(f"  Clothing/Wardrobe: {c['clothing']}")

        if snap.get("locations"):
            lines.append("\n### Locations:")
            for loc in snap["locations"]:
                desc = f": {loc['description']}" if loc.get("description") else ""
                lines.append(f"- **{loc['name']}** (`{loc['cid']}`){desc}")

        if snap.get("props"):
            lines.append("\n### Key Props:")
            for p in snap["props"]:
                lines.append(f"- **{p['name']}** (`{p['cid']}`)")

        if snap.get("scenes"):
            lines.append("\n### Narrative Scenes:")
            for sc in snap["scenes"]:
                lines.append(f"- **{sc['name']}** (`{sc['cid']}`)")
                if sc.get("description"):
                    lines.append(f"  {sc['description']}")

        if snap.get("dialogue"):
            lines.append("\n### Key Dialogue Excerpts:")
            for d in snap["dialogue"][:15]:
                spk = d.get("speaker") or "Unknown"
                delivery = f" ({d['delivery']})" if d.get("delivery") else ""
                lines.append(f"- {spk}{delivery}: \"{d.get('line')}\" (`{d['cid']}`)")

        if snap.get("frames"):
            lines.append("\n### Storyboard Frames & Media Status:")
            for f in snap["frames"][:20]:
                status = "rendered" if f.get("has_image") else "pending"
                lines.append(f"- `{f['cid']}` [{status}]: {f.get('prompt', '')[:100]}")

        lines.append(
            "\n[Instructions: You have full context awareness of this Story Atom graph. "
            "Use node CIDs (cast_*, loc_*, scene_*, frame_*) when citing or modifying narrative elements.]"
        )

        full_text = "\n".join(lines)
        if len(full_text) > limit:
            full_text = full_text[:limit] + "\n...[Story Atom graph context truncated for token limit]"
        return full_text

    def inquire(
        self,
        project_dir: Path | str,
        query_type: str,
        query_text: str = "",
        **kwargs: Any,
    ) -> Any:
        """Inquire against the cached output graph without disk re-parsing."""
        p = Path(project_dir).resolve()
        sa = self.get_graph(p)
        if not sa:
            return {"error": "Story Atom graph not available."}

        qt = query_type.lower().strip()
        if qt in ("resolve_reference", "search"):
            kind = kwargs.get("kind")
            matches = find_nodes(p, query_text, kind=kind)
            return [m.to_dict() for m in matches]

        if qt == "node":
            cid = query_text or kwargs.get("cid", "")
            return sa.node(cid)

        if qt == "cast":
            return sa.cast()

        if qt == "locations":
            return sa.locations()

        if qt == "scenes":
            return sa.scenes()

        if qt == "beats":
            return sa.beats()

        if qt == "dialogue":
            return sa.dialogue()

        if qt == "frames" or qt == "pictures":
            return [{"cid": pic.cid, "kind": pic.kind, "prompt": pic.image_prompt or pic.video_prompt or ""} for pic in sa.pictures()]

        if qt == "script":
            return sa.script_markdown()

        if qt == "contact_tree":
            entity_id = query_text or kwargs.get("entity_id", "")
            impact = edit_impact(sa, entity_id)
            return impact.to_dict()

        if qt == "counts":
            return sa.counts()

        return {"error": f"Unknown inquiry query_type: '{query_type}'"}

    def edit_node(
        self,
        project_dir: Path | str,
        cid: str,
        updates: Dict[str, Any],
        reason: str = "",
    ) -> Dict[str, Any]:
        """Apply an authored edit to one node in the graph, with backup and impact calculation."""
        p = Path(project_dir).resolve()
        old_key = self.get_graph_cache_key(p)
        try:
            res = edit_node(p, cid, updates, reason=reason)
            new_key = self.get_graph_cache_key(p)
            return {
                "ok": True,
                "cid": cid,
                "type": res.get("type"),
                "previous": res.get("previous"),
                "now": res.get("now"),
                "impact": res.get("impact"),
                "reason": reason,
                "previous_cache_key": old_key,
                "new_cache_key": new_key,
            }
        except Exception as exc:
            logger.exception("Failed to edit Story Atom node %s", cid)
            return {
                "ok": False,
                "cid": cid,
                "error": str(exc),
                "cache_key": old_key,
            }

    def prepare_call_context(
        self,
        project_dir: Path | str,
        prompt: str,
        system_instruction: str = "",
        max_chars: Optional[int] = None,
    ) -> Tuple[str, str, str]:
        """Prepare prompt, system instruction, and cache_key with cached graph context injected."""
        cache_key = self.get_graph_cache_key(project_dir)
        graph_context = self.format_context_prompt(project_dir, max_chars=max_chars)

        full_system = system_instruction
        if graph_context:
            if full_system:
                full_system = f"{graph_context}\n\n{full_system}"
            else:
                full_system = graph_context

        return prompt, full_system, cache_key


_global_graph_cache: Optional[StoryAtomGraphCacheManager] = None


def get_storyatom_graph_cache() -> StoryAtomGraphCacheManager:
    global _global_graph_cache
    if _global_graph_cache is None:
        _global_graph_cache = StoryAtomGraphCacheManager()
    return _global_graph_cache
