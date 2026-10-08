from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from web.routes import gateway_bridge_projects


class _MediaMirror:
    def is_available(self) -> bool:
        return False


class _AvailableMediaMirror:
    def is_available(self) -> bool:
        return True


class _AssetPersistence:
    """Small durable-asset model used by project-create contract tests."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict[str, Any]] = {}
        self.objects: dict[tuple[str, str], bytes] = {}

    async def ensure_asset_synced(self, project_dir: Path, rel_path: str, *, local_path=None):
        path = local_path or project_dir / rel_path
        content = path.read_bytes()
        checksum = hashlib.sha256(content).hexdigest()
        bucket = "assets"
        object_path = f"{project_dir.name}/{rel_path}"
        row = {
            "id": f"asset-{checksum[:12]}",
            "project_id": project_dir.name,
            "logical_path": rel_path,
            "storage_bucket": bucket,
            "storage_object_path": object_path,
            "checksum_sha256": checksum,
            "byte_size": len(content),
        }
        self.rows[(project_dir.name, rel_path)] = row
        self.objects[(bucket, object_path)] = content
        return row

    async def list_project_assets(self, project_id: str, *, asset_kinds=None):
        return [dict(row) for (owner, _), row in self.rows.items() if owner == project_id]

    async def download_storage_object(self, bucket: str, object_path: str) -> bytes:
        return self.objects[(bucket, object_path)]


class _StorageResponse:
    def __init__(self, status_code: int, payload: list[dict[str, Any]] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or []

    def json(self) -> list[dict[str, Any]]:
        return self._payload


class _StorageClient:
    def __init__(self, pages: dict[tuple[str, str, int], list[dict[str, Any]]]) -> None:
        self.pages = pages
        self.list_calls: list[tuple[str, str, int]] = []
        self.deleted: list[str] = []

    async def post(self, url: str, *, json: dict[str, Any], **_kwargs: Any) -> _StorageResponse:
        bucket = url.rsplit("/", 1)[-1]
        prefix = str(json.get("prefix") or "")
        offset = int(json.get("offset") or 0)
        self.list_calls.append((bucket, prefix, offset))
        return _StorageResponse(200, self.pages.get((bucket, prefix, offset), []))

    async def request(self, _method: str, _url: str, *, json: dict[str, Any], **_kwargs: Any) -> _StorageResponse:
        self.deleted.extend(str(item) for item in (json.get("prefixes") or []))
        return _StorageResponse(200)


def test_workspace_worker_overlay_identifies_legacy_missing_media(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pipeline.storyatom import recovery

    monkeypatch.setattr(
        recovery,
        "reconcile_storyatom_production",
        lambda _project_dir: {
            "frames": {"retryTargets": ["frame-missing", "frame-missing"]}
        },
    )
    workers = [
        {"id": "frame_generation", "status": "error", "failedCount": 0},
        {"id": "script_generation", "status": "error", "failedCount": 0},
    ]

    asyncio.run(gateway_bridge_projects._overlay_worker_recovery_targets(workers, tmp_path))

    assert workers[0]["retryTargets"] == ["frame-missing"]
    assert workers[0]["failedItems"] == [
        {
            "id": "frame-missing",
            "kind": "media",
            "status": "failed",
            "errorType": "render failed",
            "reasonCode": "execution_failed",
            "displayMessage": "This media item did not finish.",
        }
    ]
    assert workers[0]["failedCount"] == 1
    assert "retryTargets" not in workers[1]


def _deps(
    tmp_path: Path,
    calls: dict[str, Any],
    *,
    require_authenticated_user=None,
    fetch_user_projects_rows=None,
    resolve_authorized_project_dir=None,
    get_projects_persistence=None,
    get_assets_persistence=None,
    touch_user_project_row=None,
    build_project_summary_scoped=None,
    supabase_rest_write=None,
    supabase_rest_select=None,
    runtime_stop_project=None,
    ensure_runtime_backend=None,
    delete_user_project_row=None,
    should_force_cloud_scaffold=None,
    media_mirror=None,
    upsert_user_project_row=None,
    http_client=None,
    run_directory_jobs_inline=True,
    schedule_background=None,
    project_workers_payload=None,
    gateway_log=None,
) -> gateway_bridge_projects.GatewayBridgeProjectDependencies:
    async def default_require_authenticated_user(_request):
        return {"id": "owner_1", "email": "owner@example.com"}

    async def default_fetch_user_projects_rows(_owner_user_id: str, **_kwargs: Any):
        return []

    async def default_resolve_authorized_project_dir(owner_user_id: str, project_id: str):
        calls.setdefault("resolved", []).append((owner_user_id, project_id))
        return tmp_path / owner_user_id / project_id

    async def default_hydrate(*args, **kwargs):
        calls.setdefault("hydrates", []).append((args, kwargs))

    async def noop_async(*_args, **_kwargs):
        return None

    async def default_touch_user_project_row(*args, **kwargs):
        calls.setdefault("touches", []).append((args, kwargs))

    async def default_ensure_runtime_backend(project_id: str, project_dir: Path, **kwargs):
        calls.setdefault("runtime_ensures", []).append((project_id, project_dir, kwargs))
        return 8100

    async def default_supabase_rest_write(*args, **kwargs):
        calls.setdefault("writes", []).append((args, kwargs))
        return []

    async def default_supabase_rest_select(*args, **kwargs):
        if args and args[0] == "user_projects":
            params = args[1] if len(args) > 1 else kwargs.get("params", {})
            project_filter = str(params.get("id") or "")
            project_id = project_filter.removeprefix("eq.")
            row = calls.get("durable_project_rows", {}).get(project_id)
            return [dict(row)] if row else []
        calls.setdefault("selects", []).append((args, kwargs))
        return []

    async def default_runtime_stop_project(project_id: str):
        calls.setdefault("runtime_stops", []).append(project_id)

    async def default_delete_user_project_row(owner_user_id: str, project_id: str):
        calls.setdefault("deleted_user_rows", []).append((owner_user_id, project_id))

    async def default_upsert_user_project_row(*args, **kwargs):
        calls.setdefault("upserts", []).append((args, kwargs))
        row = {
            "id": args[2],
            "owner_user_id": args[0],
            "owner_email": args[1],
            **kwargs,
        }
        calls.setdefault("durable_project_rows", {})[row["id"]] = row
        return row

    async def default_project_workers_payload(project_id: str):
        calls.setdefault("workers", []).append(project_id)
        return []

    return gateway_bridge_projects.GatewayBridgeProjectDependencies(
        require_authenticated_user=require_authenticated_user or default_require_authenticated_user,
        resolve_authorized_project_dir=resolve_authorized_project_dir or default_resolve_authorized_project_dir,
        fetch_user_projects_rows=fetch_user_projects_rows or default_fetch_user_projects_rows,
        user_project_dir=lambda owner_user_id, project_id: tmp_path / owner_user_id / project_id,
        hydrate_project_assets_for_replica=default_hydrate,
        build_project_summary_scoped=build_project_summary_scoped or (lambda *_args, **_kwargs: {}),
        touch_user_project_row=touch_user_project_row or default_touch_user_project_row,
        current_gate_for_status=lambda _status: None,
        get_projects_persistence=get_projects_persistence or (lambda _client: None),
        http_client=object(),
        auth_enabled=lambda: True,
        supabase_rest_write=supabase_rest_write or default_supabase_rest_write,
        supabase_rest_select=supabase_rest_select or default_supabase_rest_select,
        runtime_stop_project=runtime_stop_project or default_runtime_stop_project,
        media_mirror=media_mirror or _MediaMirror(),
        get_http_client=lambda: http_client or object(),
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role",
        should_force_cloud_scaffold=should_force_cloud_scaffold or (lambda: False),
        ensure_runtime_backend=ensure_runtime_backend or default_ensure_runtime_backend,
        current_correlation_id=lambda: "cid-1",
        projects_root=tmp_path,
        app_dir=tmp_path,
        template_root=tmp_path / "_template",
        create_project_script=tmp_path / "scripts" / "create_project.py",
        slugify_project_id=lambda name: f"{name.strip().lower().replace(' ', '_')}_1",
        normalize_creativity=lambda value: value if value in {"strict", "balanced", "creative", "unbounded"} else "balanced",
        update_onboarding_description=lambda project_dir, description: calls.setdefault(
            "description_updates", []
        ).append((project_dir, description)),
        upsert_user_project_row=upsert_user_project_row or default_upsert_user_project_row,
        read_json_if_exists=lambda _path, fallback: fallback,
        get_assets_persistence=get_assets_persistence or (
            lambda _client: calls.setdefault("asset_persistence", _AssetPersistence())
        ),
        delete_user_project_row=delete_user_project_row or default_delete_user_project_row,
        normalize_email=lambda value: str(value or "").strip().lower(),
        super_admin_emails={"admin@example.com"},
        gateway_log=gateway_log or (lambda *_args, **_kwargs: None),
        run_directory_jobs_inline=run_directory_jobs_inline,
        schedule_background=schedule_background or (lambda coro: coro),
        project_workers_payload=project_workers_payload or default_project_workers_payload,
    )


def test_bridge_create_project_rejects_blank_name(tmp_path: Path) -> None:
    deps = _deps(tmp_path, {})
    payload = gateway_bridge_projects.BridgeCreateProjectRequest(
        name="   ", creationRequestId="blank-name-1"
    )

    try:
        asyncio.run(
            gateway_bridge_projects.bridge_create_project(
                payload,
                object(),
                deps=deps,
            )
        )
    except HTTPException as exc:
        assert exc.status_code == 400
        assert exc.detail == "Project name is required."
    else:
        raise AssertionError("blank project names should be rejected")


def test_bridge_normalize_project_scopes_accepts_comic_and_coerces_unknowns() -> None:
    normalize = gateway_bridge_projects.normalize_project_scopes

    assert normalize([], "comic") == ["comic"]
    assert normalize([], "short_story") == ["short_story"]
    assert normalize(["comic", "film"], "film") == ["comic", "film"]
    assert normalize(["Film", "film", " TRAILER "], "film") == ["film", "trailer"]
    assert normalize(["musical"], "unknown") == ["film"]
    assert normalize([], "") == ["film"]


def test_bridge_create_project_accepts_comic_and_forwards_scopes(
    tmp_path: Path, monkeypatch
) -> None:
    async def allow_open_balance(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"allowed": True}

    monkeypatch.setattr(
        gateway_bridge_projects,
        "require_project_open_balance",
        allow_open_balance,
    )
    script = tmp_path / "scripts" / "create_project.py"
    script.parent.mkdir(parents=True)
    # Stand-in for the real create-project subprocess: records its argv.
    script.write_text(
        "import json, os, pathlib, sys\n"
        "pathlib.Path(sys.argv[0]).with_name('argv.json').write_text(json.dumps(sys.argv[1:]))\n"
        "args=sys.argv[1:]; project=pathlib.Path(os.environ['MORPHEUSWIRE_PROJECTS_ROOT'])/args[args.index('--id')+1]\n"
        "(project/'source_files').mkdir(parents=True)\n"
        "(project/'project_manifest.json').write_text('{}', encoding='utf-8')\n"
        "(project/'source_files'/'onboarding_config.json').write_text('{}', encoding='utf-8')\n",
        encoding="utf-8",
    )
    summary = {
        "name": "Comic project",
        "description": "",
        "status": "created",
        "progress": 0,
        "coverSummary": None,
        "coverImageUrl": None,
        "currentGate": None,
    }
    deps = _deps(
        tmp_path,
        {},
        build_project_summary_scoped=lambda *_args, **_kwargs: dict(summary),
    )
    payload = gateway_bridge_projects.BridgeCreateProjectRequest(
        name="Comic project",
        projectScopes=["comic", "film"],
        creationRequestId="comic-create-1",
    )

    result = asyncio.run(
        gateway_bridge_projects.bridge_create_project(
            payload,
            object(),
            deps=deps,
        )
    )

    assert result["name"] == "Comic project"
    argv = json.loads(script.with_name("argv.json").read_text(encoding="utf-8"))
    index = argv.index("--scopes")
    assert argv[index + 1 : index + 3] == ["comic", "film"]
    assert "--project-scope" not in argv


@pytest.mark.parametrize("budget", [True, 1.5])
def test_bridge_create_project_rejects_non_integer_json_frame_budget(budget: Any) -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        gateway_bridge_projects.BridgeCreateProjectRequest(name="Invalid", frameBudget=budget)


def test_bridge_create_project_persists_exact_frame_budget_in_creation_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def allow_open_balance(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"allowed": True}

    monkeypatch.setattr(gateway_bridge_projects, "require_project_open_balance", allow_open_balance)
    script = tmp_path / "scripts" / "create_project.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        "import json, os, pathlib, sys\n"
        "args=sys.argv[1:]; pathlib.Path(sys.argv[0]).with_name('argv.json').write_text(json.dumps(args))\n"
        "project=pathlib.Path(os.environ['MORPHEUSWIRE_PROJECTS_ROOT'])/args[args.index('--id')+1]\n"
        "frames=int(args[args.index('--frame-budget')+1]); (project/'source_files').mkdir(parents=True)\n"
        "(project/'project_manifest.json').write_text('{}', encoding='utf-8')\n"
        "(project/'source_files'/'onboarding_config.json').write_text(json.dumps({'frameBudget':frames,'beatBudget':(frames+5)//6}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    calls: dict[str, Any] = {}
    deps = _deps(
        tmp_path,
        calls,
        build_project_summary_scoped=lambda *_args, **_kwargs: {
            "name": "One frame", "description": "", "status": "created", "progress": 0,
            "coverSummary": None, "coverImageUrl": None, "currentGate": None,
        },
    )
    request = gateway_bridge_projects.BridgeCreateProjectRequest(
        name="One frame", creationRequestId="one-frame-create-1", beatBudget=12, frameBudget=1,
    )

    asyncio.run(gateway_bridge_projects.bridge_create_project(request, object(), deps=deps))

    argv = json.loads(script.with_name("argv.json").read_text(encoding="utf-8"))
    assert argv[argv.index("--frame-budget") + 1] == "1"
    assert "--beat-budget" not in argv
    row = next(iter(calls["durable_project_rows"].values()))
    contract = row["manifest_summary"]["creationContract"]
    assert contract["inputs"]["frameBudget"] == 1
    assert contract["inputs"]["beatBudget"] == 1
    asset_store = calls["asset_persistence"]
    persisted = asset_store.objects[("assets", f"{row['id']}/source_files/onboarding_config.json")]
    assert json.loads(persisted) == {"frameBudget": 1, "beatBudget": 1}


def test_bridge_create_project_retry_reuses_identity_and_complete_scaffold(
    tmp_path: Path, monkeypatch
) -> None:
    async def allow_open_balance(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"allowed": True}

    monkeypatch.setattr(gateway_bridge_projects, "require_project_open_balance", allow_open_balance)
    script = tmp_path / "scripts" / "create_project.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        "import json, os, pathlib, sys\n"
        "args=sys.argv[1:]; project=pathlib.Path(os.environ['MORPHEUSWIRE_PROJECTS_ROOT'])/args[args.index('--id')+1]\n"
        "(project/'source_files').mkdir(parents=True)\n"
        "(project/'project_manifest.json').write_text('{}', encoding='utf-8')\n"
        "(project/'source_files'/'onboarding_config.json').write_text('{}', encoding='utf-8')\n",
        encoding="utf-8",
    )
    calls: dict[str, Any] = {}
    deps = _deps(
        tmp_path,
        calls,
        build_project_summary_scoped=lambda *_args, **_kwargs: {
            "name": "Stable", "description": "", "status": "created", "progress": 0,
            "coverSummary": None, "coverImageUrl": None, "currentGate": None,
        },
    )
    payload = gateway_bridge_projects.BridgeCreateProjectRequest(
        name="Stable", creationRequestId="request-1234567890"
    )
    from core.ulid import deterministic_ulid
    suffix = deterministic_ulid("owner_1:request-1234567890").lower()
    project_dir = tmp_path / "owner_1" / f"project_{suffix}"
    (project_dir / "source_files").mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")
    (project_dir / "source_files" / "onboarding_config.json").write_text("{}", encoding="utf-8")

    first = asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=deps))
    second = asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=deps))

    assert first["name"] == second["name"] == "Stable"
    assert second["id"] == project_dir.name
    assert len(calls["upserts"]) == 3
    assert {entry[0][2] for entry in calls["upserts"]} == {project_dir.name}
    row = calls["durable_project_rows"][project_dir.name]
    assert row["manifest_summary"]["creationContract"]["state"] == "ready"
    assert {asset["logicalPath"] for asset in row["manifest_summary"]["creationContract"]["confirmedAssets"]} == {
        "project_manifest.json", "source_files/onboarding_config.json"
    }


@pytest.mark.parametrize("state", ["ready", "creating", "failed"])
def test_legacy_budget_retry_preserves_ready_receipt_and_refuses_partial_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    from core.ulid import deterministic_ulid

    async def allow_open_balance(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"allowed": True}

    monkeypatch.setattr(gateway_bridge_projects, "require_project_open_balance", allow_open_balance)
    request_id = "legacy-exact-frame-retry"
    project_id = "project_" + deterministic_ulid(f"owner_1:{request_id}").lower()
    project = tmp_path / "owner_1" / project_id
    (project / "source_files").mkdir(parents=True)
    (project / "project_manifest.json").write_text('{"projectName":"Legacy"}', encoding="utf-8")
    config_path = project / "source_files/onboarding_config.json"
    config_path.write_text('{"frameBudget":72,"beatBudget":12}', encoding="utf-8")
    legacy_inputs = {
        "name": "Legacy", "description": "", "creativityLevel": "balanced",
        "projectScopes": ["film"], "beatBudget": "12", "frameBudget": "1",
        "mediaStyle": "live_clear", "seedFile": None,
    }
    fingerprint = hashlib.sha256(json.dumps(
        legacy_inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    assets = _AssetPersistence()
    confirmed = []
    for rel in ("project_manifest.json", "source_files/onboarding_config.json"):
        row = asyncio.run(assets.ensure_asset_synced(project, rel))
        confirmed.append({"logicalPath": rel, "assetId": row["id"],
                          "bucket": row["storage_bucket"], "objectPath": row["storage_object_path"],
                          "sha256": row["checksum_sha256"], "byteSize": row["byte_size"]})
    contract = {"version": "morpheus.project_creation/v1", "requestId": request_id,
                "requestFingerprint": fingerprint, "inputs": legacy_inputs,
                "state": state, "confirmedAssets": confirmed}
    persisted = {"id": project_id, "owner_user_id": "owner_1", "name": "Legacy",
                 "status": "created", "progress": 0, "concept": {"frameBudget": 72, "beatBudget": 12},
                 "manifest_summary": {"creationContract": contract}}
    calls = {"durable_project_rows": {project_id: persisted}, "asset_persistence": assets}
    before_row = json.dumps(persisted, sort_keys=True)
    before_bytes = config_path.read_bytes()
    before_objects = dict(assets.objects)
    deps = _deps(tmp_path, calls)
    payload = gateway_bridge_projects.BridgeCreateProjectRequest(
        name="Legacy", creationRequestId=request_id, beatBudget=12, frameBudget=1,
    )
    if state == "ready":
        result = asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=deps))
        assert result["id"] == project_id and result["beatBudget"] == 12
        assert config_path.read_bytes() == before_bytes
        # A cold replica must also read the already-ready identity rather than
        # recreate a one-frame scaffold over the old confirmed 72-frame input.
        config_path.unlink()
        asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=deps))
        assert not config_path.exists()
    else:
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=deps))
        assert exc_info.value.status_code == 409
        assert "reconciliation" in str(exc_info.value.detail)
        assert config_path.read_bytes() == before_bytes
    assert json.dumps(persisted, sort_keys=True) == before_row
    assert assets.objects == before_objects
    assert assets.objects[("assets", f"{project_id}/source_files/onboarding_config.json")] == before_bytes
    assert not calls.get("upserts")
    assert not calls.get("description_updates")


def test_bridge_create_project_sanitizes_subprocess_failure(
    tmp_path: Path, monkeypatch
) -> None:
    async def allow_open_balance(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"allowed": True}

    monkeypatch.setattr(
        gateway_bridge_projects,
        "require_project_open_balance",
        allow_open_balance,
    )
    script = tmp_path / "scripts" / "create_project.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        "import sys\n"
        "sys.stderr.write('Traceback /private/owner/project token=super-secret')\n"
        "raise SystemExit(1)\n",
        encoding="utf-8",
    )
    deps = _deps(tmp_path, {})

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(
            gateway_bridge_projects.bridge_create_project(
                gateway_bridge_projects.BridgeCreateProjectRequest(
                    name="Private failure", creationRequestId="private-failure-1"
                ),
                object(),
                deps=deps,
            )
        )

    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == {
        "code": "project_creation_failed",
        "message": "Project creation could not be completed.",
        "state": "failed",
        "action": "retry",
        "retryable": True,
    }
    assert "super-secret" not in repr(exc_info.value.detail)
    assert "/private/owner" not in repr(exc_info.value.detail)


def test_create_request_identity_rejects_changed_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def allow_open_balance(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"allowed": True}

    monkeypatch.setattr(gateway_bridge_projects, "require_project_open_balance", allow_open_balance)
    script = tmp_path / "scripts" / "create_project.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        "import os, pathlib, sys\n"
        "args=sys.argv[1:]; project=pathlib.Path(os.environ['MORPHEUSWIRE_PROJECTS_ROOT'])/args[args.index('--id')+1]\n"
        "(project/'source_files').mkdir(parents=True)\n"
        "(project/'project_manifest.json').write_text('{}', encoding='utf-8')\n"
        "(project/'source_files'/'onboarding_config.json').write_text('{}', encoding='utf-8')\n",
        encoding="utf-8",
    )
    calls: dict[str, Any] = {}
    deps = _deps(
        tmp_path,
        calls,
        build_project_summary_scoped=lambda *_args, **_kwargs: {
            "name": "Stable", "description": "", "status": "created", "progress": 0,
            "coverSummary": None, "coverImageUrl": None, "currentGate": None,
        },
    )
    first = gateway_bridge_projects.BridgeCreateProjectRequest(
        name="Stable", creationRequestId="same-request-identity"
    )
    asyncio.run(gateway_bridge_projects.bridge_create_project(first, object(), deps=deps))
    changed = gateway_bridge_projects.BridgeCreateProjectRequest(
        name="Renamed", creationRequestId="same-request-identity"
    )
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(gateway_bridge_projects.bridge_create_project(changed, object(), deps=deps))
    assert exc_info.value.status_code == 409
    assert "different inputs" in str(exc_info.value.detail)


def test_project_creation_recovers_after_scratch_is_discarded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def allow_open_balance(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"allowed": True}

    monkeypatch.setattr(gateway_bridge_projects, "require_project_open_balance", allow_open_balance)
    script = tmp_path / "scripts" / "create_project.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        "import json, pathlib, sys\n"
        "args=sys.argv[1:]\n"
        "root=pathlib.Path(__import__('os').environ['MORPHEUSWIRE_PROJECTS_ROOT'])\n"
        "project_id=args[args.index('--id')+1]\n"
        "name=args[args.index('--name')+1]\n"
        "project=root/project_id\n"
        "(project/'source_files').mkdir(parents=True)\n"
        "(project/'project_manifest.json').write_text(json.dumps({'projectName':name}), encoding='utf-8')\n"
        "(project/'source_files'/'onboarding_config.json').write_text(json.dumps({'projectName':name}), encoding='utf-8')\n",
        encoding="utf-8",
    )
    calls: dict[str, Any] = {}
    deps = _deps(
        tmp_path,
        calls,
        build_project_summary_scoped=lambda *_args, **_kwargs: {
            "name": "Recovery", "description": "", "status": "created", "progress": 0,
            "coverSummary": None, "coverImageUrl": None, "currentGate": None,
        },
    )
    request = gateway_bridge_projects.BridgeCreateProjectRequest(
        name="Recovery", description="Durable input", creationRequestId="recovery-create-1"
    )
    asyncio.run(gateway_bridge_projects.bridge_create_project(request, object(), deps=deps))
    row = next(iter(calls["durable_project_rows"].values()))
    contract = row["manifest_summary"]["creationContract"]
    assert row["owner_user_id"] == "owner_1"
    assert contract["inputs"]["description"] == "Durable input"
    assert contract["state"] == "ready"
    expected = {item["logicalPath"]: item for item in contract["confirmedAssets"]}
    assert set(expected) == {"project_manifest.json", "source_files/onboarding_config.json"}

    project_dir = tmp_path / "owner_1" / row["id"]
    import shutil
    shutil.rmtree(project_dir)

    from persistence import SupabasePersistence, SupabaseSettings

    client = SupabasePersistence(SupabaseSettings(
        url="https://example.supabase.co", service_role_key="service-role",
        asset_bucket="assets", export_bucket="exports", signed_url_ttl_seconds=3600,
    ))
    asset_persistence = calls["asset_persistence"]
    client.list_project_assets = asset_persistence.list_project_assets
    client.download_storage_object = asset_persistence.download_storage_object

    async def no_selection_restore(*_args: Any, **_kwargs: Any) -> bool:
        return False

    client._restore_onboarding_selection = no_selection_restore
    hydrated = asyncio.run(client.hydrate_project_tree(row["id"], tmp_path, force_refresh=True))
    for rel_path, identity in expected.items():
        content = (hydrated / rel_path).read_bytes()
        assert hashlib.sha256(content).hexdigest() == identity["sha256"]
        assert len(content) == identity["byteSize"]

    from workers.supabase_pipeline_worker import _verify_project_creation_hydration

    class WorkerPersistence:
        async def select_rows(self, table, *, filters, columns):
            assert table == "user_projects"
            return [{"id": row["id"], "owner_user_id": row["owner_user_id"],
                     "manifest_summary": row["manifest_summary"]}]

        async def get_asset_by_rel_path(self, project_id, rel_path):
            return asset_persistence.rows.get((project_id, rel_path))

    assert asyncio.run(_verify_project_creation_hydration(
        WorkerPersistence(), row["id"], "owner_1", hydrated
    )) == []
    onboarding = hydrated / "source_files" / "onboarding_config.json"
    onboarding.write_text("{}", encoding="utf-8")
    assert asyncio.run(_verify_project_creation_hydration(
        WorkerPersistence(), row["id"], "owner_1", hydrated
    )) == ["source_files/onboarding_config.json"]
    assert asyncio.run(_verify_project_creation_hydration(
        WorkerPersistence(), row["id"], "other-owner", hydrated
    )) == ["project_creation_receipt"]
    onboarding_identity = expected["source_files/onboarding_config.json"]
    onboarding.write_bytes(asset_persistence.objects[(
        onboarding_identity["bucket"], onboarding_identity["objectPath"]
    )])
    durable_asset_row = asset_persistence.rows[(row["id"], "source_files/onboarding_config.json")]
    durable_object_path = durable_asset_row["storage_object_path"]
    durable_asset_row["storage_object_path"] = "forged/replacement.json"
    assert asyncio.run(_verify_project_creation_hydration(
        WorkerPersistence(), row["id"], "owner_1", hydrated
    )) == ["source_files/onboarding_config.json"]
    durable_asset_row["storage_object_path"] = durable_object_path


def test_project_creation_failure_stays_creating_and_retry_reaches_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def allow_open_balance(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"allowed": True}

    monkeypatch.setattr(gateway_bridge_projects, "require_project_open_balance", allow_open_balance)
    script = tmp_path / "scripts" / "create_project.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        "import os, pathlib, sys\n"
        "args=sys.argv[1:]; project=pathlib.Path(os.environ['MORPHEUSWIRE_PROJECTS_ROOT'])/args[args.index('--id')+1]\n"
        "(project/'source_files').mkdir(parents=True)\n"
        "(project/'project_manifest.json').write_text('{}', encoding='utf-8')\n"
        "(project/'source_files'/'onboarding_config.json').write_text('{}', encoding='utf-8')\n",
        encoding="utf-8",
    )
    calls: dict[str, Any] = {}
    class FailOncePersistence(_AssetPersistence):
        failed = False

        async def ensure_asset_synced(self, project_dir: Path, rel_path: str, *, local_path=None):
            if not self.failed:
                self.failed = True
                raise RuntimeError("simulated storage interruption")
            return await super().ensure_asset_synced(project_dir, rel_path, local_path=local_path)

    assets = FailOncePersistence()
    deps = _deps(
        tmp_path,
        calls,
        get_assets_persistence=lambda _client: assets,
        build_project_summary_scoped=lambda *_args, **_kwargs: {
            "name": "Retry", "description": "", "status": "created", "progress": 0,
            "coverSummary": None, "coverImageUrl": None, "currentGate": None,
        },
    )
    payload = gateway_bridge_projects.BridgeCreateProjectRequest(
        name="Retry", creationRequestId="create-fails-before-ready"
    )

    with pytest.raises(HTTPException) as failed:
        asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=deps))
    assert failed.value.status_code == 502
    project_id, row = next(iter(calls["durable_project_rows"].items()))
    assert row["manifest_summary"]["creationContract"]["state"] == "creating"
    assert row["manifest_summary"]["creationContract"]["confirmedAssets"] == []

    asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=deps))
    recovered = calls["durable_project_rows"][project_id]
    assert recovered["manifest_summary"]["creationContract"]["state"] == "ready"
    assert len(recovered["manifest_summary"]["creationContract"]["confirmedAssets"]) == 2


def test_bridge_update_project_refuses_legacy_name_only_patch_before_replica_or_persistence(tmp_path: Path):
    from starlette.requests import Request

    calls = {}
    async def authenticate(_request):
        return {"id": "c4f6ab08-3252-4d70-aa7e-49d09c2e82cb"}
    async def receive():
        return {"type": "http.request", "body": b'{"name":"Legacy rename"}', "more_body": False}
    def forbidden(_client):
        raise AssertionError("Legacy rename must not reach persistence")
    request = Request({"type": "http", "method": "PATCH", "path": "/bridge/projects/project_1",
                       "headers": [(b"content-type", b"application/json")]}, receive)
    deps = _deps(tmp_path, calls, require_authenticated_user=authenticate, get_projects_persistence=forbidden)
    with pytest.raises(HTTPException) as error:
        asyncio.run(gateway_bridge_projects.bridge_update_project("project_1", request, deps=deps))
    assert error.value.status_code == 428
    assert error.value.detail["code"] == "project_metadata_precondition_required"
    assert not calls.get("resolved")


def test_bridge_update_project_sanitizes_configuration_failure_and_retains_command(tmp_path: Path):
    from starlette.requests import Request

    async def authenticate(_request):
        return {"id": "c4f6ab08-3252-4d70-aa7e-49d09c2e82cb"}
    body = json.dumps({"command_id": "424d6c81-5ec2-4fce-a8b7-ce2c3dfd8185",
                       "expected_metadata_revision": 0, "name": "Reviewed title"}).encode()
    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}
    def failed(_client):
        raise RuntimeError("Traceback /private/owner/project token=super-secret")
    request = Request({"type": "http", "method": "PATCH", "path": "/bridge/projects/project_1",
                       "headers": [(b"content-type", b"application/json")]}, receive)
    deps = _deps(tmp_path, {}, require_authenticated_user=authenticate, get_projects_persistence=failed)
    with pytest.raises(HTTPException) as error:
        asyncio.run(gateway_bridge_projects.bridge_update_project("project_1", request, deps=deps))
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "project_metadata_contract_unavailable"
    assert error.value.detail["command_id"] == "424d6c81-5ec2-4fce-a8b7-ce2c3dfd8185"
    assert "super-secret" not in repr(error.value.detail) and "/private/owner" not in repr(error.value.detail)


def test_summary_from_row_does_not_fabricate_missing_cover_url(tmp_path: Path) -> None:
    deps = _deps(tmp_path, {})

    summary = gateway_bridge_projects.summary_from_row(
        {
            "id": "project_1",
            "name": "Project One",
            "cover_image_url": None,
            "manifest_summary": {},
        },
        deps=deps,
    )

    assert summary["coverImageUrl"] is None


def test_summary_from_row_discards_legacy_remote_cover_placeholder(tmp_path: Path) -> None:
    deps = _deps(tmp_path, {})

    summary = gateway_bridge_projects.summary_from_row(
        {
            "id": "project_1",
            "name": "Project One",
            "cover_image_url": "/bridge/projects/project_1/cover?v=remote",
            "manifest_summary": {},
        },
        deps=deps,
    )

    assert summary["coverImageUrl"] is None


def test_bridge_list_projects_does_not_touch_unchanged_rows(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    row = {
        "id": "project_1",
        "name": "Project One",
        "description": "Current description",
        "status": "ready",
        "progress": 80,
        "current_gate": "timeline",
        "manifest_summary": {
            "description": "Current description",
            "coverSummary": "Current cover summary",
        },
    }

    async def fetch_user_projects_rows(_owner_user_id: str):
        return [row]

    def build_project_summary_scoped(_owner_user_id: str, _project_id: str, **_kwargs: Any):
        return {
            "id": "project_1",
            "name": "Project One",
            "description": "Current description",
            "status": "ready",
            "progress": 80,
            "currentGate": "timeline",
            "coverSummary": "Current cover summary",
        }

    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=fetch_user_projects_rows,
        build_project_summary_scoped=build_project_summary_scoped,
    )

    result = asyncio.run(
        gateway_bridge_projects.bridge_list_projects(
            object(),
            deps=deps,
        )
    )

    assert result["total"] == 1
    assert "touches" not in calls


def test_bridge_list_projects_hides_archived_v5_rows(tmp_path: Path) -> None:
    async def fetch_user_projects_rows(_owner_user_id: str):
        return [
            {"id": "archived", "status": "archived_v5"},
            {"id": "current", "name": "Current", "status": "draft"},
        ]

    deps = _deps(
        tmp_path,
        {},
        fetch_user_projects_rows=fetch_user_projects_rows,
    )

    result = asyncio.run(
        gateway_bridge_projects.bridge_list_projects(object(), deps=deps)
    )

    assert result["total"] == 1
    assert [project["id"] for project in result["items"]] == ["current"]


def test_bridge_list_projects_defaults_to_last_modified_descending(tmp_path: Path) -> None:
    async def fetch_user_projects_rows(_owner_user_id: str):
        return [
            {"id": "old", "name": "Old", "status": "draft", "created_at": "2026-01-03T00:00:00Z", "updated_at": "2026-01-04T00:00:00Z"},
            {"id": "recent", "name": "Recent", "status": "draft", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-02-01T00:00:00Z"},
        ]

    deps = _deps(tmp_path, {}, fetch_user_projects_rows=fetch_user_projects_rows)
    result = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))
    assert [project["id"] for project in result["items"]] == ["recent", "old"]


def test_bridge_list_projects_search_and_sort(tmp_path: Path) -> None:
    async def fetch_user_projects_rows(_owner_user_id: str):
        return [
            {"id": "proj-z", "name": "Zebra Project", "status": "draft", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"},
            {"id": "proj-a", "name": "Apple Movie", "status": "draft", "created_at": "2026-01-03T00:00:00Z", "updated_at": "2026-01-03T00:00:00Z"},
            {"id": "proj-m", "name": "Mango Short", "status": "draft", "created_at": "2026-01-02T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z"},
        ]

    deps = _deps(tmp_path, {}, fetch_user_projects_rows=fetch_user_projects_rows)

    # Test alphabetical sort
    alpha = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), sort="alphabetical", deps=deps))
    assert [p["id"] for p in alpha["items"]] == ["proj-a", "proj-m", "proj-z"]

    # Test alphabetical desc sort
    alpha_desc = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), sort="alphabetical_desc", deps=deps))
    assert [p["id"] for p in alpha_desc["items"]] == ["proj-z", "proj-m", "proj-a"]

    # Test oldest sort
    oldest = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), sort="oldest", deps=deps))
    assert [p["id"] for p in oldest["items"]] == ["proj-z", "proj-m", "proj-a"]

    # Test newest sort
    newest = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), sort="newest", deps=deps))
    assert [p["id"] for p in newest["items"]] == ["proj-a", "proj-m", "proj-z"]

    # Test search query filter
    searched = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), q="zebra", deps=deps))
    assert [p["id"] for p in searched["items"]] == ["proj-z"]
    assert searched["total"] == 1



def test_bridge_list_projects_prefers_row_checkpoint_over_stale_replica(tmp_path: Path) -> None:
    """A web pod whose replica trails the worker must not report the old phase.

    Live incident: the dashboard showed generating_assets / 30% for ~10h while
    user_projects already carried entity_review / 42% (written by the worker
    pod). The disk derivation below is that pod's stale replica; the row is the
    authoritative checkpoint, so the response must follow the row.
    """
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    row = {
        "id": "project_1",
        "name": "Project One",
        "status": "entity_review",
        "progress": 42,
        "current_gate": "entities",
        "skeleton_approved_at": "approved",
    }

    async def fetch_user_projects_rows(_owner_user_id: str):
        return [row]

    def build_project_summary_scoped(_owner_user_id: str, _project_id: str, **_kwargs: Any):
        return {
            "id": "project_1",
            "name": "Project One",
            "status": "generating_assets",
            "progress": 30,
            "currentGate": None,
        }

    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=fetch_user_projects_rows,
        build_project_summary_scoped=build_project_summary_scoped,
    )

    result = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))

    summary = result["items"][0]
    assert summary["status"] == "entity_review"
    assert summary["progress"] == 42
    assert summary["currentGate"] == "entities"


def test_bridge_list_projects_rejects_row_checkpoint_beyond_revoked_approvals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stale high-water row cannot override the durable approval frontier."""
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")
    row = {
        "id": "project_1",
        "name": "Project One",
        "status": "generating_frames",
        "progress": 70,
        "current_gate": None,
        "skeleton_approved_at": "approved",
        "pre_assets_approved_at": None,
        "references_approved_at": None,
        "script_approved_at": None,
        "timeline_approved_at": None,
        "video_approved_at": None,
    }

    async def fetch_user_projects_rows(_owner_user_id: str):
        return [row]

    def build_project_summary_scoped(*_args: Any, **_kwargs: Any):
        return {
            "id": "project_1",
            "name": "Project One",
            "status": "entity_review",
            "progress": 42,
            "currentGate": "entity_review",
        }

    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=fetch_user_projects_rows,
        build_project_summary_scoped=build_project_summary_scoped,
    )
    monkeypatch.setattr(
        gateway_bridge_projects,
        "_active_story_atom_project",
        lambda _project_dir: True,
    )

    result = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))

    summary = result["items"][0]
    assert (summary["status"], summary["progress"], summary["currentGate"]) == (
        "entity_review",
        42,
        "entity_review",
    )
    assert calls["touches"][0][1]["status"] == "entity_review"
    assert calls["touches"][0][1]["progress"] == 42
    assert "current_gate" not in calls["touches"][0][1]


