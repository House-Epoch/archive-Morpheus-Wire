"""Package publication state: technical accept + AI review metadata."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from storyatom.sandbox.project import SandboxProject


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def reject_publication(
    project: SandboxProject,
    findings: list[dict[str, Any]],
    *,
    ai_review: dict[str, Any] | None = None,
) -> None:
    hard = [f for f in findings if f.get("blocking") and f.get("domain") == "technical"]
    if not hard:
        hard = [f for f in findings if f.get("severity") == "error" and f.get("domain") != "semantic"]
    project.update_status(
        package_publication={
            "allowed": False,
            "technical_status": "rejected",
            "schema_version": "1.2",
            "updated_at": _now(),
            "hard_error_count": len(hard),
            "ai_review": ai_review
            or {
                "status": "blocked_by_technical",
                "findings": [f for f in findings if f.get("domain") == "semantic"],
                "revisions": [],
                "unresolved_questions": [],
                "confidence": None,
                "rounds": 0,
            },
        }
    )


def accept_publication(
    project: SandboxProject,
    content_sha256: str,
    *,
    ai_review: dict[str, Any] | None = None,
) -> None:
    project.update_status(
        package_publication={
            "allowed": True,
            "technical_status": "accepted",
            "schema_version": "1.2",
            "updated_at": _now(),
            "content_sha256": content_sha256,
            "ai_review": ai_review
            or {
                "status": "clear",
                "findings": [],
                "revisions": [],
                "unresolved_questions": [],
                "confidence": None,
                "rounds": 0,
            },
        }
    )


def publication_is_current(project: SandboxProject) -> bool:
    if not project.exists("status.json"):
        return False
    status = project.read_json("status.json")
    publication = status.get("package_publication") or {}
    technical_ok = publication.get("technical_status") == "accepted" or (
        publication.get("allowed") is True and publication.get("technical_status") is None
    )
    return technical_ok and bool(publication.get("content_sha256")) and publication.get("allowed") is True
