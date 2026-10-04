from __future__ import annotations

from pathlib import Path
import json
from uuid import uuid4

import pytest
from starlette.datastructures import Headers

from core.registered_claim_context import (
    CLAIM_FIELDS, claim_from_headers, claim_headers_from_env, registered_claim_root,
)
from core.usage_tracking import usage_job_forward_headers
from pipeline.agent.skills._internal_request_headers import internal_request_headers
from web.registered_internal_claim import (
    RegisteredInternalClaimError, assert_unique_security_headers,
    resolve_registered_internal_claim,
)


def identity():
    return {"job_id": str(uuid4()), "project_id": "project_live",
            "owner_id": str(uuid4()), "fence_token": str(uuid4()),
            "fence_version": "3", "input_revision": "a" * 64}


def transport(value):
    env = {CLAIM_FIELDS[key][0]: data for key, data in value.items()}
    return claim_headers_from_env(env)


USAGE_ID = str(uuid4())


def attributed(value):
    return Headers({**transport(value), "X-MorpheusWire-Usage-Job-Id": USAGE_ID})


def test_transport_is_complete_and_shared_across_case_insensitive_headers():
    value = identity()
    assert claim_from_headers(Headers(transport(value))) == value
    assert claim_headers_from_env({}) == {}
    with pytest.raises(ValueError, match="incomplete"):
        claim_headers_from_env({CLAIM_FIELDS["job_id"][0]: value["job_id"]})
    with pytest.raises(ValueError, match="incomplete"):
        claim_from_headers(Headers({CLAIM_FIELDS["job_id"][1]: value["job_id"]}))
    with pytest.raises(ValueError, match="malformed"):
        claim_from_headers(Headers({**transport(value),
            CLAIM_FIELDS["job_id"][1]: value["job_id"].upper()}))


def test_central_and_standalone_clients_forward_same_claim(monkeypatch):
    value = identity()
    for key, field in CLAIM_FIELDS.items():
        monkeypatch.setenv(field[0], value[key])
    monkeypatch.setenv("MORPHEUSWIRE_INTERNAL_SHARED_SECRET", "secret")
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USAGE_JOB_ID", "usage")
    expected = transport(value)
    for headers in (usage_job_forward_headers(), internal_request_headers()):
        assert {key: headers[key] for key in expected} == expected
        assert headers["X-MorpheusWire-Internal-Secret"] == "secret"
        assert headers["X-MorpheusWire-Usage-Job-Id"] == "usage"


def test_duplicate_or_folded_security_headers_are_rejected_before_secret_check():
    for raw in (
        [(b"x-morpheuswire-internal-secret", b"valid"),
         (b"X-MORPHEUSWIRE-INTERNAL-SECRET", b"invalid")],
        [(b"x-morpheuswire-usage-job-id", b"first, second")],
        [(b"x-morpheuswire-registered-job-id", b" " + str(uuid4()).encode())],
    ):
        with pytest.raises(RegisteredInternalClaimError, match="ambiguous"):
            assert_unique_security_headers(raw)


