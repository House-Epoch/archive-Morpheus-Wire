"""30-Second Continuous Composite Prompt Compiler & Storyboard Pre-Vis.

Compiles Story Atom scene cuts, beats, and frames into continuous 30-second video generations
with:
- Explicit timestamp markers: [MM:SS-MM:SS]
- Scene actions and dialogue delivery
- Camera transitions (cut, whip-pan, slow dissolve, push-in, dolly)
- Tagged asset filenames inline: [loc_...png] [cast_...tag-name.png]
- Active reference image budgeting (pruned to only assets active in that 30s window)
- Model stack enforcement:
  * Video: Seed Dance 2.5 (seedance_2_5) @ 480p standard bitrate (fallback: Grok xAI Imagine)
  * Cast: ChatGPT Image 2.5 Flare (fallback: Nano Banana 2.1)
  * Comics: ChatGPT Sunburst (2:3 or 3:4)
  * Props / World: Z-Image / Soul 2
"""
from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

from pipeline.media.higgsfield_routes import HIGGSFIELD_MEDIA_ROUTES

LOGGER = logging.getLogger("morpheuswire-composite")

CAST_LABEL_SUFFIX = ", top right corner, black text, written in apostrophes, '{name}', with white background label"


def format_timestamp(seconds: float) -> str:
    """Format seconds to MM:SS string."""
    s = max(0.0, float(seconds))
    m = int(s // 60)
    rem = int(s % 60)
    return f"{m:02d}:{rem:02d}"


def format_cast_prompt_label(name: str) -> str:
    """Mandatory name-tagging prompt suffix for generated cast reference sheets."""
    clean_name = str(name or "").strip()
    return CAST_LABEL_SUFFIX.format(name=clean_name)


def build_blocking_shot(
    scene_summary: str,
    characters: list[str] | list[dict[str, Any]],
    location: str,
    props: list[str] | None = None,
    aspect_ratio: str = "16:9",
) -> dict[str, Any]:
    """Generate a cheap pre-vis blocking still image prompt for user alignment."""
    char_names: list[str] = []
    for c in characters:
        if isinstance(c, dict):
            char_names.append(c.get("name") or c.get("cid") or "Unknown")
        else:
            char_names.append(str(c))

    chars_str = ", ".join(char_names) if char_names else "Subjects"
    props_str = f", featuring props: {', '.join(props)}" if props else ""

    prompt = (
        f"Cinematic blocking pre-visualization still frame. Staging and spatial positioning: "
        f"{chars_str} at {location or 'Location'}{props_str}. "
        f"Scene action: {scene_summary}. Wide composition, neutral lighting, storyboard pre-vis."
    )

    return {
        "kind": "storyboard_blocking",
        "prompt": prompt,
        "aspect_ratio": aspect_ratio,
        "characters": char_names,
        "location": location,
        "props": props or [],
    }


def compile_30s_composite_prompts(
    project_dir: Path | str,
    *,
    target_block_sec: float = 30.0,
    scenes: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Aggregate project beats/shots into continuous 30-second generations.

    Each 30-second block specifies:
    - [00:00-00:08] SCENE: ... TRANSITION: ... [filename.png]
    - Pruned reference image set containing only the assets active in that 30s window.
    - Model selection according to the locked hierarchy.
    """
    root = Path(project_dir)

    # Hydrate scenes and visual references
    onboarding_path = root / "source_files" / "onboarding_config.json"
    onboarding: dict[str, Any] = {}
    if onboarding_path.is_file():
        try:
            onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
        except Exception:
            onboarding = {}

    refs = onboarding.get("visualReferences") or []
    ref_by_id: dict[str, dict[str, Any]] = {}
    for r in refs:
        if isinstance(r, dict):
            cid = r.get("target_node_id") or r.get("id")
            if cid:
                ref_by_id[cid] = r
            if r.get("name"):
                ref_by_id[r["name"].lower()] = r

    # Check if master audio A1 blocks exist
    master_audio = onboarding.get("masterAudio") or {}
    audio_blocks = master_audio.get("blocks") or []

    # If scenes not provided, extract from Story Atom graph or create synthetic beats
    cut_items: list[dict[str, Any]] = []
    if scenes:
        cut_items = scenes
    else:
        # Load from story graph
        try:
            from pipeline.storyatom.graph_handle import open_story_atom_graph

            sa = open_story_atom_graph(root)
            for pic in sa.pictures():
                cid = pic.get("cid") or "frame"
                fields = pic.get("fields") or {}
                dur = float(fields.get("duration_sec") or fields.get("duration") or 3.0)
                cut_items.append(
                    {
                        "cid": cid,
                        "title": fields.get("title") or cid,
                        "summary": fields.get("prompt") or fields.get("description") or fields.get("action") or "",
                        "duration_sec": dur,
                        "transition": fields.get("transition") or "cut",
                        "location": fields.get("location") or "",
                        "cast": fields.get("cast") or [],
                        "props": fields.get("props") or [],
                        "dialogue": fields.get("dialogue") or "",
                    }
                )
        except Exception:
            LOGGER.debug("Could not read story atom pictures, checking audio blocks or default pacing.")

    if not cut_items and audio_blocks:
        # Use audio blocks directly
        for block in audio_blocks:
            for c in block.get("cuts") or []:
                cut_items.append(
                    {
                        "cid": f"cut_{c.get('cut_index', 1)}",
                        "title": f"Beat Cut {c.get('cut_index', 1)}",
                        "summary": "Dynamic musical performance matching song tempo and rhythm.",
                        "duration_sec": c.get("duration_sec", 4.0),
                        "transition": "hard cut on beat",
                        "location": "Main Stage",
                        "cast": [],
                        "props": [],
                    }
                )

    if not cut_items:
        # Minimal default sequence
        cut_items = [
            {
                "cid": "beat_01",
                "title": "Establishing",
                "summary": "Wide panoramic shot establishing the environment and setting.",
                "duration_sec": 8.0,
                "transition": "slow push-in",
                "location": "Exterior",
                "cast": [],
                "props": [],
            },
            {
                "cid": "beat_02",
                "title": "Encounter",
                "summary": "Lead character steps into frame, glancing around cautiously.",
                "duration_sec": 10.0,
                "transition": "cut to medium close-up",
                "location": "Exterior",
                "cast": [],
                "props": [],
            },
            {
                "cid": "beat_03",
                "title": "Climax Turn",
                "summary": "A sudden discovery triggers high action, camera tracking rapidly.",
                "duration_sec": 12.0,
                "transition": "whip pan to reveal",
                "location": "Exterior",
                "cast": [],
                "props": [],
            },
        ]

    # Partition cut items into 30s continuous blocks
    composite_blocks: list[dict[str, Any]] = []
    current_block_items: list[dict[str, Any]] = []
    current_block_dur = 0.0
    block_number = 1

    for item in cut_items:
        dur = float(item.get("duration_sec") or 3.0)
        if current_block_dur + dur > target_block_sec + 2.0 and current_block_items:
            # Finalize current block
            composite_blocks.append(
                _build_composite_block(
                    block_number,
                    current_block_items,
                    current_block_dur,
                    ref_by_id,
                    root,
                )
            )
            block_number += 1
            current_block_items = [item]
            current_block_dur = dur
        else:
            current_block_items.append(item)
            current_block_dur += dur

    if current_block_items:
        composite_blocks.append(
            _build_composite_block(
                block_number,
                current_block_items,
                current_block_dur,
                ref_by_id,
                root,
            )
        )

    return composite_blocks


def _build_composite_block(
    block_idx: int,
    items: list[dict[str, Any]],
    total_dur: float,
    ref_by_id: dict[str, dict[str, Any]],
    project_root: Path,
) -> dict[str, Any]:
    """Compile lines, timestamped prose, filename tags, and pruned reference attachments."""
    prompt_lines: list[str] = [
        f"Continuous 30-second multi-scene sequence (Block {block_idx:03d}):"
    ]

    cursor_sec = 0.0
    active_refs: list[str] = []
    seen_refs: set[str] = set()

    for item in items:
        dur = float(item.get("duration_sec") or 3.0)
        t_start = cursor_sec
        t_end = cursor_sec + dur
        cursor_sec = t_end

        t_str = f"[{format_timestamp(t_start)}-{format_timestamp(t_end)}]"
        trans = item.get("transition") or "cut"
        action = item.get("summary") or item.get("title") or "Action unfolds."
        dlg = item.get("dialogue")

        # Gather referenced ingredient files
        ingredient_tags: list[str] = []

        # Location
        loc_name = str(item.get("location") or "")
        if loc_name:
            loc_ref = ref_by_id.get(loc_name.lower())
            if loc_ref:
                tag = f"[{loc_ref['filename']}]"
                ingredient_tags.append(tag)
                p = loc_ref.get("path")
                if p and p not in seen_refs:
                    seen_refs.add(p)
                    active_refs.append(p)

        # Cast
        for c in item.get("cast") or []:
            c_name = (c.get("name") if isinstance(c, dict) else str(c)).lower()
            c_ref = ref_by_id.get(c_name)
            if c_ref:
                # Use labeledPath if available
                used_file = Path(c_ref.get("labeledPath") or c_ref["path"]).name
                ingredient_tags.append(f"[{used_file}]")
                p = c_ref.get("labeledPath") or c_ref.get("path")
                if p and p not in seen_refs:
                    seen_refs.add(p)
                    active_refs.append(p)

        # Props
        for prop in item.get("props") or []:
            p_name = str(prop).lower()
            p_ref = ref_by_id.get(p_name)
            if p_ref:
                ingredient_tags.append(f"[{p_ref['filename']}]")
                p = p_ref.get("path")
                if p and p not in seen_refs:
                    seen_refs.add(p)
                    active_refs.append(p)

        ingredients_clause = f" {' '.join(ingredient_tags)}" if ingredient_tags else ""
        dialogue_clause = f" (Dialogue: '{dlg}')" if dlg else ""
        prompt_lines.append(
            f"{t_str} SCENE: {action}{dialogue_clause} TRANSITION: {trans}.{ingredients_clause}"
        )

    full_composite_prompt = "\n".join(prompt_lines)

    return {
        "block_id": f"comp_{block_idx:03d}",
        "duration_sec": round(total_dur, 2),
        "cut_count": len(items),
        "composite_prompt": full_composite_prompt,
        "reference_files": active_refs,
        "model": "seedance_2_5",
        "model_fallback": HIGGSFIELD_MEDIA_ROUTES["video"]["fallback"],
        "resolution": "480p",
        "bitrate_mode": "standard",
    }


__all__ = [
    "CAST_LABEL_SUFFIX",
    "build_blocking_shot",
    "compile_30s_composite_prompts",
    "format_cast_prompt_label",
    "format_timestamp",
]
