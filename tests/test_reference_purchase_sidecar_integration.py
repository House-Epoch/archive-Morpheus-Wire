"""Patched production guard + usage middleware + actual handler, local SQL model.

This verifies the integration boundary, not joined PostgreSQL authority. The
external frozen sidecar is supplied explicitly because this author branch
does not own the registered worker/claim files. No provider network is used.
"""
import ast
import asyncio
import contextvars
import hashlib
import hmac
import importlib.util
import io
import os
from pathlib import Path
import re
import sys
import subprocess
from types import SimpleNamespace
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import httpx
from PIL import Image
import pytest

from pipeline.handlers.cast_image import CastImageHandler
from pipeline.handlers.models import CastImageInput
from pipeline.handlers import base
from pipeline.media import billing, reference_purchase as purchase
from web.sidecar_internal_generation import usage_job_binding_middleware
from tests.test_reference_purchase import Durable, Cloud, binding, activate


@pytest.mark.parametrize("path", ["/internal/generate-video", "/internal/edit-image",
    "/internal/upload-to-replicate", "/internal/future-provider-route"])
def test_closed_generic_route_preserves_canonical_denial_identifier(path):
    from web.reference_purchase_admission import reference_callback_lease
    async def run():
        with pytest.raises(purchase.ProviderOutcomeUncertain,
                match="^registered_internal_route_has_no_paid_attempt_authority:.*closed"):
            await reference_callback_lease(path=path, headers={}, body={}, claim={}, persistence=None)
    asyncio.run(run())


def apply_patch(source, patch):
    old = source.splitlines(keepends=True)
    result, cursor = [], 0
    lines = patch.splitlines(keepends=True)
    i = 2
    while i < len(lines):
        match = re.match(r"@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@", lines[i])
        assert match, lines[i]
        start = int(match[1]) - 1
        result.extend(old[cursor:start])
        cursor, i = start, i + 1
        while i < len(lines) and not lines[i].startswith("@@"):
            line = " " + lines[i] if lines[i] == "\n" else lines[i]
            if line[0] in " -":
                assert old[cursor] == line[1:]
                cursor += 1
            if line[0] in " +":
                result.append(line[1:])
            i += 1
    return "".join(result + old[cursor:])


@pytest.fixture
def registered_source(monkeypatch):
    configured = os.getenv("MORPHEUSWIRE_REFERENCE_SIDECAR_SOURCE")
    if not configured:
        pytest.skip("requires explicit frozen registered-sidecar source; not joined SQL proof")
    root = Path(configured)
    baseline_ref = os.getenv("MORPHEUSWIRE_REFERENCE_SIDECAR_BASE_REF")
    raw = (subprocess.check_output(["git", "-C", str(root), "show", baseline_ref + ":web/sidecar_app.py"])
           if baseline_ref else (root / "web/sidecar_app.py").read_bytes())
    windows_bytes = raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    assert hashlib.sha256(windows_bytes).hexdigest() == "01d7d4954fcd1d2a2cfaf49793b9332c54b7f9f113a3162e95100787516d00e4"
    for name, relative in (("core.registered_claim_context", "core/registered_claim_context.py"),
                           ("web.registered_internal_claim", "web/registered_internal_claim.py")):
        spec = importlib.util.spec_from_file_location(name, root / relative)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        monkeypatch.setitem(sys.modules, name, module)
    patch = (Path(__file__).parents[1] / "docs/architecture/reference-purchase-sidecar-integration.patch").read_text(encoding="utf-8")
    return apply_patch(raw.decode("utf-8").replace("\r\n", "\n"), patch)