@pytest.mark.asyncio
async def test_current_claim_routes_only_to_server_derived_cold_tree(tmp_path):
    value = identity()
    root = registered_claim_root(tmp_path, job_id=value["job_id"],
        owner_id=value["owner_id"], fence_token=value["fence_token"], fence_version=3)
    project_dir = root / value["project_id"]
    project_dir.mkdir(parents=True)

    class Persistence:
        calls = []
        async def rpc(self, name, args):
            self.calls.append((name, args))
            return True

    persistence = Persistence()
    resolved = await resolve_registered_internal_claim(
        attributed(value), {"output_path": "media/frame.png"},
        persistence=persistence, projects_root=tmp_path,
        internal_secret_verified=True)
    assert resolved == project_dir
    assert persistence.calls == [("morpheuswire_validate_registered_internal_claim", {
        "p_job_id": value["job_id"], "p_project_id": value["project_id"],
        "p_owner_user_id": value["owner_id"], "p_fence_token": value["fence_token"],
        "p_fence_version": 3, "p_input_revision": value["input_revision"],
        "p_usage_job_id": USAGE_ID, "p_billing_item_id": None})]

    for body in ({"output_path": "../other/frame.png"},
                 {"output_path": str(tmp_path / "published" / "frame.png")},
                 {"requests": [{"output_path": "../../escape.png"}]},
                 {"file_path": "../published/input.png"}):
        with pytest.raises(RegisteredInternalClaimError, match="escapes"):
            await resolve_registered_internal_claim(attributed(value), body,
                persistence=persistence, projects_root=tmp_path,
                internal_secret_verified=True)
    linked = project_dir / "frames"
    try:
        linked.symlink_to(project_dir / "other", target_is_directory=True)
    except (OSError, NotImplementedError):
        pass
    else:
        with pytest.raises(RegisteredInternalClaimError, match="link"):
            await resolve_registered_internal_claim(attributed(value),
                {"output_path": "frames/one.png"}, persistence=persistence,
                projects_root=tmp_path, internal_secret_verified=True)
    project_link = root / "project_link"
    try:
        project_link.symlink_to(project_dir, target_is_directory=True)
    except (OSError, NotImplementedError):
        pass
    else:
        with pytest.raises(RegisteredInternalClaimError, match="linked"):
            from web.registered_internal_claim import assert_claim_tree
            assert_claim_tree(tmp_path, project_link)


@pytest.mark.asyncio
async def test_rejected_claim_never_resolves_global_or_cold_tree(tmp_path):
    value = identity()
    root = registered_claim_root(tmp_path, job_id=value["job_id"],
        owner_id=value["owner_id"], fence_token=value["fence_token"], fence_version=3)
    (root / value["project_id"]).mkdir(parents=True)

    class Rejected:
        async def rpc(self, *_):
            return False

    with pytest.raises(RegisteredInternalClaimError, match="authentication"):
        await resolve_registered_internal_claim(attributed(value), {},
            persistence=Rejected(), projects_root=tmp_path,
            internal_secret_verified=False)
    with pytest.raises(RegisteredInternalClaimError, match="usage attribution is missing"):
        await resolve_registered_internal_claim(Headers(transport(value)), {},
            persistence=Rejected(), projects_root=tmp_path,
            internal_secret_verified=True)
    with pytest.raises(RegisteredInternalClaimError, match="stale"):
        await resolve_registered_internal_claim(attributed(value), {},
            persistence=Rejected(), projects_root=tmp_path,
            internal_secret_verified=True)
    class ClaimedUsage:
        async def rpc(self, name, args):
            if name == "morpheuswire_registered_internal_project_requires_claim":
                assert args == {"p_project_id": value["project_id"]}
                return False
            assert name == "morpheuswire_registered_internal_usage_requires_claim"
            assert args == {"p_usage_job_id": USAGE_ID}
            return True
    with pytest.raises(RegisteredInternalClaimError, match="envelope is required"):
        await resolve_registered_internal_claim(
            Headers({"X-MorpheusWire-Usage-Job-Id": USAGE_ID}),
            {"output_path": "ordinary-relative.png"},
            persistence=ClaimedUsage(), projects_root=tmp_path,
            internal_secret_verified=True,
            server_project_dir=tmp_path / value["project_id"])
    assert await resolve_registered_internal_claim(Headers({}),
        {"output_path": "normal.png"}, persistence=None,
        projects_root=tmp_path, internal_secret_verified=False,
        server_project_dir=tmp_path / value["project_id"]) is None
    with pytest.raises(RegisteredInternalClaimError, match="escapes selected project"):
        await resolve_registered_internal_claim(Headers({}),
            {"output_path": str(root / value["project_id"] / "frame.png")},
            persistence=None, projects_root=tmp_path,
            internal_secret_verified=False,
            server_project_dir=tmp_path / value["project_id"])


