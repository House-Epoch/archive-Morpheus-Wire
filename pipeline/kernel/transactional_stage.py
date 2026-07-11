"""Fenced, content-addressed stage commit for legacy and new compilers.

New compilers should write directly to transaction staging. During migration,
``commit_existing_stage_outputs`` snapshots validated legacy outputs into the
immutable object store and makes their commit authoritative in one ledger
transaction.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from pipeline.contracts.models import ArtifactEvidence
from pipeline.contracts.registry import get_stage
from pipeline.contracts.validation import validate_stage_io
from pipeline.kernel.workflow_ledger import LocalWorkflowLedger, StageHandle


PIPELINE_STATE_DIR = Path(".pipeline")


class CommittedArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    contract_name: str
    logical_path: str
    kind: str
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    object_path: str


class StageCommitManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = "morpheuswire.stage_commit.v1"
    run_id: str
    stage_key: str
    phase_number: int
    contract_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    fence_version: int = Field(ge=1)
    input_artifact_ids: tuple[str, ...]
    artifacts: tuple[CommittedArtifact, ...]
    committed_at: str


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=str(path.parent),
        prefix=f"{path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    except BaseException:
        Path(temporary_name).unlink(missing_ok=True)
        raise


def _authoritative_fence_version(local_fence_version: int) -> int:
    """Use the hosted fence in worker subprocesses, local fence otherwise."""
    hosted_token = str(os.getenv("MORPHEUSWIRE_HOSTED_LEASE_TOKEN") or "").strip()
    hosted_raw = str(os.getenv("MORPHEUSWIRE_HOSTED_FENCE_VERSION") or "").strip()
    if hosted_token and hosted_raw:
        try:
            hosted = int(hosted_raw)
        except ValueError:
            hosted = 0
        if hosted >= 1:
            return hosted
    return local_fence_version


def _store_object(root: Path, evidence: ArtifactEvidence) -> CommittedArtifact:
    source = root / evidence.logical_path
    if not source.is_file() or _sha256(source) != evidence.sha256:
        raise RuntimeError(f"output changed during commit: {evidence.logical_path}")
    object_rel = PIPELINE_STATE_DIR / "objects" / "sha256" / evidence.sha256[:2] / evidence.sha256
    destination = root / object_rel
    if destination.is_file():
        if destination.stat().st_size != evidence.size_bytes or _sha256(destination) != evidence.sha256:
            raise RuntimeError(f"content-addressed object collision: {evidence.sha256}")
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            dir=str(destination.parent),
            prefix=f"{evidence.sha256}.",
            suffix=".tmp",
        )
        os.close(descriptor)
        temporary = Path(temporary_name)
        try:
            shutil.copyfile(source, temporary)
            if _sha256(temporary) != evidence.sha256:
                raise RuntimeError(f"object copy verification failed: {evidence.logical_path}")
            os.replace(temporary, destination)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    return CommittedArtifact(
        contract_name=evidence.contract_name,
        logical_path=evidence.logical_path,
        kind=evidence.kind,
        size_bytes=evidence.size_bytes,
        sha256=evidence.sha256,
        object_path=object_rel.as_posix(),
    )


def commit_existing_stage_outputs(
    ledger: LocalWorkflowLedger,
    handle: StageHandle,
    *,
    lease_ttl_seconds: int = 300,
) -> StageCommitManifest:
    stage = get_stage(handle.phase_number)
    input_report = validate_stage_io(ledger.project_dir, stage, role="inputs")
    if not input_report.satisfied:
        raise RuntimeError(
            f"{stage.key} input contract failed: "
            + " | ".join(issue.message for issue in input_report.issues[:8])
        )
    output_report = validate_stage_io(ledger.project_dir, stage, role="outputs")
    if not output_report.satisfied:
        raise RuntimeError(
            f"{stage.key} output contract failed: "
            + " | ".join(issue.message for issue in output_report.issues[:8])
        )

    lease = ledger.acquire_stage_lease(
        stage.key,
        owner=f"{socket.gethostname()}:{os.getpid()}",
        ttl_seconds=lease_ttl_seconds,
    )
    committed = False
    try:
        artifacts = tuple(_store_object(ledger.project_dir, item) for item in output_report.artifacts)
        ledger.assert_stage_lease(lease)
        manifest = StageCommitManifest(
            run_id=ledger.run_id,
            stage_key=stage.key,
            phase_number=stage.phase_number,
            contract_hash=stage.contract_hash,
            fence_version=_authoritative_fence_version(lease.fence_version),
            input_artifact_ids=handle.input_artifact_ids,
            artifacts=artifacts,
            committed_at=datetime.now(timezone.utc).isoformat(),
        )
        manifest_bytes = (manifest.model_dump_json(indent=2) + "\n").encode("utf-8")
        manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()
        manifest_rel = (
            PIPELINE_STATE_DIR
            / "commits"
            / ledger.run_id
            / f"{stage.key}.json"
        )
        _atomic_write(ledger.project_dir / manifest_rel, manifest_bytes)
        ledger.commit_stage_transaction(
            handle,
            lease,
            contract_hash=stage.contract_hash,
            manifest_path=manifest_rel.as_posix(),
            manifest_sha256=manifest_sha256,
            manifest=manifest.model_dump(mode="json"),
            artifacts=[artifact.model_dump(mode="json") for artifact in artifacts],
        )
        committed = True
        # Convenience pointer for a later resume run. Current-run consumers use
        # the immutable run path above, so pointer failure cannot invalidate the
        # authoritative database commit.
        latest_path = ledger.project_dir / PIPELINE_STATE_DIR / "commits" / "latest" / f"{stage.key}.json"
        try:
            _atomic_write(latest_path, manifest_bytes)
        except OSError:
            pass
        return manifest
    finally:
        if not committed:
            ledger.release_stage_lease(lease)


def load_stage_commit(
    project_dir: str | Path,
    *,
    stage_key: str,
    run_id: str | None = None,
) -> StageCommitManifest | None:
    root = Path(project_dir).resolve()
    candidates: list[Path] = []
    if run_id:
        candidates.append(root / PIPELINE_STATE_DIR / "commits" / run_id / f"{stage_key}.json")
    candidates.append(root / PIPELINE_STATE_DIR / "commits" / "latest" / f"{stage_key}.json")
    for path in candidates:
        if path.is_file():
            return StageCommitManifest.model_validate_json(path.read_text(encoding="utf-8"))
    return None


def verify_committed_artifact(
    project_dir: str | Path,
    *,
    stage_key: str,
    logical_path: str,
    run_id: str | None = None,
) -> list[str]:
    root = Path(project_dir).resolve()
    try:
        commit = load_stage_commit(root, stage_key=stage_key, run_id=run_id)
    except Exception as exc:  # noqa: BLE001
        return [f"stage commit manifest invalid: {type(exc).__name__}"]
    if commit is None:
        return [f"missing transactional commit for {stage_key}"]
    stage = get_stage(stage_key)
    if commit.contract_hash != stage.contract_hash:
        return [f"transactional commit contract changed for {stage_key}"]
    artifact = next((item for item in commit.artifacts if item.logical_path == logical_path), None)
    if artifact is None:
        return [f"commit does not contain {logical_path}"]
    source = root / artifact.logical_path
    object_path = root / artifact.object_path
    issues: list[str] = []
    for label, path in (("logical", source), ("object", object_path)):
        if not path.is_file():
            issues.append(f"{label} artifact missing for {logical_path}")
        elif path.stat().st_size != artifact.size_bytes or _sha256(path) != artifact.sha256:
            issues.append(f"{label} artifact hash mismatch for {logical_path}")
    return issues


__all__ = [
    "CommittedArtifact",
    "PIPELINE_STATE_DIR",
    "StageCommitManifest",
    "commit_existing_stage_outputs",
    "load_stage_commit",
    "verify_committed_artifact",
]
