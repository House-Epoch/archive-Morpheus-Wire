from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.concept import ConceptRouteDependencies, create_concept_router


def test_concept_route_returns_creative_concept_payload() -> None:
    seen: list[str] = []
    app = FastAPI()
    app.include_router(
        create_concept_router(
            ConceptRouteDependencies(
                creative_concept_payload=lambda project_id: seen.append(project_id)
                or {"projectId": project_id, "sourceText": "Idea"},
            )
        )
    )

    response = TestClient(app).get("/api/projects/demo/concept")

    assert response.status_code == 200
    assert response.json() == {"projectId": "demo", "sourceText": "Idea"}
    assert seen == ["demo"]