def test_bridge_list_projects_clamps_surviving_artifacts_to_revoked_frontier(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Old Stage-3 facts cannot survive a revocation as script review."""
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")
    row = {
        "id": "project_1",
        "name": "Project One",
        "status": "generating_frames",
        "progress": 70,
        "current_gate": None,
        "skeleton_approved_at": "approved",
        "pre_assets_approved_at": None,
        "references_approved_at": None,
        "script_approved_at": None,
        "timeline_approved_at": None,
        "video_approved_at": None,
    }

    async def fetch_user_projects_rows(_owner_user_id: str):
        return [row]

    def build_project_summary_scoped(*_args: Any, **_kwargs: Any):
        return {
            "id": "project_1",
            "name": "Project One",
            "status": "script_review",
            "progress": 66,
            "currentGate": "script",
        }

    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=fetch_user_projects_rows,
        build_project_summary_scoped=build_project_summary_scoped,
    )
    monkeypatch.setattr(
        gateway_bridge_projects,
        "_active_story_atom_project",
        lambda _project_dir: True,
    )

    result = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))

    summary = result["items"][0]
    assert (summary["status"], summary["progress"], summary["currentGate"]) == (
        "entity_review",
        42,
        "entity_review",
    )
    assert calls["touches"][0][1]["status"] == "entity_review"
    assert calls["touches"][0][1]["progress"] == 42
    assert "current_gate" not in calls["touches"][0][1]


def test_bridge_list_projects_reconciles_revoked_preapproval_thirty_percent_row(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No approvals cap an active Story Atom project at skeleton review."""
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")
    row = {
        "id": "project_1",
        "name": "Project One",
        "status": "generating_assets",
        "progress": 30,
        "current_gate": None,
        "skeleton_approved_at": None,
        "pre_assets_approved_at": None,
        "references_approved_at": None,
        "script_approved_at": None,
        "timeline_approved_at": None,
        "video_approved_at": None,
    }

    async def fetch_user_projects_rows(_owner_user_id: str):
        return [row]

    def build_project_summary_scoped(*_args: Any, **_kwargs: Any):
        return {
            "id": "project_1",
            "name": "Project One",
            "status": "skeleton_review",
            "progress": 20,
            "currentGate": "skeleton",
        }

    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=fetch_user_projects_rows,
        build_project_summary_scoped=build_project_summary_scoped,
    )
    monkeypatch.setattr(
        gateway_bridge_projects,
        "_active_story_atom_project",
        lambda _project_dir: True,
    )

    result = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))

    summary = result["items"][0]
    assert (summary["status"], summary["progress"], summary["currentGate"]) == (
        "skeleton_review",
        20,
        "skeleton",
    )
    assert calls["touches"][0][1]["status"] == "skeleton_review"
    assert calls["touches"][0][1]["progress"] == 20
    assert "current_gate" not in calls["touches"][0][1]


