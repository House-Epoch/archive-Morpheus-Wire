#!/usr/bin/env python3
"""
Phase 1-4 Pipeline Translation Audit Report Generator
======================================================

This script:
1. Reads Phase 1 (skeleton) and Phase 2 (creative scene drafts)
2. Builds Phase 3 (graph) via cc_parser
3. Assembles Phase 3-4 prompts (image + video) via prompt_assembler
4. Cross-references all phases to detect information loss, drift, or translation errors
5. Generates a comprehensive PDF report

Usage:
    python scripts/generate_phase_comparison_report.py \
        --project projects/inter_knotted_ep1_full_frame_extract_20260428_142844 \
        --output docs/phase_translation_audit.pdf
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Ensure project root is on path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from pipeline.graph.parser import parse_skeleton, parse_creative_output, wire_edges, _manifest_legacy_from_document
from pipeline.graph.schema import NarrativeGraph
from pipeline.graph.prompt_assembler import assemble_image_prompt, assemble_video_prompt

# fpdf2 for PDF generation
from fpdf import FPDF

log = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# CONFIG
# ──────────────────────────────────────────────────────────────────────────────

REPORT_TITLE = "Morpheus Wire — Phase Translation Audit Report"
SCENE_SAMPLE_COUNT = 6  # All 6 scenes
FRAME_SAMPLE_PER_SCENE = 2  # First 2 frames per scene for deep-dive

# ──────────────────────────────────────────────────────────────────────────────
# DATA GATHERING
# ──────────────────────────────────────────────────────────────────────────────


def assemble_creative_output(project_dir: Path) -> str:
    """Concatenate scene drafts into a single creative_output.md body."""
    scenes_dir = project_dir / "creative_output" / "scenes"
    drafts = sorted(scenes_dir.glob("scene_*.md"))
    parts: list[str] = []
    for draft in drafts:
        parts.append(draft.read_text(encoding="utf-8"))
        parts.append("\n\n")
    return "\n".join(parts)


def load_phase1(project_dir: Path) -> dict:
    """Load Phase 1 skeleton as raw text + parsed entities."""
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    warnings: list[str] = []
    if skeleton_path.exists():
        skeleton_text = skeleton_path.read_text(encoding="utf-8")
    else:
        manifest_path = project_dir / "creative_output" / "manifest.md"
        if not manifest_path.exists():
            raise FileNotFoundError(f"Neither outline_skeleton.md nor manifest.md exists under {project_dir / 'creative_output'}")
        skeleton_text, _ = _manifest_legacy_from_document(manifest_path.read_text(encoding="utf-8"), warnings)
    entities = parse_skeleton(skeleton_text, warnings)
    return {
        "raw_text": skeleton_text,
        "entities": entities,
        "warnings": warnings,
    }


def load_phase2(project_dir: Path) -> dict:
    """Load Phase 2 creative output as assembled text + parsed scenes/frames."""
    warnings: list[str] = []
    phase1_skeleton = load_phase1(project_dir)
    creative_text = assemble_creative_output(project_dir)
    if not creative_text.strip():
        manifest_path = project_dir / "creative_output" / "manifest.md"
        if manifest_path.exists():
            _, creative_text = _manifest_legacy_from_document(manifest_path.read_text(encoding="utf-8"), warnings)
    name_map = phase1_skeleton["entities"]["name_map"]

    scenes_data = parse_creative_output(creative_text, phase1_skeleton["raw_text"], name_map, warnings)
    return {
        "raw_text": creative_text,
        "scenes": scenes_data,
        "warnings": warnings,
    }


def _record_get(record: Any, *keys: str, default: Any = None) -> Any:
    """Read either a dict record or an object/Pydantic record."""
    for key in keys:
        if isinstance(record, dict):
            if key in record:
                return record.get(key)
        else:
            value = getattr(record, key, None)
            if value is not None:
                return value
    return default


def _record_to_dict(record: Any) -> dict[str, Any]:
    if isinstance(record, dict):
        return dict(record)
    model_dump = getattr(record, "model_dump", None)
    if callable(model_dump):
        return dict(model_dump())
    if hasattr(record, "__dict__"):
        return dict(vars(record))
    return {"value": record}


def _dialogue_id(record: Any, fallback_index: int) -> str:
    value = _record_get(
        record,
        "dialogue_id",
        "dialogueId",
        "text_coordinate",
        "textCoordinate",
        "id",
    )
    text = str(value or "").strip()
    return text or f"dlg_report_{fallback_index:04d}"


def _dialogue_text(record: Any) -> str:
    value = _record_get(
        record,
        "line_text",
        "lineText",
        "text",
        "dialogue_text",
        "dialogueText",
        "dialogue",
        default="",
    )
    return str(value or "")


def _dialogue_start_frame(record: Any) -> str:
    value = _record_get(record, "start_frame", "startFrame", "frame_id", "frameId", default="")
    return str(value or "")


def _dialogue_end_frame(record: Any) -> str:
    value = _record_get(record, "end_frame", "endFrame", "frame_id", "frameId", default="")
    return str(value or "")


_LOCATION_DIRECTION_FIELDS = (
    "northfacing",
    "southfacing",
    "eastfacing",
    "westfacing",
    "exterior_view",
)


def _non_empty(value: Any) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def _location_direction_keys(location: Any) -> set[str]:
    directions = _record_get(location, "directions")
    if directions is not None:
        direction_data = _record_to_dict(directions)
        return {str(key) for key, value in direction_data.items() if _non_empty(value)}

    location_data = _record_to_dict(location)
    return {
        field
        for field in _LOCATION_DIRECTION_FIELDS
        if _non_empty(location_data.get(field))
    }


def build_phase3(phase1: dict, phase2: dict, project_dir: Path) -> NarrativeGraph:
    """Build Phase 3 graph from Phase 1 + Phase 2 data."""
    # Load manifest for project metadata
    manifest_path = project_dir / "project_manifest.json"
    project_id = "unknown"
    title = "Unknown"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        project_id = manifest.get("projectId", project_id)
        title = manifest.get("projectName", title)

    graph = NarrativeGraph(project={"project_id": project_id, "title": title})

    # Seed graph with skeleton entities
    for cast_node in phase1["entities"]["cast"]:
        graph.cast[cast_node.cast_id] = cast_node
    for loc_node in phase1["entities"]["locations"]:
        graph.locations[loc_node.location_id] = loc_node
    for prop_node in phase1["entities"]["props"]:
        graph.props[prop_node.prop_id] = prop_node

    # Add scenes/frames/dialogue from creative output
    for scene in phase2["scenes"]["scenes"].values():
        graph.scenes[scene.scene_id] = scene
    for frame in phase2["scenes"]["frames"]:
        graph.frames[frame.frame_id] = frame
    for index, dlg in enumerate(phase2["scenes"]["dialogue"], start=1):
        dialogue_id = _dialogue_id(dlg, index)
        payload = _record_to_dict(dlg)
        payload.setdefault("dialogue_id", dialogue_id)
        graph.dialogue[dialogue_id] = payload
    for cast_state in phase2["scenes"]["cast_states"]:
        frame = graph.frames.get(cast_state.frame_id)
        if frame is None:
            continue
        if not any(existing.cast_id == cast_state.cast_id for existing in frame.cast_visible):
            frame.cast_visible.append(cast_state)
        if cast_state.cast_id not in frame.cast_ids:
            frame.cast_ids.append(cast_state.cast_id)

    # Wire edges
    edge_warnings: list[str] = []
    wire_edges(graph, edge_warnings)
    if edge_warnings:
        log.warning("Edge wiring warnings: %d", len(edge_warnings))
    return graph


# ──────────────────────────────────────────────────────────────────────────────
# COMPARISON / AUDIT LOGIC
# ──────────────────────────────────────────────────────────────────────────────


def audit_cast_translation(phase1: dict, graph: NarrativeGraph) -> list[dict]:
    """Compare skeleton cast definitions to graph cast nodes."""
    findings: list[dict] = []
    skeleton_casts = {c.cast_id: c for c in phase1["entities"]["cast"]}
    graph_casts = graph.cast

    # Missing in graph
    for cid, cnode in skeleton_casts.items():
        if cid not in graph_casts:
            findings.append({
                "severity": "ERROR",
                "category": "Cast",
                "item": cid,
                "issue": "Cast defined in Phase 1 skeleton but missing from Phase 3 graph",
                "phase1_value": cnode.name,
                "phase3_value": None,
            })
        else:
            gnode = graph_casts[cid]
            # Name drift
            if cnode.name != gnode.name:
                findings.append({
                    "severity": "WARN",
                    "category": "Cast",
                    "item": cid,
                    "issue": "Name mismatch between Phase 1 and Phase 3",
                    "phase1_value": cnode.name,
                    "phase3_value": gnode.name,
                })
            # State tags
            skel_states = set(cnode.state_variants.keys())
            graph_states = set(gnode.state_variants.keys())
            missing_states = skel_states - graph_states
            if missing_states:
                findings.append({
                    "severity": "INFO",
                    "category": "Cast",
                    "item": cid,
                    "issue": f"State tags from skeleton not fully represented in graph: {missing_states}",
                    "phase1_value": list(skel_states),
                    "phase3_value": list(graph_states),
                })

    # Extra in graph
    for cid in graph_casts:
        if cid not in skeleton_casts:
            findings.append({
                "severity": "WARN",
                "category": "Cast",
                "item": cid,
                "issue": "Cast present in Phase 3 graph but NOT defined in Phase 1 skeleton",
                "phase1_value": None,
                "phase3_value": graph_casts[cid].name,
            })

    return findings


def audit_location_translation(phase1: dict, graph: NarrativeGraph) -> list[dict]:
    findings: list[dict] = []
    skeleton_locs = {l.location_id: l for l in phase1["entities"]["locations"]}
    graph_locs = graph.locations

    for lid, lnode in skeleton_locs.items():
        if lid not in graph_locs:
            findings.append({
                "severity": "ERROR",
                "category": "Location",
                "item": lid,
                "issue": "Location in Phase 1 skeleton missing from Phase 3 graph",
                "phase1_value": lnode.name,
                "phase3_value": None,
            })
        else:
            gnode = graph_locs[lid]
            if lnode.name != gnode.name:
                findings.append({
                    "severity": "WARN",
                    "category": "Location",
                    "item": lid,
                    "issue": "Location name mismatch",
                    "phase1_value": lnode.name,
                    "phase3_value": gnode.name,
                })
            # Direction views check. Older skeletons used a nested
            # ``directions`` object; rebuilt graphs store the same intent on
            # LocationNode direction fields.
            skel_dirs = _location_direction_keys(lnode)
            graph_dirs = _location_direction_keys(gnode)
            missing_dirs = skel_dirs - graph_dirs
            if missing_dirs:
                findings.append({
                    "severity": "INFO",
                    "category": "Location",
                    "item": lid,
                    "issue": f"Direction views lost: {missing_dirs}",
                    "phase1_value": list(skel_dirs),
                    "phase3_value": list(graph_dirs),
                })

    for lid in graph_locs:
        if lid not in skeleton_locs:
            findings.append({
                "severity": "WARN",
                "category": "Location",
                "item": lid,
                "issue": "Location in graph but not in skeleton",
                "phase1_value": None,
                "phase3_value": graph_locs[lid].name,
            })

    return findings


def audit_prop_translation(phase1: dict, graph: NarrativeGraph) -> list[dict]:
    findings: list[dict] = []
    skeleton_props = {p.prop_id: p for p in phase1["entities"]["props"]}
    graph_props = graph.props

    for pid, pnode in skeleton_props.items():
        if pid not in graph_props:
            findings.append({
                "severity": "ERROR",
                "category": "Prop",
                "item": pid,
                "issue": "Prop in Phase 1 skeleton missing from Phase 3 graph",
                "phase1_value": pnode.name,
                "phase3_value": None,
            })
        else:
            gnode = graph_props[pid]
            if pnode.name != gnode.name:
                findings.append({
                    "severity": "WARN",
                    "category": "Prop",
                    "item": pid,
                    "issue": "Prop name mismatch",
                    "phase1_value": pnode.name,
                    "phase3_value": gnode.name,
                })
            # Associated cast
            skel_assoc = set(pnode.associated_cast or [])
            graph_assoc = set(gnode.associated_cast or [])
            if skel_assoc != graph_assoc:
                findings.append({
                    "severity": "INFO",
                    "category": "Prop",
                    "item": pid,
                    "issue": "Associated cast list differs",
                    "phase1_value": list(skel_assoc),
                    "phase3_value": list(graph_assoc),
                })

    for pid in graph_props:
        if pid not in skeleton_props:
            findings.append({
                "severity": "WARN",
                "category": "Prop",
                "item": pid,
                "issue": "Prop in graph but not in skeleton",
                "phase1_value": None,
                "phase3_value": graph_props[pid].name,
            })

    return findings


def audit_scene_to_frame_fidelity(phase2: dict, graph: NarrativeGraph) -> list[dict]:
    """Check that every scene in creative output has frames in the graph."""
    findings: list[dict] = []
    scenes = phase2["scenes"]["scenes"]
    frames = list(graph.frames.values())

    for scene in scenes.values():
        scene_frames = [f for f in frames if f.scene_id == scene.scene_id]
        if not scene_frames:
            findings.append({
                "severity": "ERROR",
                "category": "Scene→Frame",
                "item": scene.scene_id,
                "issue": f"Scene '{scene.title}' has ZERO frames in graph",
                "phase2_value": scene.scene_id,
                "phase3_value": None,
            })
        else:
            # Check frame count vs skeleton expectation
            # Skeleton doesn't explicitly declare frame counts, but we can check continuity
            pass

    # Frame orphan check
    frame_scene_ids = {f.scene_id for f in frames}
    scene_ids = {s.scene_id for s in scenes.values()}
    orphan_scenes = frame_scene_ids - scene_ids
    for sid in orphan_scenes:
        findings.append({
            "severity": "ERROR",
            "category": "Scene→Frame",
            "item": sid,
            "issue": "Frames exist for scene_id not found in Phase 2 creative output",
            "phase2_value": None,
            "phase3_value": sid,
        })

    return findings


def audit_frame_prompt_translation(graph: NarrativeGraph, project_dir: Path) -> list[dict]:
    """Assemble actual prompts for sample frames and check for data loss."""
    findings: list[dict] = []
    frames = sorted(graph.frames.values(), key=lambda f: f.sequence_index)

    sampled = 0
    for frame in frames:
        if sampled >= SCENE_SAMPLE_COUNT * FRAME_SAMPLE_PER_SCENE:
            break
        if not frame.scene_id:
            continue

        try:
            image_prompt_result = assemble_image_prompt(graph, frame.frame_id, project_dir)
            video_prompt_result = assemble_video_prompt(graph, frame.frame_id, project_dir)
            image_prompt = image_prompt_result.get("prompt", "")
            video_prompt = video_prompt_result.get("prompt", "")
        except Exception as exc:
            findings.append({
                "severity": "ERROR",
                "category": "Prompt Assembly",
                "item": frame.frame_id,
                "issue": f"Exception during prompt assembly: {exc}",
                "phase3_value": str(exc),
            })
            continue

        # Check: does image prompt contain the cast names?
        for cast_state in frame.cast_visible:
            cast_node = graph.cast.get(cast_state.cast_id)
            if not cast_node:
                continue
            if cast_node.name.lower() not in image_prompt.lower():
                findings.append({
                    "severity": "WARN",
                    "category": "Prompt Translation",
                    "item": frame.frame_id,
                    "issue": f"Cast name '{cast_node.name}' missing from image prompt",
                    "phase3_graph_value": cast_node.name,
                    "phase3_prompt_snippet": image_prompt[:200],
                })

        # Check: does video prompt carry action_summary?
        action = (frame.action_summary or "").lower()
        if action and action[:30] not in video_prompt.lower():
            findings.append({
                "severity": "INFO",
                "category": "Prompt Translation",
                "item": frame.frame_id,
                "issue": "Video prompt may not fully carry frame action_summary",
                "phase3_graph_value": frame.action_summary,
                "phase3_prompt_snippet": video_prompt[:200],
            })

        sampled += 1

    return findings


def audit_dialogue_preservation(phase2: dict, graph: NarrativeGraph) -> list[dict]:
    findings: list[dict] = []
    phase2_dialogue = phase2["scenes"]["dialogue"]
    graph_dialogue = list(graph.dialogue.values())

    p2_lines = {
        _dialogue_id(d, index): d
        for index, d in enumerate(phase2_dialogue, start=1)
    }
    g_lines = {
        _dialogue_id(d, index): d
        for index, d in enumerate(graph_dialogue, start=1)
    }

    for did, dnode in p2_lines.items():
        if did not in g_lines:
            findings.append({
                "severity": "ERROR",
                "category": "Dialogue",
                "item": did,
                "issue": "Dialogue line from Phase 2 missing in Phase 3 graph",
                "phase2_value": _dialogue_text(dnode)[:100],
                "phase3_value": None,
            })

    for did in g_lines:
        if did not in p2_lines:
            findings.append({
                "severity": "WARN",
                "category": "Dialogue",
                "item": did,
                "issue": "Dialogue line in graph but not from Phase 2 parser",
                "phase2_value": None,
                "phase3_value": _dialogue_text(g_lines[did])[:100],
            })

    return findings


# ──────────────────────────────────────────────────────────────────────────────
# PDF REPORT GENERATION
# ──────────────────────────────────────────────────────────────────────────────


# Unicode-safe font paths, resolved per-platform. Hosted workers run Debian
# (DejaVu present); local runs are frequently Windows/macOS where the old
# hardcoded Linux path raised FileNotFoundError and failed every report.
def _resolve_font(candidates: tuple[str, ...]) -> str:
    for candidate in candidates:
        if Path(candidate).exists():
            return candidate
    raise FileNotFoundError(
        "No usable TTF font found; tried: " + ", ".join(candidates)
    )


_WIN_FONTS = str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts")

_DEJAVU_SANS = _resolve_font((
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    f"{_WIN_FONTS}\\arial.ttf",
    f"{_WIN_FONTS}\\segoeui.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
))
_DEJAVU_SANS_BOLD = _resolve_font((
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    f"{_WIN_FONTS}\\arialbd.ttf",
    f"{_WIN_FONTS}\\segoeuib.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    _DEJAVU_SANS,
))
_DEJAVU_SANS_OBLIQUE = _resolve_font((
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
    f"{_WIN_FONTS}\\ariali.ttf",
    f"{_WIN_FONTS}\\segoeuii.ttf",
    "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
    _DEJAVU_SANS,
))
_DEJAVU_SANS_MONO = _resolve_font((
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    f"{_WIN_FONTS}\\consola.ttf",
    f"{_WIN_FONTS}\\cour.ttf",
    "/System/Library/Fonts/Supplemental/Courier New.ttf",
    _DEJAVU_SANS,
))


class AuditPDF(FPDF):
    def __init__(self):
        super().__init__(format="letter")  # standard US-Letter page
        self.set_margins(15, 15, 15)
        self.add_font("DejaVu", "", _DEJAVU_SANS)
        self.add_font("DejaVu", "B", _DEJAVU_SANS_BOLD)
        self.add_font("DejaVu", "I", _DEJAVU_SANS_OBLIQUE)
        self.add_font("DejaVuMono", "", _DEJAVU_SANS_MONO)

    def multi_cell(self, *args, **kwargs):  # type: ignore[override]
        # fpdf2's multi_cell defaults new_x=RIGHT, which leaves the cursor at the
        # right margin so the NEXT line char-wraps into a sliver off the page.
        # Force a left-margin reset for every call so all content stays on-page.
        kwargs.setdefault("new_x", "LMARGIN")
        kwargs.setdefault("new_y", "NEXT")
        return super().multi_cell(*args, **kwargs)

    def header(self):
        self.set_font("DejaVu", "B", 12)
        self.cell(0, 10, REPORT_TITLE, align="C")
        self.ln(6)
        self.set_font("DejaVu", "", 10)
        self.cell(0, 6, f"Generated {datetime.now(timezone.utc).isoformat()}", align="C")
        self.ln(10)

    def footer(self):
        self.set_y(-15)
        self.set_font("DejaVu", "I", 8)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")

    def chapter_title(self, title: str):
        self.set_font("DejaVu", "B", 14)
        self.set_fill_color(230, 230, 230)
        self.cell(0, 10, title, new_x="LMARGIN", new_y="NEXT", fill=True)
        self.ln(4)

    def section_title(self, title: str):
        self.set_font("DejaVu", "B", 11)
        self.cell(0, 8, title, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def body_text(self, text: str):
        self.set_font("DejaVu", "", 9)
        for line in text.splitlines():
            self.multi_cell(self.w - self.l_margin - self.r_margin, 5, line)
        self.ln(2)

    def finding_row(self, finding: dict):
        sev = finding.get("severity", "INFO")
        color_map = {
            "ERROR": (200, 50, 50),
            "WARN": (220, 140, 0),
            "INFO": (50, 100, 200),
        }
        r, g, b = color_map.get(sev, (100, 100, 100))

        self.set_fill_color(r, g, b)
        self.set_text_color(255, 255, 255)
        self.set_font("DejaVu", "B", 9)
        self.cell(20, 6, sev, fill=True)
        self.set_text_color(0, 0, 0)
        self.cell(0, 6, f"  {finding.get('category', '')} - {finding.get('item', '')}", new_x="LMARGIN", new_y="NEXT")
        self.set_font("DejaVu", "", 9)
        self.multi_cell(self.w - self.l_margin - self.r_margin, 5, f"Issue: {finding.get('issue', '')}")

        # Show comparative values
        p1 = finding.get("phase1_value") or finding.get("phase2_value")
        p3 = finding.get("phase3_value") or finding.get("phase3_graph_value")
        p3p = finding.get("phase3_prompt_snippet")

        if p1 is not None:
            self.set_font("DejaVu", "I", 8)
            self.multi_cell(self.w - self.l_margin - self.r_margin, 4, f"  Source: {str(p1)[:300]}")
        if p3 is not None:
            self.set_font("DejaVu", "I", 8)
            self.multi_cell(self.w - self.l_margin - self.r_margin, 4, f"  Graph:  {str(p3)[:300]}")
        if p3p is not None:
            self.set_font("DejaVu", "I", 8)
            self.multi_cell(self.w - self.l_margin - self.r_margin, 4, f"  Prompt: {str(p3p)[:300]}")
        self.ln(2)


def _display_value(value: Any, default: str = "N/A") -> str:
    raw = getattr(value, "value", value)
    if raw is None:
        return default
    text = str(raw)
    return text if text else default


def generate_pdf(
    findings: list[dict],
    phase1: dict,
    phase2: dict,
    graph: NarrativeGraph,
    output_path: Path,
    project_dir: Path,
) -> None:
    # `project_dir` reaches the prompt-sample section (5) below. It used to be
    # read as a free variable that no scope bound, so every sample raised
    # NameError into the section's own `except Exception` and the report
    # shipped with "ERROR assembling prompts" in place of the samples.
    pdf = AuditPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    # ── Executive Summary ──
    pdf.chapter_title("1. Executive Summary")
    error_count = sum(1 for f in findings if f["severity"] == "ERROR")
    warn_count = sum(1 for f in findings if f["severity"] == "WARN")
    info_count = sum(1 for f in findings if f["severity"] == "INFO")

    summary = (
        f"This report audits the translation pipeline from Phase 1 (Skeleton) → "
        f"Phase 2 (Creative Output) → Phase 3 (Graph) → Phase 4 (Prompts).\n\n"
        f"Total Findings: {len(findings)}\n"
        f"  • ERRORS:   {error_count}\n"
        f"  • WARNINGS: {warn_count}\n"
        f"  • INFO:     {info_count}\n\n"
        f"Cast entities in skeleton: {len(phase1['entities']['cast'])}\n"
        f"Location entities:         {len(phase1['entities']['locations'])}\n"
        f"Prop entities:             {len(phase1['entities']['props'])}\n"
        f"Scenes in creative output: {len(phase2['scenes']['scenes'])}\n"
        f"Frames in graph:           {len(graph.frames)}\n"
        f"Dialogue lines in graph:   {len(graph.dialogue)}\n"
    )
    pdf.body_text(summary)

    # ── Phase 1 Deep Dive ──
    pdf.add_page()
    pdf.chapter_title("2. Phase 1 — Skeleton Output")
    pdf.body_text(
        "Phase 1 produces the creative outline skeleton with entity rosters and scene construction specs. "
        "This is the authoritative source for cast, locations, props, and staging plans."
    )

    pdf.section_title("2.1 Cast Roster (///CAST tags)")
    for cast in phase1["entities"]["cast"]:
        states = list(cast.state_variants.keys())
        pdf.body_text(
            f"• {cast.cast_id}: {cast.name}\n"
            f"  Role: {_display_value(cast.role)}, Personality: {cast.personality}\n"
            f"  Arc: {cast.arc_summary}\n"
            f"  State variants: {states}"
        )

    pdf.section_title("2.2 Location Roster (///LOCATION + ///LOCATION_DIR tags)")
    for loc in phase1["entities"]["locations"]:
        dirs = sorted(_location_direction_keys(loc))
        pdf.body_text(f"• {loc.location_id}: {loc.name}\n  Directions: {dirs}")

    pdf.section_title("2.3 Prop Roster (///PROP tags)")
    for prop in phase1["entities"]["props"]:
        pdf.body_text(f"• {prop.prop_id}: {prop.name}\n  Associated: {prop.associated_cast}")

    # ── Phase 2 Deep Dive ──
    pdf.add_page()
    pdf.chapter_title("3. Phase 2 — Creative Output (Scene Drafts)")
    pdf.body_text(
        "Phase 2 produces per-scene prose drafts with inline frame markers (/// cast:... | cam:...) "
        "and FRAME_CONTRACT blocks that lock composition, lighting, and blocking for each frame."
    )

    for scene in sorted(phase2["scenes"]["scenes"].values(), key=lambda s: s.scene_number):
        scene_frames = [f for f in graph.frames.values() if f.scene_id == scene.scene_id]
        pdf.section_title(f"3.{scene.scene_number} {scene.scene_id}: {scene.title}")
        pdf.body_text(
            f"Location: {scene.location_id or 'N/A'} | Time: {_display_value(scene.time_of_day)}\n"
            f"Mood: {scene.mood_keywords} | Pacing: {scene.pacing}\n"
            f"Frames extracted: {len(scene_frames)}"
        )

    # ── Phase 3 Deep Dive ──
    pdf.add_page()
    pdf.chapter_title("4. Phase 3 — Graph Output")
    pdf.body_text(
        "Phase 3 deterministically parses Phase 1 + Phase 2 into a structured NarrativeGraph. "
        "This section shows how frame nodes, cast states, and dialogue were rehydrated."
    )

    pdf.section_title("4.1 Frame Count by Scene")
    for scene in sorted(phase2["scenes"]["scenes"].values(), key=lambda s: s.scene_number):
        scene_frames = sorted(
            [f for f in graph.frames.values() if f.scene_id == scene.scene_id],
            key=lambda f: f.sequence_index,
        )
        pdf.body_text(f"{scene.scene_id}: {len(scene_frames)} frames")
        for frm in scene_frames[:4]:
            cast_ids = [cs.cast_id for cs in frm.cast_visible]
            dlg_ids = [
                _dialogue_id(d, index)
                for index, d in enumerate(graph.dialogue.values(), start=1)
                if _dialogue_start_frame(d) == frm.frame_id or _dialogue_end_frame(d) == frm.frame_id
            ]
            pdf.body_text(
                f"  • {frm.frame_id}: {frm.action_summary[:80] if frm.action_summary else '(no action)'}\n"
                f"    Cast states: {cast_ids} | Dialogue: {len(dlg_ids)} lines"
            )

    # ── Phase 3-4 Prompts ──
    pdf.add_page()
    pdf.chapter_title("5. Phase 3-4 — Frame Prompts (Sample)")
    pdf.body_text(
        "Prompts are assembled deterministically from the graph for image generation (Phase 5) "
        "and video generation (Phase 6). Below are representative samples."
    )

    sampled = 0
    for frame in sorted(graph.frames.values(), key=lambda f: f.sequence_index):
        if sampled >= 6:
            break
        if not frame.scene_id:
            continue
        try:
            img_result = assemble_image_prompt(graph, frame.frame_id, project_dir)
            vid_result = assemble_video_prompt(graph, frame.frame_id, project_dir)
            img_prompt = img_result.get("prompt", "")
            vid_prompt = vid_result.get("prompt", "")
        except Exception as exc:
            pdf.body_text(f"{frame.frame_id}: ERROR assembling prompts — {exc}")
            continue

        pdf.section_title(f"5.{sampled+1} {frame.frame_id}")
        pdf.body_text(f"Action: {frame.action_summary or '(none)'}")
        pdf.set_font("DejaVu", "B", 9)
        pdf.cell(0, 5, "IMAGE PROMPT:", ln=True)
        pdf.set_font("DejaVuMono", "", 7)
        avail = pdf.w - pdf.l_margin - pdf.r_margin
        for chunk in textwrap.wrap(img_prompt, 120):
            pdf.multi_cell(avail, 4, chunk)
        pdf.ln(2)

        pdf.set_font("DejaVu", "B", 9)
        pdf.cell(0, 5, "VIDEO PROMPT:", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("DejaVuMono", "", 7)
        for chunk in textwrap.wrap(vid_prompt, 120):
            pdf.multi_cell(avail, 4, chunk)
        pdf.ln(4)

        sampled += 1

    # ── Audit Findings ──
    pdf.add_page()
    pdf.chapter_title("6. Translation Audit Findings")
    pdf.body_text(
        "This section lists every detected discrepancy between phases, ordered by severity."
    )

    for sev in ("ERROR", "WARN", "INFO"):
        sev_findings = [f for f in findings if f["severity"] == sev]
        if not sev_findings:
            continue
        pdf.section_title(f"6.{ {'ERROR':'1','WARN':'2','INFO':'3'}[sev] } {sev} ({len(sev_findings)} items)")
        for finding in sev_findings:
            pdf.finding_row(finding)

    # ── Raw Appendix ──
    pdf.add_page()
    pdf.chapter_title("Appendix A — Raw Phase 1 Skeleton (first 100 lines)")
    avail = pdf.w - pdf.l_margin - pdf.r_margin
    pdf.set_font("DejaVuMono", "", 7)
    for line in phase1["raw_text"].splitlines()[:100]:
        pdf.multi_cell(avail, 3, line)

    pdf.add_page()
    pdf.chapter_title("Appendix B — Phase 2 Warnings")
    pdf.set_font("DejaVu", "", 9)
    for w in phase2["warnings"]:
        pdf.multi_cell(avail, 4, f"- {w}")

    pdf.add_page()
    pdf.chapter_title("Appendix C — Phase 1 Warnings")
    pdf.set_font("DejaVu", "", 9)
    for w in phase1["warnings"]:
        pdf.multi_cell(avail, 4, f"- {w}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(output_path))
    log.info("Report written to %s", output_path)


# ──────────────────────────────────────────────────────────────────────────────
# GRAPH-ONLY FALLBACK (frame-extraction / rep_video projects with no creative_output)
# ──────────────────────────────────────────────────────────────────────────────


def _has_creative_output(project_dir: Path) -> bool:
    """True only if the Phase 1/2 creative-output source files exist.

    Frame-extraction / rep_video projects have no ``creative_output/`` dir,
    so the Phase 1→2→3 audit path cannot run for them.

    The ``skeleton OR manifest`` test deliberately mirrors ``load_phase1()``'s
    own requirement: it reads ``outline_skeleton.md`` and falls back to
    ``manifest.md``, raising ``FileNotFoundError`` only when *neither* exists.
    So whenever this guard returns True, ``load_phase1()`` (and therefore
    ``load_phase2()``, which calls it) has the minimal file set it needs and
    will not crash. Keep this in sync with ``load_phase1()`` if its source set
    changes.
    """
    co = project_dir / "creative_output"
    return (co / "outline_skeleton.md").exists() or (co / "manifest.md").exists()


def _load_graph_safe(project_dir: Path) -> NarrativeGraph | None:
    """Load the persisted NarrativeGraph, returning None if absent/unloadable."""
    from pipeline.graph.store import GraphStore

    graph_json = project_dir / "graph" / "narrative_graph.json"
    if not graph_json.exists():
        return None
    try:
        return GraphStore(str(project_dir)).load()
    except Exception as exc:  # pragma: no cover - defensive
        log.warning("Failed to load narrative graph: %s", exc)
        return None


def _project_name_and_id(project_dir: Path) -> tuple[str, str]:
    name = project_dir.name
    project_id = "unknown"
    manifest_path = project_dir / "project_manifest.json"
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            name = manifest.get("projectName", name) or name
            project_id = manifest.get("projectId", project_id) or project_id
        except Exception:  # pragma: no cover - defensive
            pass
    return name, project_id


_COMPOSED_STATUSES = {"image_composed", "video_complete"}


def _frame_is_rendered(frame: Any, composed_dir: Path) -> bool:
    """True when a frame has a composed render, judged from graph state first.

    The hosted worker runs ``sync_project_tree(..., unlink_uploaded=True)``
    before this script, and ``persistence/assets/core.py`` unlinks
    ``frame_image`` assets after upload — so the local
    ``frames/composed/*_gen.png`` file is often gone even though the render
    succeeded. Counting only local files would report every uploaded frame as
    missing. Persisted graph fields (``composed_image_path`` /
    ``storage_object_path`` / ``status``) survive the cleanup, so they are the
    primary signal; a local file is a fallback that also tolerates naming
    variants other than ``{frame_id}_gen.png``.
    """
    if getattr(frame, "composed_image_path", None):
        return True
    if getattr(frame, "storage_object_path", None):
        return True
    if (getattr(frame, "status", "") or "").lower() in _COMPOSED_STATUSES:
        return True
    if composed_dir.is_dir():
        fid = getattr(frame, "frame_id", "")
        if fid:
            for pattern in (f"{fid}_gen.*", f"{fid}.*", f"{fid}_*.*"):
                if next(composed_dir.glob(pattern), None) is not None:
                    return True
    return False


def _dialogue_count(graph: NarrativeGraph) -> int:
    """Total dialogue lines across the graph.

    Newer graphs store dialogue turns on ``FrameNode.dialogue`` and may leave
    the top-level ``graph.dialogue`` map empty/legacy, so counting only the
    top-level map undercounts. Use whichever source is populated (the larger of
    the two) rather than summing, since the per-frame turns are usually the same
    lines re-expressed, not additional ones.
    """
    top_level = len(getattr(graph, "dialogue", {}) or {})
    per_frame = sum(
        len(getattr(f, "dialogue", []) or []) for f in graph.frames.values()
    )
    return max(top_level, per_frame)


def generate_graph_only_pdf(
    findings: list[dict],
    graph: NarrativeGraph,
    project_dir: Path,
    output_path: Path,
) -> None:
    """Build a non-empty audit PDF from graph state alone.

    Used for frame-extraction / rep_video projects that have no
    ``creative_output/`` (Phase 1/2) source, so the normal Phase 1→2→3
    translation audit is not applicable. Reuses the AuditPDF class/helpers.
    """
    project_name, project_id = _project_name_and_id(project_dir)

    pdf = AuditPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    # ── 1. Summary ──
    pdf.chapter_title("1. Summary")
    error_count = sum(1 for f in findings if f.get("severity") == "ERROR")
    warn_count = sum(1 for f in findings if f.get("severity") == "WARN")
    info_count = sum(1 for f in findings if f.get("severity") == "INFO")
    edges = getattr(graph, "edges", []) or []
    pdf.body_text(
        f"Project: {project_name}\n"
        f"Project ID: {project_id}\n"
        f"Generated: {datetime.now(timezone.utc).isoformat()}\n\n"
        "This is a frame-extraction project — Phase 1/2 creative-output audit is "
        "not applicable, so this report is generated from the project's graph "
        "state (graph/narrative_graph.json) and rendered artifacts.\n\n"
        f"Total Findings: {len(findings)}\n"
        f"  - ERRORS:   {error_count}\n"
        f"  - WARNINGS: {warn_count}\n"
        f"  - INFO:     {info_count}\n"
    )

    # ── 2. Graph Entity Counts ──
    pdf.chapter_title("2. Graph Entity Counts")
    pdf.body_text(
        f"Cast:     {len(graph.cast)}\n"
        f"Locations:{len(graph.locations)}\n"
        f"Props:    {len(graph.props)}\n"
        f"Scenes:   {len(graph.scenes)}\n"
        f"Frames:   {len(graph.frames)}\n"
        f"Dialogue: {_dialogue_count(graph)}\n"
        f"Edges:    {len(edges)}\n"
    )
    if graph.cast:
        pdf.section_title("2.1 Cast")
        for cnode in graph.cast.values():
            pdf.body_text(f"- {getattr(cnode, 'cast_id', '?')}: {getattr(cnode, 'name', '?')}")
    if graph.locations:
        pdf.section_title("2.2 Locations")
        for lnode in graph.locations.values():
            pdf.body_text(f"- {getattr(lnode, 'location_id', '?')}: {getattr(lnode, 'name', '?')}")
    if graph.props:
        pdf.section_title("2.3 Props")
        for pnode in graph.props.values():
            pdf.body_text(f"- {getattr(pnode, 'prop_id', '?')}: {getattr(pnode, 'name', '?')}")

    # ── 3. Frame Coverage (planned vs composed renders) ──
    pdf.add_page()
    pdf.chapter_title("3. Frame Coverage")
    planned_ids = sorted(graph.frames.keys())
    composed_dir = project_dir / "frames" / "composed"
    rendered = [
        fid for fid in planned_ids
        if _frame_is_rendered(graph.frames[fid], composed_dir)
    ]
    missing = [fid for fid in planned_ids if fid not in set(rendered)]
    pct = (len(rendered) / len(planned_ids) * 100.0) if planned_ids else 0.0
    pdf.body_text(
        f"Planned frames in graph: {len(planned_ids)}\n"
        f"Composed renders found:  {len(rendered)} ({pct:.0f}%)\n"
        f"Missing composed frames: {len(missing)}\n\n"
        "(Coverage is read from persisted graph state — composed_image_path / "
        "storage_object_path / status — so uploaded frames whose local files "
        "were cleaned up still count as rendered.)"
    )
    if missing:
        pdf.section_title("3.1 Missing Composed Frames")
        pdf.body_text(", ".join(missing))

    # ── 4. Scene → Frames ──
    pdf.add_page()
    pdf.chapter_title("4. Scene to Frame Listing")
    if graph.scenes:
        for sid, scene in sorted(graph.scenes.items(), key=lambda kv: str(kv[0])):
            scene_frame_ids = sorted(
                fid for fid, f in graph.frames.items() if getattr(f, "scene_id", None) == sid
            )
            title = getattr(scene, "title", "") or "(untitled)"
            pdf.section_title(f"Scene {sid}: {title}")
            pdf.body_text(
                f"Frames ({len(scene_frame_ids)}): {', '.join(scene_frame_ids) or '(none)'}"
            )
    else:
        pdf.body_text("No scenes present in graph.")

    # ── 5. Audit Findings ──
    pdf.add_page()
    pdf.chapter_title("5. Frame Prompt Audit Findings")
    if findings:
        for sev in ("ERROR", "WARN", "INFO"):
            sev_findings = [f for f in findings if f.get("severity") == sev]
            if not sev_findings:
                continue
            pdf.section_title(f"{sev} ({len(sev_findings)} items)")
            for finding in sev_findings:
                pdf.finding_row(finding)
    else:
        pdf.body_text(
            "No frame-prompt translation issues detected by "
            "audit_frame_prompt_translation."
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(output_path))
    log.info("Graph-only report written to %s", output_path)


def generate_no_graph_pdf(project_dir: Path, output_path: Path) -> None:
    """Minimal one-page PDF for projects with neither creative_output nor a graph."""
    project_name, project_id = _project_name_and_id(project_dir)
    pdf = AuditPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.chapter_title("Report Unavailable")
    pdf.body_text(
        f"Project: {project_name}\n"
        f"Project ID: {project_id}\n"
        f"Generated: {datetime.now(timezone.utc).isoformat()}\n\n"
        "This project has no creative_output/ (Phase 1/2 source) and no "
        "graph/narrative_graph.json. A Phase Translation Audit cannot be "
        "produced because there is no graph state to report from."
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(output_path))
    log.info("Minimal no-graph report written to %s", output_path)


# ──────────────────────────────────────────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────────────────────────────────────────


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Phase Translation Audit PDF")
    parser.add_argument("--project", required=True, help="Path to project directory")
    parser.add_argument("--output", default="docs/phase_translation_audit.pdf", help="Output PDF path")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    project_dir = Path(args.project).resolve()
    if not project_dir.exists():
        log.error("Project directory not found: %s", project_dir)
        return 1

    output_path = Path(args.output).resolve()

    # Frame-extraction / rep_video projects have no creative_output/ (Phase 1/2
    # source). The Phase 1→2→3 translation audit cannot run for them, so fall
    # back to a graph-based report instead of crashing.
    if not _has_creative_output(project_dir):
        log.info("No creative_output/ present — using graph-only fallback report.")
        graph = _load_graph_safe(project_dir)
        if graph is None:
            log.warning("No narrative graph found; emitting minimal report.")
            generate_no_graph_pdf(project_dir, output_path)
            log.info("Findings: %d total (%d ERROR, %d WARN, %d INFO)", 0, 0, 0, 0)
            return 0

        log.info(
            "  Graph cast: %d, locations: %d, props: %d, scenes: %d, frames: %d, dialogue: %d",
            len(graph.cast), len(graph.locations), len(graph.props),
            len(graph.scenes), len(graph.frames), _dialogue_count(graph),
        )
        findings: list[dict] = []
        findings.extend(audit_frame_prompt_translation(graph, project_dir))
        log.info("Findings: %d total (%d ERROR, %d WARN, %d INFO)",
                 len(findings),
                 sum(1 for f in findings if f.get("severity") == "ERROR"),
                 sum(1 for f in findings if f.get("severity") == "WARN"),
                 sum(1 for f in findings if f.get("severity") == "INFO"))
        generate_graph_only_pdf(findings, graph, project_dir, output_path)
        return 0

    log.info("Loading Phase 1 (skeleton)...")
    phase1 = load_phase1(project_dir)
    log.info("  Cast: %d, Locations: %d, Props: %d", len(phase1["entities"]["cast"]),
             len(phase1["entities"]["locations"]), len(phase1["entities"]["props"]))

    log.info("Loading Phase 2 (creative output)...")
    phase2 = load_phase2(project_dir)
    log.info("  Scenes: %d, Frames: %d, Dialogue: %d",
             len(phase2["scenes"]["scenes"]),
             len(phase2["scenes"]["frames"]),
             len(phase2["scenes"]["dialogue"]))

    log.info("Building Phase 3 (graph)...")
    graph = build_phase3(phase1, phase2, project_dir)
    log.info("  Graph frames: %d, cast_states: %d, dialogue: %d",
             len(graph.frames),
             sum(len(frame.cast_visible) for frame in graph.frames.values()),
             len(graph.dialogue))

    log.info("Running audits...")
    findings: list[dict] = []
    findings.extend(audit_cast_translation(phase1, graph))
    findings.extend(audit_location_translation(phase1, graph))
    findings.extend(audit_prop_translation(phase1, graph))
    findings.extend(audit_scene_to_frame_fidelity(phase2, graph))
    findings.extend(audit_dialogue_preservation(phase2, graph))
    findings.extend(audit_frame_prompt_translation(graph, project_dir))

    log.info("Findings: %d total (%d ERROR, %d WARN, %d INFO)",
             len(findings),
             sum(1 for f in findings if f["severity"] == "ERROR"),
             sum(1 for f in findings if f["severity"] == "WARN"),
             sum(1 for f in findings if f["severity"] == "INFO"))

    generate_pdf(findings, phase1, phase2, graph, output_path, project_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
