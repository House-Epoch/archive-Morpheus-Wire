"""O2 deterministic extract entrypoint — scenes, beats, dialogue, census."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pipeline.graph.extract.beats import extract_beats_for_scene
from pipeline.graph.extract.census import build_census
from pipeline.graph.extract.dialogue import extract_dialogue
from pipeline.graph.extract.scene_parser import parse_scenes


def det_extract_enabled() -> bool:
    """``MORPHEUSWIRE_DET_EXTRACT`` default OFF until claim-mode / Phase 1 wire."""
    raw = (os.getenv("MORPHEUSWIRE_DET_EXTRACT") or "0").strip().lower()
    return raw not in {"0", "false", "no", "off", ""}


def run_deterministic_extract(source_text: str) -> dict[str, Any]:
    """Run full O2 extract. Pure function of source text.

    Returns proposal JSON::

        {
          "scenes": [...],
          "beats": [...],
          "dialogue": [...],
          "candidates": [...],  # census
          "counts": {
            "scenes": N, "beats": N, "dialogue": N,
            "cast_candidates": N, "loc_candidates": N, "prop_candidates": N
          },
          "source_format": "screenplay|markdown|prose"
        }
    """
    text = source_text or ""
    scenes = parse_scenes(text)
    all_dialogue: list[dict[str, Any]] = []
    all_beats: list[dict[str, Any]] = []
    for scene in scenes:
        sid = str(scene.get("scene_id") or "")
        span = str(scene.get("source_span") or "")
        dlg = extract_dialogue(span, scene_id=sid)
        # Prefer absolute offsets when possible
        base = int(scene.get("char_start") or 0)
        for d in dlg:
            d["offset"] = base + int(d.get("offset") or 0)
        all_dialogue.extend(dlg)
        beats = extract_beats_for_scene(scene)
        all_beats.extend(beats)
        scene["beat_ids"] = [b["beat_id"] for b in beats]
        scene["dialogue_count"] = len(dlg)
        scene["beat_count"] = len(beats)

    # Also harvest dialogue from full text for census speakers missed in splits
    if not all_dialogue and text.strip():
        all_dialogue = extract_dialogue(text, scene_id="")

    candidates = build_census(
        scenes=scenes,
        dialogue=all_dialogue,
        full_text=text,
    )
    # Lucid-lines deterministic entity gate (noise cull + retype + ship/faction)
    gate_report: dict[str, Any] = {}
    try:
        from pipeline.graph.extract.entity_gate import gate_census_candidates

        gated = gate_census_candidates(text, candidates)
        candidates = list(gated.get("candidates") or candidates)
        gate_report = {
            "counts": gated.get("counts"),
            "decisions_n": len(gated.get("decisions") or []),
        }
    except Exception:  # noqa: BLE001
        gate_report = {"error": "entity_gate_failed"}

    source_format = "prose"
    if scenes:
        source_format = str(scenes[0].get("source_format") or "prose")

    cast_n = sum(1 for c in candidates if c.get("kind_guess") == "cast")
    loc_n = sum(1 for c in candidates if c.get("kind_guess") == "location")
    prop_n = sum(1 for c in candidates if c.get("kind_guess") == "prop")

    return {
        "scenes": scenes,
        "beats": all_beats,
        "dialogue": all_dialogue,
        "candidates": candidates,
        "gate": gate_report,
        "counts": {
            "scenes": len(scenes),
            "beats": len(all_beats),
            "dialogue": len(all_dialogue),
            "cast_candidates": cast_n,
            "loc_candidates": loc_n,
            "prop_candidates": prop_n,
            "candidates": len(candidates),
        },
        "source_format": source_format,
        "generator": "pipeline.graph.extract.o2",
    }


def write_extract_proposal(project_dir: Path, source_text: str) -> Path:
    """Write ``creative_output/det_extract_proposal.json`` (opt-in Phase 1 hook)."""
    proposal = run_deterministic_extract(source_text)
    out_dir = Path(project_dir) / "creative_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "det_extract_proposal.json"
    path.write_text(json.dumps(proposal, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def dialogue_inventory_count(source_text: str) -> int:
    """Count dialogue lines for strict inventory checks."""
    return len(extract_dialogue(source_text or ""))
