"""Graph-edit agent — receives the graph *file* and patches it (coding-agent style).

Does not invent topology from blank. Loads ``graph/narrative_graph.json``,
builds edit context (source + DET_ACTIVE_SCHEMA + field usage), calls
grok-latest structured CorrectionBatch, applies ops, validates, saves.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal, Mapping, Optional

from pipeline.graph.field_usage import field_usage_for_prompt
from pipeline.graph.schema import NarrativeGraph
from pipeline.graph.sketch_correct import apply_correction_ops
from pipeline.graph.sketch_correct_schemas import (
    CorrectionBatch,
    correction_batch_json_schema,
    parse_correction_batch,
)
from pipeline.graph.sketch_packet import (
    build_det_active_schema,
    render_det_active_schema_for_prompt,
)

EditRole = Literal["bible", "story", "unified"]


def _load_prompt(role: EditRole = "unified") -> str:
    base = Path(__file__).resolve().parents[2] / "agent_prompts" / "stage1"
    if role == "story":
        story_path = base / "story_graph_edit_coding_agent.md"
        if story_path.is_file():
            return story_path.read_text(encoding="utf-8")
    if role == "bible":
        bible_path = base / "bible_graph_edit_coding_agent.md"
        if bible_path.is_file():
            return bible_path.read_text(encoding="utf-8")
    path = base / "graph_edit_agent.md"
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return "You edit the proposed NarrativeGraph via CorrectionBatch ops only."


def _role_focus(role: EditRole) -> str:
    if role == "bible":
        return (
            "ROLE FOCUS: Bible / what EXISTS (coding agent).\n"
            "Prioritize entity arbitration (confirm/merge/drop/restore), world_rules, "
            "and craft-grade significance/summary on every keeper shell.\n"
            "PIPELINE: Story beats are what MapCog receives; MapCog emits multi-camera "
            "angles per beat. Your clean entity bible is what those runs attach to — "
            "do not invent multi-cam shells.\n"
            "CANONICAL NAMING (mandatory):\n"
            "- One shell per real person/place. Merge title/surname fragments into the fullest "
            "source-accurate display name (e.g. merge cast_commander_alsire → "
            "cast_commander_lyron_alsire; display_name=\"Commander Lyron Alsire\").\n"
            "- Prefer ids already on the graph; use merge then drop leftover aliases.\n"
            "- After merges, patch the keeper: display_name + name = canonical form; "
            "aliases hold shorter forms (Lyron, Commander Alsire).\n"
            "- Locations: loc_* only; never cast_* ids as places.\n"
            "- Thin significance/summary (empty, 'supporting', id-only) are open work items — fill them.\n"
            "Do not invent beat topology; drop noise cast/loc/prop."
        )
    if role == "story":
        return (
            "ROLE: Story coding agent editing narrative_graph.json via CorrectionBatch ops.\n"
            "PIPELINE: Each TRUE BEAT is the unit MapCog receives; MapCog returns multiple "
            "camera angles for that beat. Stage 1 keeps one hero shell per beat — craft the "
            "beat's story fields so MapCog has a strong story unit to expand.\n"
            "You are NOT writing a new story from scratch. Open each BEAT WORK ITEM, "
            "read SOURCE_SPAN, fix every OPEN finding (roster AND thin narrative).\n"
            "Patch: cast_present, primary_location, beat_intent, entry_state, exit_state, "
            "what_happens, title, frame cast_ids/location_id/narrative_beat, story_spine.\n"
            "Prefer precise patches over leaving defaults or chapter-heading placeholders."
        )
    return (
        "ROLE FOCUS: Unified graph editor.\n"
        "Correct topology against source + extract counts, merge duplicate entity shells to "
        "canonical names, fix per-beat rosters, then add luxurious narrative detail "
        "on Stage-1-editable fields only. Beats are MapCog inputs; one hero shell per beat."
    )


def _entity_names(graph: NarrativeGraph, cid: str) -> list[str]:
    node = (graph.cast or {}).get(cid)
    if node is None:
        return [cid]
    names = [
        str(getattr(node, "display_name", None) or ""),
        str(getattr(node, "name", None) or ""),
        cid,
        cid.replace("cast_", "").replace("_", " "),
    ]
    for a in list(getattr(node, "aliases", None) or []):
        names.append(str(a))
    # de-dupe
    out: list[str] = []
    seen: set[str] = set()
    for n in names:
        k = n.strip().lower()
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(n.strip())
    return out


def _name_in_span(names: list[str], span: str) -> bool:
    s = (span or "").lower()
    if not s:
        return False
    for n in names:
        token = (n or "").strip().lower()
        if len(token) < 2:
            continue
        if token in s:
            return True
        # last content word (surname)
        parts = [p for p in token.replace("_", " ").split() if len(p) > 2]
        if parts and parts[-1] in s:
            return True
    return False


def audit_beat_rosters(graph: NarrativeGraph) -> list[dict[str, Any]]:
    """Deterministic roster findings a coding agent must fix."""
    findings: list[dict[str, Any]] = []
    loc_ids = set((graph.locations or {}).keys())
    cast_ids = set((graph.cast or {}).keys())
    for bid in list(graph.beat_order or list((graph.beats or {}).keys())):
        beat = (graph.beats or {}).get(bid)
        if beat is None:
            continue
        span = str(
            getattr(beat, "prose_span", None)
            or getattr(beat, "what_happens", None)
            or getattr(beat, "line", None)
            or ""
        )
        cast_present = list(getattr(beat, "cast_present", None) or [])
        present_set = set(cast_present)
        loc = str(getattr(beat, "primary_location", None) or "")
        for cid in cast_present:
            if cid not in cast_ids:
                findings.append(
                    {
                        "beat_id": bid,
                        "code": "UNKNOWN_CAST_ID",
                        "detail": f"{cid} not in cast registry",
                        "severity": cid,
                    }
                )
                continue
            names = _entity_names(graph, cid)
            if span and not _name_in_span(names, span):
                findings.append(
                    {
                        "beat_id": bid,
                        "code": "CAST_NOT_IN_SPAN",
                        "detail": (
                            f"{cid} ({names[0] if names else cid}) tagged on beat but "
                            "name/surname not found in beat SOURCE_SPAN — remove unless "
                            "they speak/act in this span"
                        ),
                        "severity": cid,
                    }
                )
        # Missing on-stage: registry names that appear in span but not tagged
        if span:
            for cid in cast_ids:
                if cid in present_set:
                    continue
                names = _entity_names(graph, cid)
                strong = [n for n in names if len((n or "").strip()) >= 3]
                if strong and _name_in_span(strong, span):
                    findings.append(
                        {
                            "beat_id": bid,
                            "code": "CAST_MISSING_FROM_ROSTER",
                            "detail": (
                                f"{cid} ({strong[0]}) appears in SOURCE_SPAN but is not "
                                "in cast_present — add if they act/speak on stage"
                            ),
                            "offender": cid,
                            "suggest": cid,
                        }
                    )

        if loc:
            if not loc.startswith("loc_"):
                findings.append(
                    {
                        "beat_id": bid,
                        "code": "LOC_BAD_PREFIX",
                        "detail": f"primary_location={loc!r} must be loc_*",
                        "severity": loc,
                    }
                )
            elif loc not in loc_ids:
                findings.append(
                    {
                        "beat_id": bid,
                        "code": "UNKNOWN_LOC_ID",
                        "detail": f"{loc} not in locations registry",
                        "offender": loc,
                    }
                )
            else:
                loc_node = graph.locations[loc]
                loc_names = [
                    str(getattr(loc_node, "name", None) or ""),
                    loc.replace("loc_", "").replace("_", " "),
                ]
                if span and not _name_in_span(loc_names, span):
                    # Soft: only flag if another location name clearly appears
                    other_hits = []
                    for lid, lnode in (graph.locations or {}).items():
                        if lid == loc:
                            continue
                        onames = [str(getattr(lnode, "name", None) or ""), lid]
                        if _name_in_span(onames, span):
                            other_hits.append(lid)
                    if other_hits:
                        findings.append(
                            {
                                "beat_id": bid,
                                "code": "LOC_MISMATCH_SPAN",
                                "detail": (
                                    f"primary_location={loc} name missing from span; "
                                    f"span suggests {other_hits}"
                                ),
                                "offender": loc,
                                "suggest": other_hits[0],
                            }
                        )
        # Frame alignment
        for fid in list(getattr(beat, "frame_ids", None) or []):
            fr = (graph.frames or {}).get(fid)
            if fr is None:
                continue
            fcast = list(getattr(fr, "cast_ids", None) or [])
            floc = str(getattr(fr, "location_id", None) or "")
            for cid in fcast:
                if cid not in cast_present and cid in cast_ids:
                    names = _entity_names(graph, cid)
                    if span and not _name_in_span(names, span):
                        findings.append(
                            {
                                "beat_id": bid,
                                "frame_id": fid,
                                "code": "FRAME_CAST_NOT_IN_SPAN",
                                "detail": f"frame {fid} has {cid} not in span",
                                "offender": cid,
                            }
                        )
            for cid in cast_present:
                if cid in fcast or cid not in cast_ids:
                    continue
                names = _entity_names(graph, cid)
                if not span or _name_in_span(names, span):
                    findings.append(
                        {
                            "beat_id": bid,
                            "frame_id": fid,
                            "code": "FRAME_CAST_MISSING",
                            "detail": (
                                f"frame {fid} missing beat cast_present member {cid}"
                            ),
                            "offender": cid,
                            "suggest": cid,
                        }
                    )
            if loc and floc and floc != loc:
                findings.append(
                    {
                        "beat_id": bid,
                        "frame_id": fid,
                        "code": "FRAME_LOC_MISMATCH",
                        "detail": f"frame loc {floc} != beat loc {loc}",
                        "offender": floc,
                        "suggest": loc,
                    }
                )
    return findings


def _is_true_beat_node(beat_id: str, beat: Any) -> bool:
    """True beats are MapCog input units; scene shells are chapter containers."""
    kind = str(getattr(beat, "node_kind", None) or "").strip().lower()
    if kind in {"beat", "true_beat", "event"}:
        return True
    if kind == "scene":
        return False
    parent = str(getattr(beat, "parent_scene_id", None) or "").strip()
    if parent and parent != beat_id:
        return True
    if str(beat_id).startswith("scene_"):
        return False
    return True


def _text_thin(value: Any, *, min_len: int = 24) -> bool:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) < min_len:
        return True
    low = text.lower()
    if low in {"supporting", "location", "prop", "character", "none", "n/a", "todo"}:
        return True
    if re.match(r"^chapter\s+\d+", low) and len(text) < 80:
        return True
    if re.search(r"·\s*beat\s+\d+", low) and len(text) < 40:
        return True
    return False


def audit_narrative_quality(graph: NarrativeGraph) -> list[dict[str, Any]]:
    """Thin storytelling fields the Story coding agent must craft/fix."""
    findings: list[dict[str, Any]] = []
    spine = getattr(graph, "story_spine", None)
    if spine is not None:
        logline = getattr(spine, "logline", None) or ""
        throughline = getattr(spine, "throughline", None) or ""
        arc = list(getattr(spine, "arc", None) or [])
        if _text_thin(logline, min_len=40):
            findings.append(
                {
                    "beat_id": "story_spine",
                    "code": "THIN_SPINE_LOGLINE",
                    "detail": "story_spine.logline missing or thin — write one sentence with stakes",
                    "offender": "logline",
                }
            )
        if _text_thin(throughline, min_len=20):
            findings.append(
                {
                    "beat_id": "story_spine",
                    "code": "THIN_SPINE_THROUGHLINE",
                    "detail": "story_spine.throughline missing — dramatic question of the piece",
                    "offender": "throughline",
                }
            )
        if len([a for a in arc if str(a).strip()]) < 3:
            findings.append(
                {
                    "beat_id": "story_spine",
                    "code": "THIN_SPINE_ARC",
                    "detail": "story_spine.arc needs 3–7 causal movements",
                    "offender": "arc",
                }
            )

    true_beats: list[tuple[str, Any]] = []
    for bid in list(graph.beat_order or list((graph.beats or {}).keys())):
        beat = (graph.beats or {}).get(bid)
        if beat is None:
            continue
        if not _is_true_beat_node(bid, beat):
            # Chapter shells still need a synopsis if empty
            if _text_thin(getattr(beat, "what_happens", None), min_len=40) and _text_thin(
                getattr(beat, "scene_intent", None) or getattr(beat, "beat_intent", None),
                min_len=20,
            ):
                findings.append(
                    {
                        "beat_id": bid,
                        "code": "THIN_SCENE_SHELL",
                        "detail": (
                            "scene shell missing chapter-level intent/synopsis — "
                            "fill scene_intent + short what_happens"
                        ),
                        "offender": bid,
                    }
                )
            continue
        true_beats.append((bid, beat))

    for bid, beat in true_beats:
        span = str(
            getattr(beat, "prose_span", None)
            or getattr(beat, "what_happens", None)
            or getattr(beat, "line", None)
            or ""
        )
        has_span = len(span.strip()) >= 40
        intent = getattr(beat, "beat_intent", None) or getattr(beat, "scene_intent", None)
        entry = getattr(beat, "entry_state", None)
        exit_s = getattr(beat, "exit_state", None)
        what = getattr(beat, "what_happens", None) or getattr(beat, "line", None)
        title = getattr(beat, "title", None)

        if has_span and _text_thin(intent, min_len=20):
            findings.append(
                {
                    "beat_id": bid,
                    "code": "THIN_BEAT_INTENT",
                    "detail": "beat_intent empty/thin — why this beat exists dramatically",
                    "offender": "beat_intent",
                }
            )
        if has_span and _text_thin(entry, min_len=16):
            findings.append(
                {
                    "beat_id": bid,
                    "code": "THIN_ENTRY_STATE",
                    "detail": "entry_state empty/thin — concrete starting condition",
                    "offender": "entry_state",
                }
            )
        if has_span and _text_thin(exit_s, min_len=16):
            findings.append(
                {
                    "beat_id": bid,
                    "code": "THIN_EXIT_STATE",
                    "detail": "exit_state empty/thin — concrete ending that hands off next beat",
                    "offender": "exit_state",
                }
            )
        if has_span and _text_thin(what, min_len=48):
            findings.append(
                {
                    "beat_id": bid,
                    "code": "THIN_WHAT_HAPPENS",
                    "detail": (
                        "what_happens empty/thin/chapter-heading — compress SOURCE_SPAN "
                        "into 2–4 stageable story sentences (MapCog input unit)"
                    ),
                    "offender": "what_happens",
                }
            )
        if _text_thin(title, min_len=4) or (
            title and re.search(r"·\s*beat\s+\d+", str(title), flags=re.I)
        ):
            findings.append(
                {
                    "beat_id": bid,
                    "code": "THIN_BEAT_TITLE",
                    "detail": "title is generic or mechanical — short specific beat name",
                    "offender": "title",
                }
            )

        for fid in list(getattr(beat, "frame_ids", None) or []):
            fr = (graph.frames or {}).get(fid)
            if fr is None:
                continue
            nb = getattr(fr, "narrative_beat", None)
            if has_span and _text_thin(nb, min_len=24):
                findings.append(
                    {
                        "beat_id": bid,
                        "frame_id": fid,
                        "code": "THIN_NARRATIVE_BEAT",
                        "detail": (
                            f"frame {fid} narrative_beat empty/thin — one imageable story "
                            "moment (MapCog expands multi-cam from this beat)"
                        ),
                        "offender": fid,
                    }
                )

    # Reciprocity soft check on consecutive true beats
    for i in range(len(true_beats) - 1):
        bid_a, beat_a = true_beats[i]
        bid_b, beat_b = true_beats[i + 1]
        exit_a = str(getattr(beat_a, "exit_state", None) or "").strip()
        entry_b = str(getattr(beat_b, "entry_state", None) or "").strip()
        if exit_a and entry_b and exit_a == entry_b and len(exit_a) < 80:
            findings.append(
                {
                    "beat_id": bid_b,
                    "code": "ENTRY_EXIT_CLONE",
                    "detail": (
                        f"entry_state of {bid_b} clones exit_state of {bid_a} — "
                        "differentiate handoff (state change, not copy-paste)"
                    ),
                    "offender": "entry_state",
                    "suggest": bid_a,
                }
            )
    return findings


def audit_entity_shell_quality(graph: NarrativeGraph) -> list[dict[str, Any]]:
    """Thin entity cards the Bible coding agent must craft/fix."""
    findings: list[dict[str, Any]] = []
    for cid, node in (graph.cast or {}).items():
        st = str(getattr(node, "sketch_status", None) or "").lower()
        if st == "dropped":
            continue
        name = str(
            getattr(node, "display_name", None) or getattr(node, "name", None) or cid
        ).strip()
        sig = getattr(node, "significance", None)
        summary = getattr(node, "summary", None)
        if _text_thin(sig, min_len=12) or str(sig or "").strip().lower() in {
            "supporting",
            "protagonist",
            "antagonist",
        }:
            findings.append(
                {
                    "entity_kind": "cast",
                    "entity_id": cid,
                    "code": "THIN_CAST_SIGNIFICANCE",
                    "detail": (
                        f"{cid} ({name}) needs story-function significance "
                        "(why this person matters in THIS plot)"
                    ),
                    "offender": "significance",
                }
            )
        if _text_thin(summary, min_len=12) or str(summary or "").strip().lower() in {
            "supporting",
            "character",
        }:
            findings.append(
                {
                    "entity_kind": "cast",
                    "entity_id": cid,
                    "code": "THIN_CAST_SUMMARY",
                    "detail": f"{cid} ({name}) needs a short identity summary (not wardrobe)",
                    "offender": "summary",
                }
            )
    for lid, node in (graph.locations or {}).items():
        st = str(getattr(node, "sketch_status", None) or "").lower()
        if st == "dropped":
            continue
        name = str(getattr(node, "name", None) or lid).strip()
        sig = getattr(node, "significance", None)
        summary = getattr(node, "summary", None)
        if _text_thin(sig, min_len=12):
            findings.append(
                {
                    "entity_kind": "location",
                    "entity_id": lid,
                    "code": "THIN_LOC_SIGNIFICANCE",
                    "detail": f"{lid} ({name}) needs dramatic-function significance",
                    "offender": "significance",
                }
            )
        if _text_thin(summary, min_len=12):
            findings.append(
                {
                    "entity_kind": "location",
                    "entity_id": lid,
                    "code": "THIN_LOC_SUMMARY",
                    "detail": f"{lid} ({name}) needs a short place summary",
                    "offender": "summary",
                }
            )
    world = getattr(graph, "world", None)
    if world is not None:
        for field in ("era", "culture", "technology_level", "principles"):
            val = getattr(world, field, None)
            if _text_thin(val, min_len=8):
                findings.append(
                    {
                        "entity_kind": "world",
                        "entity_id": "world",
                        "code": "THIN_WORLD_FIELD",
                        "detail": f"world.{field} empty/thin — structural rule from SOURCE",
                        "offender": field,
                    }
                )
    return findings


def apply_deterministic_roster_fixes(graph: NarrativeGraph) -> dict[str, Any]:
    """Auto-strip false cast / fix locs / add clear span hits before LLM; return report."""
    findings = audit_beat_rosters(graph)
    removed = 0
    added = 0
    loc_fixed = 0
    frames_synced = 0
    by_beat_remove: dict[str, list[str]] = {}
    by_beat_add: dict[str, list[str]] = {}
    for f in findings:
        code = f.get("code")
        bid = str(f.get("beat_id") or "")
        offender = str(f.get("offender") or "")
        if code in {"CAST_NOT_IN_SPAN", "UNKNOWN_CAST_ID"} and offender:
            by_beat_remove.setdefault(bid, []).append(offender)
        if code == "CAST_MISSING_FROM_ROSTER" and offender:
            by_beat_add.setdefault(bid, []).append(offender)
        if code == "LOC_MISMATCH_SPAN" and f.get("suggest"):
            beat = (graph.beats or {}).get(bid)
            if beat is not None:
                try:
                    beat.primary_location = str(f["suggest"])
                    loc_fixed += 1
                    for fid in list(getattr(beat, "frame_ids", None) or []):
                        fr = (graph.frames or {}).get(fid)
                        if fr is not None:
                            fr.location_id = str(f["suggest"])
                except Exception:  # noqa: BLE001
                    pass
        if code == "FRAME_LOC_MISMATCH" and f.get("suggest"):
            fr = (graph.frames or {}).get(str(f.get("frame_id") or ""))
            if fr is not None:
                try:
                    fr.location_id = str(f["suggest"])
                    loc_fixed += 1
                except Exception:  # noqa: BLE001
                    pass

    for bid, offenders in by_beat_remove.items():
        beat = (graph.beats or {}).get(bid)
        if beat is None:
            continue
        bad = {o for o in offenders if o}
        if not bad:
            continue
        cp = list(getattr(beat, "cast_present", None) or [])
        new_cp = [c for c in cp if c not in bad]
        if new_cp != cp:
            beat.cast_present = new_cp
            removed += len(cp) - len(new_cp)
        for fid in list(getattr(beat, "frame_ids", None) or []):
            fr = (graph.frames or {}).get(fid)
            if fr is None:
                continue
            fcast = list(getattr(fr, "cast_ids", None) or [])
            nf = [c for c in fcast if c not in bad]
            if nf != fcast:
                fr.cast_ids = nf
                frames_synced += 1

    for bid, adds in by_beat_add.items():
        beat = (graph.beats or {}).get(bid)
        if beat is None:
            continue
        banned = set(by_beat_remove.get(bid) or [])
        cp = list(getattr(beat, "cast_present", None) or [])
        for cid in adds:
            if not cid or cid in banned or cid in cp:
                continue
            if cid not in (graph.cast or {}):
                continue
            cp.append(cid)
            added += 1
        if cp != list(getattr(beat, "cast_present", None) or []):
            beat.cast_present = cp
        for fid in list(getattr(beat, "frame_ids", None) or []):
            fr = (graph.frames or {}).get(fid)
            if fr is None:
                continue
            if list(getattr(fr, "cast_ids", None) or []) != list(cp):
                fr.cast_ids = list(cp)
                frames_synced += 1
            bloc = str(getattr(beat, "primary_location", None) or "")
            if bloc and str(getattr(fr, "location_id", None) or "") != bloc:
                try:
                    fr.location_id = bloc
                    frames_synced += 1
                except Exception:  # noqa: BLE001
                    pass

    for bid in list(graph.beat_order or list((graph.beats or {}).keys())):
        beat = (graph.beats or {}).get(bid)
        if beat is None:
            continue
        cp = list(getattr(beat, "cast_present", None) or [])
        bloc = str(getattr(beat, "primary_location", None) or "")
        for fid in list(getattr(beat, "frame_ids", None) or []):
            fr = (graph.frames or {}).get(fid)
            if fr is None:
                continue
            if list(getattr(fr, "cast_ids", None) or []) != cp:
                fr.cast_ids = list(cp)
                frames_synced += 1
            if bloc and str(getattr(fr, "location_id", None) or "") != bloc:
                try:
                    fr.location_id = bloc
                    frames_synced += 1
                except Exception:  # noqa: BLE001
                    pass

    remaining = audit_beat_rosters(graph)
    return {
        "findings_n": len(findings),
        "cast_removed": removed,
        "cast_added": added,
        "loc_fixed": loc_fixed,
        "frames_synced": frames_synced,
        "findings_before": findings,
        "findings_after": remaining,
        "findings": remaining,
    }

def _build_story_work_items(graph: NarrativeGraph, findings: list[dict[str, Any]]) -> str:
    """Coding-agent work package: one file-like block per true beat with span + bugs."""
    by_beat: dict[str, list[dict[str, Any]]] = {}
    for f in findings:
        by_beat.setdefault(str(f.get("beat_id") or ""), []).append(f)

    lines: list[str] = [
        "=== BEAT WORK ITEMS (MapCog input units — fix every OPEN finding) ===",
        "Each TRUE BEAT is what MapCog receives; MapCog outputs multi-camera angles later.",
        "Stage 1: one hero shell per beat. Craft story fields + roster truth.",
        "For each beat: read SOURCE_SPAN; fix cast/loc; fill thin intent/entry/exit/what_happens;",
        "seed frame narrative_beat (story moment, not lens language).",
        "Rules: on-stage only; empty cast OK for pure establish; no multi-cam invent.",
        "",
    ]
    order = list(graph.beat_order or list((graph.beats or {}).keys()))
    # Spine findings first
    spine_findings = by_beat.get("story_spine") or []
    if spine_findings:
        lines.append("--- FILE story_spine.json ---")
        spine = getattr(graph, "story_spine", None)
        lines.append(
            json.dumps(
                {
                    "logline": getattr(spine, "logline", None) if spine else "",
                    "throughline": getattr(spine, "throughline", None) if spine else "",
                    "arc": list(getattr(spine, "arc", None) or []) if spine else [],
                },
                ensure_ascii=False,
            )
        )
        lines.append("OPEN_FINDINGS (must fix with spine patch ops):")
        for f in spine_findings:
            lines.append(f"  - [{f.get('code')}] {f.get('detail')}")
        lines.append("")

    for bid in order:
        beat = (graph.beats or {}).get(bid)
        if beat is None:
            continue
        is_true = _is_true_beat_node(bid, beat)
        open_f = by_beat.get(bid) or []
        # Skip clean scene shells with no findings (Story still can patch them if thin flags exist)
        if not is_true and not open_f:
            continue
        span = str(
            getattr(beat, "prose_span", None)
            or getattr(beat, "what_happens", None)
            or getattr(beat, "line", None)
            or ""
        )
        if len(span) > 900:
            span = span[:900] + "…"
        cast = list(getattr(beat, "cast_present", None) or [])
        loc = getattr(beat, "primary_location", None) or ""
        frame_seeds = []
        for fid in list(getattr(beat, "frame_ids", None) or [])[:3]:
            fr = (graph.frames or {}).get(fid)
            if fr is None:
                continue
            frame_seeds.append(
                {
                    "frame_id": fid,
                    "narrative_beat": (getattr(fr, "narrative_beat", None) or "")[:160],
                    "cast_ids": list(getattr(fr, "cast_ids", None) or []),
                    "location_id": getattr(fr, "location_id", None),
                }
            )
        lines.append(f"--- FILE beats/{bid}.json ---")
        lines.append(
            json.dumps(
                {
                    "beat_id": bid,
                    "node_kind": getattr(beat, "node_kind", None)
                    or ("beat" if is_true else "scene"),
                    "mapcog_input_unit": is_true,
                    "parent_scene_id": getattr(beat, "parent_scene_id", None),
                    "title": getattr(beat, "title", None),
                    "cast_present": cast,
                    "primary_location": loc,
                    "frame_ids": list(getattr(beat, "frame_ids", None) or []),
                    "beat_intent": getattr(beat, "beat_intent", None)
                    or getattr(beat, "scene_intent", None),
                    "entry_state": getattr(beat, "entry_state", None),
                    "exit_state": getattr(beat, "exit_state", None),
                    "what_happens": (getattr(beat, "what_happens", None) or "")[:280],
                    "hero_frames": frame_seeds,
                },
                ensure_ascii=False,
            )
        )
        lines.append("SOURCE_SPAN:")
        lines.append(span or "(empty — use what_happens + adjacent beats)")
        if open_f:
            lines.append("OPEN_FINDINGS (must fix with ops):")
            for f in open_f:
                lines.append(
                    f"  - [{f.get('code')}] {f.get('detail')} "
                    f"offender={f.get('offender')} suggest={f.get('suggest')}"
                )
        else:
            lines.append(
                "OPEN_FINDINGS: none "
                "(still verify roster + craft intent/entry/exit/what_happens if thin)"
            )
        lines.append("")
    # Registry cheat sheet
    lines.append("=== CAST REGISTRY (canonical ids) ===")
    for cid, n in (graph.cast or {}).items():
        lines.append(
            f"  {cid}: display={getattr(n, 'display_name', None)!r} "
            f"sig={str(getattr(n, 'significance', None) or '')[:60]!r} "
            f"aliases={list(getattr(n, 'aliases', None) or [])}"
        )
    lines.append("=== LOCATION REGISTRY ===")
    for lid, n in (graph.locations or {}).items():
        lines.append(
            f"  {lid}: name={getattr(n, 'name', None)!r} "
            f"sig={str(getattr(n, 'significance', None) or '')[:60]!r}"
        )
    return "\n".join(lines)


def _build_bible_work_items(graph: NarrativeGraph, findings: list[dict[str, Any]]) -> str:
    """Coding-agent package for entity shells + world rules."""
    lines: list[str] = [
        "=== ENTITY WORK ITEMS (Bible coding agent — craft clean identity) ===",
        "Beats are MapCog inputs later; your job is a clean cast/loc/prop bible those beats attach to.",
        "Merge aliases, drop noise, fill thin significance/summary, set world rules from SOURCE.",
        "",
    ]
    if findings:
        lines.append("OPEN_FINDINGS (must close with ops):")
        for f in findings:
            lines.append(
                f"  - [{f.get('code')}] {f.get('entity_kind')}:{f.get('entity_id')} "
                f"{f.get('detail')} offender={f.get('offender')}"
            )
        lines.append("")
    lines.append("--- FILE cast_registry.json ---")
    for cid, n in (graph.cast or {}).items():
        lines.append(
            json.dumps(
                {
                    "id": cid,
                    "display_name": getattr(n, "display_name", None),
                    "name": getattr(n, "name", None),
                    "aliases": list(getattr(n, "aliases", None) or []),
                    "significance": getattr(n, "significance", None),
                    "summary": getattr(n, "summary", None),
                    "sketch_status": getattr(n, "sketch_status", None),
                },
                ensure_ascii=False,
            )
        )
    lines.append("--- FILE location_registry.json ---")
    for lid, n in (graph.locations or {}).items():
        lines.append(
            json.dumps(
                {
                    "id": lid,
                    "name": getattr(n, "name", None),
                    "significance": getattr(n, "significance", None),
                    "summary": getattr(n, "summary", None),
                    "sketch_status": getattr(n, "sketch_status", None),
                },
                ensure_ascii=False,
            )
        )
    world = getattr(graph, "world", None)
    lines.append("--- FILE world.json ---")
    if world is not None:
        if hasattr(world, "model_dump"):
            lines.append(json.dumps(world.model_dump(mode="json"), ensure_ascii=False)[:2000])
        else:
            lines.append(json.dumps(world if isinstance(world, dict) else {}, ensure_ascii=False)[:2000])
    else:
        lines.append("{}")
    return "\n".join(lines)


def build_graph_edit_user_prompt(
    *,
    source_text: str,
    graph: NarrativeGraph,
    census: Optional[Mapping[str, Any]] = None,
    role: EditRole = "unified",
    creative_freedom: str = "balanced",
    graph_path: str = "",
    findings: Optional[list[dict[str, Any]]] = None,
) -> str:
    packet = build_det_active_schema(
        census=census,
        extract=(census or {}).get("extract") if isinstance(census, Mapping) else None,
        graph=graph,
        culled=getattr(graph, "culled_items", None),
    )
    schema_text = render_det_active_schema_for_prompt(packet, max_chars=6000)
    graph_dump = graph.model_dump(mode="json")
    compact = {
        "claim_meta": graph_dump.get("claim_meta"),
        "story_spine": graph_dump.get("story_spine"),
        "world": {
            k: graph_dump.get("world", {}).get(k)
            for k in ("era", "culture", "technology_level", "principles", "architecture_style")
        },
        "cast": {
            cid: {
                "name": n.get("name"),
                "display_name": n.get("display_name"),
                "summary": n.get("summary"),
                "significance": n.get("significance"),
                "sketch_status": n.get("sketch_status"),
                "aliases": n.get("aliases"),
            }
            for cid, n in (graph_dump.get("cast") or {}).items()
        },
        "locations": {
            lid: {
                "name": n.get("name"),
                "summary": n.get("summary"),
                "significance": n.get("significance"),
                "sketch_status": n.get("sketch_status"),
            }
            for lid, n in (graph_dump.get("locations") or {}).items()
        },
        "beats": {
            bid: {
                "title": b.get("title"),
                "beat_intent": b.get("beat_intent"),
                "entry_state": b.get("entry_state"),
                "exit_state": b.get("exit_state"),
                "what_happens": b.get("what_happens"),
                "line": b.get("line"),
                "prose_span": (b.get("prose_span") or "")[:400],
                "cast_present": b.get("cast_present"),
                "primary_location": b.get("primary_location"),
                "frame_ids": b.get("frame_ids"),
            }
            for bid, b in (graph_dump.get("beats") or {}).items()
        },
        "frames": {
            fid: {
                "parent_beat_id": f.get("parent_beat_id"),
                "narrative_beat": f.get("narrative_beat"),
                "cast_ids": f.get("cast_ids"),
                "location_id": f.get("location_id"),
            }
            for fid, f in (graph_dump.get("frames") or {}).items()
        },
        "beat_order": graph_dump.get("beat_order"),
        "frame_order": graph_dump.get("frame_order"),
    }
    graph_json = json.dumps(compact, indent=2, ensure_ascii=False)
    if len(graph_json) > 16000:
        graph_json = graph_json[:15980] + "\n… [truncated]\n"

    usage = field_usage_for_prompt(stage1_only=True, max_chars=3500)
    parts = [
        f"GRAPH_FILE: {graph_path or 'graph/narrative_graph.json'}",
        f"creative_freedom: {creative_freedom}",
        _role_focus(role),
        "",
        usage,
        "",
        "DET_ACTIVE_SCHEMA:",
        schema_text,
        "",
        "PROPOSED_GRAPH (structured document — patch via ops):",
        graph_json,
    ]
    if role in {"story", "unified"}:
        # Prefer caller-supplied package when present (already roster + narrative);
        # otherwise rebuild both audits.
        if findings is not None:
            merged = list(findings)
        else:
            merged = audit_beat_rosters(graph) + audit_narrative_quality(graph)
        parts.extend(
            [
                "",
                _build_story_work_items(graph, merged),
                "",
                "TASK:",
                "1) Close EVERY OPEN_FINDING (roster codes AND thin narrative codes).",
                "2) Verify cast_present against each SOURCE_SPAN (on-stage only).",
                "3) Sync each hero frame cast_ids/location_id to its parent beat.",
                "4) Craft spine + every true beat's intent/entry/exit/what_happens + frame narrative_beat.",
                "5) Remember: true beats are MapCog input units; do NOT invent multi-cam ranks.",
                "6) Do not re-introduce cast names that fail the span check.",
            ]
        )
    else:
        entity_findings = (
            list(findings) if findings is not None else audit_entity_shell_quality(graph)
        )
        parts.extend(
            [
                "",
                "SOURCE (full):",
                (source_text or "")[:14000],
                "",
                _build_bible_work_items(graph, entity_findings),
                "",
                "TASK:",
                "1) Merge duplicate cast/loc shells; drop noise; confirm keepers.",
                "2) Close EVERY OPEN entity finding (thin significance/summary/world).",
                "3) Canonical display_name/name + aliases; loc_* only for places.",
                "4) Do not invent multi-cam or beat topology — Story owns beat narrative.",
            ]
        )
    parts.extend(
        [
            "",
            "Emit CorrectionBatch JSON only — ops applied to the graph file like a coding agent PR.",
        ]
    )
    return "\n".join(parts)


_TITLE_TOKENS = {
    "commander", "captain", "doctor", "dr", "mr", "mrs", "ms", "miss", "sir",
    "lady", "lord", "agent", "general", "colonel", "major", "sergeant",
    "admiral", "chief", "inspector", "professor", "prince", "princess", "king", "queen",
}


def _norm_name(s: str) -> str:
    return " ".join((s or "").lower().replace("_", " ").split())


def _name_tokens(s: str) -> list[str]:
    return [t for t in _norm_name(s).split() if t and t not in _TITLE_TOKENS and len(t) > 1]


def _should_merge_cast_names(a: str, b: str) -> bool:
    """True when two display names are the same person under different labels."""
    na, nb = _norm_name(a), _norm_name(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    ta, tb = set(_name_tokens(a)), set(_name_tokens(b))
    if not ta or not tb:
        return False
    # Shared surname (last significant token) + one is prefix/subset of the other
    if ta & tb:
        # "alsire" in both "commander alsire" and "commander lyron alsire"
        if (ta <= tb or tb <= ta) and len(ta & tb) >= 1:
            return True
        # Overlap of ≥2 content tokens
        if len(ta & tb) >= 2:
            return True
    return False


def _rewrite_cast_refs(graph: NarrativeGraph, drop: str, into: str) -> None:
    for beat in (graph.beats or {}).values():
        cp = list(getattr(beat, "cast_present", None) or [])
        if drop in cp:
            beat.cast_present = [into if x == drop else x for x in cp]
            # de-dupe preserving order
            seen: set[str] = set()
            beat.cast_present = [x for x in beat.cast_present if not (x in seen or seen.add(x))]  # type: ignore[func-returns-value]
    for fr in (graph.frames or {}).values():
        cids = list(getattr(fr, "cast_ids", None) or [])
        if drop in cids:
            fr.cast_ids = [into if x == drop else x for x in cids]
            seen2: set[str] = set()
            fr.cast_ids = [x for x in fr.cast_ids if not (x in seen2 or seen2.add(x))]  # type: ignore[func-returns-value]


def _rewrite_loc_refs(graph: NarrativeGraph, drop: str, into: str) -> None:
    for beat in (graph.beats or {}).values():
        if str(getattr(beat, "primary_location", "") or "") == drop:
            try:
                beat.primary_location = into
            except Exception:  # noqa: BLE001
                pass
    for fr in (graph.frames or {}).values():
        if str(getattr(fr, "location_id", "") or "") == drop:
            try:
                fr.location_id = into
            except Exception:  # noqa: BLE001
                pass


def purge_dropped_entities(graph: NarrativeGraph) -> dict[str, int]:
    """Hard-remove nodes with sketch_status=dropped (and scrub refs)."""
    removed = {"cast": 0, "location": 0, "prop": 0}
    for kind, reg in (
        ("cast", graph.cast),
        ("location", graph.locations),
        ("prop", graph.props),
    ):
        for eid in list((reg or {}).keys()):
            node = reg.get(eid)
            if node is None:
                continue
            st = str(getattr(node, "sketch_status", "") or "").lower()
            if st != "dropped":
                continue
            if kind == "cast":
                for beat in (graph.beats or {}).values():
                    cp = list(getattr(beat, "cast_present", None) or [])
                    if eid in cp:
                        beat.cast_present = [x for x in cp if x != eid]
                for fr in (graph.frames or {}).values():
                    cids = list(getattr(fr, "cast_ids", None) or [])
                    if eid in cids:
                        fr.cast_ids = [x for x in cids if x != eid]
            elif kind == "location":
                for beat in (graph.beats or {}).values():
                    if str(getattr(beat, "primary_location", "") or "") == eid:
                        try:
                            beat.primary_location = ""
                        except Exception:  # noqa: BLE001
                            pass
                for fr in (graph.frames or {}).values():
                    if str(getattr(fr, "location_id", "") or "") == eid:
                        try:
                            fr.location_id = ""
                        except Exception:  # noqa: BLE001
                            pass
            try:
                del reg[eid]
                removed[kind] += 1
            except Exception:  # noqa: BLE001
                pass
    return removed


def _dedupe_entity_aliases(graph: NarrativeGraph) -> dict[str, Any]:
    """Merge obvious duplicate cast/loc shells (substring / shared surname).

    Examples: cast_commander_alsire → cast_commander_lyron_alsire,
    loc_petey_shop → loc_peteys_tailor_shop.
    Prefers confirmed over dropped/proposed; longer canonical display name wins.
    """
    merged = 0

    def _cast_rank(cid: str, node: Any) -> tuple:
        st = str(getattr(node, "sketch_status", "") or "")
        conf = 2 if st == "confirmed" else (0 if st == "dropped" else 1)
        name = _norm_name(getattr(node, "display_name", None) or getattr(node, "name", None) or cid)
        # Prefer more content tokens (Commander Lyron Alsire > Commander Alsire)
        tokens = _name_tokens(name)
        return (conf, len(tokens), len(name), -len(cid))

    cast_ids = list((graph.cast or {}).keys())
    for i, cid in enumerate(cast_ids):
        if cid not in graph.cast:
            continue
        node = graph.cast[cid]
        name = getattr(node, "display_name", None) or getattr(node, "name", None) or cid
        for cid2 in cast_ids[i + 1 :]:
            if cid2 not in graph.cast or cid not in graph.cast:
                continue
            node2 = graph.cast[cid2]
            name2 = getattr(node2, "display_name", None) or getattr(node2, "name", None) or cid2
            if not _should_merge_cast_names(str(name), str(name2)):
                continue
            # Keeper = higher rank
            if _cast_rank(cid, node) >= _cast_rank(cid2, node2):
                into, drop = cid, cid2
            else:
                into, drop = cid2, cid
            if drop not in graph.cast or into not in graph.cast:
                continue
            into_node = graph.cast[into]
            drop_node = graph.cast[drop]
            aliases = list(getattr(into_node, "aliases", None) or [])
            drop_name = str(
                getattr(drop_node, "display_name", None) or getattr(drop_node, "name", None) or drop
            )
            for a in (drop_name, drop):
                if a and a not in aliases and _norm_name(a) != _norm_name(
                    getattr(into_node, "display_name", None) or getattr(into_node, "name", None) or into
                ):
                    aliases.append(a)
            try:
                into_node.aliases = aliases
                # Prefer longer display as canonical
                into_disp = str(getattr(into_node, "display_name", None) or getattr(into_node, "name", None) or "")
                drop_disp = str(getattr(drop_node, "display_name", None) or getattr(drop_node, "name", None) or "")
                if len(_name_tokens(drop_disp)) > len(_name_tokens(into_disp)):
                    into_node.display_name = drop_disp
                    into_node.name = drop_disp
                if hasattr(into_node, "sketch_status"):
                    into_node.sketch_status = "confirmed"
            except Exception:  # noqa: BLE001
                pass
            _rewrite_cast_refs(graph, drop, into)
            del graph.cast[drop]
            merged += 1

    # Locations: substring / token-subset merge
    loc_ids = list((graph.locations or {}).keys())
    for i, lid in enumerate(loc_ids):
        if lid not in graph.locations:
            continue
        node = graph.locations[lid]
        name = _norm_name(getattr(node, "name", None) or lid)
        if len(name) < 4:
            continue
        for lid2 in loc_ids[i + 1 :]:
            if lid2 not in graph.locations or lid not in graph.locations:
                continue
            node2 = graph.locations[lid2]
            name2 = _norm_name(getattr(node2, "name", None) or lid2)
            if not name2:
                continue
            ta, tb = set(name.split()), set(name2.split())
            if not (name == name2 or name in name2 or name2 in name or (ta and tb and (ta <= tb or tb <= ta))):
                continue
            into, drop = (lid, lid2) if len(name) >= len(name2) else (lid2, lid)
            if drop not in graph.locations or into not in graph.locations:
                continue
            _rewrite_loc_refs(graph, drop, into)
            del graph.locations[drop]
            merged += 1

    purged = purge_dropped_entities(graph)
    return {"merged": merged, "purged": purged}


def run_graph_edit_on_file(
    project_dir: Path | str,
    *,
    source_text: str = "",
    role: EditRole = "unified",
    allow_llm: bool = True,
    model: str = "",
    creative_freedom: str = "balanced",
    dry_run: bool = False,
    actor: str = "graph_edit_agent",
) -> dict[str, Any]:
    """Load graph file, call LLM editor, apply ops, save (unless dry_run)."""
    project_dir = Path(project_dir)
    from pipeline.graph.store import GraphStore

    store = GraphStore(project_dir)
    if not store.exists():
        raise FileNotFoundError(f"No graph at {store.graph_path}; run lucid_bootstrap first")
    graph = store.load()

    # Topology freeze guard
    meta = dict(getattr(graph, "claim_meta", None) or {})
    if meta.get("topology_frozen") and role in {"bible", "unified"}:
        # Still allow narrative patches after freeze, but strip topology ops later
        pass

    census = {}
    census_path = project_dir / "creative_output" / "census_proposal.json"
    if census_path.is_file():
        try:
            census = json.loads(census_path.read_text(encoding="utf-8"))
            extract_path = project_dir / "creative_output" / "det_extract_proposal.json"
            if extract_path.is_file() and "extract" not in census:
                census["extract"] = json.loads(extract_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            census = {}

    if not source_text.strip():
        pitch = project_dir / "source_files" / "pitch.md"
        if pitch.is_file():
            source_text = pitch.read_text(encoding="utf-8", errors="replace")

    topology_frozen = bool(meta.get("topology_frozen"))
    det_fix_report: dict[str, Any] = {}
    open_findings: list[dict[str, Any]] = []

    # Coding-agent pre-pass: deterministic roster audit + auto-fix before LLM.
    if role in {"story", "unified"} and not topology_frozen:
        try:
            det_fix_report = apply_deterministic_roster_fixes(graph)
            open_findings = list(det_fix_report.get("findings") or [])
            # Narrative quality is advisory for the LLM work package (not auto-rewritten).
            open_findings = open_findings + audit_narrative_quality(graph)
            if not dry_run and (
                int(det_fix_report.get("cast_removed") or 0)
                or int(det_fix_report.get("cast_added") or 0)
                or int(det_fix_report.get("loc_fixed") or 0)
                or int(det_fix_report.get("frames_synced") or 0)
            ):
                graph.build_log.append(
                    f"graph_edit_agent[{role}]: det_roster_fix "
                    f"removed={det_fix_report.get('cast_removed')} "
                    f"added={det_fix_report.get('cast_added')} "
                    f"loc={det_fix_report.get('loc_fixed')} "
                    f"frames={det_fix_report.get('frames_synced')} "
                    f"open_after={len(open_findings)}"
                )
                store.save(graph)
        except Exception as exc:  # noqa: BLE001
            det_fix_report = {"error": str(exc)}
            open_findings = audit_beat_rosters(graph) + audit_narrative_quality(graph)
    elif role in {"story", "unified"}:
        open_findings = audit_beat_rosters(graph) + audit_narrative_quality(graph)
    elif role == "bible":
        open_findings = audit_entity_shell_quality(graph)

    batch: CorrectionBatch
    if allow_llm:
        from pipeline.llm.task_routing import get_sync_graph_edit_client, graph_edit_model

        system = _load_prompt(role)
        user = build_graph_edit_user_prompt(
            source_text=source_text,
            graph=graph,
            census=census,
            role=role,
            creative_freedom=creative_freedom,
            graph_path=str(store.graph_path),
            findings=open_findings if role in {"story", "unified"} else None,
        )
        # Always Grok (xAI) for graph-edit — never DeepSeek global default.
        client = get_sync_graph_edit_client()
        model_name = (model or "").strip() or graph_edit_model()
        if role == "story":
            temperature = 0.2
            max_tokens = 16384
        elif role == "bible":
            temperature = 0.3
            max_tokens = 12288
        else:
            temperature = 0.25
            max_tokens = 16384
        result = client.generate_json(
            schema=correction_batch_json_schema(),
            system_prompt=system,
            prompt=user,
            model=model_name,
            task_hint=f"graph_edit_{role}",
            temperature=temperature,
            max_tokens=max_tokens,
            schema_name="correction_batch",
        )
        if not isinstance(result, dict):
            raise RuntimeError(f"graph_edit LLM returned {type(result).__name__}")
        batch = parse_correction_batch(result)
    else:
        batch = CorrectionBatch(
            ops=[],
            notes="allow_llm=False; deterministic roster pre-pass only",
            meta={"role": role, "det_fix": det_fix_report},
        )

    # Persist raw batch for audit
    claims_dir = project_dir / "creative_output" / "claims"
    claims_dir.mkdir(parents=True, exist_ok=True)
    (claims_dir / f"graph_edit_{role}.json").write_text(
        json.dumps(batch.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    ops = batch.to_ops()
    # If frozen: keep narrative patch/confirm; strip topology-mutation fields
    # and drop structural ops (merge/drop/add/restore).
    if meta.get("topology_frozen"):
        topology_keys = {
            "frame_ids",
            "beat_id",
            "frame_id",
            "beat_order",
            "frame_order",
            "cast_present",
            "cast_ids",
            "primary_location",
            "location_id",
        }
        filtered = []
        for o in ops:
            if o.op not in {"patch", "confirm"}:
                continue
            if o.op == "patch" and o.fields:
                cleaned = {k: v for k, v in o.fields.items() if k not in topology_keys}
                if not cleaned:
                    continue
                o = o.model_copy(update={"fields": cleaned})
            filtered.append(o)
        ops = filtered

    report = apply_correction_ops(graph, ops, actor=f"{actor}:{role}", dry_run=dry_run)
    if not dry_run:
        # Stamp editor meta
        graph.claim_meta = {
            **dict(getattr(graph, "claim_meta", None) or {}),
            "last_graph_edit_role": role,
            "mode": "lucid_bootstrap+graph_edit",
        }
        # Collapse near-duplicate cast/loc shells left by extract (e.g. Lyron aliases)
        try:
            dedupe_report = _dedupe_entity_aliases(graph)
        except Exception:  # noqa: BLE001
            dedupe_report = {}
        post_fix: dict[str, Any] = {}
        if role in {"story", "unified"} and not topology_frozen:
            try:
                post_fix = apply_deterministic_roster_fixes(graph)
                det_fix_report = {
                    **(det_fix_report or {}),
                    "post_llm": {
                        "cast_removed": post_fix.get("cast_removed"),
                        "cast_added": post_fix.get("cast_added"),
                        "loc_fixed": post_fix.get("loc_fixed"),
                        "frames_synced": post_fix.get("frames_synced"),
                        "open_after": len(post_fix.get("findings") or []),
                    },
                }
            except Exception as exc:  # noqa: BLE001
                post_fix = {"error": str(exc)}
        graph.build_log.append(
            f"graph_edit_agent[{role}]: applied={len(report.get('applied') or [])} "
            f"skipped={len(report.get('skipped') or [])} errors={len(report.get('errors') or [])}"
            + (f" dedupe={dedupe_report}" if dedupe_report else "")
            + (
                f" post_det={post_fix.get('cast_removed')}/{post_fix.get('cast_added')}"
                if post_fix and "error" not in post_fix
                else ""
            )
        )
        store.save(graph)
        # Refresh det_active_schema
        try:
            from pipeline.graph.sketch_packet import build_det_active_schema

            packet = build_det_active_schema(
                census=census,
                extract=census.get("extract") if isinstance(census.get("extract"), dict) else None,
                graph=graph,
                culled=getattr(graph, "culled_items", None),
            )
            (project_dir / "creative_output" / "det_active_schema.json").write_text(
                json.dumps(packet, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except Exception:  # noqa: BLE001
            pass

    return {
        "ok": True,
        "role": role,
        "ops_n": len(ops),
        "report": report,
        "graph_path": str(store.graph_path),
        "batch_path": str(claims_dir / f"graph_edit_{role}.json"),
        "dry_run": dry_run,
        "det_fix": det_fix_report,
        "open_findings_n": len(
            (det_fix_report or {}).get("findings") or open_findings or []
        ),
    }


def freeze_topology(project_dir: Path | str, *, by: str = "stage1_approve") -> dict[str, Any]:
    """Stage 1 approve: freeze topology so later agents cannot restructure shells."""
    from pipeline.graph.store import GraphStore

    store = GraphStore(project_dir)
    if not store.exists():
        return {"ok": False, "reason": "no_graph"}
    graph = store.load()
    meta = dict(getattr(graph, "claim_meta", None) or {})
    meta["topology_frozen"] = True
    meta["topology_frozen_by"] = by
    graph.claim_meta = meta
    graph.build_log.append(f"topology_frozen by={by}")
    store.save(graph)
    return {"ok": True, "topology_frozen": True, "graph_path": str(store.graph_path)}


__all__ = [
    "apply_deterministic_roster_fixes",
    "audit_beat_rosters",
    "build_graph_edit_user_prompt",
    "freeze_topology",
    "run_graph_edit_on_file",
]
