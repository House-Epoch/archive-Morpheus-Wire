"""
Supabase Storage service for Project Greenlight.

Handles all blob storage operations: images, documents, checkpoints.
"""

from greenlight.core.supabase_client import get_admin_client


BUCKETS = {
    "references": "reference-images",
    "storyboard": "storyboard-frames",
    "uploads": "uploads",
    "checkpoints": "checkpoint-images",
}


class StorageService:
    """Wrapper around Supabase Storage for image/file operations."""

    def __init__(self, client=None):
        self.client = client or get_admin_client()

    def _bucket(self, bucket_key: str) -> str:
        return BUCKETS.get(bucket_key, bucket_key)

    def upload_image(
        self, bucket_key: str, project_id: str, filename: str, data: bytes,
        content_type: str = "image/png",
    ) -> str:
        """Upload an image to storage. Returns the storage path."""
        bucket = self._bucket(bucket_key)
        path = f"{project_id}/{filename}"

        self.client.storage.from_(bucket).upload(
            path,
            data,
            file_options={"content-type": content_type, "upsert": "true"},
        )
        return path

    def get_signed_url(
        self, bucket_key: str, path: str, expires_in: int = 3600,
    ) -> str:
        """Get a signed URL for a storage object."""
        bucket = self._bucket(bucket_key)
        result = self.client.storage.from_(bucket).create_signed_url(path, expires_in)
        return result.get("signedURL", "")

    def get_public_url(self, bucket_key: str, path: str) -> str:
        """Get a public URL (only works if bucket is public)."""
        bucket = self._bucket(bucket_key)
        return self.client.storage.from_(bucket).get_public_url(path)

    def download_image(self, bucket_key: str, path: str) -> bytes:
        """Download an image from storage."""
        bucket = self._bucket(bucket_key)
        return self.client.storage.from_(bucket).download(path)

    def delete_image(self, bucket_key: str, path: str) -> bool:
        """Delete an image from storage."""
        bucket = self._bucket(bucket_key)
        self.client.storage.from_(bucket).remove([path])
        return True

    def list_files(
        self, bucket_key: str, project_id: str, prefix: str = "",
    ) -> list[str]:
        """List files in a project's storage folder."""
        bucket = self._bucket(bucket_key)
        folder = f"{project_id}/{prefix}" if prefix else project_id
        result = self.client.storage.from_(bucket).list(folder)
        return [f["name"] for f in result] if result else []

    def delete_project_files(self, project_id: str):
        """Delete all files for a project across all buckets."""
        for bucket_key in BUCKETS:
            try:
                files = self.list_files(bucket_key, project_id)
                if files:
                    bucket = self._bucket(bucket_key)
                    paths = [f"{project_id}/{f}" for f in files]
                    self.client.storage.from_(bucket).remove(paths)
            except Exception:
                pass  # Best effort cleanup
