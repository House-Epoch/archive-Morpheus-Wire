from __future__ import annotations

from pathlib import Path


def extract_text(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    # Empty paragraphs are kept. v1 dropped them, which quietly deleted the only
    # marker most manuscripts have for a break — and deciding a blank line is
    # noise is a reading of the document, not a format detail.
    return "\n".join(p.text for p in doc.paragraphs)
