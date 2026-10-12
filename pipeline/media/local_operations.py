"""Local, file-backed operation receipts for provider work.

Receipts record intent and artifact outcome inside each project. They do not
authorize a provider, bill an account, or call a hosted persistence service.
The project production state remains the authority for artifact freshness.
"""

from __future__ import annotations

import hashlib
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from core.financials import MODEL_COSTS


class LocalOperationError(RuntimeError):
    """A local operation receipt could not be safely written or resumed."""


_STAGE_MODEL = {
    "references": "google/nano-banana-2-lite",
    "frames": "google/nano-banana-2-lite",
    "edits": "google/nano-banana-2-lite",
    "restyle": "google/nano-banana-2-lite",
    "pages": "openai/gpt-image-2",
    "clips": "grok-imagine-video-1.5",
}


@dataclass(frozen=True, slots=True)
class ProviderCostEstimate:
    provider: str
    model: str
    estimated_usd: float | None


def estimate_provider_cost(stage: str, *, duration_seconds: float | None = None) -> ProviderCostEstimate:
    """Return an informational estimate from the local provider price table."""
    model = _STAGE_MODEL.get(stage, "")
    entry = MODEL_COSTS.get(model, {})
    unit_cost = entry.get("usd")
    if not model or not isinstance(unit_cost, (int, float)):
        estimate = None
    else:
        units = max(0.0, float(duration_seconds or 1.0)) if entry.get("unit") == "second" else 1.0
        estimate = round(float(unit_cost) * units, 6)
    return ProviderCostEstimate(
        provider=model.split("/", 1)[0] if model else "unknown",
        model=model or "unknown",
        estimated_usd=estimate,
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _append_receipt(root: Path, record: dict[str, Any]) -> None:
    path = root / ".morpheus" / "local_operations.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as exc:
        raise LocalOperationError(f"Could not persist local operation receipt: {exc}") from exc


@dataclass(slots=True)
class LocalOperationLease:
    item_id: str
    stage: str
    project_dir: Path | None = None
    input_hash: str = ""
    artifact_path: Path | None = None
    estimate: ProviderCostEstimate | None = None
    enabled: bool = True
    should_execute: bool = True
    reconciled_artifact_hash: str | None = None
    metadata: dict[str, Any] | None = None

    def _record(self, state: str, **extra: Any) -> None:
        if not self.enabled or self.project_dir is None:
            return
        estimate = self.estimate or ProviderCostEstimate("unknown", "unknown", None)
        _append_receipt(
            self.project_dir,
            {
                "record_type": "morpheus.local_provider_operation/v1",
                "timestamp": _utc_now(),
                "state": state,
                "stage": self.stage,
                "item_id": self.item_id,
                "input_hash": self.input_hash,
                "artifact_path": str(self.artifact_path) if self.artifact_path else "",
                "provider": estimate.provider,
                "model": estimate.model,
                "estimated_usd": estimate.estimated_usd,
                **(self.metadata or {}),
                **extra,
            },
        )

    @contextmanager
    def operation_context(self) -> Iterator[None]:
        yield

    async def complete(self, *, artifact_content_hash: str | None = None) -> None:
        content_hash = artifact_content_hash
        if content_hash is None and self.artifact_path is not None:
            content_hash = _hash_file(self.artifact_path)
        self.reconciled_artifact_hash = content_hash
        self._record("complete", artifact_sha256=content_hash)

    async def fail(self, reason: str = "") -> None:
        # Store the category only; provider messages can contain private data.
        self._record("failed", error_category=reason.split(":", 1)[0][:80])


async def start_local_operation(
    *,
    project_dir: Path | str,
    stage: str,
    item_id: str,
    input_hash: str,
    durable_artifact_path: Path | str | None = None,
    duration_seconds: float | None = None,
    estimate: ProviderCostEstimate | None = None,
    recovery_requested: bool = False,
    metadata: dict[str, Any] | None = None,
) -> LocalOperationLease:
    """Persist a local start receipt and return a lifecycle handle.

    Estimates always come from this repository's local price table.
    """
    root = Path(project_dir).resolve()
    artifact = Path(durable_artifact_path) if durable_artifact_path else None
    if artifact is not None and not artifact.is_absolute():
        artifact = root / artifact
    if estimate is None:
        estimate = estimate_provider_cost(stage, duration_seconds=duration_seconds)
    lease = LocalOperationLease(
        item_id=str(item_id),
        stage=str(stage),
        project_dir=root,
        input_hash=str(input_hash),
        artifact_path=artifact,
        estimate=estimate,
        metadata=dict(metadata or {}),
    )
    lease._record("started", recovery_requested=bool(recovery_requested))
    return lease


__all__ = [
    "LocalOperationError",
    "LocalOperationLease",
    "ProviderCostEstimate",
    "estimate_provider_cost",
    "start_local_operation",
]