def test_bridge_list_projects_keeps_replica_when_it_leads_the_row(tmp_path: Path) -> None:
    """The override is one-directional: a fresher replica still wins, so a
    lagging row cannot drag a project's visible progress backwards."""
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    row = {"id": "project_1", "name": "Project One", "status": "onboarding", "progress": 2}

    async def fetch_user_projects_rows(_owner_user_id: str):
        return [row]

    def build_project_summary_scoped(_owner_user_id: str, _project_id: str, **_kwargs: Any):
        return {
            "id": "project_1",
            "name": "Project One",
            "status": "skeleton_review",
            "progress": 20,
            "currentGate": "skeleton",
        }

    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=fetch_user_projects_rows,
        build_project_summary_scoped=build_project_summary_scoped,
    )

    result = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))

    summary = result["items"][0]
    assert summary["status"] == "skeleton_review"
    assert summary["progress"] == 20


def test_bridge_list_projects_bounds_hydration_concurrency(tmp_path: Path) -> None:
    import dataclasses

    calls: dict[str, Any] = {}
    rows = [{"id": f"project_{i}", "name": f"P{i}", "status": "ready"} for i in range(30)]

    async def fetch_user_projects_rows(_owner_user_id: str):
        return rows

    concurrency = {"current": 0, "max": 0}

    async def tracking_hydrate(project_id: str, owner_user_id: str, project_dir: Path, *, force: bool = False):
        concurrency["current"] += 1
        concurrency["max"] = max(concurrency["max"], concurrency["current"])
        await asyncio.sleep(0.01)
        concurrency["current"] -= 1

    # Local dirs must exist so build_project_summary_scoped is attempted (the
    # hydrate path only runs for rows with ids, which all have).
    for row in rows:
        (tmp_path / "owner_1" / row["id"]).mkdir(parents=True, exist_ok=True)

    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=fetch_user_projects_rows,
        build_project_summary_scoped=lambda *_a, **_k: {"id": "x"},
    )
    deps = dataclasses.replace(deps, hydrate_project_assets_for_replica=tracking_hydrate)

    result = asyncio.run(
        gateway_bridge_projects.bridge_list_projects(object(), limit=100, hydrate=True, deps=deps)
    )

    assert result["total"] == 30
    # The fan-out must never exceed the configured cap, even with 30 projects.
    assert concurrency["max"] <= gateway_bridge_projects._LIST_HYDRATE_CONCURRENCY
    assert concurrency["max"] >= 1


