#!/usr/bin/env python3
"""Build docs/morpheus_wire_v3.2.mmap from the lean v3.2 plan tree.

Uses SpatialLang .mmap package layout (xsd/) as the MindManager container.
Document.xml is a clean topic tree — no governance StableId encyclopedia.
"""
from __future__ import annotations

import base64
import os
import uuid
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

REPO = Path(__file__).resolve().parents[1]
OUT_MMAP = REPO / "docs" / "morpheus_wire_v3.2.mmap"
TEMPLATE_MMAP = Path(
    r"C:\Users\Nikoles\Documents\0.Blackbox\0.creation_engine\SpatialLang\docs\SpatialLang_v3_8.mmap"
)
MD_SOURCE = REPO / "docs" / "morpheus_wire_v3.2.md"


def oid() -> str:
    return base64.b64encode(uuid.uuid4().bytes).decode("ascii")


def attr(text: str) -> str:
    return xml_escape(text, entities={'"': "&quot;", "'": "&apos;"})


def topic_xml(text: str, children: list | None = None) -> str:
    kids = children or []
    sub = ""
    if kids:
        inner = "".join(topic_xml(t, c) for t, c in kids)
        sub = f"<ap:SubTopics>{inner}</ap:SubTopics>"
    # MindManager SpatialLang style: SubTopics before Text when both present
    body = sub + f'<ap:Text PlainText="{attr(text)}"/>'
    return f'<ap:Topic OId="{oid()}">{body}</ap:Topic>'


