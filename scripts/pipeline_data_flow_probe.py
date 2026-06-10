#!/usr/bin/env python3
"""Mechanically record the data that lands when the pipeline's core runs.

This is a *data-flow recorder*, not a generation run. It drives ONLY the
API-free mechanical core of the pipeline — the same chain the live pipeline
smoke test exercises before it makes any image/video calls:

    build graph  ->  GraphStore.save  ->  materialize_all  ->  assemble_all_prompts

No Replicate, no xAI, no Supabase, no network. The seed is the canonical
``build_live_smoke_graph`` fixture from ``tests/test_pipeline_smoke_e2e.py`` so
the recording reflects a real, maintained pipeline input rather than an ad-hoc
graph invented here.

What it records:
  - LANDING MAP — every file the core writes to the project tree, with byte
    size, the function/phase that produced it, and a fully-flattened inventory
    of every leaf field path + JSON type + a truncated sample value.
  - SCHEMA SURFACE — every field declared on the graph node models, split into
    active vs. deprecated (``Field(exclude=True)``) so the report can quantify
    how much of the declared schema each artifact actually carries.

Outputs (default ``docs/data_flow/``):
  - landing_manifest.json   machine-readable: artifacts -> fields[]
  - field_inventory.csv     one row per (artifact, field_path, type, sample)
  - schema_surface.json     per-model active/deprecated field catalog
  - MECHANICAL_RECORDING.md  generated tables (do not hand-edit)
  - sample_run/             the actual project tree that landed (the evidence)

Re-run after any change to the materializer, prompt assembler, or graph schema:

    python3 scripts/pipeline_data_flow_probe.py
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import shutil
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

_APP_ROOT = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from pipeline.graph.materializer import materialize_all
from pipeline.graph.prompt_assembler import assemble_all_prompts
from pipeline.graph.store import GraphStore

# The canonical, maintained local fixture. Importing the test module is cheap
# and side-effect-light (it only loads .env defaults, which are absent here);
# it does NOT trigger the live smoke, which is gated behind an env flag.
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph

# Graph node models — introspected for the schema-surface catalog.
from pipeline.graph import schema as _schema
from pipeline.graph import schema_support as _schema_support
from pipeline.graph.field_provenance import FieldProvenance


_SAMPLE_LIMIT = 160


# ─── Producer / phase classification ─────────────────────────────────────────
# Maps a landed artifact (by its path shape) to the function that wrote it and
# the pipeline phase that owns that write. Sourced from a read of
# pipeline/graph/materializer.py and pipeline/graph/prompt_assembler/core.py.

def classify_artifact(rel: str) -> dict[str, str]:
    parts = rel.split("/")
    head = parts[0]

    if head == "source_files":
        return _c("seed / onboarding input", "Phase 0–1 (inputs)", "input",
                  "Operator-supplied source material + onboarding config")
    if rel == "graph/narrative_graph.json":
        return _c("GraphStore.save", "Phase 1–3 (graph build)", "graph",
                  "Canonical NarrativeGraph — the pipeline source of truth")
    if head == "graph" and "cast_bible" in parts:
        return _c("ReferenceImageCollector.build_cast_bible", "Phase 3 (prompt assembly)", "bible",
                  "Cast/location appearance bible snapshot (versioned)")
    if rel == "project_manifest.json":
        return _c("materialize_manifest", "Phase 3 (materialize)", "node_export",
                  "Master manifest — frames[], cast[], locations[], props[], castBible")
    if rel == "dialogue.json":
        return _c("materialize_dialogue", "Phase 3 (materialize)", "node_export",
                  "Flat dialogue ledger with timing + video-extension metadata")
    if rel == "logs/scene_coordinator/visual_analysis.json":
        return _c("materialize_visual_analysis", "Phase 3 (materialize)", "node_export",
                  "Visual direction + entity generation-priority order")
    if rel == "logs/continuity_contacts.jsonl":
        return _c("observability.continuity_report.record_contact", "Phase 3–6 (observability)", "observability",
                  "Default-on continuity contact-point ledger (engine/llm/fallback/mechanical)")
    if len(parts) == 2 and head in {"cast", "locations", "props"} and rel.endswith(".json"):
        return _c(f"materialize_{_singular(head)}_profiles", "Phase 3 (materialize)", "node_export",
                  f"Per-{_singular(head)} flat profile (graph node export)")
    if parts[:2] == ["frames", "prompts"]:
        return _c("assemble_image_prompt", "Phase 5 handoff (frame gen)", "frame_prompt",
                  "Frame image-generation prompt packet")
    if parts[:2] == ["video", "prompts"]:
        return _c("assemble_video_prompt", "Phase 6 handoff (video gen)", "video_prompt",
                  "Frame video-generation prompt packet")
    if parts[:2] == ["cast", "prompts"]:
        return _c("assemble_composite_prompt", "Phase 4 handoff (reference gen)", "reference_prompt",
                  "Cast composite reference prompt")
    if parts[:2] == ["locations", "prompts"]:
        return _c("assemble_location_prompt", "Phase 4 handoff (reference gen)", "reference_prompt",
                  "Location reference prompt")
    if parts[:2] == ["props", "prompts"]:
        return _c("assemble_prop_prompt", "Phase 4 handoff (reference gen)", "reference_prompt",
                  "Prop reference prompt")
    return _c("unknown", "unclassified", "other", "")


def _c(producer: str, phase: str, layer: str, role: str) -> dict[str, str]:
    return {"producer": producer, "phase": phase, "layer": layer, "role": role}


def _singular(head: str) -> str:
    return {"cast": "cast", "locations": "location", "props": "prop"}[head]


# ─── JSON field flattening ───────────────────────────────────────────────────

def json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def sample_value(value: Any, limit: int = _SAMPLE_LIMIT) -> str:
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False, default=str)
    else:
        text = str(value)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def flatten(obj: Any, prefix: str = "") -> Iterator[tuple[str, str, str]]:
    """Yield (dotted_path, json_type, sample) for every leaf + container marker.

    Arrays are recorded both as a ``path[]`` marker (with element count) and by
    recursing into the first element, so object-arrays expose their inner schema
    (e.g. ``frames[].castIds[]``) exactly once.
    """
    if isinstance(obj, dict):
        if not obj:
            yield (prefix, "object", "{}")
            return
        for key, val in obj.items():
            child = f"{prefix}.{key}" if prefix else key
            yield from flatten(val, child)
    elif isinstance(obj, list):
        marker = f"{prefix}[]"
        if not obj:
            yield (marker, "array", "[]")
            return
        yield (marker, "array", f"[{len(obj)} item(s)] e.g. {sample_value(obj[0])}")
        yield from flatten(obj[0], marker)
    else:
        yield (prefix, json_type(obj), sample_value(obj))


def field_inventory(obj: Any) -> list[dict[str, str]]:
    seen: dict[str, dict[str, str]] = {}
    for path, jtype, sample in flatten(obj):
        if path and path not in seen:
            seen[path] = {"path": path, "type": jtype, "sample": sample}
    return list(seen.values())


# ─── Schema-surface introspection ────────────────────────────────────────────

_SCHEMA_GROUPS: dict[str, list[str]] = {
    "Project / World": ["ProjectNode", "WorldContext", "VisualDirection"],
    "Cast": ["CastNode", "CastIdentity", "CastVoice", "CastStateVariant", "CastAgeVariant"],
    "Location": ["LocationNode", "SubLocationNode", "Floorplan",
                 "LocationDirectionVariant", "LandmarkRecord"],
    "Prop": ["PropNode", "PropStateVariant"],
    "Beat / Frame": ["BeatNode", "FrameNode", "FrameCastVisible", "FramePropVisible",
                     "FrameDialogueTurn", "FrameDialogueEnvironment", "FrameSceneIntent",
                     "FrameSensitivityHints", "FrameQCReport"],
    "Prompt packets": ["CastPromptNode", "LocationPromptNode", "PropPromptNode",
                       "FramePromptNode", "VideoPromptNode", "BeatPromptNode"],
    "Provenance": ["Provenance", "FieldProvenance"],
}


def _resolve_model(name: str) -> Any | None:
    for module in (_schema, _schema_support):
        model = getattr(module, name, None)
        if model is not None:
            return model
    if name == "FieldProvenance":
        return FieldProvenance
    return None


def _annotation_str(field_info: Any) -> str:
    annotation = getattr(field_info, "annotation", None)
    text = getattr(annotation, "__name__", None) or str(annotation)
    return text.replace("typing.", "").replace("pipeline.graph.", "")


def schema_surface() -> dict[str, Any]:
    groups: dict[str, Any] = {}
    totals = Counter()
    for group, model_names in _SCHEMA_GROUPS.items():
        models: dict[str, Any] = {}
        for name in model_names:
            model = _resolve_model(name)
            if model is None or not hasattr(model, "model_fields"):
                continue
            fields = []
            for field_name, info in model.model_fields.items():
                if field_name == "field_provenance":
                    continue
                excluded = bool(getattr(info, "exclude", False))
                fields.append({
                    "name": field_name,
                    "type": _annotation_str(info),
                    "required": info.is_required(),
                    "deprecated": excluded,
                })
            active = sum(1 for f in fields if not f["deprecated"])
            deprecated = sum(1 for f in fields if f["deprecated"])
            models[name] = {
                "fields": fields,
                "active_count": active,
                "deprecated_count": deprecated,
                "total_count": len(fields),
            }
            totals["active"] += active
            totals["deprecated"] += deprecated
            totals["total"] += len(fields)
        groups[group] = models
    return {"groups": groups, "totals": dict(totals)}


# ─── Recording ───────────────────────────────────────────────────────────────

def run_core(work_dir: Path) -> dict[str, Any]:
    """Drive the API-free mechanical core and return the runtime counts."""
    graph = build_live_smoke_graph(work_dir)
    store = GraphStore(work_dir)
    store.save(graph)
    graph = store.load()
    materialize_counts = materialize_all(graph, work_dir)
    graph = store.load()
    prompt_counts = assemble_all_prompts(graph, work_dir)
    return {
        "seed": "tests.test_pipeline_smoke_e2e.build_live_smoke_graph",
        "project_id": getattr(graph.project, "project_id", ""),
        "graph_counts": {
            "cast": len(graph.cast),
            "locations": len(graph.locations),
            "props": len(graph.props),
            "beats": len(graph.beats),
            "frames": len(graph.frames),
            "dialogue": len(graph.dialogue_order),
        },
        "materialize_counts": materialize_counts,
        "prompt_counts": prompt_counts,
    }


def record_landing(work_dir: Path) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    for path in sorted(work_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(work_dir).as_posix()
        size = path.stat().st_size
        classification = classify_artifact(rel)
        record: dict[str, Any] = {
            "path": rel,
            "bytes": size,
            **classification,
        }
        if path.suffix == ".json":
            try:
                obj = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                obj = None
            if obj is not None:
                fields = field_inventory(obj)
                record["top_level_keys"] = sorted(obj.keys()) if isinstance(obj, dict) else []
                record["field_count"] = len(fields)
                record["fields"] = fields
        else:
            record["top_level_keys"] = []
            record["field_count"] = 0
            record["fields"] = []
        artifacts.append(record)
    return artifacts


# ─── Directional engine recording (opt-in, mechanical) ──────────────────────
# The directional engine is a deterministic geometry solver: location.floorplan
# + frame.scene_intent -> camera_facing + per-entity screen blocking, a top-down
# / camera blocking render, and a continuity-contact ledger. The smoke seed
# carries neither floorplan nor scene_intent, so the engine no-ops there. This
# builds a minimal floorplan'd 2-cast scene (a master + two over-the-shoulder
# shots) so the engine actually solves and we can record what it lands. Needs
# Node.js for the solve; cairosvg renders the PNG fallback.

_DIR_LOC = "loc_teahouse"
_DIR_VARIANT_COLORS = {"north": (200, 30, 30), "east": (30, 200, 30),
                       "west": (30, 30, 200), "south": (200, 200, 30)}


def directional_available() -> bool:
    try:
        from pipeline.directional import DirectionalProvider
        DirectionalProvider().ping()
        return True
    except Exception:  # noqa: bare-except-ok - any failure means "engine unavailable"
        return False


def _build_directional_graph() -> Any:
    from pipeline.graph.schema import (
        BeatNode, CastNode, FrameNode, LocationNode, NarrativeGraph, ProjectNode, Provenance,
    )
    from pipeline.graph.schema_support import (
        CameraIntent, EntityPlacement, Floorplan, FloorplanObject, FloorplanWall,
        FrameCastVisible, FrameSceneIntent,
    )
    prov = Provenance(source_prose_chunk="directional probe", generated_by="pipeline_data_flow_probe")
    floorplan = Floorplan(
        grid_width=8.0, grid_depth=8.0,
        walls=[FloorplanWall(side=s, desc=f"{s} wall") for s in ("north", "south", "east", "west")],
        objects=[FloorplanObject(object_id="prop_table", desc="a low tea table", x=0.0, z=0.0, landmark=True)],
    )

    def placements() -> list:
        return [
            EntityPlacement(entity_id="cast_nova", x=-0.4, z=0.0, facing="cast_kenji", looking_at="cast_kenji"),
            EntityPlacement(entity_id="cast_kenji", x=0.4, z=0.0, facing="cast_nova", looking_at="cast_nova"),
        ]

    def frame(fid: str, seq: int, cam: Any) -> Any:
        return FrameNode(
            frame_id=fid, scene_id="beat_1", parent_beat_id="beat_1", sequence_index=seq,
            location_id=_DIR_LOC, shot_description=f"{fid} tea-house shot",
            cast_ids=["cast_nova", "cast_kenji"],
            # Authored blocking left EMPTY so any populated value is engine-sourced.
            cast_visible=[
                FrameCastVisible(cast_id="cast_nova", state="base", active_state_tag="base"),
                FrameCastVisible(cast_id="cast_kenji", state="base", active_state_tag="base"),
            ],
            camera_facing="",  # left empty -> only the engine can populate it
            scene_intent=FrameSceneIntent(placements=placements(), camera=cam), provenance=prov,
        )

    return NarrativeGraph(
        project=ProjectNode(project_id="directional_probe", title="Directional Probe"),
        beats={"beat_1": BeatNode(beat_id="beat_1", provenance=prov)},
        cast={
            "cast_nova": CastNode(cast_id="cast_nova", name="Nova", provenance=prov),
            "cast_kenji": CastNode(cast_id="cast_kenji", name="Kenji", provenance=prov),
        },
        locations={_DIR_LOC: LocationNode(location_id=_DIR_LOC, name="Tea House",
                                          floorplan=floorplan, provenance=prov)},
        frames={
            # Authored in AGENT space (+z = north; directional_bridge._to_world_z
            # flips into engine space): the master camera sits SOUTH of the
            # table (z=-0.9) and faces north across it.
            "f_001": frame("f_001", 0, CameraIntent(mode="global", x=0.0, z=-0.9, facing="north")),
            "f_002": frame("f_002", 1, CameraIntent(mode="focus", on="cast_nova", ots="cast_kenji")),
            "f_003": frame("f_003", 2, CameraIntent(mode="focus", on="cast_kenji", ots="cast_nova")),
        },
        frame_order=["f_001", "f_002", "f_003"],
    )


def run_directional(out_dir: Path) -> dict[str, Any]:
    """Drive the directional engine on a floorplan'd scene; record what lands."""
    from PIL import Image
    from pipeline.graph.prompt_assembler import frame_prompt_node_to_handler_prompt
    from pipeline.graph.directional_bridge import render_frame_blocking
    from observability.continuity_report import read_records

    sample_dir = out_dir / "directional_sample"
    if sample_dir.exists():
        shutil.rmtree(sample_dir)
    sample_dir.mkdir(parents=True, exist_ok=True)

    work = out_dir / ".directional_run"
    if work.exists():
        shutil.rmtree(work)
    (work / "locations" / "variants").mkdir(parents=True, exist_ok=True)
    for facing, color in _DIR_VARIANT_COLORS.items():
        Image.new("RGB", (32, 32), color).save(work / "locations" / "variants" / f"{_DIR_LOC}_{facing}.png")

    contact_dir = work / "continuity"
    # Point contact logging at the temp dir, but restore the prior value in the
    # finally so later phases (e.g. --live) don't keep writing into — and thus
    # recreate — this throwaway dir after we clean it up.
    prior_report_dir = os.environ.get("MORPHEUSWIRE_CONTINUITY_REPORT_DIR")
    os.environ["MORPHEUSWIRE_CONTINUITY_REPORT_DIR"] = str(contact_dir)

    try:
        graph = _build_directional_graph()
        frames: list[dict[str, Any]] = []
        for fid in graph.frame_order:
            # The real Phase-5 per-frame prep path: solves geometry, projects
            # blocking, resolves the cardinal location pointer, emits contacts.
            prep = frame_prompt_node_to_handler_prompt(graph, fid, project_dir=work)
            renders = render_frame_blocking(graph, fid, work)
            frame = graph.frames[fid]
            loc_refs = [str(r) for r in prep.get("reference_images", [])
                        if "locations/variants/" in str(r).replace("\\", "/")]
            for kind, rel in renders.items():
                src = Path(rel) if Path(rel).is_absolute() else work / rel
                if src.exists():
                    shutil.copy(src, sample_dir / f"{fid}_{kind}.png")
            cam = frame.scene_intent.camera if frame.scene_intent else None
            frames.append({
                "frame_id": fid,
                "camera_intent": cam.model_dump() if cam else {},
                "camera_facing_engine": frame.camera_facing,
                "location_reference": Path(loc_refs[0]).name if loc_refs else None,
                "renders": sorted(renders.keys()),
                "blocking": [
                    {"cast_id": cv.cast_id, "position": cv.position, "depth": cv.depth,
                     "body_facing": cv.body_facing, "head_facing": cv.head_facing,
                     "eye_direction": cv.eye_direction}
                    for cv in frame.cast_visible
                ],
            })

        records = read_records(contact_dir)
        jsonl = contact_dir / "continuity_contacts.jsonl"
        if jsonl.exists():
            shutil.copy(jsonl, sample_dir / "continuity_contacts.jsonl")

        taxonomy: Counter = Counter()
        for rec in records:
            taxonomy[f"{rec.get('contact_point')}::{rec.get('source')}"] += 1

        return {
            "seed": "floorplan'd tea-house, 2 cast, 3 shots (master + 2 OTS)",
            "node_engine": True,
            "camera_facing_sequence": [f["camera_facing_engine"] for f in frames],
            "frames": frames,
            "contact_record_count": len(records),
            "contact_taxonomy": dict(taxonomy),
        }
    finally:
        if prior_report_dir is None:
            os.environ.pop("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", None)
        else:
            os.environ["MORPHEUSWIRE_CONTINUITY_REPORT_DIR"] = prior_report_dir
        shutil.rmtree(work, ignore_errors=True)