def test_bridge_list_projects_skips_hydration_by_default(tmp_path: Path) -> None:
    import dataclasses

    calls: dict[str, Any] = {}
    rows = [{"id": "project_1", "name": "Project One", "status": "ready"}]

    async def fetch_user_projects_rows(_owner_user_id: str):
        return rows

    async def tracking_hydrate(*_args: Any, **_kwargs: Any):
        calls["hydrated"] = True

    deps = _deps(tmp_path, calls, fetch_user_projects_rows=fetch_user_projects_rows)
    deps = dataclasses.replace(deps, hydrate_project_assets_for_replica=tracking_hydrate)

    result = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))

    assert result["total"] == 1
    assert "hydrated" not in calls


def test_bridge_list_projects_includes_latest_pipeline_job_health(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}

    async def fetch_user_projects_rows(_owner_user_id: str):
        return [
            {
                "id": "project_1",
                "name": "Project One",
                "status": "generating_frames",
                "progress": 70,
            }
        ]

    async def select(table: str, *, params: dict[str, Any]):
        assert table == "morpheuswire_pipeline_jobs"
        assert params["project_id"] == "in.(project_1)"
        return [
            {
                "project_id": "project_1",
                "job_key": "frame_generation:5:new",
                "status": "error",
                "progress": 62,
                "message": "Traceback /private/owner/project token=super-secret",
                "cancel_requested": False,
                "updated_at": "2026-07-30T12:00:00+00:00",
            },
            {
                "project_id": "project_1",
                "job_key": "frame_generation:5:old",
                "status": "complete",
                "progress": 100,
                "message": "Older attempt completed.",
                "cancel_requested": False,
                "updated_at": "2026-07-29T12:00:00+00:00",
            },
        ]

    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=fetch_user_projects_rows,
        supabase_rest_select=select,
    )

    result = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))

    assert result["items"][0]["pipelineJob"] == {
        "key": "frame_generation:5:new",
        "status": "error",
        "progress": 62,
        "message": "This step stopped before it finished.",
        "cancelRequested": False,
        "updatedAt": "2026-07-30T12:00:00+00:00",
        "execution": {
            "state": "failed",
            "readiness": None,
            "reasonCode": "execution_failed",
            "failureOwner": None,
            "requiresUserInput": None,
            "recoveryMode": None,
            "displayMessage": "This step stopped before it finished.",
            "action": "retry",
            "retryable": True,
            "lane": None,
            "jobKey": "frame_generation:5:new",
            "packageId": None,
            "revisions": {
                "current": None,
                "package": None,
                "input": None,
                "expected": None,
                "retryScope": None,
                "match": None,
            },
            "revisionState": None,
            "replanRequired": False,
            "resolutionAction": None,
            "fence": None,
            "updatedAt": "2026-07-30T12:00:00+00:00",
        },
    }


