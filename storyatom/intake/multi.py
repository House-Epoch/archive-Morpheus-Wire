"""Multi-format intake into a project sandbox.

The boundary between a host filesystem and a run: files are copied in, hashed,
manifested, and turned into the coordinate substrate exactly once. What a run may
accept is a policy decision made here; what the accepted bytes *mean* is not
decided anywhere in this package.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from storyatom.intake.grid import Grid
from storyatom.intake.image import IMAGE_SUFFIXES, mime_for
from storyatom.intake.normalize import DOCX_SUFFIXES, PDF_SUFFIXES, normalize
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject

TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".json"}
SUPPORTED_SUFFIXES = TEXT_SUFFIXES | PDF_SUFFIXES | DOCX_SUFFIXES | IMAGE_SUFFIXES

# Product surface order — prose first, then documents, then reference images.
SUPPORTED_FORMATS_HELP = (
    "txt, md, pdf, docx, png, jpeg/jpg, webp"
)

# The v1.5 sandbox layout names these `source/grid.*`. `sandbox/paths.py` still
# carries the v1 spellings and belongs to another module's rewrite.
GRID_JSON = "source/grid.json"
GRID_TXT = "source/grid.txt"


def _hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _mime(suffix: str, path: Path) -> str:
    if suffix in IMAGE_SUFFIXES:
        return mime_for(path)
    if suffix in PDF_SUFFIXES:
        return "application/pdf"
    if suffix in DOCX_SUFFIXES:
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return "text/plain"


def intake_files(
    project: SandboxProject,
    file_paths: list[Path],
    *,
    max_bytes: int,
) -> dict[str, Any]:
    """Copy files into intake/raw, normalize them, write the manifest and the grid.

    The raw copy is the asset: v1 wrote images a second time under source/assets
    and then had two paths for one file, either of which could be the one a later
    wave was handed.
    """
    total = 0
    entries: list[dict[str, Any]] = []
    accepted: list[Path] = []

    for src in file_paths:
        src = Path(src)
        if not src.is_file():
            raise FileNotFoundError(f"Not a file: {src}")
        suffix = src.suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            allowed = ", ".join(sorted(SUPPORTED_SUFFIXES))
            raise ValueError(
                f"Unsupported source type {suffix or '(none)'}; "
                f"allowed: {allowed} ({SUPPORTED_FORMATS_HELP})"
            )
        data = src.read_bytes()
        total += len(data)
        if total > max_bytes:
            raise ValueError(f"Upload exceeds max size ({max_bytes} bytes)")
        rel = project.copy_into_intake(src, src.name)
        resolved = project.resolve(rel)
        accepted.append(resolved)
        entries.append(
            {
                "original_name": src.name,
                "sandbox_path": rel,
                "sha256": _hash_bytes(data),
                "bytes": len(data),
                "suffix": suffix,
                "mime": _mime(suffix, src),
            }
        )

    grid = normalize(accepted, asset_root=project.root)
    manifest = {
        "files": entries,
        "total_bytes": total,
        "file_count": len(entries),
        "row_count": len(grid.rows),
    }
    project.write_json(P.INTAKE_MANIFEST, manifest)
    project.write_json(GRID_JSON, grid.to_dict())
    project.write_text(GRID_TXT, grid.render())
    project.update_status(status="intake", phase="0")
    return {"manifest": manifest, "grid": grid.to_dict()}


def load_grid(project: SandboxProject) -> Grid:
    return Grid.from_dict(project.read_json(GRID_JSON))
