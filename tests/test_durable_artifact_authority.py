"""Which storage authority decides that a rendered artifact exists.

The web role never trusts a pod-local file: the Studio may only call a render
durably complete when the asset index carries a Storage pointer. The worker
renders into its local cache first and stamps the Storage pointer at the
end-of-stage sync, so it must keep trusting its own fresh renders — otherwise
the planner would re-plan paid work it just finished.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.storyatom.production_state import durable_artifact_exists

REL = "frames/composed/frame_0001_gen.png"


def _render_locally(project: Path) -> None:
    (project / "frames" / "composed").mkdir(parents=True, exist_ok=True)
    (project / REL).write_bytes(b"rendered bytes")


def _configure_supabase(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role")


def test_worker_role_trusts_its_local_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _configure_supabase(monkeypatch)
    monkeypatch.setenv("MORPHEUSWIRE_SERVICE_ROLE", "worker")
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_CLOUD_STORAGE", "1")
    _render_locally(tmp_path)

    assert durable_artifact_exists(tmp_path, {"image_artifact_id": REL}) is True


def test_web_role_requires_an_indexed_storage_pointer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_supabase(monkeypatch)
    monkeypatch.setenv("MORPHEUSWIRE_SERVICE_ROLE", "web")
    _render_locally(tmp_path)

    assert durable_artifact_exists(tmp_path, {"image_artifact_id": REL}) is False
    assert (
        durable_artifact_exists(
            tmp_path,
            {
                "image_artifact_id": REL,
                "storage_bucket": "project-assets",
                "storage_object_path": "project/.objects/frame_image/abc.png",
            },
        )
        is True
    )


def test_missing_file_is_not_proof_of_absence_when_indexed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_supabase(monkeypatch)
    monkeypatch.setenv("MORPHEUSWIRE_SERVICE_ROLE", "worker")

    row = {
        "image_artifact_id": REL,
        "storage_objects": {
            REL: {"storage_bucket": "project-assets", "storage_object_path": "project/x.png"}
        },
    }
    assert durable_artifact_exists(tmp_path, row) is True