def test_bridge_list_projects_prefers_actionable_error_over_later_complete(
    tmp_path: Path,
) -> None:
    """A recovered upstream complete must not hide the still-failed next step."""
    calls: dict[str, Any] = {}

    async def fetch_user_projects_rows(_owner_user_id: str):
        return [
            {
                "id": "gambit",
                "name": "The Gambit Demo",
                "status": "generating_script",
                "progress": 62,
            }
        ]

    async def select(table: str, *, params: dict[str, Any]):
        assert table == "morpheuswire_pipeline_jobs"
        return [
            {
                "project_id": "gambit",
                "job_key": "reference_build",
                "status": "complete",
                "progress": 100,
                "message": "Pipeline job completed",
                "cancel_requested": False,
                "updated_at": "2026-08-25T08:43:03+00:00",
            },
            {
                "project_id": "gambit",
                "job_key": "script_generation",
                "status": "error",
                "progress": 100,
                "message": "Worker error: worker_prerequisite_incomplete: reference_build status is error",
                "cancel_requested": False,
                "updated_at": "2026-08-25T07:37:32+00:00",
            },
        ]

    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=fetch_user_projects_rows,
        supabase_rest_select=select,
    )
    result = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))
    job = result["items"][0]["pipelineJob"]
    assert job["key"] == "script_generation"
    assert job["status"] == "error"


def test_bridge_list_projects_bounds_optional_pipeline_job_lookup(
    tmp_path: Path,
    monkeypatch,
) -> None:
    calls: dict[str, Any] = {}

    async def fetch_user_projects_rows(_owner_user_id: str):
        return [{"id": "project_1", "name": "Project One", "status": "ready"}]

    async def slow_select(_table: str, *, params: dict[str, Any]):
        assert params["project_id"] == "in.(project_1)"
        await asyncio.sleep(0.1)
        return []

    monkeypatch.setattr(
        gateway_bridge_projects,
        "_LIST_PIPELINE_JOB_LOOKUP_TIMEOUT_SECONDS",
        0.01,
    )
    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=fetch_user_projects_rows,
        supabase_rest_select=slow_select,
    )

    result = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))

    assert result["total"] == 1
    assert result["items"][0]["id"] == "project_1"
    assert "pipelineJob" not in result["items"][0]


def test_bridge_select_project_hydrates_without_starting_runtime(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    background: list[asyncio.Task[Any]] = []
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    deps = _deps(
        tmp_path,
        calls,
        schedule_background=lambda coro: background.append(asyncio.create_task(coro)),
    )

    async def run() -> dict[str, Any]:
        result = await gateway_bridge_projects.bridge_select_project(
            "project_1",
            object(),
            deps=deps,
        )
        await asyncio.gather(*background)
        return result

    result = asyncio.run(run())

    assert result == {
        "projectId": "project_1",
        "apiBaseUrl": "/runtime/project_1",
    }
    assert calls["resolved"] == [("owner_1", "project_1")]
    assert calls.get("runtime_ensures") is None
    assert calls["hydrates"][0][0][:3] == ("project_1", "owner_1", project_dir)
    assert calls["touches"] == [
        (("owner_1", "project_1"), {"mark_opened": True})
    ]


def test_workspace_refresh_coalesces_select_and_workspace_requests(tmp_path: Path) -> None:
    import dataclasses

    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    class TrackingMirror:
        MediaMirrorUnavailable = RuntimeError

        def is_available(self) -> bool:
            return True

        async def download_project_tree(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
            calls["mirror"] = calls.get("mirror", 0) + 1
            await asyncio.sleep(0.02)
            return {
                "downloaded": 0,
                "missing": 0,
                "skipped_media": 0,
                "skipped_stale": 1,
                "failed": [],
                "bytes": 0,
            }

    async def hydrate(*_args: Any, **_kwargs: Any) -> None:
        calls["hydrate"] = calls.get("hydrate", 0) + 1
        await asyncio.sleep(0.02)

    background: list[asyncio.Task[Any]] = []
    deps = _deps(
        tmp_path,
        calls,
        media_mirror=TrackingMirror(),
        should_force_cloud_scaffold=lambda: True,
        schedule_background=lambda coro: background.append(asyncio.create_task(coro)),
    )
    deps = dataclasses.replace(deps, hydrate_project_assets_for_replica=hydrate)
    gateway_bridge_projects._workspace_refreshed_at.clear()
    gateway_bridge_projects._workspace_refresh_locks.clear()

    async def run() -> None:
        await asyncio.gather(
            gateway_bridge_projects.ensure_project_workspace_ready(
                "project_1", project_dir, "owner_1", deps=deps
            ),
            gateway_bridge_projects.ensure_project_workspace_ready(
                "project_1", project_dir, "owner_1", deps=deps
            ),
        )
        await asyncio.gather(*background)

    asyncio.run(run())

    assert calls["mirror"] == 1
    assert calls["hydrate"] == 1


def test_bridge_project_workspace_does_not_start_runtime(tmp_path: Path, monkeypatch) -> None:
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    import web.workspace_snapshot as workspace_snapshot

    monkeypatch.setattr(
        workspace_snapshot,
        "build_workspace_snapshot",
        lambda project_id, project_dir: {"project": {"id": project_id}},
    )

    deps = _deps(tmp_path, calls)
    result = asyncio.run(
        gateway_bridge_projects.bridge_project_workspace(
            "project_1",
            object(),
            deps=deps,
        )
    )
    assert result["project"]["id"] == "project_1"
    assert result["workers"] == []
    assert calls.get("runtime_ensures") is None
    assert calls["workers"] == ["project_1"]


def test_bridge_project_workspace_attaches_queue_workers(tmp_path: Path, monkeypatch) -> None:
    """Gateway workspace must carry the failed queue row Studio uses for Retry."""
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    import web.workspace_snapshot as workspace_snapshot

    monkeypatch.setattr(
        workspace_snapshot,
        "build_workspace_snapshot",
        lambda project_id, project_dir: {"project": {"id": project_id}, "workers": []},
    )

    async def failed_frame_worker(project_id: str):
        calls.setdefault("workers", []).append(project_id)
        return [
            {
                "id": "frame_generation",
                "name": "Story Atom Frame Images",
                "status": "error",
                "progress": 100,
                "message": "frame_scene_0004_0011 (frame): provider returned no image",
                "targetPhase": 5,
            }
        ]

    deps = _deps(tmp_path, calls, project_workers_payload=failed_frame_worker)
    result = asyncio.run(
        gateway_bridge_projects.bridge_project_workspace(
            "project_1",
            object(),
            deps=deps,
        )
    )
    assert result["workers"][0]["id"] == "frame_generation"
    assert result["workers"][0]["status"] == "error"
    assert "0004_0011" in result["workers"][0]["message"]


def test_bridge_workspace_auto_recovers_pre_fix_windows_path_failure_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    import web.workspace_snapshot as workspace_snapshot

    monkeypatch.setattr(
        workspace_snapshot,
        "build_workspace_snapshot",
        lambda project_id, _project_dir: {"project": {"id": project_id}, "workers": []},
    )
    worker_reads = 0

    async def failed_then_queued(_project_id: str):
        nonlocal worker_reads
        worker_reads += 1
        if worker_reads == 1:
            return [
                {
                    "id": "atom_outline",
                    "status": "error",
                    "failureCause": "project_path_too_long",
                    "execution": {"reasonCode": "project_path_too_long"},
                }
            ]
        return [{"id": "atom_outline", "status": "queued", "progress": 0}]

    async def select_job(_table: str, params: dict[str, str], **_kwargs: Any):
        calls.setdefault("recovery_selects", []).append(params)
        return [
            {
                "project_id": "project_1",
                "job_key": "atom_outline",
                "status": "error",
                "target_phase": 1,
                "active_phase": 1,
                "attempt_count": 1,
                "cancel_requested": False,
                "payload": {
                    "failure_cause": "project_path_too_long",
                    "circuit_breaker": {"same_count": 1, "total_count": 1},
                    "dispatch_revision": "old-revision",
                    "required_worker_revision": "old-revision",
                },
            }
        ]

    async def patch_job(method: str, table: str, **kwargs: Any):
        calls.setdefault("recovery_writes", []).append((method, table, kwargs))
        return [{"job_key": "atom_outline", "status": "queued"}]

    deps = _deps(
        tmp_path,
        calls,
        project_workers_payload=failed_then_queued,
        supabase_rest_select=select_job,
        supabase_rest_write=patch_job,
    )
    result = asyncio.run(
        gateway_bridge_projects.bridge_project_workspace("project_1", object(), deps=deps)
    )

    assert result["workers"] == [
        {"id": "atom_outline", "status": "queued", "progress": 0}
    ]
    assert worker_reads == 2
    method, table, kwargs = calls["recovery_writes"][0]
    assert (method, table) == ("PATCH", "morpheuswire_pipeline_jobs")
    assert kwargs["params"]["status"] == "eq.error"
    assert kwargs["body"]["status"] == "queued"
    assert kwargs["body"]["payload"]["project_path_too_long_retry_count"] == 1
    assert kwargs["body"]["payload"]["resolutionAction"] == (
        "automatic_wrapper_checkpoint_retry"
    )
    assert kwargs["body"]["payload"]["prior_failure_cause"] == "project_path_too_long"
    assert "failure_cause" not in kwargs["body"]["payload"]
    assert "required_worker_revision" not in kwargs["body"]["payload"]


def test_missing_media_authorization_repairs_only_from_durable_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import persistence
    from pipeline.ensemble import spend
    from pipeline.media import items
    from pipeline.storyatom import adapter

    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)

    class FakePersistence:
        async def select_rows(self, *_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
            return []

        async def create_media_execution_authorization(self, **kwargs: Any) -> dict[str, Any]:
            calls.setdefault("authorizations", []).append(kwargs)
            return {"id": kwargs["authorization_id"]}

    fake = FakePersistence()
    monkeypatch.setenv("MORPHEUSWIRE_MEDIA_BILLING_MODE", "per_item")
    monkeypatch.setattr(persistence, "get_pipeline_jobs_persistence", lambda _client: fake)
    monkeypatch.setattr(adapter, "current_authoring_revision", lambda _root: "rev-current")
    monkeypatch.setattr(
        items,
        "paid_stage_scopes_for_job",
        lambda *_args, **_kwargs: (("frames", ("frame_1",)),),
    )
    monkeypatch.setattr(
        spend,
        "build_spend_plan",
        lambda *_args, **_kwargs: SimpleNamespace(
            authoring_revision="rev-current",
            estimated_max_usd=0.25,
            plan_hash="plan-current",
        ),
    )
    deps = _deps(tmp_path, calls)

    repaired = asyncio.run(
        gateway_bridge_projects._repair_missing_media_authorization(
            "project_1",
            project_dir=project_dir,
            owner_user_id="owner_1",
            job_key="frame_generation",
            worker={"retryTargets": ["frame_1"]},
            durable_project_row={"script_approved_at": "2026-09-02T00:00:00Z"},
            deps=deps,
        )
    )

    assert repaired is True
    assert calls["authorizations"][0]["actor_id"] == "owner_1"
    assert calls["authorizations"][0]["stage"] == "frames"
    assert calls["authorizations"][0]["authoring_revision"] == "rev-current"
    assert calls["authorizations"][0]["defer_authoring_binding"] is False


def test_missing_media_authorization_never_infers_unrecorded_consent(
    tmp_path: Path,
) -> None:
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    deps = _deps(tmp_path, calls)

    repaired = asyncio.run(
        gateway_bridge_projects._repair_missing_media_authorization(
            "project_1",
            project_dir=project_dir,
            owner_user_id="owner_1",
            job_key="frame_generation",
            worker={},
            durable_project_row={"script_approved_at": None},
            deps=deps,
        )
    )

    assert repaired is False


def test_bridge_workspace_does_not_loop_exhausted_windows_path_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    import web.workspace_snapshot as workspace_snapshot

    monkeypatch.setattr(
        workspace_snapshot,
        "build_workspace_snapshot",
        lambda project_id, _project_dir: {"project": {"id": project_id}, "workers": []},
    )

    async def failed_worker(_project_id: str):
        return [
            {
                "id": "atom_outline",
                "status": "error",
                "failureCause": "project_path_too_long",
            }
        ]

    async def exhausted_job(_table: str, _params: dict[str, str], **_kwargs: Any):
        return [
            {
                "job_key": "atom_outline",
                "status": "error",
                "cancel_requested": False,
                "payload": {
                    "failure_cause": "project_path_too_long",
                    "circuit_breaker": {"total_count": 2},
                    "project_path_too_long_retry_count": 2,
                },
            }
        ]

    deps = _deps(
        tmp_path,
        calls,
        project_workers_payload=failed_worker,
        supabase_rest_select=exhausted_job,
    )
    result = asyncio.run(
        gateway_bridge_projects.bridge_project_workspace("project_1", object(), deps=deps)
    )

    assert result["workers"][0]["status"] == "error"
    assert calls.get("writes") is None


def test_bridge_workspace_auto_recovers_reference_path_failure_with_exact_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    import web.workspace_snapshot as workspace_snapshot

    monkeypatch.setattr(
        workspace_snapshot,
        "build_workspace_snapshot",
        lambda project_id, _project_dir: {"project": {"id": project_id}, "workers": []},
    )
    targets = ["pkg_loc_river_orb_000", "pkg_loc_river_orb_060"]
    worker_reads = 0

    async def failed_then_queued(_project_id: str):
        nonlocal worker_reads
        worker_reads += 1
        if worker_reads == 1:
            return [
                {
                    "id": "reference_build",
                    "status": "error",
                    "failureCause": "project_path_too_long",
                    "retryTargets": targets,
                }
            ]
        return [{"id": "reference_build", "status": "queued", "progress": 0}]

    async def select_job(_table: str, _params: dict[str, str], **_kwargs: Any):
        return [
            {
                "job_key": "reference_build",
                "status": "error",
                "cancel_requested": False,
                "payload": {
                    "failure_cause": "project_path_too_long",
                    "circuit_breaker": {"same_count": 1, "total_count": 1},
                },
            }
        ]

    async def patch_job(method: str, table: str, **kwargs: Any):
        calls.setdefault("recovery_writes", []).append((method, table, kwargs))
        return [{"job_key": "reference_build", "status": "queued"}]

    deps = _deps(
        tmp_path,
        calls,
        project_workers_payload=failed_then_queued,
        supabase_rest_select=select_job,
        supabase_rest_write=patch_job,
    )
    result = asyncio.run(
        gateway_bridge_projects.bridge_project_workspace("project_1", object(), deps=deps)
    )

    assert result["workers"] == [
        {"id": "reference_build", "status": "queued", "progress": 0}
    ]
    payload = calls["recovery_writes"][0][2]["body"]["payload"]
    assert payload["retryTargets"] == targets
    assert payload["project_path_too_long_retry_count"] == 1


def test_bridge_workspace_auto_recovers_legacy_partial_video_with_exact_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    import web.workspace_snapshot as workspace_snapshot
    from pipeline.storyatom import recovery

    monkeypatch.setattr(
        workspace_snapshot,
        "build_workspace_snapshot",
        lambda project_id, _project_dir: {"project": {"id": project_id}, "workers": []},
    )
    monkeypatch.setattr(
        recovery,
        "reconcile_storyatom_production",
        lambda _project_dir: {
            "clips": {
                "retryTargets": ["clip_scene_0001_0001", "clip_scene_0001_0005"]
            }
        },
    )

    async def repair_authorization(*_args: Any, **kwargs: Any) -> bool:
        calls["repair_authorization"] = kwargs
        return True

    monkeypatch.setattr(
        gateway_bridge_projects,
        "_repair_missing_media_authorization",
        repair_authorization,
    )
    worker_reads = 0

    async def failed_then_queued(_project_id: str):
        nonlocal worker_reads
        worker_reads += 1
        if worker_reads == 1:
            return [
                {
                    "id": "video_generation",
                    "status": "error",
                    "failureCause": "unknown",
                    "failedCount": 2,
                }
            ]
        return [{"id": "video_generation", "status": "queued", "progress": 0}]

    async def select_job(_table: str, _params: dict[str, str], **_kwargs: Any):
        return [
            {
                "job_key": "video_generation",
                "status": "error",
                "cancel_requested": False,
                "payload": {
                    "failure_cause": "unknown",
                    "circuit_breaker": {"same_count": 1, "total_count": 1},
                },
            }
        ]

    async def patch_job(method: str, table: str, **kwargs: Any):
        calls.setdefault("recovery_writes", []).append((method, table, kwargs))
        return [{"job_key": "video_generation", "status": "queued"}]

    async def project_rows(_owner_user_id: str, **_kwargs: Any):
        return [
            {
                "id": "project_1",
                "timeline_approved_at": "2026-09-02T00:00:00Z",
            }
        ]

    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=project_rows,
        project_workers_payload=failed_then_queued,
        supabase_rest_select=select_job,
        supabase_rest_write=patch_job,
    )
    result = asyncio.run(
        gateway_bridge_projects.bridge_project_workspace("project_1", object(), deps=deps)
    )

    assert result["workers"] == [
        {"id": "video_generation", "status": "queued", "progress": 0}
    ]
    payload = calls["recovery_writes"][0][2]["body"]["payload"]
    assert payload["retryTargets"] == [
        "clip_scene_0001_0001",
        "clip_scene_0001_0005",
    ]
    assert payload["media_partial_failure_retry_count"] == 1
    assert calls["repair_authorization"]["require_zero_settled_job"] is False


def test_bridge_project_workspace_exposes_typed_queue_status_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, Any] = {}
    logs: list[tuple[str, dict[str, Any]]] = []
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    import web.workspace_snapshot as workspace_snapshot

    monkeypatch.setattr(
        workspace_snapshot,
        "build_workspace_snapshot",
        lambda project_id, _project_dir: {
            "project": {
                "id": project_id,
                "status": "generating_video",
                "progress": 80,
            },
            "workers": [],
        },
    )

    async def unavailable_workers(_project_id: str):
        raise RuntimeError("Traceback /private/project token=super-secret")

    def capture_log(_level: int, event: str, **fields: Any) -> None:
        logs.append((event, fields))

    deps = _deps(
        tmp_path,
        calls,
        project_workers_payload=unavailable_workers,
        gateway_log=capture_log,
    )
    result = asyncio.run(
        gateway_bridge_projects.bridge_project_workspace(
            "project_1",
            object(),
            deps=deps,
        )
    )

    assert [worker["id"] for worker in result["workers"]] == [
        "pipeline-queue-status"
    ]
    assert result["workers"][0]["execution"]["reasonCode"] == (
        "pipeline_queue_status_unavailable"
    )
    assert result["workers"][0]["execution"]["action"] == "wait"
    assert result["executionState"]["state"] == "blocked"
    assert result["executionState"]["source"] == "pipeline_job"
    assert logs == [
        (
            "workspace_workers_attach_failed",
            {"project_id": "project_1", "error_type": "RuntimeError"},
        )
    ]
    assert "super-secret" not in repr(result)
    assert "/private/project" not in repr(result)
    assert "super-secret" not in repr(logs)


def test_bridge_project_workspace_overlays_current_revision_before_execution_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    import web.workspace_snapshot as workspace_snapshot
    from pipeline.storyatom import consumption

    monkeypatch.setattr(
        workspace_snapshot,
        "build_workspace_snapshot",
        lambda project_id, _project_dir: {
            "project": {
                "id": project_id,
                "status": "generating_video",
                "progress": 80,
            },
            "workers": [],
        },
    )
    monkeypatch.setattr(
        consumption,
        "resolve_presentation_revision",
        lambda _project_dir: ("revision-b", "test", True),
    )

    async def queued_stale_worker(_project_id: str):
        return [
            {
                "id": "video_generation",
                "name": "Film render",
                "status": "queued",
                "progress": 0,
                "message": "Waiting in queue",
                "expectedAuthoringRevision": "revision-a",
                # This is a private lease capability and must never cross the
                # gateway member boundary even if an adapter includes it.
                "projectFenceToken": "secret-lease-capability",
                "execution": {
                    "state": "queued",
                    "readiness": None,
                    "reasonCode": "already_queued",
                    "displayMessage": "Waiting in the generation queue.",
                    "action": "wait",
                    "retryable": False,
                    "jobKey": "video_generation",
                    "revisions": {"expected": "revision-a"},
                    "fence": {
                        "version": 7,
                        "token": "nested-secret-lease-capability",
                    },
                },
            }
        ]

    deps = _deps(tmp_path, calls, project_workers_payload=queued_stale_worker)
    result = asyncio.run(
        gateway_bridge_projects.bridge_project_workspace(
            "project_1",
            object(),
            deps=deps,
        )
    )

    worker = result["workers"][0]
    assert worker["currentAuthoringRevision"] == "revision-b"
    assert worker["revisionState"] == "stale"
    assert worker["replanRequired"] is True
    assert worker["resolutionAction"] == "wait_current_revision"
    assert worker["execution"]["state"] == "replanning"
    assert worker["execution"]["action"] == "wait"
    assert worker["execution"]["retryable"] is False
    assert worker["execution"]["resolutionAction"] == "wait_current_revision"
    assert worker["execution"]["fence"] == {"version": 7}
    assert worker["execution"]["revisions"] == {
        "expected": "revision-a",
        "current": "revision-b",
        "match": False,
    }
    assert "projectFenceToken" not in worker
    assert "secret-lease-capability" not in repr(result)
    assert "nested-secret-lease-capability" not in repr(result)
    assert "failedItems" not in worker
    assert result["executionState"]["state"] == "replanning"
    assert result["executionState"]["action"] == "wait"
    assert result["executionState"]["source"] == "pipeline_job"


def test_bridge_project_workspace_overlays_durable_approvals_before_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cold scaffold must not open an earlier gate over a failed later job."""
    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")

    import web.workspace_snapshot as workspace_snapshot
    import web.workspace_progress_storyatom as workspace_progress_storyatom

    monkeypatch.setattr(
        workspace_snapshot,
        "build_workspace_snapshot",
        lambda project_id, _project_dir: {
            "project": {"id": project_id, "status": "reference_review", "progress": 58},
            "workflow": {"approvals": {}},
            "workers": [],
        },
    )

    seen: dict[str, Any] = {}

    def derive(_project_dir: Path, approvals: dict[str, Any]):
        seen["approvals"] = approvals
        return "generating_frames", 70

    monkeypatch.setattr(workspace_progress_storyatom, "derive_storyatom_status", derive)

    async def fetch_rows(_owner_user_id: str, *, fresh: bool = False):
        seen["fresh"] = fresh
        return [
            {
                "id": "project_1",
                "skeleton_approved_at": "s1",
                "pre_assets_approved_at": "s2",
                "references_approved_at": "s3",
                "script_approved_at": "s4",
            }
        ]

    deps = _deps(tmp_path, calls, fetch_user_projects_rows=fetch_rows)
    result = asyncio.run(
        gateway_bridge_projects.bridge_project_workspace("project_1", object(), deps=deps)
    )

    assert (result["project"]["status"], result["project"]["progress"]) == (
        "generating_frames",
        70,
    )
    assert seen["approvals"]["scriptApprovedAt"] == "s4"
    assert seen["fresh"] is True
    assert result["workflow"]["approvals"] == seen["approvals"]


def test_bridge_delete_hides_listing_and_returns_before_purge(tmp_path: Path) -> None:
    """The directory must lose the card immediately; the wipe is a job.

    Multi-act projects used to run the whole storage/SQL cascade on the
    DELETE request. The proxy timed out, the card came back, and the
    operator was stuck on the page. Hide the user_projects row, 202, and
    leave the rest for the background task.
    """
    calls: dict[str, Any] = {}
    scheduled: list[Any] = []

    def schedule_background(coro):
        scheduled.append(coro)
        coro.close()
        return None

    deps = _deps(
        tmp_path,
        calls,
        run_directory_jobs_inline=False,
        schedule_background=schedule_background,
    )

    result = asyncio.run(
        gateway_bridge_projects.bridge_delete_project(
            "project_1",
            object(),
            deps=deps,
        )
    )

    assert result["deleted"] == "project_1"
    assert result["accepted"] is True
    assert result["hidden"] is True
    assert result["user_projects_deleted"] is True
    assert calls["deleted_user_rows"] == [("owner_1", "project_1")]
    assert scheduled, "purge must be scheduled, not run on the request"
    assert calls.get("runtime_stops") is None
    writes = calls.get("writes") or []
    assert writes, "audit tombstone must land before the hide"
    assert writes[0][0][1] == gateway_bridge_projects.PROJECT_AUDIT_TABLE


def test_bridge_delete_project_cascades_when_project_row_missing(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}

    async def resolve_authorized_project_dir(_owner_user_id: str, _project_id: str):
        raise HTTPException(status_code=404, detail="Project not found.")

    deps = _deps(
        tmp_path,
        calls,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
    )

    result = asyncio.run(
        gateway_bridge_projects.bridge_delete_project(
            "project_1",
            object(),
            deps=deps,
        )
    )

    assert result["deleted"] == "project_1"
    assert result["jobs_cancelled"] == {"flagged": 0, "drained": True, "elapsed_ms": 0}
    assert result["backend_stopped"] is True
    assert result["local_dir_removed"] is False
    assert result["user_projects_deleted"] is True
    assert calls["runtime_stops"] == ["project_1"]
    assert calls["deleted_user_rows"] == [("owner_1", "project_1")]


def test_bridge_delete_project_refuses_another_owners_project(tmp_path: Path) -> None:
    """A 404 from the authorization probe must not be read as 'safe to wipe'.

    resolve_authorized_project_dir raises 404 both for a ghost row and for a
    project owned by somebody else. The cascade filters every table on
    project_id alone and writes with the service-role key, so treating the two
    alike let any authenticated caller destroy another tenant's project while
    that tenant kept their user_projects row -- and so kept seeing the project,
    emptied.
    """
    calls: dict[str, Any] = {}

    async def resolve_authorized_project_dir(_owner_user_id: str, _project_id: str):
        raise HTTPException(status_code=404, detail="Project not found.")

    async def supabase_rest_select(table: str, params: dict[str, Any], *_args, **_kwargs):
        calls.setdefault("selects", []).append((table, params))
        if table == "user_projects":
            return [{"id": "victim_project", "owner_user_id": "someone_else"}]
        return []

    deps = _deps(
        tmp_path,
        calls,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        supabase_rest_select=supabase_rest_select,
    )

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(
            gateway_bridge_projects.bridge_delete_project(
                "victim_project",
                object(),
                deps=deps,
            )
        )

    # 404, not 403: the caller must not learn the project exists.
    assert excinfo.value.status_code == 404
    # Nothing destructive may have run.
    assert calls.get("runtime_stops") is None
    assert calls.get("deleted_user_rows") is None
    assert calls.get("writes") is None


def test_bridge_delete_project_refuses_when_ownership_probe_errors(tmp_path: Path) -> None:
    """The probe fails closed -- a Supabase blip must not authorize a wipe."""
    calls: dict[str, Any] = {}

    async def resolve_authorized_project_dir(_owner_user_id: str, _project_id: str):
        raise HTTPException(status_code=404, detail="Project not found.")

    async def supabase_rest_select(*_args, **_kwargs):
        raise RuntimeError("supabase unavailable")

    deps = _deps(
        tmp_path,
        calls,
        resolve_authorized_project_dir=resolve_authorized_project_dir,
        supabase_rest_select=supabase_rest_select,
    )

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(
            gateway_bridge_projects.bridge_delete_project(
                "project_1",
                object(),
                deps=deps,
            )
        )

    assert excinfo.value.status_code == 404
    assert calls.get("deleted_user_rows") is None


def test_cascade_delete_project_state_recursively_deletes_storage_objects(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    storage = _StorageClient(
        {
            (
                "project-assets",
                "project_1/",
                0,
            ): [
                {"name": "root.png", "id": "object-root"},
                {"name": "video", "id": None},
            ],
            (
                "project-assets",
                "project_1/video/",
                0,
            ): [
                {"name": "clips", "id": None},
            ],
            (
                "project-assets",
                "project_1/video/clips/",
                0,
            ): [
                {"name": "f_001.mp4", "id": "object-clip"},
            ],
        }
    )
    deps = _deps(
        tmp_path,
        calls,
        media_mirror=_AvailableMediaMirror(),
        http_client=storage,
    )

    result = asyncio.run(
        gateway_bridge_projects.cascade_delete_project_state(
            "owner_1",
            "project_1",
            None,
            deps=deps,
        )
    )

    assert "project_1/video/clips/f_001.mp4" in storage.deleted
    assert "project_1/root.png" in storage.deleted
    assert result["storage_objects_cleared"]["project-assets"] == 2


def test_cascade_delete_project_state_skips_user_row_delete_without_owner(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)

    result = asyncio.run(
        gateway_bridge_projects.cascade_delete_project_state(
            "",
            "orphan_project",
            None,
            deps=deps,
        )
    )

    assert result["user_projects_deleted"] is False
    assert "deleted_user_rows" not in calls


def test_cascade_delete_writes_audit_tombstone_before_destruction(tmp_path: Path) -> None:
    """Every deletion leaves a durable audit row, written before anything dies.

    Live 2026-07-28/29: two projects were fully cascaded and only a rotated
    gateway log line recorded it — nobody could answer "who deleted this".
    """
    calls: dict[str, Any] = {}
    deps = _deps(tmp_path, calls)

    asyncio.run(
        gateway_bridge_projects.cascade_delete_project_state(
            "owner_1",
            "project_1",
            None,
            deps=deps,
            audit={
                "actor_user_id": "owner_1",
                "actor_email": "owner@example.com",
                "source": "bridge_delete",
                "user_agent": "test-agent",
            },
        )
    )

    writes = calls["writes"]
    first_args, first_kwargs = writes[0]
    assert first_args[0] == "POST"
    assert first_args[1] == gateway_bridge_projects.PROJECT_AUDIT_TABLE
    body = first_kwargs["body"]
    assert body["action"] == "project_deleted"
    assert body["project_id"] == "project_1"
    assert body["actor_email"] == "owner@example.com"
    assert body["source"] == "bridge_delete"
    assert body["user_agent"] == "test-agent"


def test_cascade_delete_aborts_when_audit_write_fails(tmp_path: Path) -> None:
    """An unauditable delete must not run: no backend stop, no row deletes."""
    calls: dict[str, Any] = {}

    async def failing_rest_write(method, table, **kwargs):
        if table == gateway_bridge_projects.PROJECT_AUDIT_TABLE:
            raise RuntimeError("audit table unavailable")
        calls.setdefault("writes", []).append(((method, table), kwargs))
        return []

    deps = _deps(tmp_path, calls, supabase_rest_write=failing_rest_write)

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(
            gateway_bridge_projects.cascade_delete_project_state(
                "owner_1",
                "project_1",
                None,
                deps=deps,
            )
        )

    assert excinfo.value.status_code == 503
    assert "runtime_stops" not in calls
    assert "deleted_user_rows" not in calls
    assert not calls.get("writes")


def test_summary_checkpoint_patch_never_regresses_workflow_checkpoint() -> None:
    """A cold-pod local derivation (multi-pod deploy: worker ran the phases,
    this web pod only holds intake files) must not stomp the reconciled
    checkpoint back to an earlier phase on list refresh."""
    row = {
        "status": "skeleton_review",
        "progress": 20,
        "current_gate": "outline",
        "description": "Old description",
        "manifest_summary": {"description": "Old description"},
    }
    cold_summary = {
        "status": "onboarding",
        "progress": 2,
        "currentGate": None,
        "description": "New description",
    }

    patch = gateway_bridge_projects._summary_checkpoint_patch(row, cold_summary)

    assert "status" not in patch
    assert "progress" not in patch
    assert "current_gate" not in patch
    # Non-checkpoint listing fields still refresh.
    assert patch["description"] == "New description"


def test_summary_checkpoint_patch_still_moves_checkpoint_forward() -> None:
    row = {"status": "skeleton_review", "progress": 20, "current_gate": "outline"}
    summary = {"status": "entity_review", "progress": 42, "currentGate": "entity"}

    patch = gateway_bridge_projects._summary_checkpoint_patch(row, summary)

    assert patch["status"] == "entity_review"
    assert patch["progress"] == 42
    assert "current_gate" not in patch


def test_bridge_list_projects_id_filter_reaches_beyond_the_first_page(tmp_path: Path) -> None:
    """Deep links (/?project=, completion-email CTAs) resolve by id.

    The target may be older than anything on the first page, so the filter
    must return it regardless of pagination — and an id the caller does not
    own must yield an empty page, never another user's row.
    """
    calls: dict[str, Any] = {}
    rows = [
        {
            "id": f"project_{index}",
            "name": f"Project {index}",
            "created_at": f"2026-07-{index:02d}T00:00:00Z",
        }
        for index in range(1, 31)
    ]

    async def fetch_user_projects_rows(_owner_user_id: str, *, fresh: bool = False):
        assert fresh is True  # Explicit project recall bypasses the directory cache.
        return [dict(row) for row in rows]

    deps = _deps(tmp_path, calls, fetch_user_projects_rows=fetch_user_projects_rows)

    page = asyncio.run(
        gateway_bridge_projects.bridge_list_projects(
            object(), limit=16, project_id="project_1", deps=deps
        )
    )
    assert page["total"] == 1
    assert [item["id"] for item in page["items"]] == ["project_1"]

    missing = asyncio.run(
        gateway_bridge_projects.bridge_list_projects(
            object(), limit=16, project_id="someone_elses_project", deps=deps
        )
    )
    assert missing["total"] == 0
    assert missing["items"] == []


def test_bridge_get_project_notify_inherits_account_default(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}

    async def supabase_rest_select(table: str, params: dict[str, Any] | None = None, **_kwargs: Any):
        calls.setdefault("selects", []).append((table, params or {}))
        if table == "morpheuswire_projects":
            return [{"gate_notify_opt_in": None}]
        if table == "user_profiles":
            return [{"phase_complete_email_opt_in": True}]
        return []

    deps = _deps(tmp_path, calls, supabase_rest_select=supabase_rest_select)
    result = asyncio.run(
        gateway_bridge_projects.bridge_get_project_notify("project_1", object(), deps=deps)
    )
    assert result == {"enabled": True, "projectOptIn": None, "accountOptIn": True}


def test_bridge_get_project_notify_project_bell_wins(tmp_path: Path) -> None:
    async def supabase_rest_select(table: str, params: dict[str, Any] | None = None, **_kwargs: Any):
        if table == "morpheuswire_projects":
            return [{"gate_notify_opt_in": False}]
        if table == "user_profiles":
            return [{"phase_complete_email_opt_in": True}]
        return []

    deps = _deps(tmp_path, {}, supabase_rest_select=supabase_rest_select)
    result = asyncio.run(
        gateway_bridge_projects.bridge_get_project_notify("project_1", object(), deps=deps)
    )
    assert result["enabled"] is False
    assert result["projectOptIn"] is False


def test_bridge_set_project_notify_writes_project_flag(tmp_path: Path) -> None:
    calls: dict[str, Any] = {}

    class Request:
        async def json(self) -> dict[str, Any]:
            return {"enabled": False}

    async def supabase_rest_write(*args: Any, **kwargs: Any):
        calls.setdefault("writes", []).append((args, kwargs))
        return []

    deps = _deps(tmp_path, calls, supabase_rest_write=supabase_rest_write)
    result = asyncio.run(
        gateway_bridge_projects.bridge_set_project_notify("project_1", Request(), deps=deps)
    )
    assert result == {"enabled": False, "projectOptIn": False}
    assert calls["writes"]
    method, table = calls["writes"][0][0][:2]
    assert method == "PATCH"
    assert table == "morpheuswire_projects"
    assert calls["writes"][0][1]["body"] == {"gate_notify_opt_in": False}


def test_bridge_list_projects_builds_disk_summaries_off_the_loop_and_reuses_them(tmp_path: Path) -> None:
    """Live 2026-09-02: sixteen graph opens on the loop stalled the gateway 12-36 s."""
    import threading
    import time as _time

    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")
    row = {"id": "project_1", "name": "Project One", "status": "ready", "progress": 80, "updated_at": "2026-09-02T00:00:00Z", "metadata_revision": 9}
    builds: list[str] = []
    loop_thread = threading.get_ident()

    async def fetch_user_projects_rows(_owner_user_id: str):
        return [row]

    def build_project_summary_scoped(_owner_user_id: str, project_id: str, **_kwargs: Any):
        builds.append(f"{project_id}@{threading.get_ident() != loop_thread}")
        return {"id": project_id, "name": "From disk", "status": "ready", "progress": 80}

    deps = _deps(tmp_path, calls, fetch_user_projects_rows=fetch_user_projects_rows, build_project_summary_scoped=build_project_summary_scoped)
    gateway_bridge_projects._summary_cache.clear()

    first = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))
    second = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))
    assert first["items"][0]["name"] == "Project One"
    assert second["items"][0]["name"] == "Project One"
    assert first["items"][0]["metadataRevision"] == 9
    assert second["items"][0]["metadataRevision"] == 9
    # The cached source summary still builds once off-loop; display metadata
    # comes from its canonical row on each response.
    # built once, in a worker thread, then served from the cache
    assert builds == ["project_1@True"]

    # a replica change (an approval landing in the workspace state) invalidates the entry
    _time.sleep(0.01)
    (project_dir / "logs").mkdir()
    (project_dir / "logs" / "ui_workspace_state.json").write_text("{}", encoding="utf-8")
    asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))
    assert len(builds) == 2
    gateway_bridge_projects._summary_cache.clear()


def test_bridge_list_projects_falls_back_to_the_row_when_a_disk_summary_is_slow(tmp_path: Path, monkeypatch) -> None:
    import time as _time

    calls: dict[str, Any] = {}
    project_dir = tmp_path / "owner_1" / "project_1"
    project_dir.mkdir(parents=True)
    (project_dir / "project_manifest.json").write_text("{}", encoding="utf-8")
    row = {"id": "project_1", "name": "Row name", "status": "entity_review", "progress": 42, "updated_at": "x"}

    async def fetch_user_projects_rows(_owner_user_id: str):
        return [row]

    def build_project_summary_scoped(_owner_user_id: str, project_id: str, **_kwargs: Any):
        _time.sleep(0.5)
        return {"id": project_id, "name": "Too late", "status": "ready", "progress": 100}

    monkeypatch.setattr(gateway_bridge_projects, "_SUMMARY_BUILD_TIMEOUT_SECONDS", 0.05)
    logs: list[str] = []
    deps = _deps(
        tmp_path,
        calls,
        fetch_user_projects_rows=fetch_user_projects_rows,
        build_project_summary_scoped=build_project_summary_scoped,
        gateway_log=lambda _level, event, **_fields: logs.append(event),
    )
    gateway_bridge_projects._summary_cache.clear()

    result = asyncio.run(gateway_bridge_projects.bridge_list_projects(object(), deps=deps))
    item = result["items"][0]
    assert item["name"] == "Row name"
    assert item["status"] == "entity_review"
    assert item["progress"] == 42
    assert "bridge_list_projects_summary_timeout" in logs
    gateway_bridge_projects._summary_cache.clear()

def _metadata_creation_receipt_fixture(*, legacy=False, state="ready"):
    from core.ulid import deterministic_ulid

    request_id = "metadata-replay-contract"
    project_id = "project_" + deterministic_ulid(f"owner_1:{request_id}").lower()
    payload = gateway_bridge_projects.BridgeCreateProjectRequest(
        name="Original launch name", creationRequestId=request_id, beatBudget=12, frameBudget=1,
    )
    inputs = {
        "name": "Original launch name", "description": "", "creativityLevel": "balanced",
        "projectScopes": ["film"], "beatBudget": "12" if legacy else 1,
        "frameBudget": "1" if legacy else 1, "mediaStyle": "live_clear", "seedFile": None,
    }
    fingerprint = hashlib.sha256(json.dumps(
        inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    contract = {
        "version": "morpheus.project_creation/v1", "requestId": request_id,
        "requestFingerprint": fingerprint, "inputs": inputs, "state": state,
        "confirmedAssets": [{
            "logicalPath": rel, "assetId": "confirmed-" + str(index), "bucket": "assets",
            "objectPath": f"owner_1/{project_id}/{rel}", "sha256": "a" * 64, "byteSize": 2,
        } for index, rel in enumerate(("project_manifest.json", "source_files/onboarding_config.json"))]
        if state == "ready" else [],
    }
    row = {
        "id": project_id, "owner_user_id": "owner_1", "name": "Current renamed title",
        "description": "Current description", "status": "script_review", "progress": 53,
        "metadata_revision": 7, "concept": {"projectName": "Original launch name", "frameBudget": 72 if legacy else 1},
        "manifest_summary": {"creationContract": contract},
    }
    return payload, row


@pytest.mark.parametrize("legacy", [False, True])
def test_ready_creation_replay_reads_current_name_without_balance_scratch_storage_or_row_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, legacy: bool,
) -> None:
    payload, row = _metadata_creation_receipt_fixture(legacy=legacy)
    before = json.dumps(row, sort_keys=True)
    calls = {"durable_project_rows": {row["id"]: row}}

    async def unexpected_async(*args, **kwargs):
        raise AssertionError("Accepted creation replay must not repeat setup or touch balance")

    def unexpected_sync(*args, **kwargs):
        raise AssertionError("Accepted creation replay must not read scratch or touch storage")

    monkeypatch.setattr(gateway_bridge_projects, "require_project_open_balance", unexpected_async)
    monkeypatch.setattr(gateway_bridge_projects.asyncio, "create_subprocess_exec", unexpected_async)
    deps = _deps(tmp_path, calls, build_project_summary_scoped=unexpected_sync,
                 get_assets_persistence=unexpected_sync, upsert_user_project_row=unexpected_async)
    first = asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=deps))
    second = asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=deps))
    assert first == second
    assert first["id"] == row["id"]
    assert first["name"] == "Current renamed title"
    assert first["status"] == "script_review" and first["progress"] == 53
    assert not (tmp_path / "owner_1").exists()
    assert json.dumps(row, sort_keys=True) == before
    assert not calls.get("description_updates") and not calls.get("writes")


@pytest.mark.parametrize("damage", ["owner", "missing_contract", "request_id", "fingerprint", "inputs", "ready_assets"])
def test_creation_replay_refuses_unverified_identity_without_modifying_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, damage: str,
) -> None:
    payload, row = _metadata_creation_receipt_fixture()
    contract = row["manifest_summary"]["creationContract"]
    if damage == "owner":
        row["owner_user_id"] = "another-owner"
    elif damage == "missing_contract":
        row["manifest_summary"] = {}
    elif damage == "request_id":
        contract["requestId"] = "another-request"
    elif damage == "fingerprint":
        contract["requestFingerprint"] = "0" * 64
    elif damage == "inputs":
        contract["inputs"]["name"] = "Silently changed intake"
    elif damage == "ready_assets":
        contract["confirmedAssets"] = []
    before = json.dumps(row, sort_keys=True)
    calls = {"durable_project_rows": {row["id"]: row}}

    async def unexpected_balance(*args, **kwargs):
        raise AssertionError("Unverified identity must be rejected before balance/setup")

    monkeypatch.setattr(gateway_bridge_projects, "require_project_open_balance", unexpected_balance)
    with pytest.raises(HTTPException) as error:
        asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=_deps(tmp_path, calls)))
    assert error.value.status_code == 409
    assert json.dumps(row, sort_keys=True) == before
    assert not calls.get("upserts") and not calls.get("writes")
    assert not (tmp_path / "owner_1").exists()


@pytest.mark.parametrize("state", ["creating", "failed"])
def test_incomplete_creation_retry_retains_launch_name_and_current_display_name_separately(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str,
) -> None:
    payload, row = _metadata_creation_receipt_fixture(state=state)
    original_inputs = json.loads(json.dumps(row["manifest_summary"]["creationContract"]["inputs"]))
    calls = {"durable_project_rows": {row["id"]: row}}
    balance_calls = []

    async def allow_balance(*args, **kwargs):
        balance_calls.append((args, kwargs))
        return {"allowed": True}

    monkeypatch.setattr(gateway_bridge_projects, "require_project_open_balance", allow_balance)
    script = tmp_path / "scripts" / "create_project.py"
    script.parent.mkdir()
    script.write_text(
        "import json, os, pathlib, sys\n"
        "args=sys.argv[1:]; name=args[args.index('--name')+1]\n"
        "project=pathlib.Path(os.environ['MORPHEUSWIRE_PROJECTS_ROOT'])/args[args.index('--id')+1]\n"
        "(project/'source_files').mkdir(parents=True)\n"
        "content=json.dumps({'projectName':name})\n"
        "(project/'project_manifest.json').write_text(content, encoding='utf-8')\n"
        "(project/'source_files'/'onboarding_config.json').write_text(content, encoding='utf-8')\n",
        encoding="utf-8",
    )

    def launch_summary(owner_id, project_id):
        manifest = json.loads((tmp_path / owner_id / project_id / "project_manifest.json").read_text(encoding="utf-8"))
        return {"id": project_id, "name": manifest["projectName"], "description": "", "status": "created", "progress": 0}

    result = asyncio.run(gateway_bridge_projects.bridge_create_project(
        payload, object(), deps=_deps(tmp_path, calls, build_project_summary_scoped=launch_summary),
    ))
    assert result["name"] == "Current renamed title"
    assert len(balance_calls) == 1
    assert all(entry[1]["name"] == "Current renamed title" for entry in calls["upserts"])
    after = calls["durable_project_rows"][row["id"]]
    assert after["manifest_summary"]["creationContract"]["inputs"] == original_inputs
    assert after["manifest_summary"]["creationContract"]["state"] == "ready"
    project_dir = tmp_path / "owner_1" / row["id"]
    for rel in ("project_manifest.json", "source_files/onboarding_config.json"):
        assert json.loads((project_dir / rel).read_text(encoding="utf-8"))["projectName"] == "Original launch name"

@pytest.mark.parametrize("field,bad_value", [
    ("assetId", None), ("assetId", " "), ("bucket", ""), ("objectPath", None),
    ("objectPath", "bad\x00reference"), ("sha256", "g" * 64), ("sha256", "a" * 63),
    ("byteSize", -1), ("byteSize", True), ("byteSize", "2"), ("byteSize", 1.5),
])
def test_ready_creation_replay_refuses_malformed_required_asset_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str, bad_value: Any,
) -> None:
    payload, row = _metadata_creation_receipt_fixture()
    row["manifest_summary"]["creationContract"]["confirmedAssets"][0][field] = bad_value
    before = json.dumps(row, sort_keys=True)
    calls = {"durable_project_rows": {row["id"]: row}}

    async def unexpected_balance(*args, **kwargs):
        raise AssertionError("Unverified accepted evidence must not re-enter creation")

    monkeypatch.setattr(gateway_bridge_projects, "require_project_open_balance", unexpected_balance)
    with pytest.raises(HTTPException) as error:
        asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=_deps(tmp_path, calls)))
    assert error.value.status_code == 409
    assert "reconciliation" in str(error.value.detail)
    assert json.dumps(row, sort_keys=True) == before
    assert not calls.get("upserts") and not calls.get("writes")
    assert not (tmp_path / "owner_1").exists()


def test_ready_creation_replay_refuses_duplicate_required_asset_receipts(tmp_path: Path):
    payload, row = _metadata_creation_receipt_fixture()
    assets = row["manifest_summary"]["creationContract"]["confirmedAssets"]
    assets.append({**assets[0], "assetId": "competing-receipt"})
    before = json.dumps(row, sort_keys=True)
    calls = {"durable_project_rows": {row["id"]: row}}
    with pytest.raises(HTTPException) as error:
        asyncio.run(gateway_bridge_projects.bridge_create_project(payload, object(), deps=_deps(tmp_path, calls)))
    assert error.value.status_code == 409
    assert "reconciliation" in str(error.value.detail)
    assert json.dumps(row, sort_keys=True) == before
    assert not calls.get("upserts") and not calls.get("writes")
