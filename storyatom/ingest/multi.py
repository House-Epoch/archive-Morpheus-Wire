"""Multi-format intake into a project sandbox."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from storyatom.ingest.docx_mod import extract_text as extract_docx
from storyatom.ingest.grid import AssetRef, SourceGrid
from storyatom.ingest.image import IMAGE_SUFFIXES, mime_for
from storyatom.ingest.pdf import extract_text as extract_pdf
from storyatom.ingest.text import extract_text as extract_text_file
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject

TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".json"}
PDF_SUFFIXES = {".pdf"}
DOCX_SUFFIXES = {".docx"}
SUPPORTED_SUFFIXES = TEXT_SUFFIXES | PDF_SUFFIXES | DOCX_SUFFIXES | IMAGE_SUFFIXES


def _hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ingest_files(
    project: SandboxProject,
    file_paths: list[Path],
    *,
    max_bytes: int,
) -> dict[str, Any]:
    """Copy files into intake/raw, build source grid + assets, write manifest."""
    total = 0
    entries: list[dict[str, Any]] = []
    grid = SourceGrid()
    asset_n = 0

    for src in file_paths:
        src = Path(src)
        if not src.is_file():
            raise FileNotFoundError(f"Not a file: {src}")
        suffix = src.suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES and suffix != "":
            allowed = ", ".join(sorted(SUPPORTED_SUFFIXES))
            raise ValueError(f"Unsupported source type {suffix or '(none)'}; allowed: {allowed}")
        data = src.read_bytes()
        total += len(data)
        if total > max_bytes:
            raise ValueError(f"Upload exceeds max size ({max_bytes} bytes)")
        rel = project.copy_into_intake(src, src.name)
        digest = _hash_bytes(data)
        mime = mime_for(src) if suffix in IMAGE_SUFFIXES else (
            "application/pdf" if suffix == ".pdf" else
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document" if suffix == ".docx" else
            "text/plain"
        )
        entry = {
            "original_name": src.name,
            "sandbox_path": rel,
            "sha256": digest,
            "bytes": len(data),
            "suffix": suffix,
            "mime": mime,
        }
        entries.append(entry)

        if suffix in TEXT_SUFFIXES or suffix == "":
            text = extract_text_file(project.resolve(rel))
            grid.add_text(src.name, text)
        elif suffix in PDF_SUFFIXES:
            text = extract_pdf(project.resolve(rel))
            grid.add_text(src.name, text)
        elif suffix in DOCX_SUFFIXES:
            text = extract_docx(project.resolve(rel))
            grid.add_text(src.name, text)
        elif suffix in IMAGE_SUFFIXES:
            asset_n += 1
            asset_id = f"asset_{asset_n:03d}"
            asset_rel = f"{P.SOURCE_ASSETS}/{asset_id}{suffix}"
            project.write_bytes(asset_rel, data)
            grid.add_asset(
                AssetRef(
                    id=asset_id,
                    kind="image",
                    path=asset_rel,
                    mime=mime,
                    note=f"uploaded image {src.name}",
                    source_file=src.name,
                )
            )
            grid.add_text(src.name, f"[image {asset_id}] visual source: {src.name} (see multimodal asset)")

    manifest = {
        "files": entries,
        "total_bytes": total,
        "file_count": len(entries),
    }
    project.write_json(P.INTAKE_MANIFEST, manifest)
    project.write_json(P.SOURCE_GRID_JSON, grid.to_dict())
    project.write_text(P.SOURCE_GRID_TXT, grid.format_for_prompt())
    project.update_status(status="ingested", phase="ingest", progress_pct=8)
    return {"manifest": manifest, "grid": grid.to_dict()}


def load_grid(project: SandboxProject) -> SourceGrid:
    return SourceGrid.from_dict(project.read_json(P.SOURCE_GRID_JSON))
