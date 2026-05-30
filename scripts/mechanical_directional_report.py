#!/usr/bin/env python3
"""Mechanical directional/continuity debrief PDF.

Standard-paper (Letter), width-constrained. Three mechanical sections:
  1. API CONTACTS    — every captured LLM/media call: inputs + responses
                       (from a prompt-trace prompts.jsonl).
  2. DIRECTION FORMULAS — the deterministic directional-engine solves
                       (camera_facing + per-entity screen geometry) for a
                       scene across its camera directions — the geometry that
                       replaces LLM spatial guessing.
  3. RENDERS (PNG)   — every image artifact embedded width-constrained: the
                       cardinal location crops (the camera-view swap), the 2D
                       compositions, and the composed frames.

Nothing here is interpretive — it is a forensic dump for fast debugging.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, so `import pipeline` resolves

from PIL import Image as PILImage
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Image, PageBreak, Table, TableStyle, Preformatted,
)

PAGE = letter
MARGIN = 0.6 * inch
AVAIL_W = PAGE[0] - 2 * MARGIN

# All reports land in the operator's Downloads by default (override with MORPHEUSWIRE_REPORTS_DIR).
DEFAULT_REPORTS_DIR = Path(os.getenv("MORPHEUSWIRE_REPORTS_DIR", str(Path.home() / "Downloads")))


def _styles():
    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle("h1b", parent=ss["Heading1"], fontSize=16, spaceAfter=8, textColor=colors.HexColor("#1b2230")))
    ss.add(ParagraphStyle("h2b", parent=ss["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#3a4660")))
    ss.add(ParagraphStyle("mono", parent=ss["Code"], fontSize=7.2, leading=8.6))
    ss.add(ParagraphStyle("small", parent=ss["Normal"], fontSize=8, leading=10))
    ss.add(ParagraphStyle("cap", parent=ss["Normal"], fontSize=8, textColor=colors.HexColor("#6f7f9f"), spaceAfter=6))
    return ss


def _trunc(v: Any, n: int = 1400) -> str:
    s = v if isinstance(v, str) else json.dumps(v, default=str, ensure_ascii=False)
    s = s.replace("\t", "  ")
    return s if len(s) <= n else s[:n] + f"\n…<truncated {len(s)-n} chars>"


def _img_flowable(path: Path, max_w: float = AVAIL_W, cap: str = "", ss=None):
    try:
        with PILImage.open(path) as im:
            w, h = im.size
        scale = min(max_w / w, 1.0)
        iw, ih = w * scale, h * scale
        # cap height so a wide image still fits on a page
        if ih > 4.2 * inch:
            ih = 4.2 * inch
            iw = ih * (w / h)
        flow = [Image(str(path), width=iw, height=ih)]
        if cap and ss:
            flow.append(Paragraph(cap, ss["cap"]))
        return flow
    except Exception as exc:  # noqa: BLE001
        return [Paragraph(f"[render unavailable: {path.name} — {exc}]", ss["small"] if ss else getSampleStyleSheet()["Normal"])]


def _api_contacts(trace_path: Path, ss) -> list:
    flow = [Paragraph("API Contacts (inputs + responses)", ss["h1b"])]
    if not trace_path or not trace_path.exists():
        flow.append(Paragraph("No prompt-trace JSONL provided.", ss["small"]))
        return flow
    rows = [json.loads(l) for l in trace_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    flow.append(Paragraph(f"{len(rows)} captured calls from {trace_path}", ss["cap"]))
    for i, r in enumerate(rows, 1):
        phase = r.get("caller") or r.get("phase") or "?"
        model = r.get("model") or r.get("provider") or "?"
        kind = r.get("kind") or r.get("request_kind") or "call"
        temp = r.get("temperature")
        sysp = r.get("system") or ""
        msgs = r.get("messages") or r.get("prompt") or r.get("input") or r.get("request") or ""
        msgs_s = msgs if isinstance(msgs, str) else json.dumps(msgs, default=str, ensure_ascii=False)
        inp = f"[system]\n{sysp}\n\n[messages]\n{msgs_s}" if sysp else msgs_s
        out = r.get("response_text") or r.get("response") or r.get("output") or r.get("text") or ""
        hdr = f"#{i} · {kind} · model={model} · phase={phase}" + (f" · temp={temp}" if temp is not None else "")
        flow.append(Paragraph(hdr, ss["h2b"]))
        flow.append(Paragraph("INPUT:", ss["small"]))
        flow.append(Preformatted(_trunc(inp), ss["mono"]))
        flow.append(Paragraph("RESPONSE:", ss["small"]))
        flow.append(Preformatted(_trunc(out), ss["mono"]))
        flow.append(Spacer(1, 6))
    return flow


def _direction_formulas(ss) -> list:
    """Live deterministic engine solves — the 'direction formulas generated'."""
    flow = [Paragraph("Direction Formulas (deterministic engine solves)", ss["h1b"])]
    try:
        from pipeline.directional import DirectionalProvider, to_frame_cast_fields
    except Exception as exc:  # noqa: BLE001
        flow.append(Paragraph(f"[engine unavailable: {exc}]", ss["small"]))
        return flow
    p = DirectionalProvider()
    env = {"id": "tailor", "grid": {"width": 8, "depth": 8},
           "walls": [{"side": "north", "desc": "shelving + window"}, {"side": "south", "desc": "fitting area"},
                     {"side": "east", "desc": "thread wall"}, {"side": "west", "desc": "door"}],
           "structures": [{"id": "cutting_table", "pos": {"x": 0, "z": 0}, "desc": "cutting table", "landmark": True}]}
    cast = [{"id": "cast_ana", "kind": "cast", "pos": {"x": -1.5, "z": 0}, "facing": "cast_tailor", "looking_at": "cast_tailor"},
            {"id": "cast_tailor", "kind": "cast", "pos": {"x": 1.5, "z": 0}, "facing": "cast_ana", "looking_at": "cast_ana"}]
    shots = [("master (cam pos z+4 facing north)", {"mode": "global", "pos": {"x": 0, "z": 4}, "facing": "north"}),
             ("OTS onto ana (reverse over tailor shoulder)", {"mode": "focus", "on": "cast_ana", "ots": "cast_tailor"}),
             ("OTS onto tailor (reverse over ana shoulder)", {"mode": "focus", "on": "cast_tailor", "ots": "cast_ana"})]
    flow.append(Paragraph("Scene: ANA (west seat) + TAILOR (east seat) across the cutting table. "
                          "The engine solves screen geometry from one top-down XZ model — each shot "
                          "yields a different camera_facing → a different cardinal location crop is used (the camera-view swap).", ss["cap"]))
    for label, cam in shots:
        solve = p.solve_frame(env, cast, cam)
        flow.append(Paragraph(f"SHOT: {label}  →  camera_facing = <b>{solve['camera_facing']}</b>  →  uses crop loc_tailor_shop_{solve['camera_facing']}.png", ss["h2b"]))
        data = [["entity", "screen_position", "depth", "head_facing", "body_facing", "eye_direction", "off_screen"]]
        for e in solve["entities"]:
            f = to_frame_cast_fields(e)
            data.append([e["id"], f["position"], f["depth"], f["head_facing"], f["body_facing"], f["eye_direction"], str(e.get("off_screen", False))])
        t = Table(data, colWidths=[1.1*inch, 1.15*inch, 0.85*inch, 0.85*inch, 1.0*inch, 0.95*inch, 0.6*inch])
        t.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2230")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9fb4d8")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        flow.append(t)
        flow.append(Spacer(1, 6))
    return flow


def _renders(groups: list[tuple[str, list[Path]]], ss) -> list:
    flow = [Paragraph("Renders (PNG, width-constrained)", ss["h1b"])]
    for title, paths in groups:
        paths = [p for p in paths if p.exists()]
        if not paths:
            continue
        flow.append(Paragraph(title, ss["h2b"]))
        for p in paths:
            flow.extend(_img_flowable(p, cap=p.name, ss=ss))
            flow.append(Spacer(1, 4))
    return flow


def _contact_ledger(continuity_path: Path | None, ss) -> list:
    """The mechanical all-contact ledger: every continuity contact point + its source signal."""
    flow = [Paragraph("Contact-Point Ledger (engine | llm | fallback)", ss["h1b"])]
    if not continuity_path or not Path(continuity_path).exists():
        flow.append(Paragraph("No continuity contact report captured for this run.", ss["small"]))
        return flow
    rows: list[dict] = []
    try:
        for line in Path(continuity_path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    except Exception as exc:  # noqa: BLE001
        flow.append(Paragraph(f"[ledger read failed: {exc}]", ss["small"]))
        return flow
    from collections import Counter, defaultdict
    by_cp: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        by_cp[str(r.get("contact_point", "?"))][str(r.get("source", "?"))] += 1
    flow.append(Paragraph(f"{len(rows)} contact records. Any <b>llm</b>/<b>fallback</b> count is a contact point NOT driven by the deterministic engine — the debug signal.", ss["cap"]))
    data = [["contact_point", "engine", "llm", "fallback", "mechanical", "other"]]
    for cp, c in sorted(by_cp.items()):
        other = sum(v for k, v in c.items() if k not in ("engine", "llm", "fallback", "mechanical"))
        data.append([cp, str(c.get("engine", 0)), str(c.get("llm", 0)), str(c.get("fallback", 0)), str(c.get("mechanical", 0)), str(other)])
    t = Table(data, colWidths=[2.4*inch, 0.7*inch, 0.6*inch, 0.8*inch, 1.0*inch, 0.6*inch])
    t.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2230")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9fb4d8")),
    ]))
    flow.append(t)
    flow.append(Spacer(1, 8))
    flow.append(Paragraph("Records (contact · frame · [source] payload):", ss["h2b"]))
    for r in rows[:80]:
        pl = json.dumps(r.get("payload", {}), default=str)[:280]
        flow.append(Preformatted(f"{r.get('contact_point','?')} · {r.get('frame_id','')} · [{r.get('source','')}] {pl}", ss["mono"]))
    if len(rows) > 80:
        flow.append(Paragraph(f"…+{len(rows)-80} more records", ss["cap"]))
    return flow


def _test_results(tests, ss) -> list:
    """Per-test pass/fail/duration table — the report of ALL tests in the session."""
    flow = [Paragraph("Test Results (all tests)", ss["h1b"])]
    if not tests:
        flow.append(Paragraph("No test results captured for this session.", ss["small"]))
        return flow
    passed = sum(1 for t in tests if t.get("outcome") == "passed")
    failed = sum(1 for t in tests if t.get("outcome") == "failed")
    skipped = sum(1 for t in tests if t.get("outcome") == "skipped")
    total_dur = sum(float(t.get("duration", 0) or 0) for t in tests)
    flow.append(Paragraph(
        f"{len(tests)} tests — <b>{passed} passed</b>, {failed} failed, {skipped} skipped · {total_dur:.2f}s",
        ss["cap"]))
    data = [["test", "outcome", "dur(s)"]]
    style_rows = []
    for i, t in enumerate(tests):
        outcome = str(t.get("outcome", ""))
        data.append([str(t.get("nodeid", ""))[-78:], outcome, f"{float(t.get('duration', 0) or 0):.3f}"])
        col = (colors.HexColor("#c0392b") if outcome == "failed"
               else colors.HexColor("#7f8c8d") if outcome == "skipped"
               else colors.HexColor("#1e8449"))
        style_rows.append(("TEXTCOLOR", (1, i + 1), (1, i + 1), col))
    tbl = Table(data, colWidths=[5.3 * inch, 0.9 * inch, 0.7 * inch])
    tbl.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2230")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9fb4d8")),
    ] + style_rows))
    flow.append(tbl)
    fails = [t for t in tests if t.get("outcome") in ("failed", "error") and t.get("detail")]
    if fails:
        flow.append(Spacer(1, 8))
        flow.append(Paragraph("Failure details", ss["h2b"]))
        for t in fails:
            flow.append(Paragraph(str(t.get("nodeid", ""))[-80:], ss["small"]))
            flow.append(Preformatted(str(t.get("detail", ""))[:1800], ss["mono"]))
    return flow


def build_report(out: Path, *, tests=None, trace: Path | None = None, continuity: Path | None = None,
                 cardinals: Path | None = None, compositions=(), frames=(), schematic: Path | None = None,
                 project_dir: Path | None = None, include_formulas: bool = False) -> Path:
    """Build the mechanical debrief PDF. Returns the output path. Defaults output to Downloads."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # Auto-discover renders from a project dir when given.
    if project_dir:
        project_dir = Path(project_dir)
        if cardinals is None and (project_dir / "locations" / "variants").exists():
            cardinals = project_dir / "locations" / "variants"
        if not frames and (project_dir / "frames" / "composed").exists():
            frames = sorted((project_dir / "frames" / "composed").glob("*.png"))

    ss = _styles()

    def _has_rows(p) -> bool:
        try:
            return bool(p) and Path(p).exists() and any(
                line.strip() for line in Path(p).read_text(encoding="utf-8").splitlines())
        except Exception:  # noqa: BLE001
            return False

    card_imgs: list[Path] = []
    if cardinals and Path(cardinals).exists():
        for d in ("north", "east", "west", "south"):
            card_imgs += sorted(Path(cardinals).glob(f"*_{d}.png"))
    render_groups = [
        g for g in [
            ("Cardinal location crops — camera-view swap (N → E → W → S)", card_imgs),
            ("2D compositions (engine screen-space layout)", [Path(p) for p in compositions]),
            ("Composed frames", [Path(p) for p in frames]),
            ("Top-down scene schematic", [Path(schematic)] if schematic else []),
        ] if any(Path(p).exists() for p in g[1])
    ]

    # Only emit sections that actually have data — no empty pages.
    sections: list[list] = []
    if tests is not None:
        sections.append(_test_results(tests, ss))
    if _has_rows(trace):
        sections.append(_api_contacts(trace, ss))
    if _has_rows(continuity):
        sections.append(_contact_ledger(continuity, ss))
    if include_formulas:
        sections.append(_direction_formulas(ss))
    if render_groups:
        sections.append(_renders(render_groups, ss))

    story: list = [
        Paragraph("Mechanical Test / Directional / Continuity Debrief", ss["h1b"]),
        Paragraph(f"generated {time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime())} · Letter · width-constrained · sections-with-data only", ss["cap"]),
        Spacer(1, 8),
    ]
    if not sections:
        story.append(Paragraph("No data captured for this run.", ss["small"]))
    for i, sec in enumerate(sections):
        if i:
            story.append(PageBreak())
        story += sec

    doc = SimpleDocTemplate(str(out), pagesize=PAGE, leftMargin=MARGIN, rightMargin=MARGIN,
                            topMargin=MARGIN, bottomMargin=MARGIN, title="Mechanical Directional Debrief")
    doc.build(story)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace", type=Path, default=None, help="prompt-trace prompts.jsonl")
    ap.add_argument("--continuity", type=Path, default=None, help="continuity_contacts.jsonl")
    ap.add_argument("--out", type=Path, default=None, help="output PDF (defaults to Downloads)")
    ap.add_argument("--cardinals", type=Path, default=None)
    ap.add_argument("--compositions", type=Path, nargs="*", default=[])
    ap.add_argument("--frames", type=Path, nargs="*", default=[])
    ap.add_argument("--schematic", type=Path, default=None)
    ap.add_argument("--project-dir", type=Path, default=None)
    args = ap.parse_args()
    out = args.out or (DEFAULT_REPORTS_DIR / f"morpheuswire_directional_debrief_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.pdf")
    path = build_report(out, trace=args.trace, continuity=args.continuity, cardinals=args.cardinals,
                        compositions=args.compositions, frames=args.frames, schematic=args.schematic,
                        project_dir=args.project_dir)
    print(f"PDF written: {path}")


if __name__ == "__main__":
    main()
