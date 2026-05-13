from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter


@dataclass(frozen=True)
class ConceptRouteDependencies:
    creative_concept_payload: Callable[[str], dict[str, Any]]


def create_concept_router(deps: ConceptRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{project_id}/concept")
    async def get_project_concept(project_id: str) -> dict[str, Any]:
        return deps.creative_concept_payload(project_id)

    return router