# ─── Live API tail (opt-in; real paid Replicate/xAI calls) ──────────────────
# Exercises the generation tail the mechanical core stops short of: a real grok
# chat probe, real xAI image generation for each reference + frame (the frame
# consumes the references), and the real multimodal grok-vision REP refine that
# *looks at* the generated frame and authors the motion prompt. Records metadata
# only (model, latency, bytes, response, before/after refine text); the binary
# media is written to a temp dir and intentionally NOT persisted to the report.

def run_live_tail() -> dict[str, Any]:
    import asyncio

    work = Path(tempfile.mkdtemp(prefix="dataflow_live_"))
    store = GraphStore(work)
    store.save(build_live_smoke_graph(work))
    graph = store.load()
    materialize_all(graph, work)
    assemble_all_prompts(graph, work)

    from pipeline.handlers.xai_image import XAIImageHandler
    from pipeline.handlers.models import XAIImageInput
    from pipeline.graph.prompt_assembler.refiner import refine_rep_video_prompt
    from pipeline.llm.xai_client import XAIClient, DEFAULT_MODEL, resolve_model_alias

    record: dict[str, Any] = {
        "llm_model": resolve_model_alias(DEFAULT_MODEL),
        "image_model": None,
        "llm_probe": None,
        "images": [],
        "rep_refine": [],
        "media_dir": str(work),
    }

    async def _gen(handler: Any, prompt_json: dict[str, Any]) -> dict[str, Any]:
        out_path = work / prompt_json["out_path"]
        refs = [work / r for r in prompt_json.get("ref_images", []) if (work / r).exists()]
        inp = XAIImageInput(prompt=prompt_json["prompt"], output_path=out_path,
                            aspect_ratio=prompt_json.get("size", "landscape_16_9"),
                            resolution="1k", reference_images=refs)
        t0 = time.time()
        out = await handler.generate(inp)
        return {"asset": prompt_json["out_path"], "ok": out.success, "model": out.model_used,
                "latency_s": round(time.time() - t0, 2), "refs_sent": len(refs),
                "bytes": out_path.stat().st_size if out.success and out_path.exists() else 0,
                "response_id": out.response_id, "error": out.error}

    async def _run() -> None:
        client = XAIClient()
        t0 = time.time()
        txt = await client.generate_text(prompt="Reply with exactly: live grok online",
                                         system_prompt="Obey literally.", task_hint="dataflow_probe",
                                         temperature=0.0, max_tokens=16)
        record["llm_probe"] = {"latency_s": round(time.time() - t0, 2), "response": txt}

        handler = XAIImageHandler(replicate_token=os.getenv("REPLICATE_API_TOKEN", ""),
                                  xai_key=os.getenv("XAI_API_KEY", ""))
        try:
            for rel in ("cast/prompts/cast_nova_composite.json",
                        "locations/prompts/loc_rooftop_location.json",
                        "props/prompts/prop_signal_pager_prop.json"):
                record["images"].append(await _gen(handler, json.loads((work / rel).read_text())))
            marked = store.load()
            marked.cast["cast_nova"].composite_path = "cast/composites/cast_nova_ref.png"
            marked.locations["loc_rooftop"].primary_image_path = "locations/primary/loc_rooftop.png"
            marked.props["prop_signal_pager"].image_path = "props/generated/prop_signal_pager.png"
            store.save(marked)
            assemble_all_prompts(marked, work)
            for fid in marked.frame_order:
                prompt_json = json.loads((work / "frames" / "prompts" / f"{fid}_image.json").read_text())
                image = await _gen(handler, prompt_json)
                record["images"].append(image)
                if image["ok"]:
                    frame_graph = store.load()
                    frame_graph.frames[fid].composed_image_path = prompt_json["out_path"]
                    frame_graph.frames[fid].status = "generated"
                    store.save(frame_graph)
                    assemble_all_prompts(frame_graph, work)
            for fid in store.load().frame_order:
                vp_path = work / "video" / "prompts" / f"{fid}_video.json"
                if not vp_path.exists():
                    continue
                video_prompt = json.loads(vp_path.read_text())
                before = video_prompt.get("rep_video_prompt", "")
                t0 = time.time()
                refined = await refine_rep_video_prompt(video_prompt, work, api_key="")
                record["rep_refine"].append({
                    "frame_id": fid, "latency_s": round(time.time() - t0, 2),
                    "refined_by": refined.get("refined_by"),
                    "status": refined.get("rep_video_prompt_status"),
                    "rep_duration": refined.get("rep_duration"),
                    "rep_video_prompt_before": before,
                    "rep_video_prompt_after": refined.get("rep_video_prompt", ""),
                })
        finally:
            await handler.close()

    asyncio.run(_run())
    record["image_model"] = next((i["model"] for i in record["images"] if i.get("model")), None)
    return record


