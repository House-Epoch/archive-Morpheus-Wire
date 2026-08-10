from __future__ import annotations

from pathlib import Path


def extract_text(path: Path) -> str:
    try:
        from docx import Document
    except ImportError as exc:
        raise ImportError(
            "Reading .docx needs python-docx. Install with: "
            "python -m pip install 'python-docx>=1.1.0'"
        ) from exc

    doc = Document(str(path))
    # Empty paragraphs are kept. v1 dropped them, which quietly deleted the only
    # marker most manuscripts have for a break — and deciding a blank line is
    # noise is a reading of the document, not a format detail.
    return "\n".join(p.text for p in doc.paragraphs)
