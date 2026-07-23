"""Claim-safe service build revision normalization."""

from __future__ import annotations

from persistence.pipeline_jobs import (
    _current_service_build_revision,
    normalize_service_build_revision,
)


def test_normalize_accepts_git_sha() -> None:
    assert normalize_service_build_revision("a7f923845693c410e320ce66ac563bd7003a178a") == "a7f923845693"
    assert normalize_service_build_revision("ABCDEF1") == "abcdef1"


def test_normalize_rejects_railway_deployment_id() -> None:
    assert normalize_service_build_revision("43cbe151-cecd-4ec8-b930-06b04eb20064") == "dev"
    assert normalize_service_build_revision("43cbe151-cec") == "dev"


def test_normalize_dev_and_empty() -> None:
    assert normalize_service_build_revision("dev") == "dev"
    assert normalize_service_build_revision("DEV") == "dev"
    assert normalize_service_build_revision("") == "dev"
    assert normalize_service_build_revision(None) == "dev"


def test_current_revision_skips_deployment_id_for_git_sha(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", "43cbe151-cec")
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "a7f923845693c410e320ce66ac563bd7003a178a")
    monkeypatch.delenv("GIT_COMMIT_SHA", raising=False)
    monkeypatch.delenv("SOURCE_COMMIT", raising=False)
    assert _current_service_build_revision() == "a7f923845693"


def test_current_revision_falls_back_to_dev(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_BUILD_REVISION", "43cbe151-cec")
    monkeypatch.delenv("RAILWAY_GIT_COMMIT_SHA", raising=False)
    monkeypatch.delenv("GIT_COMMIT_SHA", raising=False)
    monkeypatch.delenv("SOURCE_COMMIT", raising=False)
    assert _current_service_build_revision() == "dev"
