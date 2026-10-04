"""Actual callback guard/resolvers, modeled SQL replies, no provider or DB calls.

Extract only the production guard and reauthorization functions to avoid server
startup. Claim parsing, tree validation, billing admission and lease contexts are
the real implementations. This is source integration evidence, not SQL proof.
"""
import ast
import asyncio
import contextvars
import hmac
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import Request
from fastapi.responses import JSONResponse

from core.registered_claim_context import CLAIM_FIELDS, registered_claim_root
from core.cloud_errors import SupabaseRequestError
from pipeline.media.reference_purchase import current_reference_purchase


class AuthorityReplies:
    def __init__(self, claim, status):
        self.claim, self.status = claim, status
        self.usage, self.billing = str(uuid4()), str(uuid4())
        self.events = []
        self.registered_default = False
        self.accept = True

    async def select_rows(self, table, **kwargs):
        self.events.append((table, kwargs))
        if table == "morpheuswire_pipeline_jobs":
            assert kwargs["filters"]["id"] == "eq." + self.claim["job_id"]
            return [{"job_key": "reference_build"}]
        assert table == "morpheuswire_media_item_charges"
        assert kwargs["filters"]["id"] == "eq." + self.billing
        return [dict(id=self.billing, status=self.status, stage="references",
            project_id=self.claim["project_id"], user_id=self.claim["owner_id"],
            usage_job_id=self.usage, lease_token=str(uuid4()), item_id="cast:a",
            input_hash="request-hash", metadata={"authoring_revision": self.claim["input_revision"]})]

    async def rpc(self, name, args):
        self.events.append((name, args))
        if name == "morpheuswire_registered_internal_project_requires_claim":
            return self.registered_default
        if name == "morpheuswire_validate_registered_internal_claim":
            assert self.status == "reserved"
            assert args == dict(p_job_id=self.claim["job_id"], p_project_id=self.claim["project_id"],
                p_owner_user_id=self.claim["owner_id"], p_fence_token=self.claim["fence_token"],
                p_fence_version=int(self.claim["fence_version"]), p_input_revision=self.claim["input_revision"],
                p_usage_job_id=self.usage, p_billing_item_id=self.billing)
            return self.accept
        assert name == "morpheuswire_validate_reference_recovery_claim"
        assert self.status == "settled"
        assert args == dict(p_claim=self.claim, p_usage_job_id=self.usage, p_billing_item_ids=[self.billing])
        if not self.accept:
            return None
        return dict(mode="settled_recovery", may_submit=False,
                    usage_job_id=self.usage, billing_item_ids=[self.billing])


@pytest.fixture
def harness(tmp_path):
    claim = dict(job_id=str(uuid4()), project_id="project_native_outer", owner_id=str(uuid4()),
                 fence_token=str(uuid4()), fence_version="2", input_revision="sha256:approved-source")
    cold = registered_claim_root(tmp_path, job_id=claim["job_id"], owner_id=claim["owner_id"],
        fence_token=claim["fence_token"], fence_version=2) / claim["project_id"]
    cold.mkdir(parents=True)
    source_path = Path(os.getenv("MORPHEUSWIRE_PROJECT_AUTHORITY_SOURCE") or
                       Path(__file__).parents[1] / "web/sidecar_app.py")
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    names = {"_internal_shared_secret_guard", "_reauthorize_registered_claim"}
    functions = [node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name in names]
    assert {node.name for node in functions} == names
    for node in functions:
        node.decorator_list = []
    state = SimpleNamespace(default=None, defaults=0, db=None)
    def default():
        state.defaults += 1
        return state.default
    context = dict(Request=Request, JSONResponse=JSONResponse, hmac=hmac,
        _INTERNAL_SECRET_HEADER="X-MorpheusWire-Internal-Secret",
        _INTERNAL_SHARED_SECRET="secret", _REQUIRE_INTERNAL_SHARED_SECRET=True,
        SINGLE_PROJECT_DIR=None, PROJECTS_ROOT=tmp_path, supabase_http_client=None,
        get_pipeline_jobs_persistence=lambda _: state.db, _default_project_dir=default,
        _project_dir_var=contextvars.ContextVar("project", default=None),
        _registered_claim_request_var=contextvars.ContextVar("claim", default=None))
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(source_path), "exec"), context)
    headers = {field[1]: claim[key] for key, field in CLAIM_FIELDS.items()}
    headers["X-MorpheusWire-Internal-Secret"] = "secret"
    async def invoke(supplied, body, handler):
        payload = json.dumps(body).encode()
        async def receive():
            return {"type": "http.request", "body": payload, "more_body": False}
        request = Request(dict(type="http", method="POST", path="/internal/generate-image",
            raw_path=b"/internal/generate-image", query_string=b"", scheme="http",
            server=("local.test", 80), client=("local", 1),
            headers=[(key.lower().encode(), value.encode()) for key, value in supplied.items()]), receive)
        return await context["_internal_shared_secret_guard"](request, handler)
    return SimpleNamespace(claim=claim, cold=cold, context=context, state=state,
                           headers=headers, invoke=invoke, root=tmp_path)


@pytest.mark.parametrize("failure", [
    SupabaseRequestError("policy registry unavailable", status_code=404),
    RuntimeError("ordinary route failure"),
])
def test_noninternal_route_failure_preserves_original_error(harness, failure):
    async def run():
        request = Request(dict(type="http", method="POST",
            path="/api/projects/project_native_outer/skeleton/generate",
            raw_path=b"/api/projects/project_native_outer/skeleton/generate",
            query_string=b"", scheme="http", headers=[]))
        async def handler(_):
            raise failure
        with pytest.raises(type(failure)) as caught:
            await harness.context["_internal_shared_secret_guard"](request, handler)
        assert caught.value is failure
        assert harness.context["_project_dir_var"].get() is None
        assert harness.context["_registered_claim_request_var"].get() is None
        assert current_reference_purchase() is None
    asyncio.run(run())


