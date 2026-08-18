from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from web.error_responses import install_error_handlers


def test_structured_http_detail_remains_convertible_problem_json() -> None:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/revision-fence")
    async def revision_fence() -> None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "authoring_revision_mismatch",
                "message": "Story changes were detected.",
                "state": "replanning",
                "action": "replan",
                "retryable": True,
                "revisions": {"current": "B", "expected": "A", "match": False},
            },
        )

    response = TestClient(app).get(
        "/revision-fence", headers={"x-correlation-id": "corr-1"}
    )

    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "https://morpheuswire.io/errors/authoring_revision_mismatch",
        "title": "Conflict",
        "status": 409,
        "detail": "Story changes were detected.",
        "instance": "http://testserver/revision-fence",
        "correlation_id": "corr-1",
        "code": "authoring_revision_mismatch",
        "state": "replanning",
        "action": "replan",
        "retryable": True,
        "revisions": {"current": "B", "expected": "A", "match": False},
    }


def test_string_http_detail_keeps_legacy_problem_shape() -> None:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/legacy")
    async def legacy() -> None:
        raise HTTPException(status_code=404, detail="Project not found")

    body = TestClient(app).get("/legacy").json()

    assert body["status"] == 404
    assert body["detail"] == "Project not found"
    assert "code" not in body
