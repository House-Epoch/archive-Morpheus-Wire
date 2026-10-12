"""Shared path + pack helpers for Story Atom.mmap maintenance scripts."""

from __future__ import annotations

import argparse
import os
import tempfile
import zipfile
from pathlib import Path


def workspace_root() -> Path:
    """Repo root (parent of scripts/)."""
    return Path(__file__).resolve().parents[1]


def default_workspace_mmap() -> Path:
    return workspace_root() / "Story Atom.mmap"


def default_downloads_mmap() -> Path:
    home = Path.home()
    return home / "Downloads" / "Story Atom.mmap"


def resolve_mmap_paths(
    downloads: str | None = None,
    workspace: str | None = None,
) -> tuple[Path, Path]:
    """
    Resolve source/target mmap paths.

    Env overrides:
      STORYATOM_MMAP_DOWNLOADS
      STORYATOM_MMAP_WORKSPACE
    """
    dl = Path(
        downloads
        or os.environ.get("STORYATOM_MMAP_DOWNLOADS")
        or default_downloads_mmap()
    ).expanduser()
    ws = Path(
        workspace
        or os.environ.get("STORYATOM_MMAP_WORKSPACE")
        or default_workspace_mmap()
    ).expanduser()
    return dl, ws


def add_mmap_path_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--downloads",
        default=None,
        help="Path to Downloads Story Atom.mmap (or STORYATOM_MMAP_DOWNLOADS)",
    )
    parser.add_argument(
        "--workspace",
        default=None,
        help="Path to workspace Story Atom.mmap (or STORYATOM_MMAP_WORKSPACE)",
    )


def temp_extract_dir(name: str = "story_atom_mmap") -> Path:
    base = Path(tempfile.gettempdir()) / name
    return base


def pack_mmap(
    extract_dir: Path,
    out_mmap: Path,
    *,
    original_mmap: Path | None = None,
) -> None:
    """
    Write a .mmap zip.

    Prefer copying unmodified members from *original_mmap* so XSD/binaries
    keep their original compressed bytes (avoids noisy unrelated diffs).
    Only Document.xml is taken from extract_dir when original is available.
    """
    out_mmap = Path(out_mmap)
    extract_dir = Path(extract_dir)
    doc_path = extract_dir / "Document.xml"
    if not doc_path.is_file():
        raise FileNotFoundError(f"Missing Document.xml in {extract_dir}")

    tmp_out = out_mmap.with_suffix(out_mmap.suffix + ".tmp")
    if tmp_out.exists():
        tmp_out.unlink()

    original = Path(original_mmap) if original_mmap else None
    if original and original.is_file():
        with zipfile.ZipFile(original, "r") as z_in, zipfile.ZipFile(
            tmp_out, "w", compression=zipfile.ZIP_DEFLATED
        ) as z_out:
            for info in z_in.infolist():
                name = info.filename
                if name.replace("\\", "/").endswith("Document.xml"):
                    data = doc_path.read_bytes()
                    # Preserve metadata except size/CRC will be recomputed
                    z_out.writestr(info, data)
                else:
                    z_out.writestr(info, z_in.read(name))
    else:
        with zipfile.ZipFile(tmp_out, "w", compression=zipfile.ZIP_DEFLATED) as z_out:
            for f in extract_dir.rglob("*"):
                if f.is_file():
                    z_out.write(f, f.relative_to(extract_dir).as_posix())

    if out_mmap.exists():
        out_mmap.unlink()
    tmp_out.replace(out_mmap)
