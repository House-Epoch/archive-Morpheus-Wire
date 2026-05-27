from __future__ import annotations

from web.sidecar_worker_payloads import (
    queue_job_matches_worker_origin,
    resolve_worker_origin,
    service_build_revision,
)


def test_service_build_revision_prefers_explicit_and_truncates(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", "1234567890abcdef")
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "railway")

    assert service_build_revision() == "1234567890ab"


def test_service_build_revision_defaults_to_dev(monkeypatch) -> None:
    for name in (
        "SCREENWIRE_BUILD_REVISION",
        "RAILWAY_GIT_COMMIT_SHA",
        "GIT_COMMIT_SHA",
        "SOURCE_COMMIT",
    ):
        monkeypatch.delenv(name, raising=False)

    assert service_build_revision() == "dev"


def test_resolve_worker_origin_prefers_explicit(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_WORKER_ORIGIN", "custom-origin")
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV", "1")

    assert resolve_worker_origin() == "custom-origin"


def test_resolve_worker_origin_defaults_by_environment(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_WORKER_ORIGIN", raising=False)
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV", "true")

    assert resolve_worker_origin() == "local-dev"

    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV", raising=False)
    assert resolve_worker_origin() == "deploy-hermetic-v2"


def test_queue_job_matches_worker_origin_preserves_deploy_aliases() -> None:
    assert queue_job_matches_worker_origin({"payload": {"worker_origin": "deploy"}}, "deploy-hermetic-v2")
    assert queue_job_matches_worker_origin({"payload": {"worker_origin": "deploy-hermetic-v2"}}, "deploy")
    assert not queue_job_matches_worker_origin({"payload": {"worker_origin": "local-dev"}}, "deploy")
