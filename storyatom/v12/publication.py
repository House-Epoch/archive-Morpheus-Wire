"""Fail-closed package publication state."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from storyatom.sandbox.project import SandboxProject


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def reject_publication(project: SandboxProject, findings: list[dict[str, Any]]) -> None:
    project.update_status(package_publication={"allowed": False, "schema_version": "1.2", "updated_at": _now(), "hard_error_count": sum(1 for f in findings if f.get("severity") == "error")})


def accept_publication(project: SandboxProject, content_sha256: str) -> None:
    project.update_status(package_publication={"allowed": True, "schema_version": "1.2", "updated_at": _now(), "content_sha256": content_sha256})


def publication_is_current(project: SandboxProject) -> bool:
    if not project.exists("status.json"):
        return False
    status = project.read_json("status.json")
    publication = status.get("package_publication") or {}
    return publication.get("allowed") is True and bool(publication.get("content_sha256"))
