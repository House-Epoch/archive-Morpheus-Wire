from types import SimpleNamespace
from uuid import uuid4
from pathlib import Path
import hashlib
import pytest

from pipeline.production.artifacts import ArtifactError, CloudArtifacts


class StorageDouble:
    enabled = True
    settings = SimpleNamespace(asset_bucket="project-assets", export_bucket="project-exports")

    def __init__(self):
        self.user = str(uuid4())
        self.rows, self.objects, self.requests = {}, {}, []
        self.corrupt = False

    def _headers(self, extra=None):
        return extra or {}

    async def select_rows(self, table, *, filters, columns=None):
        if table == "user_projects":
            return [{"id": "test-project"}] if filters["owner_user_id"] == "eq." + self.user and filters["id"] == "eq.test-project" else []
        if "id" not in filters:
            # Index scan: find rows by their recorded metadata rather than by
            # one known identity (PostgREST `metadata->>key=eq.value`).
            return [row for row in self.rows.values()
                    if filters.get("project_id") == "eq." + row["project_id"]
                    and all((row.get("metadata") or {}).get(key.removeprefix("metadata->>")) == value.removeprefix("eq.")
                            for key, value in filters.items() if key.startswith("metadata->>"))]
        value = self.rows.get(filters["id"][3:])
        return [value] if value and filters["project_id"] == "eq." + value["project_id"] else []

    async def _request(self, method, path, *, headers, content=None, json=None, params=None):
        self.requests.append((method, path, headers))
        if path.startswith("/storage/"):
            key = path.removeprefix("/storage/v1/object/")
            if key in self.objects:
                raise RuntimeError("duplicate")
            self.objects[key] = content
        else:
            self.rows.setdefault(json["id"], json)

    async def _upload_storage_object(self, bucket, object_path, content, *, content_type, cache_control="3600"):
        # #838 routed CloudArtifacts.put through the Assets upload helper so
        # payloads past hosted Storage's standard POST ceiling use TUS. The
        # double never grew the method, so every put fell into put()'s
        # uncertain-upload branch and then KeyError'd on the recovery read.
        await self._request("POST", f"/storage/v1/object/{bucket}/{object_path}",
                            headers={"Content-Type": content_type}, content=content)

    async def download_storage_object(self, bucket, key):
        value = self.objects[bucket + "/" + key]
        return value + b"corrupt" if self.corrupt else value

    async def create_signed_url(self, bucket, key, *, expires_in):
        return "https://storage.example/access?ephemeral=true"


@pytest.mark.asyncio
async def test_artifact_is_content_addressed_verified_and_idempotent():
    db = StorageDouble()
    store = CloudArtifacts(db, namespace="test-run")
    args = dict(project_id="test-project", user_id=db.user, content=b"source", media_type="text/plain", role="source")
    artifact = await store.put(**args)
    again = await CloudArtifacts(db, namespace="test-run").put(**args)
    assert again == artifact
    assert len([r for r in db.requests if r[1].startswith("/storage/")]) == 1
    assert artifact.sha256 == hashlib.sha256(b"source").hexdigest()
    assert artifact.reference()["durable_uri"].startswith("supabase://project-assets/test-project/")
    await store.access(project_id="test-project", user_id=db.user, artifact_id=artifact.artifact_id)
    assert "ephemeral" not in str(db.rows)


@pytest.mark.asyncio
async def test_corrupt_upload_cannot_be_indexed_complete():
    db = StorageDouble()
    db.corrupt = True
    with pytest.raises(ArtifactError, match="verification"):
        await CloudArtifacts(db, namespace="test-run").put(project_id="test-project", user_id=db.user, content=b"source", media_type="text/plain", role="source")
    assert db.rows == {}


@pytest.mark.asyncio
async def test_wrong_user_is_denied_before_storage_write():
    db = StorageDouble()
    with pytest.raises(PermissionError):
        await CloudArtifacts(db, namespace="test-run").put(project_id="test-project", user_id=str(uuid4()), content=b"source", media_type="text/plain", role="source")
    assert not db.requests


@pytest.mark.asyncio
async def test_analysis_and_clean_media_never_share_identity():
    db = StorageDouble()
    store = CloudArtifacts(db, namespace="test-run")
    args = dict(project_id="test-project", user_id=db.user, content=b"pixels", media_type="image/png")
    annotated = await store.put(**args, role="analysis_board")
    clean = await store.put(**args, role="provider_storyboard")
    assert annotated.artifact_id != clean.artifact_id


@pytest.mark.asyncio
async def test_missing_migration_source_is_reported_without_fabrication(tmp_path):
    db = StorageDouble()
    result = await CloudArtifacts(db, namespace="test-run").migrate_file(project_id="test-project", user_id=db.user, source=tmp_path / "missing", media_type="text/plain", role="source")
    assert result == {"status": "missing_source", "artifact": None}
    assert not db.requests


def test_missing_cloud_config_fails_clearly():
    with pytest.raises(ArtifactError, match="SUPABASE_URL"):
        CloudArtifacts(None, namespace="test-run")


def test_probe_never_calls_an_outage_successful_expiry():
    from scripts.ms_storage_probe import probe_passed
    report = {key: True for key in ("sha256_verified", "fresh_client_recovery",
        "missing_source_reported", "other_user_service_denied", "anonymous_rls_denied", "renewed_bytes_match")}
    report.update(initial_access_status=200, renewed_access_status=200, expired_access_status=400)
    assert probe_passed(report)
    for field in ("initial_access_status", "renewed_access_status", "expired_access_status"):
        assert not probe_passed({**report, field: 503})
    assert not probe_passed({**report, "expired_access_status": 200})


@pytest.mark.asyncio
async def test_existing_upload_route_cannot_succeed_with_missing_cloud_config(tmp_path, monkeypatch):
    from web.sidecar_upload_helpers import AssetPersistenceDependencies, sync_project_asset_if_needed
    monkeypatch.setenv("MORPHEUSWIRE_SERVICE_ROLE", "web")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    deps = AssetPersistenceDependencies(lambda _: None, None, lambda _: True, lambda *a, **k: None)
    with pytest.raises(RuntimeError, match="Supabase persistence is required"):
        await sync_project_asset_if_needed(tmp_path, "frames/frame.png", deps=deps)


@pytest.mark.asyncio
async def test_existing_upload_route_cannot_swallow_cloud_failure(tmp_path, monkeypatch):
    from web.sidecar_upload_helpers import AssetPersistenceDependencies, sync_project_asset_if_needed
    monkeypatch.setenv("MORPHEUSWIRE_SERVICE_ROLE", "web")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    # Mock the disposable file check; no real cloud/media claims from this test.
    class FailingCloud:
        async def ensure_asset_synced(self, *a, **k):
            raise RuntimeError("cloud write failed")
    monkeypatch.setattr("persistence.assets.core._path_exists", lambda _: True)
    monkeypatch.setattr("persistence.assets.core._path_is_file", lambda _: True)
    deps = AssetPersistenceDependencies(lambda _: FailingCloud(), None, lambda _: True, lambda *a, **k: None)
    with pytest.raises(RuntimeError, match="cloud write failed"):
        await sync_project_asset_if_needed(tmp_path, "frames/frame.png", deps=deps)