# Lean tree = instructional product map (mirrors morpheus_wire_v3.2.md)
TREE: list[tuple[str, list]] = [
    (
        "0. Decree — New architecture",
        [
            (
                "0.1 Production path is NEW",
                [
                    ("Named-agent ensemble over project graph = the pipeline [NEW]", []),
                    ("Hermetic manifest + stage2 node-REP orchestration = RETIRED [RETIRE]", []),
                    ("SpatialLang vendored as Spatial3D = spatial core [PORT]", []),
                    ("Platform shell (auth, economy, queue, Studio, gates, styles, Whisper, tagger, timeline UX) = INHERIT/REBUILD", []),
                ],
            ),
            (
                "0.2 What retired means",
                [
                    ("Not scheduled as default for new projects", []),
                    ("Craft may be absorbed into prompts / mechanical modules", []),
                    ("Code may stay behind flags during migration only", []),
                ],
            ),
            (
                "0.3 Must inherit (non-optional)",
                [
                    ("Parallel beats + 2-step place → neighbor coherence with sensitivities → Phase 3", []),
                    ("Visible image labels on refs only (image_tagger) → Phase 2", []),
                    ("Timeline ops (slots, trims, gaps, transitions) → Phase 5 + Studio + Morpheus", []),
                    ("Morpheus sole chat operator → always-on [REBUILD]", []),
                ],
            ),
            (
                "0.4 Data flow",
                [
                    ("P0 source freeze → P1 outline [GATE OUTLINE]", []),
                    ("P2 Prop + Spatial BUILD → LocationConstruct → camera_views + tags [GATE ENTITY, REFERENCES]", []),
                    ("P3 Beats parallel step1 place / step2 neighbor → Act (ACTS)", []),
                    ("P4 6 cameras → select ≤4 location views by overlap → frames [GATE TIMELINE]", []),
                    ("P5 beat-slot media [GATE VIDEO] · Morpheus always-on", []),
                ],
            ),
        ],
    ),
    (
        "1. Product",
        [
            ("Promise: idea/script → film (MVP), trailer, comic, music video [SOON]", []),
            (
                "Differentiators",
                [
                    ("Graph-first", []),
                    ("SpatialLang-native worlds (construct + camera views)", []),
                    ("Five human gates", []),
                    ("Dirty-targeted re-renders", []),
                    ("Beat-slot timeline", []),
                    ("Neighbor-coherent beats (2-step)", []),
                ],
            ),
            (
                "Scope ladder",
                [
                    ("FILM — MVP full path; model-native audio + Whisper", []),
                    ("TRAILER — next; standalone then derive-from-film", []),
                    ("COMIC — next; pages in Phase 5", []),
                    ("MUSIC VIDEO — SOON; user track; lipsync later", []),
                ],
            ),
        ],
    ),
    (
        "2. UX (shell inherits)",
        [
            ("Keep chrome: landing, auth, home, workspace, export, share, wallet, mobile, gates UI [INHERIT]", []),
            ("Onboarding: idea/upload + style + budget; then scope + creative freedom [REFACTOR]", []),
            (
                "Gates",
                [
                    ("OUTLINE — world/story/scenes/cast", []),
                    ("ENTITY — props + constructs", []),
                    ("REFERENCES — tagged cast/prop/location views", []),
                    ("TIMELINE — beat slots + frames", []),
                    ("VIDEO — clips / stitch", []),
                ],
            ),
            ("Timeline: ordered beat slots; frames reorderable in slot; gap tools; Morpheus operates [INHERIT ops]", []),
        ],
    ),
    (
        "3. Pipeline phases",
        [
            (
                "Phase 0 — Init [REFACTOR]",
                [
                    ("Normalize + freeze sources", []),
                    ("Optional strict seed (zero confidence)", []),
                    ("Assemble prompt stack; pin SpatialLang registry hash", []),
                ],
            ),
            (
                "Phase 1 — Outline [NEW]",
                [
                    ("Wave A parallel: World · Story", []),
                    ("Wave B parallel: Scene · Cast", []),
                    ("GATE OUTLINE · prompt cast photo upload", []),
                ],
            ),
            (
                "Phase 2 — Entities + world construct + refs [NEW+PORT]",
                [
                    ("Parallel: Prop · Spatial BUILD", []),
                    ("Input: graph location slice", []),
                    ("Agent expands sparse place → BUILD SpatialLang", []),
                    ("Engine → LocationConstruct (construct_hash)", []),
                    ("Walkthrough cameras: interior / exterior / environment", []),
                    ("Previz → grids → styled gen → location.camera_views[]", []),
                    ("Tag refs with visible labels; never tag final frames", []),
                    ("GATE ENTITY · GATE REFERENCES", []),
                ],
            ),
            (
                "Phase 3 — Beats + act [NEW+INHERIT]",
                [
                    ("Beat Agent parallel; prose only; no SpatialLang", []),
                    ("Explicit cast_states / prop_states; beat ↔ act 1:1", []),
                    ("Step 1 PLACE + sensitivities[]", []),
                    ("Step 2 COHERENCE with neighbor summaries + sensitivities", []),
                    ("Mechanical bounded repairs + sensitivity ledger", []),
                    ("Act op: ACTS profile; E-repair cap 3", []),
                ],
            ),
            (
                "Phase 4 — Frames [NEW mechanical]",
                [
                    ("Frame freeform agent retired", []),
                    ("6 cameras from act (fixed roles)", []),
                    ("Annotate · 2×3 grid · one gen · dissect", []),
                    ("select_location_views(act_camera, views, max_k=4) by surface/frustum overlap", []),
                    ("Ref budget: cast-state > location views ≤4 > props > continuity", []),
                    ("GATE TIMELINE after slot curation", []),
                ],
            ),
            (
                "Phase 5 — Final media [INHERIT machinery]",
                [
                    ("Film: slots → R2V [SPIKE multi-frame cuts] · Whisper · transitions · GATE VIDEO", []),
                    ("Trailer / comic / music video when scope enabled", []),
                    ("Dirty DAG: construct hash change invalidates acts/frames", []),
                ],
            ),
        ],
    ),
    (
        "4. Graph essentials",
        [
            ("One schema module; retire triple v3/v4 adapters after migration", []),
            ("location: construct ref + camera_views[]", []),
            ("beat: staging, bindings, act pin, slot frames, clip", []),
            ("Contracts live in docs/contracts/ + code — not this map", []),
        ],
    ),
    (
        "5. Agents",
        [
            ("P1: World, Story → Scene, Cast", []),
            ("P2: Prop, Spatial BUILD", []),
            ("P3: Beat×N (2-step) → Act op", []),
            ("P4: mechanical (+ optional validator)", []),
            ("P5: mechanical media", []),
            ("Always: Morpheus [REBUILD] — graph/timeline tools; dirty + cost; gates", []),
            (
                "Prompt scaffold",
                [
                    ("agent_prompts/shared, phase1..5, morpheus, spatial3d/", []),
                    ("spatial3d BUILD/ACTS generated + stamped", []),
                    ("_retired/ = hermetic + stage2 reference only", []),
                    ("Full usage prompts: docs/MORPHEUS_WIRE_V2.1_NEW_ARCHITECTURE.md", []),
                ],
            ),
        ],
    ),
    (
        "6. Spatial3D [PORT]",
        [
            ("From 0.creation_engine/SpatialLang → pipeline/spatial/spatiallang/", []),
            ("Generated BUILD/ACTS → agent_prompts/spatial3d/", []),
            ("Retire mapcog_client · sync_mapcog_spatial3d · MapCog spatial3d path", []),
            ("MW on top: construct, walkthrough, 6-cam, annotate, select≤4, viewer, dirty", []),
            ("Language SoT = SpatialLang repo only — never dump catalog here", []),
        ],
    ),
    (
        "7. Media identity [INHERIT]",
        [
            ("Tag cast/prop/location views", []),
            ("Never tag final frames/video", []),
            ("Rename → force re-tag", []),
        ],
    ),
    (
        "8. Migration",
        [
            ("KEEP: queue, economy, auth, Studio shell, Whisper, tagger, timeline ops, Morpheus surface", []),
            ("REFACTOR: phase drivers, single schema, SpatialLang package, beat slots, 2-step beats", []),
            ("RETIRE: hermetic spine, stage2 orchestration, mapcog path, monolithic active prompts", []),
        ],
    ),
    (
        "9. Build sequence",
        [
            ("M0 — Vendor SpatialLang; bind LocationConstruct; kill mapcog stubs", []),
            ("M1 — Graph spine + camera_views + dirty DAG + beat slots", []),
            ("M2 — P0–P1 agents + prompt tree + OUTLINE + Morpheus align", []),
            ("M3 — P2 Prop/Spatial + walkthrough library + tagger + gates", []),
            ("M4 — P3 2-step beats + Act; P4 6-cam + ≤4 select + timeline", []),
            ("M4.5 — Spikes: multi-frame R2V, overlap scorer, annotation legibility", []),
            ("M5 — Film (then trailer/comic) media + economy confirms", []),
            ("M6 — Trailer derive · music video stub", []),
        ],
    ),
    (
        "10. Blocking spikes only",
        [
            ("Multi-frame R2V as in-clip cuts — else fallback subclips", []),
            ("Location view overlap quality before M4 frame spend", []),
            ("Tagged vs untagged bytes into image models", []),
            ("SpatialLang loop: in-process Python vs Node sidecar", []),
        ],
    ),
    (
        "11. Decisions (short)",
        [
            ("New architecture; old functional orchestration retired", []),
            ("SpatialLang in-tree; MapCog path out", []),
            ("Inherit 2-step neighbor beats, labels, timeline, Morpheus rebuild", []),
            ("LocationConstruct first-class; images = camera views", []),
            ("Frame gen ≤4 location views by overlap", []),
            ("Beat ↔ act 1:1; Beat Agent never writes SpatialLang", []),
            ("Events single-authored by Story; explicit state bindings", []),
            ("Multi-frame R2V preferred path is spike-gated", []),
        ],
    ),
    (
        "12. Doc control",
        [
            ("This mmap: docs/morpheus_wire_v3.2.mmap (product flow)", []),
            ("Markdown twin: docs/morpheus_wire_v3.2.md", []),
            ("Instructional prompts: docs/MORPHEUS_WIRE_V2.1_NEW_ARCHITECTURE.md", []),
            ("SpatialLang: external repo", []),
            ("Contracts: docs/contracts/ + code", []),
            (f"Source markdown: {MD_SOURCE.name}", []),
        ],
    ),
]


