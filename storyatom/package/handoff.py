"""Observable deterministic generation-package handoff artifacts.

Unlike the optional wiki/media views, these files are service contracts consumed
by Morpheuse Wire. Failure is therefore propagated to the caller; a missing
handoff artifact must never be indistinguishable from an empty package set.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storyatom.package.contracts import compile_packages

__all__ = ["write_cast_checkpoint", "write_generation_handoff"]


def _destination(out: Path, name: str, scope: str | None) -> Path:
    suffix = f".{scope}" if scope else ""
    path = Path(out) / "graph" / f"{name}{suffix}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _write(path: Path, payload: dict[str, Any]) -> Path:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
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
