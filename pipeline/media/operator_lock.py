"""Last-line lock: generate must not overwrite an operator drop.

Skip lists and job-cancel can miss a race (drop lands after the task was
queued, or the provider call is already in flight). A sidecar lock next to
the still, plus the production stamp, is the refuse that still fires.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

OPERATOR_UPLOAD_MARKERS = frozenset(
    {"user_uploaded", "user-upload", "uploaded", "ui_upload", "user_upload"}
)
LOCK_SUFFIX = ".operator-upload.json"


def lock_path_for(image: Path) -> Path:
    return image.with_name(image.name + LOCK_SUFFIX)


def write_operator_lock(image: Path, *, source: str = "ui_upload") -> Path:
    """Stamp intent beside the still. Safe to call before or after the PNG."""
    target = lock_path_for(image)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "modified_by": str(source or "ui_upload"),
        "at": datetime.now(timezone.utc).isoformat(),
        "image": image.name,
    }
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return target


def operator_lock_exists(image: Path) -> bool:
    return lock_path_for(image).is_file()


def _record_is_upload(record: dict[str, Any]) -> bool:
    if not record:
        return False
    if record.get("user_uploaded") is True:
        return True
    for key in ("modified_by", "source", "status"):
        if str(record.get(key) or "").strip().lower() in OPERATOR_UPLOAD_MARKERS:
            return True
    return False


def _rel_of(project_dir: Path, image: Path) -> str:
    try:
        return image.resolve().relative_to(project_dir.resolve()).as_posix()
    except ValueError:
        return image.name


def production_marks_upload(project_dir: Path, image: Path) -> bool:
    """True when production_state already stamped this still as an operator drop."""
    prod_path = project_dir / "graph" / "production_state.json"
    if not prod_path.is_file():
        return False
    try:
        payload = json.loads(prod_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(payload, dict):
        return False
    artifacts = payload.get("artifacts")
    if not isinstance(artifacts, dict):
        return False
    rel = _rel_of(project_dir, image)
    for record in artifacts.values():
        if not isinstance(record, dict) or not _record_is_upload(record):
            continue
        stamped = str(record.get("image_artifact_id") or "").replace("\\", "/").lstrip("/")
        if stamped and stamped == rel:
            return True
    return False


def refuse_overwrite(project_dir: Path | None, image: Path | None) -> str:
    """Why generate must not write ``image``, or empty if it may.

    Lock file wins even when production_state has not flushed yet.
    Production stamp wins for drops that predate the lock file.
    """
    if image is None:
        return ""
    if operator_lock_exists(image):
        return "operator-upload lock"
    if project_dir is not None and production_marks_upload(Path(project_dir), image):
        return "production upload stamp"
    return ""
