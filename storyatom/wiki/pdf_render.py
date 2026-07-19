"""Deterministic US Letter PDF from wiki_model (no LLM).

Renders speaker-blocked dialogue as script-style lines under each beat.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def render_wiki_pdf(wiki_model: dict[str, Any], dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(dest),
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
        title=str(wiki_model.get("title") or "Story Atom Wiki"),
        author="Story Atom",
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle(
        "SA_H1",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=16,
        spaceAfter=10,
        spaceBefore=4,
    )
    h2 = ParagraphStyle(
        "SA_H2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        spaceAfter=6,
        spaceBefore=10,
    )
    h3 = ParagraphStyle(
        "SA_H3",
        parent=styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        spaceAfter=4,
        spaceBefore=8,
    )
    body = ParagraphStyle(
        "SA_Body",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=10,
        leading=13,
        spaceAfter=4,
    )
    item_title = ParagraphStyle(
        "SA_ItemTitle",
        parent=body,
        fontName="Helvetica-Bold",
        spaceBefore=4,
    )
    dialogue_label = ParagraphStyle(
        "SA_DialogueLabel",
        parent=body,
        fontName="Helvetica-Bold",
        fontSize=9,
        textColor="#333333",
        spaceBefore=6,
        spaceAfter=2,
    )
    dialogue_line = ParagraphStyle(
        "SA_DialogueLine",
        parent=body,
        fontName="Helvetica",
        fontSize=10,
        leading=13,
        leftIndent=12,
        spaceAfter=2,
    )
    dialogue_empty = ParagraphStyle(
        "SA_DialogueEmpty",
        parent=body,
        fontName="Helvetica-Oblique",
        fontSize=9,
        textColor="#666666",
        leftIndent=12,
        spaceAfter=4,
    )
    stat_cell = ParagraphStyle(
        "SA_StatCell",
        parent=body,
        fontName="Helvetica-Bold",
        fontSize=14,
        leading=12,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#17324D"),
        spaceAfter=0,
    )

    story: list[Any] = []
    story.append(Paragraph(_esc(wiki_model.get("title") or "Story Atom Wiki"), h1))
    pid = wiki_model.get("project_id")
    if pid:
        story.append(Paragraph(_esc(f"Project ID: {pid}"), body))
    story.append(Spacer(1, 0.15 * inch))

    for section in wiki_model.get("sections") or []:
        story.append(Paragraph(_esc(section.get("heading") or "Section"), h2))
        if section.get("kind") == "stats_grid":
            stat_values = list(section.get("stats") or [])
            if stat_values:
                cells = [
                    Paragraph(
                        f"{_esc(str(stat.get('value', 0)))}<br/><font size=\"7\" color=\"#526577\">{_esc(str(stat.get('label') or 'Total').upper())}</font>",
                        stat_cell,
                    )
                    for stat in stat_values
                ]
                table = Table([cells], colWidths=[doc.width / len(cells)] * len(cells))
                table.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EEF3F7")),
                            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#B8C6D1")),
                            ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CCD6DE")),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 2),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                            ("TOPPADDING", (0, 0), (-1, -1), 7),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                        ]
                    )
                )
                story.append(table)
            story.append(Spacer(1, 0.08 * inch))
            continue
        for line in section.get("body") or []:
            if str(line).strip():
                # Multi-line dialogue bodies
                for part in str(line).split("\n"):
                    if part.strip():
                        if section.get("kind") == "dialogue" or _looks_like_dialogue_line(part):
                            story.append(Paragraph(_esc(part), dialogue_line))
                        else:
                            story.append(Paragraph(_esc(part), body))

        for item in section.get("items") or []:
            kind = str(item.get("kind") or "")
            title = item.get("title") or ""
            text = item.get("text") or ""
            block = item.get("dialogue_block")

            if kind == "dialogue" or (title and str(title).lower() == "dialogue"):
                if title:
                    story.append(Paragraph(_esc(str(title)), dialogue_label))
                if block and isinstance(block, list) and block:
                    for row in block:
                        story.append(Paragraph(_esc(_format_row(row)), dialogue_line))
                elif text:
                    if "(no spoken lines" in str(text).lower():
                        story.append(Paragraph(_esc(str(text)), dialogue_empty))
                    else:
                        for part in str(text).split("\n"):
                            if part.strip():
                                story.append(Paragraph(_esc(part), dialogue_line))
                continue

            if kind == "dialogue_empty":
                if title:
                    story.append(Paragraph(_esc(str(title)), dialogue_label))
                story.append(Paragraph(_esc(str(text) or "(no spoken lines)"), dialogue_empty))
                continue

            if kind == "beat_header":
                if title:
                    story.append(Paragraph(_esc(str(title)), h3))
                if text:
                    story.append(Paragraph(_esc(str(text)), body))
                continue

            if title:
                story.append(Paragraph(_esc(str(title)), item_title))
            if text:
                for part in str(text).split("\n"):
                    if part.strip():
                        story.append(Paragraph(_esc(part), body))

        story.append(Spacer(1, 0.08 * inch))

    doc.build(story)
    return dest


def _format_row(row: dict[str, Any]) -> str:
    name = str(row.get("speaker_name") or row.get("speaker_id") or "UNKNOWN").upper()
    direction = str(row.get("direction") or "").strip()
    line = str(row.get("line") or "").strip()
    if direction:
        return f"{name} ({direction}): {line}"
    return f"{name}: {line}"


def _looks_like_dialogue_line(text: str) -> bool:
    t = text.strip()
    if not t or ":" not in t[:64]:
        return False
    left = t.split(":", 1)[0].strip()
    return bool(left) and left.upper() == left and len(left) < 48


def _esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )
