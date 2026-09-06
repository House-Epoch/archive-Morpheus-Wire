"""Opt-in real Supabase artifact/recovery probe; no paid generation.

Creates only a fresh ms-test-* project owned by the authenticated test account.
Leaves its exact objects for evidence/review. Never touches unrelated projects.
Secrets are read from environment only and are never printed.
"""
from __future__ import annotations
import argparse
import asyncio
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from persistence import get_persistence_client
from pipeline.production.artifacts import CloudArtifacts


async def probe(project_id: str | None = None) -> dict:
    client = get_persistence_client()
    if client is None:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY required")
    email = os.environ.get("TEST_ACCOUNT_USER") or os.environ.get("TEST_USER_EMAIL")
    password = os.environ.get("TEST_USER_PASSWORD")
    anon = os.environ.get("SUPABASE_ANON_KEY") or os.environ.get("VITE_SUPABASE_ANON_KEY")
    if not all((email, password, anon)):
        raise RuntimeError("TEST_ACCOUNT_USER/TEST_USER_EMAIL, TEST_USER_PASSWORD and SUPABASE_ANON_KEY required")
    async with httpx.AsyncClient(timeout=30) as http:
        response = await http.post(client.settings.url + "/auth/v1/token?grant_type=password",
            headers={"apikey": anon}, json={"email": email, "password": password})
        if response.status_code != 200:
            raise RuntimeError(f"Test account sign-in failed (HTTP {response.status_code})")
        auth = response.json()
        user_id = auth["user"]["id"]
        namespace = "ms-handoff-20260905"
        store = CloudArtifacts(client, namespace=namespace)
        project = project_id or "ms-test-" + uuid4().hex[:16]
        if not project.startswith("ms-test-"):
            raise RuntimeError("Probe accepts only isolated ms-test-* projects")
        if not project_id:
            await client.upsert_rows("user_projects", {"id": project, "owner_user_id": user_id,
                "owner_email": email, "name": "MS isolated storage probe", "concept": {"test_namespace": namespace}}, on_conflict="id")
            await client.upsert_rows("morpheuswire_projects", {"id": project, "slug": project,
                "name": "MS isolated storage probe", "owner_user_id": user_id, "storage_prefix": project,
                "metadata": {"test_namespace": namespace}}, on_conflict="id")
        payload = b"Fictional storage probe: Mara sees a brass key on a table.\n"
        artifact = await store.put(project_id=project, user_id=user_id, content=payload,
                                   media_type="text/plain", role="source")
        with tempfile.TemporaryDirectory(prefix="ms-disposable-") as scratch:
            absent = await store.migrate_file(project_id=project, user_id=user_id,
                source=Path(scratch) / "never-existed.txt", media_type="text/plain", role="source")
        # A fresh client is a separate cloud reader with no shared media files.
        from persistence.runtime import SupabasePersistence
        recovered_client = SupabasePersistence(client.settings)
        recovered_store = CloudArtifacts(recovered_client, namespace=namespace)
        recovered, data = await recovered_store.read(project_id=project, user_id=user_id, artifact_id=artifact.artifact_id)
        denied = False
        try:
            await recovered_store.read(project_id=project, user_id=str(uuid4()), artifact_id=artifact.artifact_id)
        except PermissionError:
            denied = True
        signed = await recovered_store.access(project_id=project, user_id=user_id, artifact_id=artifact.artifact_id, expires_in=1)
        initial = await http.get(signed)
        await asyncio.sleep(3)
        expired = await http.get(signed, headers={"Cache-Control": "no-cache"})
        renewed = await recovered_store.access(project_id=project, user_id=user_id, artifact_id=artifact.artifact_id, expires_in=60)
        fresh = await http.get(renewed)
        # Direct RLS probe with anonymous credentials; tokens are never output.
        private = await http.get(client.settings.url + "/rest/v1/morpheuswire_project_assets",
            headers={"apikey": anon, "Authorization": "Bearer " + anon},
            params={"id": "eq." + artifact.artifact_id, "select": "id"})
        anonymous_denied = private.status_code in (401, 403) or (private.status_code == 200 and private.json() == [])
        report = {"scope": "real Supabase Storage/DB, synthetic text bytes, zero generation",
            "project_id": project, "namespace": namespace, "artifact": artifact.reference(),
            "byte_size": len(data), "sha256_verified": hashlib.sha256(data).hexdigest() == artifact.sha256,
            "fresh_client_recovery": recovered == artifact and data == payload,
            "missing_source_reported": absent == {"status": "missing_source", "artifact": None},
            "other_user_service_denied": denied, "anonymous_rls_denied": anonymous_denied,
            "initial_access_status": initial.status_code, "expired_access_status": expired.status_code,
            "renewed_access_status": fresh.status_code, "renewed_bytes_match": fresh.content == payload,
            "cleanup": "Retained only the named isolated project/artifact for evidence; no unrelated data changed.",
            "limitations": ["Not a browser demonstration", "Not generation", "Fresh client is not a restarted full application", "No second authenticated user RLS test"]}
        await recovered_client.aclose()
        await client.aclose()
        return report


def probe_passed(result: dict) -> bool:
    flags = ("sha256_verified", "fresh_client_recovery", "missing_source_reported",
             "other_user_service_denied", "anonymous_rls_denied", "renewed_bytes_match")
    return (all(result.get(key) is True for key in flags)
            and result.get("initial_access_status") == 200
            and result.get("renewed_access_status") == 200
            and result.get("expired_access_status") in (400, 401, 403))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", help="Reopen exact isolated project from earlier probe")
    args = parser.parse_args()
    try:
        result = asyncio.run(probe(args.project))
        print(json.dumps(result, indent=2))
        raise SystemExit(0 if probe_passed(result) else 1)
    except Exception as exc:
        # SDK errors can include transport credentials. Name the class only.
        print(json.dumps({"ok": False, "error_type": type(exc).__name__, "scope": "real storage probe; incomplete"}))
        raise SystemExit(1)
