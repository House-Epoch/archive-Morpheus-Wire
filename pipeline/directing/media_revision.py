"""Input-bound media receipts. Existing files alone never establish currency."""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path
from typing import Any


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def project_path(root: Path, relative: str | Path) -> Path:
    root = Path(root).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Media path escapes the project folder.")
    return path


def file_digest(path: Path) -> str:
    if not path.is_file():
        return "missing"
    with path.open("rb") as stream:
        value = hashlib.file_digest(stream, "sha256")
    return value.hexdigest()


def read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def receipt_path(artifact: Path) -> Path:
    return artifact.with_suffix(artifact.suffix + ".receipt.json")


def input_revision(root: Path, *, plan: Any, prompt: str, references: list[str], route: Any) -> str:
    return digest({"plan": plan, "prompt": prompt, "route": route,
                   "references": {r: file_digest(project_path(root, r)) for r in references}})


def is_current(artifact: Path, revision: str) -> bool:
    receipt = read_json(receipt_path(artifact)) or {}
    return (receipt.get("input_revision") == revision and artifact.is_file()
            and receipt.get("artifact_sha256") == file_digest(artifact))


def checkpoint(artifact: Path, revision: str, **metadata: Any) -> None:
    if not artifact.is_file() or not artifact.stat().st_size:
        raise ValueError("Cannot accept an empty or missing render.")
    write_json(receipt_path(artifact), {"format": "morpheus.media-receipt/1", "input_revision": revision,
                                       "artifact_sha256": file_digest(artifact), **metadata})


def candidate_path(artifact: Path) -> Path:
    """Immutable provider output; promotion never destroys the recoverable attempt."""
    return attempt_directory(artifact) / uuid.uuid4().hex / artifact.name


def attempt_directory(artifact: Path) -> Path:
    artifact = artifact.resolve()
    root = next((p for p in artifact.parents if (p / "project.json").is_file()), None)
    if root is None:
        raise ValueError("A project manifest is required for a recoverable render attempt.")
    return project_path(root, Path("work/media_attempts") / digest(artifact.relative_to(root).as_posix()))


def promote(candidate: Path, artifact: Path) -> None:
    artifact.parent.mkdir(parents=True, exist_ok=True)
    temporary = artifact.with_name(f".{artifact.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_bytes(candidate.read_bytes())
    temporary.replace(artifact)
