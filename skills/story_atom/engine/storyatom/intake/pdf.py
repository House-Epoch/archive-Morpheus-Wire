from __future__ import annotations

from pathlib import Path


def extract_text(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ImportError(
            "Reading .pdf needs pypdf. Install with: "
            "python -m pip install 'pypdf>=4.0.0'"
        ) from exc

    reader = PdfReader(str(path))
    parts: list[str] = []
    for i, page in enumerate(reader.pages, start=1):
        # The page marker is the only trace of pagination a text extraction keeps,
        # and a coordinate landing on it should still say which page it came from.
        parts.append(f"[pdf page {i}]\n{page.extract_text() or ''}")
    return "\n\n".join(parts)
