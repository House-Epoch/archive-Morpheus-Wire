from __future__ import annotations

from pathlib import Path


def extract_text(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        text = text.strip()
        if text:
            parts.append(f"[pdf page {i}]\n{text}")
        else:
            parts.append(f"[pdf page {i}]\n(no extractable text)")
    return "\n\n".join(parts) if parts else "(empty pdf)"