def build_document() -> bytes:
    root_children = [(t, c) for t, c in TREE]
    root = topic_xml(
        "Morpheus Wire v3.2 — Product Map (lean NEW architecture)",
        root_children,
    )
    xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<ap:Map xmlns:ap="http://schemas.mindjet.com/MindManager/Application/2003" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:cor="http://schemas.mindjet.com/MindManager/Core/2003" OId="{oid()}" xsi:schemaLocation="http://schemas.mindjet.com/MindManager/Application/2003 http://schemas.mindjet.com/MindManager/Application/2003 http://schemas.mindjet.com/MindManager/Core/2003 http://schemas.mindjet.com/MindManager/Core/2003 http://schemas.mindjet.com/MindManager/Delta/2003 http://schemas.mindjet.com/MindManager/Delta/2003 http://schemas.mindjet.com/MindManager/Primitive/2003 http://schemas.mindjet.com/MindManager/Primitive/2003" xmlns:pri="http://schemas.mindjet.com/MindManager/Primitive/2003">
  <cor:Custom Index="0" Uri="http://schemas.mindjet.com/MindManager/UpdateCompatibility/2004"/>
  <ap:OneTopic>{root}</ap:OneTopic>
</ap:Map>
'''
    return xml.encode("utf-8")


def main() -> None:
    if not TEMPLATE_MMAP.is_file():
        raise SystemExit(f"Template mmap missing: {TEMPLATE_MMAP}")
    doc = build_document()
    OUT_MMAP.parent.mkdir(parents=True, exist_ok=True)

    # Copy xsd entries from SpatialLang package; write new Document.xml
    with zipfile.ZipFile(TEMPLATE_MMAP, "r") as src, zipfile.ZipFile(
        OUT_MMAP, "w", compression=zipfile.ZIP_DEFLATED
    ) as dst:
        for info in src.infolist():
            name = info.filename.replace("\\", "/")
            if name == "Document.xml" or name.endswith("/"):
                continue
            if name.startswith("xsd/"):
                dst.writestr(info, src.read(info.filename))
        # MindManager often expects Document.xml first; write it explicitly
        dst.writestr("Document.xml", doc)

    # Count topics
    count = doc.count(b"<ap:Topic ")
    size = OUT_MMAP.stat().st_size
    print(f"Wrote {OUT_MMAP}")
    print(f"  size={size} bytes topics≈{count}")
    print(f"  mirrors {MD_SOURCE}")


if __name__ == "__main__":
    main()
