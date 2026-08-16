"""Observable deterministic generation-package handoff artifacts.

Unlike optional wiki/media views, these files are service contracts consumed by
Morpheuse Wire. Invalid scopes are rejected before path construction and writes
are atomic so a crash cannot leave corrupt canonical JSON behind.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from storyatom.package.contracts import compile_packages

__all__ = ["write_cast_checkpoint", "write_generation_handoff"]

_ALLOWED_SCOPES = frozenset({
    "full-feature", "feature-length", "short-film", "comic", "trailer",
})


def _destination(out: Path, name: str, scope: str | None) -> Path:
    if scope is not None and scope not in _ALLOWED_SCOPES:
        raise ValueError(f"invalid package scope {scope!r}")
    suffix = f".{scope}" if scope else ""
    path = Path(out) / "graph" / f"{name}{suffix}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _write(path: Path, payload: dict[str, Any]) -> Path:
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    staged: Path | None = None
    try:
        with NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
            staged = Path(handle.name)
        os.replace(staged, path)
        staged = None
    finally:
        if staged is not None:
            try:
                staged.unlink()
            except FileNotFoundError:
                pass
    return path


def write_cast_checkpoint(store: Any, out: Path, *, scope: str | None = None) -> Path:
    """Write cast roots/age/state variants as soon as entity truth is ready."""
    return _write(
        _destination(out, "generation_packages.cast", scope),
        compile_packages(store, scope=scope, families={"cast"}),
    )


def write_generation_handoff(store: Any, out: Path, *, scope: str | None = None) -> Path:
    """Write the complete generation package manifest and all explicit gaps."""
    return _write(
        _destination(out, "generation_packages", scope),
        compile_packages(store, scope=scope),
    )
