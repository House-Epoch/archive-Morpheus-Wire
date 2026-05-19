#!/usr/bin/env python3
"""Generate a mechanical PDF of per-frame prompts for a project.

The report is intentionally literal: it loads the canonical graph, runs the
current prompt assembler for each FrameNode, and prints the fields that drive
the image prompt plus the exact prompt text handed to the frame renderer.
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from pipeline.graph.prompt_assembler import assemble_frame_prompt, assemble_video_prompt
from pipeline.graph.schema import NarrativeGraph


DEJAVU = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
DEJAVU_MONO = Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")


def _register_fonts() -> tuple[str, str]:
    body = "Helvetica"
    mono = "Courier"
    if DEJAVU.exists():
        pdfmetrics.registerFont(TTFont("DejaVuSans", str(DEJAVU)))
        body = "DejaVuSans"
    if DEJAVU_MONO.exists():
        pdfmetrics.registerFont(TTFont("DejaVuSansMono", str(DEJAVU_MONO)))
        mono = "DejaVuSansMono"
    return body, mono


BODY_FONT, MONO_FONT = _register_fonts()


def _load_graph(project_dir: Path) -> NarrativeGraph:
    graph_path = project_dir / "graph" / "narrative_graph.json"
    if not graph_path.exists():
        raise FileNotFoundError(f"Missing graph file: {graph_path}")
    return NarrativeGraph.model_validate_json(graph_path.read_text(encoding="utf-8"))


def _clean(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "value"):
        value = getattr(value, "value")
    if isinstance(value, (list, tuple, set)):
        return ", ".join(_clean(item) for item in value if _clean(item))
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def _join_ids(values: list[Any]) -> str:
    cleaned = [_clean(value) for value in values if _clean(value)]
    return ", ".join(cleaned) if cleaned else "(none)"


def _dialogue_summary(frame: Any) -> str:
    turns = getattr(frame, "dialogue", []) or []
    if not turns:
        return "none"
    lines: list[str] = []
    for turn in turns:
        speaker = _clean(getattr(turn, "speaker_tag", "")) or _clean(getattr(turn, "cast_id", "")) or "speaker"
        text = _clean(getattr(turn, "text", ""))
        tone = _clean(getattr(turn, "tone_delivery", ""))
        suffix = f" [{tone}]" if tone else ""
        lines.append(f"{speaker}: {text}{suffix}")
    return "\n".join(lines)


def _visible_cast_summary(graph: NarrativeGraph, frame: Any) -> str:
    rows: list[str] = []
    for item in getattr(frame, "cast_visible", []) or []:
        cast_id = _clean(getattr(item, "cast_id", ""))
        node = graph.cast.get(cast_id)
        name = _clean(getattr(node, "name", "")) or _clean(getattr(node, "display_name", ""))
        label = f"{cast_id}"
        if name:
            label += f" ({name})"
        details = []
        for field_name in (
            "position",
            "depth",
            "eye_direction",
            "head_facing",
            "body_facing",
            "posture",
            "state",
            "action",
            "movement",
            "acting_cue",
            "interaction_document",
        ):
            value = _clean(getattr(item, field_name, ""))
            if value:
                details.append(f"{field_name}: {value}")
        props_held = _clean(getattr(item, "props_held", []))
        if props_held:
            details.append(f"props_held: {props_held}")
        props_interacted = _clean(getattr(item, "props_interacted", []))
        if props_interacted:
            details.append(f"props_interacted: {props_interacted}")
        details_text = "; ".join(details)
        rows.append(f"{label}: {details_text}" if details_text else label)
    return "\n".join(rows) if rows else "(none)"


def _visible_prop_summary(frame: Any) -> str:
    rows: list[str] = []
    for item in getattr(frame, "prop_visible", []) or []:
        prop_id = _clean(getattr(item, "prop_id", ""))
        action = _clean(getattr(item, "interaction_document", "")) or _clean(getattr(item, "state", ""))
        rows.append(f"{prop_id}: {action}" if action else prop_id)
    return "\n".join(rows) if rows else "(none)"


def _paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    escaped = escape(text or "")
    escaped = escaped.replace("\n", "<br/>")
    return Paragraph(escaped, style)


def _wrapped_lines(text: str, width: int = 118) -> list[str]:
    lines: list[str] = []
    for raw_line in (text or "").splitlines() or [""]:
        if not raw_line:
            lines.append("")
            continue
        wrapped = textwrap.wrap(
            raw_line,
            width=width,
            replace_whitespace=False,
            drop_whitespace=False,
            break_long_words=False,
            break_on_hyphens=False,
        )
        if not wrapped:
            wrapped = textwrap.wrap(raw_line, width=width, break_long_words=True)
        lines.extend(wrapped or [""])
    return lines


def _add_code_block(story: list[Any], text: str, style: ParagraphStyle, lines_per_block: int = 42) -> None:
    lines = _wrapped_lines(text)
    for start in range(0, len(lines), lines_per_block):
        chunk = "\n".join(lines[start : start + lines_per_block])
        story.append(_paragraph(chunk, style))
        story.append(Spacer(1, 0.06 * inch))


def _field_table(rows: list[tuple[str, str]], styles: dict[str, ParagraphStyle]) -> Table:
    table_data = [
        [_paragraph(label, styles["table_label"]), _paragraph(value or "(none)", styles["table_body"])]
        for label, value in rows
    ]
    table = Table(table_data, colWidths=[1.55 * inch, 5.25 * inch], hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c8c8c8")),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f0f0f0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _saved_prompt_match(project_dir: Path, frame_id: str, assembled: dict[str, Any]) -> str:
    saved_path = project_dir / "frames" / "prompts" / f"{frame_id}_image.json"
    if not saved_path.exists():
        return "no saved image prompt file"
    try:
        saved = json.loads(saved_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return f"saved prompt JSON error: {exc}"
    return "yes" if saved.get("prompt") == assembled.get("prompt") else "no"


def _page_footer(canvas: Any, doc: SimpleDocTemplate) -> None:
    canvas.saveState()
    canvas.setFont(BODY_FONT, 7)
    canvas.setFillColor(colors.HexColor("#666666"))
    canvas.drawRightString(
        doc.pagesize[0] - doc.rightMargin,
        0.35 * inch,
        f"Frame Prompt Mechanical Report - page {doc.page}",
    )
    canvas.restoreState()


def build_pdf(project_dir: Path, output_path: Path, include_video: bool = False) -> None:
    graph = _load_graph(project_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=letter,
        rightMargin=0.55 * inch,
        leftMargin=0.55 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
        title="Frame Prompt Mechanical Report",
    )
    base_styles = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle(
            "MechanicalTitle",
            parent=base_styles["Title"],
            fontName=BODY_FONT,
            fontSize=18,
            leading=22,
            alignment=TA_CENTER,
            spaceAfter=10,
        ),
        "h1": ParagraphStyle(
            "MechanicalHeading",
            parent=base_styles["Heading1"],
            fontName=BODY_FONT,
            fontSize=12,
            leading=15,
            spaceBefore=8,
            spaceAfter=5,
        ),
        "h2": ParagraphStyle(
            "MechanicalSubheading",
            parent=base_styles["Heading2"],
            fontName=BODY_FONT,
            fontSize=9.5,
            leading=12,
            spaceBefore=7,
            spaceAfter=4,
        ),
        "body": ParagraphStyle(
            "MechanicalBody",
            parent=base_styles["BodyText"],
            fontName=BODY_FONT,
            fontSize=8.5,
            leading=11,
            spaceAfter=5,
        ),
        "table_label": ParagraphStyle(
            "MechanicalTableLabel",
            parent=base_styles["BodyText"],
            fontName=BODY_FONT,
            fontSize=7.5,
            leading=9,
        ),
        "table_body": ParagraphStyle(
            "MechanicalTableBody",
            parent=base_styles["BodyText"],
            fontName=BODY_FONT,
            fontSize=7.5,
            leading=9,
        ),
        "code": ParagraphStyle(
            "MechanicalCode",
            parent=base_styles["Code"],
            fontName=MONO_FONT,
            fontSize=6.25,
            leading=7.5,
            borderColor=colors.HexColor("#d7d7d7"),
            borderWidth=0.25,
            borderPadding=4,
            backColor=colors.HexColor("#fbfbfb"),
            spaceAfter=3,
        ),
    }

    frame_ids = list(graph.frame_order) or sorted(graph.frames)
    story: list[Any] = []
    story.append(_paragraph("Frame Prompt Mechanical Report", styles["title"]))
    summary_rows = [
        ("Project", f"{graph.project.project_id} - {graph.project.title or '(untitled)'}"),
        ("Project dir", project_dir.as_posix()),
        ("Generated", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Graph frames", str(len(graph.frames))),
        ("Frame order", str(len(frame_ids))),
        ("Prompt source", "assemble_frame_prompt(graph, frame_id, project_dir)"),
        ("Assembler contract", "FrameNode plus FramePromptNode. Dialogue and audio fields are excluded from image prompt generation."),
        ("Video included", "yes" if include_video else "no"),
    ]
    story.append(_field_table(summary_rows, styles))
    story.append(Spacer(1, 0.12 * inch))

    index_rows = [["Frame", "Beat", "Visible cast", "Dialogue", "Saved prompt match"]]
    assembled_prompts: dict[str, dict[str, Any]] = {}
    for frame_id in frame_ids:
        frame = graph.frames.get(frame_id)
        if frame is None:
            continue
        assembled = assemble_frame_prompt(graph, frame_id, project_dir=project_dir)
        assembled_prompts[frame_id] = assembled
        index_rows.append(
            [
                frame_id,
                _clean(getattr(frame, "parent_beat_id", "")) or _clean(getattr(frame, "scene_id", "")),
                _join_ids(list(getattr(frame, "cast_ids", []) or [])),
                "yes" if getattr(frame, "dialogue", []) else "no",
                _saved_prompt_match(project_dir, frame_id, assembled),
            ]
        )

    index_table = Table(index_rows, colWidths=[0.75 * inch, 2.15 * inch, 2.25 * inch, 0.7 * inch, 0.95 * inch])
    index_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cccccc")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9e9e9")),
                ("FONTNAME", (0, 0), (-1, 0), BODY_FONT),
                ("FONTSIZE", (0, 0), (-1, -1), 6.5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(_paragraph("Frame Index", styles["h1"]))
    story.append(index_table)
    story.append(PageBreak())

    for offset, frame_id in enumerate(frame_ids, start=1):
        frame = graph.frames.get(frame_id)
        if frame is None:
            continue
        assembled = assembled_prompts.get(frame_id) or assemble_frame_prompt(graph, frame_id, project_dir=project_dir)
        prompt_text = _clean(assembled.get("prompt", ""))
        story.append(_paragraph(f"{offset:03d}. {frame_id}", styles["h1"]))
        story.append(
            _field_table(
                [
                    ("Beat", _clean(getattr(frame, "parent_beat_id", "")) or _clean(getattr(frame, "scene_id", ""))),
                    ("Sequence", str(getattr(frame, "sequence_index", ""))),
                    ("Location", _clean(getattr(frame, "location_id", ""))),
                    ("Visible cast", _visible_cast_summary(graph, frame)),
                    ("Visible props", _visible_prop_summary(frame)),
                    ("Dialogue on frame", _dialogue_summary(frame)),
                    ("Image size", _clean(assembled.get("size", ""))),
                    ("Output path", _clean(assembled.get("out_path", ""))),
                    ("Reference images", _join_ids(list(assembled.get("reference_images", []) or []))),
                    ("Saved prompt match", _saved_prompt_match(project_dir, frame_id, assembled)),
                ],
                styles,
            )
        )
        story.append(_paragraph("FrameNode Visual Source Fields", styles["h2"]))
        story.append(
            _field_table(
                [
                    ("shot_description", _clean(getattr(frame, "shot_description", ""))),
                    ("background_visual_description", _clean(getattr(frame, "background_visual_description", ""))),
                    ("lighting", _clean(getattr(frame, "lighting", ""))),
                    ("emotion", _clean(getattr(frame, "emotion", ""))),
                ],
                styles,
            )
        )
        story.append(_paragraph("Exact Image Frame Prompt", styles["h2"]))
        _add_code_block(story, prompt_text, styles["code"])

        if include_video:
            video_prompt = assemble_video_prompt(graph, frame_id, project_dir=project_dir)
            story.append(_paragraph("Paired Video Prompt", styles["h2"]))
            _add_code_block(story, _clean(video_prompt.get("prompt", "")), styles["code"])

        if offset != len(frame_ids):
            story.append(PageBreak())

    doc.build(story, onFirstPage=_page_footer, onLaterPages=_page_footer)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a mechanical PDF of assembled frame prompts.")
    parser.add_argument("--project-dir", required=True, type=Path, help="Project directory containing graph/narrative_graph.json")
    parser.add_argument("--output", type=Path, help="Output PDF path. Defaults to project reports/frame_prompts_mechanical.pdf")
    parser.add_argument("--include-video", action="store_true", help="Also include paired per-frame video prompts")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    output = args.output or (project_dir / "reports" / "frame_prompts_mechanical.pdf")
    build_pdf(project_dir, output.resolve(), include_video=args.include_video)
    print(output.resolve())


if __name__ == "__main__":
    main()
