"""Deterministic source normalization and stable line/column coordinates."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline.storyatom.models import SourceDocumentRef, SourcePoint, SourceSpan


DEFAULT_TAB_WIDTH = 4

#: Declared-source suffixes that are known binary formats.  These are
#: legitimate ``sourceFiles`` entries -- ``apply_visual_references_to_onboarding``
#: appends every operator-supplied visual reference image to the declaration,
#: and ``web/routes/concept.py`` appends every upload -- so they are skipped by
#: the narrative-source readers rather than treated as an error.
#:
#: This is deliberately a denylist rather than a text allowlist: an
#: extension-less or unusually-suffixed story document is still a valid
#: narrative source, and :func:`read_source_document_text` reports a clear,
#: named error if such a file turns out not to be decodable.
NON_TEXT_SOURCE_SUFFIXES = frozenset(
    {
        # Images (visual references)
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".gif",
        ".bmp",
        ".tif",
        ".tiff",
        ".avif",
        ".heic",
        ".heif",
        ".svg",
        ".ico",
        # Audio/video
        ".mp4",
        ".mov",
        ".webm",
        ".mkv",
        ".avi",
        ".mp3",
        ".wav",
        ".m4a",
        # Archives and opaque blobs
        ".zip",
        ".gz",
        ".tar",
        ".7z",
        ".rar",
        ".bin",
        ".pyc",
        ".psd",
        ".sketch",
        ".fig",
    }
)


def is_text_source_document(path: Path | str) -> bool:
    """True when a declared source can be read as narrative text.

    Visual-reference images ride in the same ``sourceFiles`` list as the story
    documents (see ``core.visual_references.apply_visual_references_to_onboarding``),
    so every consumer that reads declared sources as text must filter with this
    first.
    """
    return Path(path).suffix.lower() not in NON_TEXT_SOURCE_SUFFIXES


def read_source_document_text(path: Path) -> str:
    """Read one authored source document as deterministic text.

    Onboarding declarations may point at uploaded PDF/DOCX files as well as
    plain-text files.  Treating every declared path as UTF-8 text corrupts
    binary document headers (and, on Windows, surfaced as a misleading
    ``UnicodeDecodeError`` before graph construction).  Keep document
    extraction at the normalization boundary so phase 0 and resume use the
    same source representation and hashes.

    Known binary suffixes normalize to empty text.  Anything else that fails to
    decode raises a named ``ValueError`` instead of a bare ``UnicodeDecodeError``
    so the operator-facing failure payload says *which* declared source broke.
    """
    source = Path(path)
    suffix = source.suffix.lower()
    # Binary declarations are legitimate -- SUPPORTED_SOURCE_SUFFIXES in
    # pipeline/storyatom/adapter.py accepts .png/.jpg/.jpeg/.webp, and story-atom
    # intake ingests them as visual reference. They carry no extractable text, so
    # they normalize to empty rather than being decoded.
    #
    # Live failure this fixes (2026-07-26): a project whose sourceFiles[] named a
    # PNG died at stage 1 with
    #     UnicodeDecodeError: 'utf-8' codec can't decode byte 0x89 in position 0
    # -- 0x89 is the first byte of the PNG magic number. The rule was already
    # right in two other places and missing here: web/workspace_sources.py
    # filters to a text-only extension allowlist, and web/routes/concept.py:79
    # guards with `"" if is_image else ...`. pipeline/ensemble/runner.py:449
    # and :539 call this function on every declared source with no such guard,
    # so the crash landed in the pipeline rather than at upload time.
    #
    # Widened from core.visual_references.IMAGE_SUFFIXES to
    # NON_TEXT_SOURCE_SUFFIXES: web/routes/concept.py appends EVERY upload to
    # sourceFiles before it checks whether the file is an image, so a .heic
    # straight off an iPhone, an .avif, an .mp4 or a .zip reached this decode
    # by exactly the same route as the .png did.
    if suffix in NON_TEXT_SOURCE_SUFFIXES:
        return ""
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except Exception as exc:  # pragma: no cover - dependency packaging
            raise RuntimeError("PDF source extraction requires pypdf") from exc
        try:
            reader = PdfReader(str(source))
            return "\n\n".join(
                (page.extract_text() or "").strip() for page in reader.pages
            ).strip()
        except Exception as exc:
            raise ValueError(
                f"unable to extract text from PDF source: {source.name}"
            ) from exc
    if suffix == ".docx":
        try:
            from docx import Document
        except Exception as exc:  # pragma: no cover - dependency packaging
            raise RuntimeError("DOCX source extraction requires python-docx") from exc
        try:
            document = Document(str(source))
            return "\n".join(paragraph.text for paragraph in document.paragraphs).strip()
        except Exception as exc:
            raise ValueError(
                f"unable to extract text from DOCX source: {source.name}"
            ) from exc
    try:
        return source.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        # The bare decode error names only a byte offset, so the operator-facing
        # failure payload used to read "can't decode byte 0x89 in position 0"
        # with no indication of which declared source was at fault.
        raise ValueError(
            f"unable to read source as UTF-8 text: {source.name} "
            f"(byte 0x{exc.object[exc.start]:02x} at position {exc.start})"
        ) from exc


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_source_text(text: str, *, tab_width: int = DEFAULT_TAB_WIDTH) -> str:
    """Produce NFC/LF text with tabs expanded to deterministic tab stops."""
    if tab_width < 1:
        raise ValueError("tab_width must be positive")
    normalized = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.expandtabs(tab_width).rstrip() for line in normalized.split("\n"))


@dataclass(frozen=True, slots=True)
class NormalizedSource:
    document_id: str
    name: str
    original_text: str
    text: str
    original_sha256: str
    normalized_sha256: str

    @classmethod
    def create(cls, document_id: str, text: str, *, name: str = "") -> "NormalizedSource":
        if not document_id:
            raise ValueError("document_id is required")
        normalized = normalize_source_text(text)
        return cls(
            document_id=document_id,
            name=name,
            original_text=text,
            text=normalized,
            original_sha256=_sha256(text),
            normalized_sha256=_sha256(normalized),
        )

    def reference(self, *, normalized_path: str = "") -> SourceDocumentRef:
        return SourceDocumentRef(
            document_id=self.document_id,
            name=self.name,
            original_sha256=self.original_sha256,
            normalized_sha256=self.normalized_sha256,
            normalized_path=normalized_path,
        )

    def point(self, offset: int) -> SourcePoint:
        if offset < 0 or offset > len(self.text):
            raise ValueError("source offset is outside normalized text")
        prefix = self.text[:offset]
        line = prefix.count("\n") + 1
        last_newline = prefix.rfind("\n")
        column = offset + 1 if last_newline < 0 else offset - last_newline
        return SourcePoint(line=line, column=column, offset=offset)

    def span(self, start: int, end: int) -> SourceSpan:
        if start < 0 or end < start or end > len(self.text):
            raise ValueError("invalid normalized source span")
        return SourceSpan(
            document_id=self.document_id,
            normalized_sha256=self.normalized_sha256,
            start=self.point(start),
            end=self.point(end),
            excerpt=self.text[start:end],
        )

    def locate(self, excerpt: str, *, after: int = 0) -> SourceSpan:
        start = self.text.find(normalize_source_text(excerpt), after)
        if start < 0:
            raise ValueError("excerpt is not present in normalized source")
        normalized_excerpt = normalize_source_text(excerpt)
        return self.span(start, start + len(normalized_excerpt))

    def resolve(self, span: SourceSpan) -> str:
        if span.document_id != self.document_id:
            raise ValueError("source span document mismatch")
        if span.normalized_sha256 != self.normalized_sha256:
            raise ValueError("source span hash mismatch")
        value = self.text[span.start.offset : span.end.offset]
        if span.excerpt and span.excerpt != value:
            raise ValueError("source span excerpt mismatch")
        return value


def persist_normalized_source(
    project_dir: Path,
    source_path: Path,
    text: str,
    *,
    authority: str = "canonical",
) -> dict[str, Any]:
    """Persist normalized text and a content-addressed coordinate index."""
    if authority not in {"canonical", "derived"}:
        raise ValueError("source authority must be canonical or derived")
    root = Path(project_dir).resolve()
    source = Path(source_path).resolve()
    try:
        rel_source = source.relative_to(root).as_posix()
    except ValueError as exc:
        raise ValueError("source_path must be inside project_dir") from exc
    document_id = "source_" + hashlib.sha256(rel_source.encode("utf-8")).hexdigest()[:16]
    normalized = NormalizedSource.create(document_id, text, name=source.name)
    safe_stem = "".join(char if char.isalnum() or char in "-_" else "_" for char in source.stem)
    rel_normalized = Path("source_files") / ".normalized" / f"{safe_stem}_{document_id[-8:]}.txt"
    target = root / rel_normalized
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(normalized.text, encoding="utf-8", newline="\n")
    record = {
        **normalized.reference(normalized_path=rel_normalized.as_posix()).model_dump(mode="json"),
        "sourcePath": rel_source,
        "lineCount": normalized.text.count("\n") + 1,
        "tabWidth": DEFAULT_TAB_WIDTH,
        "authority": authority,
    }
    index_path = root / "source_files" / "source_index.json"
    try:
        index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.is_file() else {}
    except (OSError, json.JSONDecodeError):
        index = {}
    documents = dict(index.get("documents") or {}) if isinstance(index, dict) else {}
    documents[document_id] = record
    index_payload = {"schemaVersion": 1, "documents": documents}
    index_path.write_text(
        json.dumps(index_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return record


__all__ = [
    "DEFAULT_TAB_WIDTH",
    "NormalizedSource",
    "normalize_source_text",
    "persist_normalized_source",
    "read_source_document_text",
]