# ─── Emit ────────────────────────────────────────────────────────────────────

def write_csv(path: Path, artifacts: list[dict[str, Any]]) -> int:
    rows = 0
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["artifact", "layer", "producer", "phase", "field_path", "type", "sample"])
        for art in artifacts:
            for field in art.get("fields", []):
                writer.writerow([
                    art["path"], art["layer"], art["producer"], art["phase"],
                    field["path"], field["type"], field["sample"],
                ])
                rows += 1
    return rows


def write_markdown(path: Path, summary: dict[str, Any]) -> None:
    run = summary["run"]
    artifacts = summary["artifacts"]
    surface = summary["schema_surface"]

    by_layer: Counter = Counter()
    bytes_by_layer: Counter = Counter()
    fields_by_layer: Counter = Counter()
    for art in artifacts:
        by_layer[art["layer"]] += 1
        bytes_by_layer[art["layer"]] += art["bytes"]
        fields_by_layer[art["layer"]] += art.get("field_count", 0)

    total_fields = sum(art.get("field_count", 0) for art in artifacts)
    total_bytes = sum(art["bytes"] for art in artifacts)

    lines: list[str] = []
    add = lines.append
    add("# Mechanical Recording — Pipeline Data Flow")
    add("")
    add("> GENERATED by `scripts/pipeline_data_flow_probe.py` — do not hand-edit.")
    add("> Re-run the probe to refresh. Companion analysis: `DATA_FLOW_REPORT.md`.")
    add("")
    add(f"- Recorded at: `{summary['generated_at']}`")
    add(f"- Seed fixture: `{run['seed']}`")
    add(f"- Project id: `{run['project_id']}`")
    add("- Driver chain: `build graph -> GraphStore.save -> materialize_all -> assemble_all_prompts` (no API calls)")
    add("")
    add("## Run counts")
    add("")
    add("| Stage | Counts |")
    add("|---|---|")
    add(f"| Graph nodes | {_kv(run['graph_counts'])} |")
    add(f"| materialize_all | {_kv(run['materialize_counts'])} |")
    add(f"| assemble_all_prompts | {_kv(run['prompt_counts'])} |")
    add("")
    add(f"**Totals:** {len(artifacts)} files landed · {total_fields} leaf field paths · {total_bytes:,} bytes")
    add("")
    add("## Landing map by layer")
    add("")
    add("| Layer | Files | Fields | Bytes |")
    add("|---|--:|--:|--:|")
    for layer in ["input", "graph", "node_export", "bible", "reference_prompt",
                  "frame_prompt", "video_prompt", "observability", "other"]:
        if by_layer.get(layer):
            add(f"| {layer} | {by_layer[layer]} | {fields_by_layer[layer]} | {bytes_by_layer[layer]:,} |")
    add("")
    add("## Every artifact that landed")
    add("")
    add("| Artifact | Layer | Fields | Bytes | Producer | Phase |")
    add("|---|---|--:|--:|---|---|")
    for art in sorted(artifacts, key=lambda a: (a["layer"], a["path"])):
        add(f"| `{art['path']}` | {art['layer']} | {art.get('field_count', 0)} | "
            f"{art['bytes']:,} | `{art['producer']}` | {art['phase']} |")
    add("")
    add("## Schema surface — declared graph fields (active vs. deprecated)")
    add("")
    add("Field counts from the pydantic node models. *Deprecated* = "
        "`Field(exclude=True)` (kept import-compatible, omitted from fresh graph JSON).")
    add("")
    add("| Model | Active | Deprecated | Total |")
    add("|---|--:|--:|--:|")
    for group, models in surface["groups"].items():
        if not models:
            continue
        add(f"| **{group}** | | | |")
        for name, info in models.items():
            add(f"| {name} | {info['active_count']} | {info['deprecated_count']} | {info['total_count']} |")
    t = surface["totals"]
    add(f"| **TOTAL** | **{t.get('active', 0)}** | **{t.get('deprecated', 0)}** | **{t.get('total', 0)}** |")
    add("")
    add("## Field-level inventory")
    add("")
    add("The complete (artifact x field_path x type x sample) inventory is in "
        "`field_inventory.csv`; the structured form (with per-artifact field lists) "
        "is in `landing_manifest.json`. The recorded project tree is under `sample_run/`.")
    add("")

    directional = summary.get("directional")
    if directional:
        add("## Directional engine output (deterministic geometry solve)")
        add("")
        add(f"Seed: {directional['seed']}. The engine resolves `camera_facing` and "
            "projects per-entity screen blocking from `location.floorplan` + "
            "`frame.scene_intent` — no LLM. Evidence + renders under `directional_sample/`.")
        add("")
        add(f"**camera_facing swap across shots:** `{directional['camera_facing_sequence']}` "
            "(master → over-the-shoulder-left → over-the-shoulder-right).")
        add("")
        add("| Frame | camera_facing | Cast | position | depth | body_facing |")
        add("|---|---|---|---|---|---|")
        for frame in directional["frames"]:
            for block in frame["blocking"]:
                add(f"| `{frame['frame_id']}` | {frame['camera_facing_engine']} | "
                    f"{block['cast_id']} | {block['position']} | {block['depth']} | "
                    f"{block['body_facing']} |")
        add("")
        add(f"**Continuity contacts:** {directional['contact_record_count']} records "
            "(`directional_sample/continuity_contacts.jsonl`), by `point::source`:")
        add("")
        for key, count in sorted(directional["contact_taxonomy"].items()):
            add(f"- `{key}` × {count}")
        add("")

    live = summary.get("live")
    if live:
        ok_images = sum(1 for i in live["images"] if i.get("ok"))
        add("## Live API tail (real paid generation calls)")
        add("")
        add(f"- **LLM connectivity** (`{live['llm_model']}`): "
            f"response `{live['llm_probe']['response']!r}` in {live['llm_probe']['latency_s']}s")
        add(f"- **Image generation** (`{live['image_model']}`): "
            f"{ok_images}/{len(live['images'])} succeeded")
        add("")
        add("| Asset | ok | latency_s | bytes | refs_sent |")
        add("|---|:--:|--:|--:|--:|")
        for image in live["images"]:
            add(f"| `{image['asset']}` | {'✓' if image['ok'] else '✗'} | "
                f"{image['latency_s']} | {image['bytes']:,} | {image['refs_sent']} |")
        add("")
        if live["rep_refine"]:
            add("**Live multimodal REP refine** — grok-vision reads each generated frame "
                "and authors the motion prompt (deterministic assembly leaves it empty):")
            add("")
            for refine in live["rep_refine"]:
                before = "∅ (empty)" if not refine["rep_video_prompt_before"] else "(present)"
                add(f"- `{refine['frame_id']}` — {refine['latency_s']}s, "
                    f"`{refine['status']}`, duration={refine['rep_duration']}s; "
                    f"before: {before}; after: {len(refine['rep_video_prompt_after'])} chars")
            add("")
            first = live["rep_refine"][0]
            add(f"> Example ({first['frame_id']}): "
                f"{first['rep_video_prompt_after']}")
            add("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _kv(mapping: dict[str, Any]) -> str:
    return ", ".join(f"{key}={value}" for key, value in mapping.items())


def build_report(
    out_dir: Path,
    work_dir: Path | None = None,
    *,
    directional: bool = False,
    live: bool = False,
) -> dict[str, Any]:
    # This probe runs throwaway projects; it must not push graph snapshots or
    # telemetry to the shared Supabase project DB — the ephemeral project_id
    # isn't a real row, so the snapshot upsert fails an FK check. Neutralise
    # persistence (from_env returns None without these) so the probe stays a
    # pure local recorder. xAI/Replicate generation calls are unaffected — they
    # hit the providers directly, not Supabase.
    for _supabase_var in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
        os.environ.pop(_supabase_var, None)

    out_dir.mkdir(parents=True, exist_ok=True)
    owns_work_dir = work_dir is None
    if owns_work_dir:
        work_dir = out_dir / ".probe_run"
        if work_dir.exists():
            shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    run = run_core(work_dir)
    artifacts = record_landing(work_dir)
    surface = schema_surface()

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "run": run,
        "totals": {
            "files": len(artifacts),
            "leaf_field_paths": sum(a.get("field_count", 0) for a in artifacts),
            "bytes": sum(a["bytes"] for a in artifacts),
        },
        "artifacts": artifacts,
        "schema_surface": surface,
    }

    if directional:
        directional_record = run_directional(out_dir)
        (out_dir / "directional_recording.json").write_text(
            json.dumps(directional_record, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        summary["directional"] = directional_record

    if live:
        live_record = run_live_tail()
        live_record.pop("media_dir", None)  # the binaries are not persisted
        (out_dir / "live_recording.json").write_text(
            json.dumps(live_record, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        summary["live"] = live_record

    (out_dir / "landing_manifest.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (out_dir / "schema_surface.json").write_text(
        json.dumps(surface, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    csv_rows = write_csv(out_dir / "field_inventory.csv", artifacts)
    write_markdown(out_dir / "MECHANICAL_RECORDING.md", summary)

    sample_dir = out_dir / "sample_run"
    if sample_dir.exists():
        shutil.rmtree(sample_dir)
    shutil.copytree(
        work_dir, sample_dir,
        ignore=shutil.ignore_patterns(".probe_run", ".directional_run", "*.png", "*.mp4", "*.jpg"),
    )

    if owns_work_dir:
        shutil.rmtree(work_dir, ignore_errors=True)

    summary["csv_rows"] = csv_rows
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=_APP_ROOT / "docs" / "data_flow",
        help="Output directory for the recording (default: docs/data_flow).",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help="Where to run the pipeline core (default: a temp dir under --out).",
    )
    parser.add_argument(
        "--directional", action="store_true",
        help="Also drive the deterministic directional engine (needs Node.js) and "
             "record its camera_facing/blocking solve + continuity contacts + renders.",
    )
    parser.add_argument(
        "--live", action="store_true",
        help="Also run the REAL generation tail (paid xAI image + grok LLM REP refine) "
             "on the recorded prompts. Requires XAI_API_KEY + REPLICATE_API_TOKEN.",
    )
    parser.add_argument("--quiet", action="store_true", help="Silence pipeline WARNING logs.")
    args = parser.parse_args()

    if args.quiet:
        logging.disable(logging.WARNING)

    if args.directional and not directional_available():
        print("WARNING: --directional requested but the Node directional engine is "
              "unavailable; skipping the directional recording.", file=sys.stderr)
        args.directional = False

    summary = build_report(
        args.out.resolve(), args.work_dir,
        directional=args.directional, live=args.live,
    )
    run = summary["run"]
    print(f"Recorded {summary['totals']['files']} artifacts "
          f"({summary['totals']['leaf_field_paths']} leaf field paths, "
          f"{summary['csv_rows']} CSV rows) -> {args.out}")
    print(f"  graph:       {_kv(run['graph_counts'])}")
    print(f"  materialize: {_kv(run['materialize_counts'])}")
    print(f"  prompts:     {_kv(run['prompt_counts'])}")
    print(f"  schema:      {summary['schema_surface']['totals']}")
    if "directional" in summary:
        print(f"  directional: camera_facing={summary['directional']['camera_facing_sequence']}, "
              f"{summary['directional']['contact_record_count']} contacts")
    if "live" in summary:
        live = summary["live"]
        ok_images = sum(1 for i in live["images"] if i.get("ok"))
        print(f"  live:        LLM={live['llm_probe']['response']!r}, "
              f"{ok_images}/{len(live['images'])} images via {live['image_model']}, "
              f"{len(live['rep_refine'])} REP refine(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
