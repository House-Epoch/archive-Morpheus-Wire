"""Immutable artifacts using the existing Supabase asset index and Storage.

No durable local paths, implicit project creation, or local fallback. Ownership
is checked even though the injected server client uses a service-role key.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from persistence.assets import MORPHEUSWIRE_PROJECT_ASSETS_TABLE

_COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}\Z")
_ROLES = frozenset({"source", "graph", "catalog", "look", "intent", "package", "manifest", "observation", "recipe", "identity", "state", "place", "frame", "clip", "video_sample", "analysis_board", "provider_storyboard", "catalog_page", "pdf", "export", "checkpoint", "timeline", "semantic-validation-envelope"})


class ArtifactError(RuntimeError):
    pass


@dataclass(frozen=True)
class Artifact:
    artifact_id: str
    project_id: str
    bucket: str
    object_key: str
    sha256: str
    media_type: str
    byte_size: int
    role: str

    def reference(self) -> dict:
        return {"artifact_id": self.artifact_id, "sha256": self.sha256,
                "media_type": self.media_type,
                "durable_uri": f"supabase://{self.bucket}/{self.object_key}"}


class CloudArtifacts:
    def __init__(self, persistence, *, namespace: str):
        if persistence is None or not persistence.enabled:
            raise ArtifactError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
        if not _COMPONENT.fullmatch(namespace):
            raise ArtifactError("Explicit safe production/test namespace required")
        self.client, self.namespace = persistence, namespace

    async def authorize(self, project_id: str, user_id: str) -> None:
        if not _COMPONENT.fullmatch(project_id):
            raise ArtifactError("Invalid project identity")
        try:
            UUID(user_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise PermissionError("Authenticated user required") from exc
        rows = await self.client.select_rows("user_projects", filters={
            "id": f"eq.{project_id}", "owner_user_id": f"eq.{user_id}", "limit": "1"}, columns="id")
        if not rows:
            raise PermissionError("Project not available to this user")

    async def put(self, *, project_id: str, user_id: str, content: bytes,
                  media_type: str, role: str, source_request_id: str | None = None) -> Artifact:
        await self.authorize(project_id, user_id)
        if not content or role not in _ROLES or not re.fullmatch(r"[a-z0-9.+-]+/[a-z0-9.+-]+", media_type):
            raise ArtifactError("Nonempty bytes, supported role and MIME type required")
        if source_request_id is not None and not _COMPONENT.fullmatch(source_request_id):
            raise ArtifactError("Provider request must be an ID, not a URL or path")
        checksum = hashlib.sha256(content).hexdigest()
        # Role and MIME are part of identity: annotated analysis is never
        # accidentally rebound as a clean provider input with identical bytes.
        identity = str(uuid5(NAMESPACE_URL, f"ms:{project_id}:{self.namespace}:{role}:{media_type}:{checksum}"))
        key = f"{project_id}/ms/{self.namespace}/{role}/{identity}/{checksum}"
        bucket = self.client.settings.export_bucket if role == "export" else self.client.settings.asset_bucket
        existing = await self.client.select_rows(MORPHEUSWIRE_PROJECT_ASSETS_TABLE,
            filters={"id": f"eq.{identity}", "project_id": f"eq.{project_id}", "limit": "1"})
        if not existing:
            # Content-addressed create. Route through Assets upload so payloads
            # above hosted Storage's standard POST ceiling (~50 MiB) use TUS;
            # orchid clips.zip (~134 MiB) EntityTooLarge'd the old direct POST
            # and the recovery download then 400'd a missing object, parking
            # automatic assembly as false needs_input after 23/23 clips.
            # On uncertain response, verify the same key; never mint a new
            # paid artifact identity or overwrite different bytes.
            try:
                await self.client._upload_storage_object(
                    bucket, key, content, content_type=media_type,
                    cache_control="max-age=31536000, immutable")
            except Exception:  # noqa: BLE001 - an uncertain upload must verify the same immutable object
                recovered = await self.client.download_storage_object(bucket, key)
                if hashlib.sha256(recovered).hexdigest() != checksum:
                    raise ArtifactError("Upload outcome could not be verified") from None
        actual = await self.client.download_storage_object(bucket, key)
        if len(actual) != len(content) or hashlib.sha256(actual).hexdigest() != checksum:
            raise ArtifactError("Cloud artifact checksum/size verification failed")
        if not existing:
            row = {"id": identity, "project_id": project_id,
                   "logical_path": f"ms/{self.namespace}/{role}/{identity}",
                   "storage_bucket": bucket, "storage_object_path": key,
                   "asset_kind": "ms_artifact", "file_name": identity,
                   "content_type": media_type, "byte_size": len(content), "checksum_sha256": checksum,
                   "metadata": {"contract": "ms.handoff/1.0.0", "namespace": self.namespace,
                                "role": role, "source_request_id": source_request_id}}
            # Ignore duplicate identity writes; do not overwrite provenance.
            await self.client._request("POST", f"/rest/v1/{MORPHEUSWIRE_PROJECT_ASSETS_TABLE}",
                params={"on_conflict": "id"}, headers=self.client._headers({
                    "Prefer": "resolution=ignore-duplicates,return=minimal"}), json=row)
        # The object's complete bytes were verified against this content
        # address above; describe authorizes and validates the immutable index
        # entry without downloading the same payload a second time. The index
        # must still name exactly the object that was verified.
        artifact = await self.describe(project_id=project_id, user_id=user_id, artifact_id=identity)
        if (artifact.bucket != bucket or artifact.object_key != key or artifact.sha256 != checksum
                or artifact.byte_size != len(content) or artifact.media_type != media_type
                or artifact.role != role):
            raise ArtifactError("Cloud artifact index differs from its verified content address")
        return artifact

    async def describe(self, *, project_id: str, user_id: str, artifact_id: str,
                       maximum_bytes: int | None = None) -> Artifact:
        """Authorize an immutable index entry without fetching media bytes.

        Enough for identity, location, size and role — previews, signed URLs,
        and export preflight. Anything that consumes the payload still uses
        ``read``, which verifies the object's complete bytes against this
        immutable identity.
        """
        if maximum_bytes is not None and (type(maximum_bytes) is not int or maximum_bytes < 1):
            raise ArtifactError('Artifact read limit must be a positive integer')
        await self.authorize(project_id, user_id)
        try:
            UUID(artifact_id)
        except (TypeError, ValueError, AttributeError) as exc:
            raise ArtifactError("Invalid artifact identity") from exc
        rows = await self.client.select_rows(MORPHEUSWIRE_PROJECT_ASSETS_TABLE,
            filters={"id": f"eq.{artifact_id}", "project_id": f"eq.{project_id}", "limit": "1"})
        if not rows:
            raise FileNotFoundError("Artifact unavailable in this project")
        row = rows[0]
        if maximum_bytes is not None and (type(row.get('byte_size')) is not int
                                          or not 0 < row['byte_size'] <= maximum_bytes):
            raise ArtifactError('Artifact exceeds the explicit read limit')
        metadata = row.get("metadata") or {}
        role = metadata.get("role")
        if metadata.get("namespace") != self.namespace or role not in _ROLES:
            raise ArtifactError("Artifact namespace/role mismatch")
        expected_prefix = f"{project_id}/ms/{self.namespace}/{role}/{artifact_id}/"
        key = row["storage_object_path"]
        checksum = row["checksum_sha256"]
        if not re.fullmatch(r"[a-f0-9]{64}", checksum or "") or key != expected_prefix + checksum:
            raise ArtifactError("Invalid immutable cloud object key")
        bucket = row["storage_bucket"]
        if bucket not in (self.client.settings.asset_bucket, self.client.settings.export_bucket):
            raise ArtifactError("Artifact bucket outside configured storage")
        return Artifact(artifact_id, project_id, bucket, key, checksum, row["content_type"], row["byte_size"], role)

    async def read(self, *, project_id: str, user_id: str, artifact_id: str,
                   maximum_bytes: int | None = None) -> tuple[Artifact, bytes]:
        artifact = await self.describe(project_id=project_id, user_id=user_id,
            artifact_id=artifact_id, maximum_bytes=maximum_bytes)
        content = await self.client.download_storage_object(artifact.bucket, artifact.object_key)
        if len(content) != artifact.byte_size or hashlib.sha256(content).hexdigest() != artifact.sha256:
            raise ArtifactError("Cloud artifact checksum/size verification failed")
        return artifact, content

    async def access(self, *, project_id: str, user_id: str, artifact_id: str, expires_in: int = 60) -> str:
        if type(expires_in) is not int or not 1 <= expires_in <= 86400:
            raise ArtifactError("Invalid access lifetime")
        # Signing needs the authorized immutable location, not the payload;
        # downloading a whole export just to mint its URL is pure transfer.
        artifact = await self.describe(project_id=project_id, user_id=user_id, artifact_id=artifact_id)
        # Return to caller only; never save a signed URL in a record.
        return await self.client.create_signed_url(artifact.bucket, artifact.object_key, expires_in=expires_in)

    async def migrate_file(self, *, project_id: str, user_id: str, source: Path,
                           media_type: str, role: str) -> dict:
        """Explicit compatibility import; absent bytes stay an unresolved record.

        The operator supplies an exact path. No path is copied to the durable
        artifact identity, and the original legacy record is never deleted.
        """
        await self.authorize(project_id, user_id)
        if not source.is_file():
            return {"status": "missing_source", "artifact": None}
        artifact = await self.put(project_id=project_id, user_id=user_id,
            content=source.read_bytes(), media_type=media_type, role=role)
        return {"status": "migrated", "artifact": artifact.reference()}