@pytest.mark.asyncio
async def test_sidecar_middleware_closes_all_generic_registered_media_routes_before_handler(tmp_path, monkeypatch):
    import httpx
    from starlette.requests import Request
    from starlette.responses import JSONResponse
    from web import sidecar_app

    value = identity()
    project_dir = registered_claim_root(tmp_path, job_id=value["job_id"],
        owner_id=value["owner_id"], fence_token=value["fence_token"],
        fence_version=3) / value["project_id"]
    project_dir.mkdir(parents=True)
    monkeypatch.setattr(sidecar_app, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(sidecar_app, "_default_project_dir",
                        lambda: tmp_path / "published" / value["project_id"])
    monkeypatch.setattr(sidecar_app, "_INTERNAL_SHARED_SECRET", "secret")
    monkeypatch.setattr(sidecar_app, "_REQUIRE_INTERNAL_SHARED_SECRET", True)

    class Persistence:
        allowed = True
        registered_project = False
        async def rpc(self, name, args):
            if name == "morpheuswire_registered_internal_project_requires_claim":
                assert args == {"p_project_id": value["project_id"]}
                return self.registered_project
            assert name == "morpheuswire_validate_registered_internal_claim"
            return self.allowed

    persistence = Persistence()
    monkeypatch.setattr(sidecar_app, "get_pipeline_jobs_persistence", lambda _: persistence)
    called = []

    async def handler(_request):
        called.append(sidecar_app._current_project_dir())
        return JSONResponse({"ok": True})

    async def invoke(headers, body, path):
        payload = json.dumps(body).encode()
        sent = False
        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": payload, "more_body": False}
            return {"type": "http.disconnect"}
        scope = {"type": "http", "method": "POST", "path": path,
                 "query_string": b"", "headers": [(key.lower().encode(), str(value).encode())
                    for key, value in headers.items()]}
        return await sidecar_app._internal_shared_secret_guard(Request(scope, receive), handler)

    headers = {**transport(value), "X-MorpheusWire-Usage-Job-Id": USAGE_ID,
               "X-Morpheuswire-Internal-Secret": "secret"}
    from dataclasses import fields
    from web.routes.internal import (
        InternalGenerationRouteDependencies, create_internal_generation_router,
    )
    dependencies = InternalGenerationRouteDependencies(**{
        field.name: handler for field in fields(InternalGenerationRouteDependencies)})
    routes = {route.path for route in create_internal_generation_router(dependencies).routes}
    assert len(routes) == 14
    for path in routes:
        for attributed_headers in (headers, {**headers,
                "X-MorpheusWire-Billing-Item-Id": str(uuid4())}):
            response = await invoke(attributed_headers,
                {"output_path": "frames/one.png"}, path)
            assert response.status_code == 409
            assert response.body and b"no_paid_attempt_authority" in response.body
    assert (await invoke(headers, {"output_path": "frames/one.png"},
                         "/internal/future-provider-route")).status_code == 409
    assert called == []
    assert sidecar_app._project_dir_var.get() != project_dir

    assert (await invoke({**transport(value), "X-Morpheuswire-Internal-Secret": "wrong"},
                         {"output_path": "frames/three.png"},
                         "/internal/generate-frame")).status_code == 401
    assert called == []
    persistence.registered_project = True
    assert (await invoke({"X-Morpheuswire-Internal-Secret": "secret"},
                         {"output_path": "ordinary-relative.png"},
                         "/internal/generate-frame")).status_code == 409
    assert called == []
    persistence.registered_project = False
    assert (await invoke({"X-Morpheuswire-Internal-Secret": "secret"},
                         {"output_path": "ordinary-relative.png"},
                         "/internal/generate-frame")).status_code == 200
    assert called == [tmp_path / "published" / value["project_id"]]
    # The provider hook still rechecks the canonical claim as a second guard
    # for any future journaled route, but cannot make these generic routes safe.
    outbound = []
    token = sidecar_app._registered_claim_request_var.set((Headers(headers),
        {"output_path": "frames/four.png"}, project_dir))
    try:
        persistence.allowed = False
        client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda req: (outbound.append(req), httpx.Response(200))[1]),
            event_hooks={"request": [sidecar_app._registered_provider_request_hook]})
        try:
            with pytest.raises(RegisteredInternalClaimError, match="stale"):
                await client.get("https://provider.example.invalid/render")
        finally:
            await client.aclose()
    finally:
        sidecar_app._registered_claim_request_var.reset(token)
    assert outbound == []
