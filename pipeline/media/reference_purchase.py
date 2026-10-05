"""References' one-way provider purchase boundary; billing stays in MediaItemLease.

One primary call per existing media item. A retry reads the same provider ID,
never buys a fallback. The SQL journal is authoritative, including after Stop.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
import json
import os
from uuid import UUID

from pipeline.handlers.replicate_recovery import ProviderOutcomeUncertain
from pipeline.production.artifacts import CloudArtifacts

TABLE = "morpheuswire_reference_purchases"
RPC = "morpheuswire_reference_purchase"
_binding: ContextVar[ReferenceBinding | None] = ContextVar("reference_purchase", default=None)
_recovery: ContextVar[tuple[str, str] | None] = ContextVar("reference_purchase_read", default=None)
_batch: ContextVar[tuple | None] = ContextVar("reference_purchase_batch", default=None)


def canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode()


def purchase_id(billing_item_id: str) -> str:
    # SQL verifies this exact slot identity; a new worker/fence cannot mint another.
    return str(UUID(hex=hashlib.md5((str(UUID(billing_item_id)) + ":primary").encode()).hexdigest()))


@dataclass(frozen=True)
class ReferenceBinding:
    billing_item_id: str
    lease_token: str
    project_id: str
    owner_user_id: str
    usage_job_id: str
    source_revision: str
    input_hash: str
    fence_token: str
    fence_version: int

    @classmethod
    def from_lease(cls, lease):
        info = lease.metadata.get("reference_purchase") or {}
        return cls(
            lease.item_charge_id,
            lease.lease_token,
            str(info.get("project_id") or os.getenv("MORPHEUSWIRE_REGISTERED_PROJECT_ID") or ""),
            str(info.get("owner_user_id") or os.getenv("MORPHEUSWIRE_REGISTERED_OWNER_ID") or ""),
            str(info.get("usage_job_id") or os.getenv("MORPHEUSWIRE_CURRENT_USAGE_JOB_ID") or ""),
            str(info.get("source_revision") or os.getenv("MORPHEUSWIRE_EXPECTED_AUTHORING_REVISION") or ""),
            str(info.get("input_hash") or ""),
            str(info.get("fence_token") or lease.metadata.get("fence_token") or os.getenv("MORPHEUSWIRE_PROJECT_FENCE_TOKEN") or ""),
            int(info.get("fence_version") or lease.metadata.get("fence_version") or os.getenv("MORPHEUSWIRE_PROJECT_FENCE_VERSION") or "0"),
        )

    def data(self):
        return dict(billing_item_id=self.billing_item_id, lease_token=self.lease_token or None,
            project_id=self.project_id, owner_user_id=self.owner_user_id,
            usage_job_id=self.usage_job_id, source_revision=self.source_revision,
            input_hash=self.input_hash, fence_token=self.fence_token or None,
            fence_version=self.fence_version)


@contextmanager
def activate_reference_purchase(lease):
    token = _binding.set(ReferenceBinding.from_lease(lease))
    try:
        yield
    finally:
        _binding.reset(token)


def current_reference_purchase():
    return _binding.get()


@dataclass(frozen=True)
class ReferenceBatchLease:
    leases: tuple

    @contextmanager
    def usage_context(self):
        token = _batch.set(self.leases)
        try:
            yield
        finally:
            _batch.reset(token)


def current_reference_batch():
    return _batch.get()


def authorized_recovery_request(request) -> bool:
    """Hook seam: only the exact GET established by a durable journal row.

    A caller-supplied header never grants this exception. No POST, cancel,
    unrelated URL, or publication operation is admitted through this context.
    """
    expected = _recovery.get()
    return bool(expected and request.method == "GET" and str(request.url) == expected[1])


class ReferencePurchase:
    def __init__(self, persistence, binding: ReferenceBinding):
        self.client, self.binding = persistence, binding
        self.cloud = CloudArtifacts(persistence, namespace="reference-purchases")
        self.id = purchase_id(binding.billing_item_id)
        self.row = None

    async def step(self, operation, **evidence):
        try:
            row = await self.client.rpc(RPC, {"p_id": self.id, "p_operation": operation,
                "p_data": {**self.binding.data(), **evidence}})
        except Exception as exc:
            raise ProviderOutcomeUncertain("Reference purchase journal did not acknowledge " + operation) from exc
        if not isinstance(row, dict) or row.get("id") != self.id:
            raise ProviderOutcomeUncertain("Reference purchase journal identity differs")
        self.row = row
        return row

    async def prepare(self, model, body):
        content = canonical(body)
        request_digest = hashlib.sha256(content).hexdigest()
        # An existing attempt keeps its original artifact, even after a new claim.
        row = await self.step("read")
        if row.get("state") == "absent":
            artifact = await self.cloud.put(project_id=self.binding.project_id,
                user_id=self.binding.owner_user_id, content=content,
                media_type="application/json", role="manifest")
            reference = artifact.reference()
        else:
            reference = row["request_reference"]
        return await self.step("prepare", provider="replicate", model=model,
            request_digest=request_digest, request_reference=reference)

    async def save_response(self, row, body):
        if not isinstance(body, dict) or body.get("id") != row.get("provider_request_id"):
            raise ProviderOutcomeUncertain("Reference result does not match its purchased identity")
        if body.get("status") not in {"succeeded", "failed", "canceled"}:
            return body
        artifact = await self.cloud.put(project_id=row["project_id"], user_id=row["owner_user_id"],
            content=canonical(body), media_type="application/json", role="observation")
        await self.step("response", provider_request_id=body["id"],
            response_reference=artifact.reference(), response_status=body["status"],
            transport_job_id=row["transport_job_id"], transport_fence_token=row["transport_fence_token"],
            transport_fence_version=row["transport_fence_version"])
        return body

    async def saved_response(self, row):
        reference = row["response_reference"]
        artifact, raw = await self.cloud.read(project_id=row["project_id"], user_id=row["owner_user_id"],
            artifact_id=reference["artifact_id"], maximum_bytes=32 * 1024 * 1024)
        if artifact.reference() != reference:
            raise ProviderOutcomeUncertain("Saved reference response changed identity")
        value = json.loads(raw)
        if value.get("id") != row["provider_request_id"]:
            raise ProviderOutcomeUncertain("Saved reference response changed provider identity")
        return value

    async def recover_original(self, http, headers):
        """Purchase-facts-only recovery, including when current inputs have changed.

        This returns provider bytes only. It never writes a project pointer,
        stamps a reference, settles a wallet, or grants a new submission.
        """
        row = await self.step("read")
        if row.get("response_reference"):
            return await self.saved_response(row)
        identity = row.get("provider_request_id")
        if not identity:
            raise ProviderOutcomeUncertain("Reference submission needs reconciliation; replacement refused")
        url = "https://api.replicate.com/v1/predictions/" + identity
        token = _recovery.set((self.id, url))
        try:
            response = await http.get(url, headers={"Authorization": headers.get("Authorization", "")})
            response.raise_for_status()
        finally:
            _recovery.reset(token)
        return await self.save_response(row, response.json())

    async def predict(self, http, model, pred_input, headers):
        row = await self.prepare(model, {"input": pred_input})
        if row.get("provider_request_id") or row.get("response_reference"):
            return await self.recover_original(http, headers)
        if row["state"] != "prepared":
            raise ProviderOutcomeUncertain("Reference POST outcome is unknown; replacement refused")
        begun = await self.step("begin")
        if not begun.get("may_submit"):
            return await self.recover_original(http, headers)
        try:
            response = await http.post("https://api.replicate.com/v1/models/" + model + "/predictions",
                json={"input": pred_input}, headers=headers)
            response.raise_for_status()
            value = response.json()
            identity = value.get("id") if isinstance(value, dict) else None
            if not isinstance(identity, str) or not identity.isalnum() or len(identity) > 64:
                raise ProviderOutcomeUncertain("Reference POST returned no valid purchase identity")
            # Await durable identity before any provider GET or output download.
            row = await self.step("receipt", provider_request_id=identity,
                transport_job_id=begun["transport_job_id"],
                transport_fence_token=begun["transport_fence_token"],
                transport_fence_version=begun["transport_fence_version"])
            return await self.save_response(row, value)
        except BaseException as exc:
            # Even cancellation is ambiguous. Do not turn it into new permission.
            try:
                await asyncio.shield(self.step("unknown", transport_job_id=begun["transport_job_id"],
                    transport_fence_token=begun["transport_fence_token"],
                    transport_fence_version=begun["transport_fence_version"]))
            except BaseException:
                pass
            if isinstance(exc, (KeyboardInterrupt, SystemExit, asyncio.CancelledError)):
                raise
            raise ProviderOutcomeUncertain("Reference POST or receipt outcome needs reconciliation") from exc

    async def resolve(self, http, headers, *, polls=120, interval=2):
        for _ in range(polls):
            result = await self.recover_original(http, headers)
            if result.get("status") in {"succeeded", "failed", "canceled"}:
                return result
            await asyncio.sleep(interval)
        raise ProviderOutcomeUncertain("Reference purchase remains pending; replacement refused")