@pytest.mark.parametrize("status", ["reserved", "settled"])
@pytest.mark.parametrize("mode", ["shared_unrelated", "shared_hidden", "shared_none", "single_match", "single_mismatch"])
def test_registered_project_authority(harness, status, mode):
    async def run():
        h = harness
        h.state.db = db = AuthorityReplies(h.claim, status)
        h.state.default = h.root / (".registered_claims" if mode == "shared_hidden" else "unrelated")
        if mode == "shared_none":
            h.state.default = None
        if mode.startswith("single_"):
            h.context["SINGLE_PROJECT_DIR"] = h.root / (h.claim["project_id"] if mode == "single_match" else "another_project")
        headers = dict(h.headers, **{"X-MorpheusWire-Usage-Job-Id": db.usage,
                                    "X-MorpheusWire-Billing-Item-Id": db.billing})
        touched = []
        async def handler(_):
            touched.append("handler")
            assert h.context["_project_dir_var"].get() == h.cold
            active = current_reference_purchase()
            assert active and active.billing_item_id == db.billing and active.usage_job_id == db.usage
            return JSONResponse({"ok": True})
        response = await h.invoke(headers, {"output_path": str(h.cold / "cast/a.png")}, handler)
        assert response.status_code == (409 if mode == "single_mismatch" else 200)
        assert touched == ([] if mode == "single_mismatch" else ["handler"])
        assert h.state.defaults == 0
        assert h.context["_project_dir_var"].get() is None
        assert h.context["_registered_claim_request_var"].get() is None
        assert current_reference_purchase() is None
        authorities = [name for name, _ in db.events if name.startswith("morpheuswire_validate_")]
        if mode != "single_mismatch":
            expected = ("morpheuswire_validate_registered_internal_claim" if status == "reserved"
                        else "morpheuswire_validate_reference_recovery_claim")
            assert authorities == [expected] * (2 if status == "reserved" else 3)
    asyncio.run(run())


@pytest.mark.parametrize("status", ["reserved", "settled"])
def test_current_authority_is_rechecked_after_handler(harness, status):
    async def run():
        h = harness
        h.state.db = db = AuthorityReplies(h.claim, status)
        h.state.default = h.root / "unrelated"
        headers = dict(h.headers, **{"X-MorpheusWire-Usage-Job-Id": db.usage,
                                    "X-MorpheusWire-Billing-Item-Id": db.billing})
        touched = []
        async def handler(_):
            touched.append("handler")
            db.accept = False
            return JSONResponse({"ok": True})
        response = await h.invoke(headers, {"output_path": str(h.cold / "cast/a.png")}, handler)
        assert response.status_code == 409 and touched == ["handler"]
        assert h.state.defaults == 0
        assert h.context["_registered_claim_request_var"].get() is None
        assert h.context["_project_dir_var"].get() is None
        assert current_reference_purchase() is None
    asyncio.run(run())


@pytest.mark.parametrize("invalid", ["partial", "uuid", "version", "empty", "secret", "outside", "sql_denied"])
@pytest.mark.parametrize("status", ["reserved", "settled"])
def test_invalid_registered_envelopes_and_authority_do_not_reach_handler(harness, status, invalid):
    async def run():
        h = harness
        h.state.db = db = AuthorityReplies(h.claim, status)
        h.state.default = h.root / "unrelated"
        headers = dict(h.headers, **{"X-MorpheusWire-Usage-Job-Id": db.usage,
                                    "X-MorpheusWire-Billing-Item-Id": db.billing})
        if invalid == "partial":
            del headers[CLAIM_FIELDS["fence_token"][1]]
        if invalid in {"uuid", "empty"}:
            headers[CLAIM_FIELDS["job_id"][1]] = "bad" if invalid == "uuid" else ""
        if invalid == "version":
            headers[CLAIM_FIELDS["fence_version"][1]] = "02"
        if invalid == "secret":
            headers["X-MorpheusWire-Internal-Secret"] = "wrong"
        db.accept = invalid != "sql_denied"
        touched = []
        async def handler(_):
            touched.append("handler")
            return JSONResponse({"ok": True})
        output = h.root / "unrelated/a.png" if invalid == "outside" else h.cold / "cast/a.png"
        response = await h.invoke(headers, {"output_path": str(output)}, handler)
        assert response.status_code == (401 if invalid == "secret" else 400 if invalid == "empty" else 409)
        assert touched == [] and h.state.defaults == 0
        if invalid in {"partial", "uuid", "version", "empty", "secret"}:
            assert db.events == []
    asyncio.run(run())


@pytest.mark.parametrize("registered", [False, True])
@pytest.mark.parametrize("single", [False, True])
def test_legacy_default_classification_is_preserved(harness, registered, single):
    async def run():
        h = harness
        h.state.default = h.root / "legacy_project"
        h.state.default.mkdir()
        h.context["SINGLE_PROJECT_DIR"] = h.root / "different_explicit_project" if single else None
        h.state.db = db = AuthorityReplies(h.claim, "reserved")
        db.registered_default = registered
        touched = []
        async def handler(_):
            touched.append("handler")
            return JSONResponse({"ok": True})
        response = await h.invoke({"X-MorpheusWire-Internal-Secret": "secret"},
            {"output_path": str(h.state.default / "a.png")}, handler)
        assert response.status_code == (409 if registered else 200)
        assert touched == ([] if registered else ["handler"])
        assert h.state.defaults == 1
        assert db.events == [("morpheuswire_registered_internal_project_requires_claim",
                              {"p_project_id": "legacy_project"})]
    asyncio.run(run())