@pytest.mark.parametrize("failure", [None, "unjournaled", "foreign", "forged_usage", "mixed_batch", "generic", "stale_claim", "changed_body"])
def test_integrated_settled_recovery_and_denials(registered_source, monkeypatch, tmp_path, failure):
    async def run():
        bound = binding()
        job_id = str(uuid4())
        claim = dict(job_id=job_id, project_id=bound.project_id, owner_id=bound.owner_user_id,
                     fence_token=bound.fence_token, fence_version="1", input_revision=bound.source_revision)

        class Database(Durable):
            async def rpc(self, name, args):
                if name == "morpheuswire_validate_reference_recovery_claim":
                    self.events.append("recovery_rpc")
                    assert args["p_claim"] == claim
                    ids = args["p_billing_item_ids"]
                    if failure == "stale_claim" or args["p_usage_job_id"] != bound.usage_job_id:
                        raise RuntimeError("current or original usage authority denied")
                    for charge_id in ids:
                        charge = self.charges[charge_id]
                        if (charge["status"] != "settled" or charge["user_id"] != bound.owner_user_id
                                or purchase.purchase_id(charge_id) not in self.rows):
                            raise RuntimeError("original settled journal denied")
                    return dict(mode="settled_recovery", may_submit=False,
                                usage_job_id=bound.usage_job_id, billing_item_ids=ids)
                if name == "morpheuswire_validate_registered_internal_claim":
                    self.events.append("generic_claim_rpc")
                    return False  # Historical usage/settled charge is never new-spend authority.
                return await super().rpc(name, args)

        db = Database()
        monkeypatch.setattr(purchase, "CloudArtifacts", Cloud)
        monkeypatch.setattr(base, "get_persistence_client", lambda: db)
        monkeypatch.setattr(billing, "get_persistence_client", lambda: db)
        monkeypatch.setattr(base._COST_TRACKER, "record_replicate", lambda **kw: db.events.append("cost"))
        from core.registered_claim_context import registered_claim_root, CLAIM_FIELDS
        cold = registered_claim_root(tmp_path, job_id=job_id, owner_id=bound.owner_user_id,
            fence_token=bound.fence_token, fence_version=1) / bound.project_id
        cold.mkdir(parents=True)
        image = io.BytesIO()
        Image.new("RGB", (12, 24)).save(image, format="PNG")
        requests = []
        async def provider(request):
            requests.append((request.method, str(request.url)))
            if request.method == "POST":
                return httpx.Response(200, json={"id":"settledoriginal1", "status":"succeeded",
                    "output":"https://output.test/settledoriginal1"})
            assert request.url.host == "output.test"
            return httpx.Response(200, content=image.getvalue())
        output = cold / "cast/composites/a_ref.png"
        def inp(prompt="A"):
            return CastImageInput(cast_id="a", prompt=prompt, media_style="live_action", output_dir=cold, output_path=output)
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
            handler = CastImageHandler(replicate_token="test", http_client=client)
            token = activate(bound)
            try:
                assert (await handler.generate(inp())).success
            finally:
                purchase._binding.reset(token)
            output.unlink()
            requests.clear()
            db.events.clear()
            db.charges[bound.billing_item_id] = dict(id=bound.billing_item_id, status="settled", stage="references",
                project_id=bound.project_id, user_id=bound.owner_user_id, usage_job_id=bound.usage_job_id,
                lease_token=bound.lease_token, item_id="cast:a", input_hash=bound.input_hash,
                metadata={"authoring_revision":bound.source_revision})
            if failure == "unjournaled":
                db.rows.clear()
            if failure == "foreign":
                db.charges[bound.billing_item_id]["user_id"] = str(uuid4())
            app = FastAPI()
            touched = []
            async def audit(request, call_next):
                touched.append("audit")
                return await call_next(request)
            app.middleware("http")(audit)
            app.middleware("http")(usage_job_binding_middleware)
            context = dict(app=app, Request=Request, JSONResponse=JSONResponse, httpx=httpx,
                hmac=hmac, _INTERNAL_SECRET_HEADER="X-MorpheusWire-Internal-Secret",
                PROJECTS_ROOT=tmp_path, _INTERNAL_SHARED_SECRET="secret", _REQUIRE_INTERNAL_SHARED_SECRET=True,
                supabase_http_client=None, get_pipeline_jobs_persistence=lambda _: db,
                _default_project_dir=lambda: tmp_path / "published" / bound.project_id,
                _project_dir_var=contextvars.ContextVar("test-project", default=None),
                _registered_claim_request_var=contextvars.ContextVar("test-claim", default=None))
            names = {"_internal_shared_secret_guard", "_reauthorize_registered_claim", "_registered_provider_request_hook"}
            tree = ast.parse(registered_source)
            functions = [node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name in names]
            assert len(functions) == 3
            exec(compile(ast.Module(body=functions, type_ignores=[]), "patched-sidecar", "exec"), context)
            client.event_hooks["request"].append(context["_registered_provider_request_hook"])
            @app.post("/internal/generate-image")
            @app.post("/internal/generate-video")
            @app.post("/internal/batch-generate-image")
            async def endpoint(request: Request):
                touched.append("handler")
                active = purchase.current_reference_purchase()
                assert active and active.usage_job_id == bound.usage_job_id
                result = await handler.generate(inp("changed" if failure == "changed_body" else "A"))
                return JSONResponse({"success":result.success})
            headers = {field[1]:claim[key] for key,field in CLAIM_FIELDS.items()}
            headers.update({"X-MorpheusWire-Internal-Secret":"secret", "X-MorpheusWire-Usage-Job-Id":bound.usage_job_id,
                            "X-MorpheusWire-Billing-Item-Id":bound.billing_item_id})
            if failure == "forged_usage":
                headers["X-MorpheusWire-Usage-Job-Id"] = str(uuid4())
            path = "/internal/generate-video" if failure == "generic" else "/internal/generate-image"
            body = {"output_path":str(output)}
            if failure == "mixed_batch":
                other = str(uuid4())
                db.charges[other] = {"status":"reserved"}
                body = {"items":[{"billing_item_id":bound.billing_item_id},{"billing_item_id":other}]}
                path = "/internal/batch-generate-image"
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local.test") as browser:
                response = await browser.post(path, headers=headers, json=body)
            if failure == "changed_body":
                assert response.status_code == 409 and touched == ["audit", "handler"]
                assert requests == [] and not output.exists()
            elif failure:
                assert response.status_code == 409
                assert touched == [] and requests == [] and not output.exists()
            else:
                assert response.status_code == 200 and response.json() == {"success":True}
                assert touched == ["audit", "handler"] and output.exists()
                assert requests == [("GET", "https://output.test/settledoriginal1")]
                assert "generic_claim_rpc" not in db.events
                from web.reference_purchase_admission import reference_callback_lease
                lease = await reference_callback_lease(path=path, headers=headers, body=body, claim=claim, persistence=db)
                assert lease._closed
                await lease.settle(artifact_content_hash="f" * 64)
                await lease.release("recovered")
            assert db.settlements == [] and db.releases == []
            assert context["_registered_claim_request_var"].get() is None
    asyncio.run(run())
