from __future__ import annotations

from pathlib import Path
from typing import Any

from web.workspace_state import load_json


_SOURCE_DOCUMENT_PREVIEW_CHARS = 120_000
_SOURCE_DOCUMENT_TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".json",
    ".csv",
    ".tsv",
    ".srt",
    ".vtt",
    ".pdf",
    ".docx",
}


def _build_source_documents(project_dir: Path) -> list[dict[str, Any]]:
    source_dir = project_dir / "source_files"
    if not source_dir.is_dir():
        return []

    system_names = {"onboarding_config.json", "scene_map.json", "context_review.md", "visual_references.md"}
    onboarding = load_json(source_dir / "onboarding_config.json", {})
    declared_paths: list[Path] = []
    seen_declared: set[Path] = set()
    for item in (onboarding.get("sourceFiles") or []) if isinstance(onboarding, dict) else []:
        if not isinstance(item, str) or not item.strip():
            continue
        raw_path = Path(item.strip())
        candidates = [project_dir / raw_path]
        if not raw_path.is_absolute():
            candidates.append(source_dir / raw_path)
        for candidate in candidates:
            if candidate in seen_declared:
                continue
            if candidate.is_file():
                declared_paths.append(candidate)
                seen_declared.add(candidate)
                break

    declared_user_uploads = [path for path in declared_paths if path.name != "pitch.md"]
    candidate_paths = declared_user_uploads or declared_paths or sorted(source_dir.iterdir(), key=lambda item: item.name.lower())
    documents: list[dict[str, Any]] = []
    for path in candidate_paths:
        if not path.is_file() or path.name in system_names:
            continue
        suffix = path.suffix.lower()
        if suffix not in _SOURCE_DOCUMENT_TEXT_EXTENSIONS:
            continue
        try:
            text = _read_source_document_text(path)
            # Report the normalized text payload size, not platform newline
            # expansion on disk (CRLF would otherwise change API responses).
            size = len(text.encode("utf-8"))
        except OSError:
            continue
        if not text.strip():
            continue
        truncated = len(text) > _SOURCE_DOCUMENT_PREVIEW_CHARS
        documents.append({
            "name": path.name,
            "path": path.relative_to(project_dir).as_posix(),
            "size": size,
            "text": text[:_SOURCE_DOCUMENT_PREVIEW_CHARS],
            "truncated": truncated,
        })
    return documents


def _read_source_document_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            return "\n\n".join((page.extract_text() or "").strip() for page in reader.pages).strip()
        except Exception:
            return ""
    if suffix == ".docx":
        try:
            from docx import Document
            document = Document(str(path))
            return "\n".join(paragraph.text for paragraph in document.paragraphs).strip()
        except Exception:
            return ""
    return path.read_text(encoding="utf-8", errors="replace")
