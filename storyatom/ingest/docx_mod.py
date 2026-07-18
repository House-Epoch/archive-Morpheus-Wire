from __future__ import annotations

from pathlib import Path


def extract_text(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    paras = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
    return "\n".join(paras) if paras else "(empty docx)"
