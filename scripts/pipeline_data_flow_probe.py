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
                  "frame_prompt", "video_prompt", "other"]:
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
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _kv(mapping: dict[str, Any]) -> str:
    return ", ".join(f"{key}={value}" for key, value in mapping.items())


def build_report(out_dir: Path, work_dir: Path | None = None) -> dict[str, Any]:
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
    shutil.copytree(work_dir, sample_dir, ignore=shutil.ignore_patterns(".probe_run"))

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
    parser.add_argument("--quiet", action="store_true", help="Silence pipeline WARNING logs.")
    args = parser.parse_args()

    if args.quiet:
        logging.disable(logging.WARNING)

    summary = build_report(args.out.resolve(), args.work_dir)
    run = summary["run"]
    print(f"Recorded {summary['totals']['files']} artifacts "
          f"({summary['totals']['leaf_field_paths']} leaf field paths, "
          f"{summary['csv_rows']} CSV rows) -> {args.out}")
    print(f"  graph:       {_kv(run['graph_counts'])}")
    print(f"  materialize: {_kv(run['materialize_counts'])}")
    print(f"  prompts:     {_kv(run['prompt_counts'])}")
    print(f"  schema:      {summary['schema_surface']['totals']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
