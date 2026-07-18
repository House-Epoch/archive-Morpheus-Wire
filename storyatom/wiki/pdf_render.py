"""Deterministic US Letter PDF from wiki_model (no LLM)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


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

    story: list[Any] = []
    story.append(Paragraph(_esc(wiki_model.get("title") or "Story Atom Wiki"), h1))
    pid = wiki_model.get("project_id")
    if pid:
        story.append(Paragraph(_esc(f"Project ID: {pid}"), body))
    story.append(Spacer(1, 0.15 * inch))

    for section in wiki_model.get("sections") or []:
        story.append(Paragraph(_esc(section.get("heading") or "Section"), h2))
        for line in section.get("body") or []:
            if str(line).strip():
                story.append(Paragraph(_esc(str(line)), body))
        for item in section.get("items") or []:
            title = item.get("title") or ""
            text = item.get("text") or ""
            if title:
                story.append(Paragraph(_esc(str(title)), item_title))
            if text:
                story.append(Paragraph(_esc(str(text)), body))
        story.append(Spacer(1, 0.08 * inch))

    doc.build(story)
    return dest


def _esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )
