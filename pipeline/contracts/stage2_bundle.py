"""Canonical, hash-verified Stage 2 -> Stage 3 handoff bundle."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from pipeline.contracts.registry import get_stage


STAGE2_BUNDLE_REL_PATH = Path("creative_output/stage2_bundle.json")


class Stage2ArtifactRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    logical_path: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    size_bytes: int = Field(ge=0)
    role: Literal["input", "authored", "projection"]


class Stage2Counts(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    scenes: int = Field(ge=1)
    frames: int = Field(ge=1)
    cast_bundles: int = Field(ge=0)
    prop_bundles: int = Field(ge=0)


class Stage2Bundle(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["morpheuswire.stage2_bundle.v1"]
    stage_key: Literal["phase_2_writer"]
    stage_contract_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    run_id: str
    created_at: str
    inputs: dict[str, Stage2ArtifactRef]
    authored: dict[str, Stage2ArtifactRef]
    projections: dict[str, Stage2ArtifactRef]
    counts: Stage2Counts


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _reference(root: Path, path: Path, role: Literal["input", "authored", "projection"]) -> Stage2ArtifactRef:
    resolved = path.resolve()
    logical_path = resolved.relative_to(root.resolve()).as_posix()
    return Stage2ArtifactRef(
        logical_path=logical_path,
        sha256=_sha256(resolved),
        size_bytes=resolved.stat().st_size,
        role=role,
    )


def publish_stage2_bundle(
    project_dir: str | Path,
    *,
    run_id: str,
) -> Stage2Bundle:
    root = Path(project_dir).resolve()
    creative = root / "creative_output"
    paths = {
        "outline": creative / "outline_skeleton.md",
        "manifest": creative / "manifest.md",
        "frame_contracts": creative / "phase2_node_rep_frame_contracts.json",
        "summary": creative / "phase2_node_rep_summary.json",
        "rep_wave": creative / "phase2_node_rep_wave.json",
        "creative_output": creative / "creative_output.md",
    }
    missing = [name for name, path in paths.items() if not path.is_file()]
    if missing:
        raise RuntimeError("Stage 2 cannot publish handoff; missing: " + ", ".join(missing))

    try:
        summary = json.loads(paths["summary"].read_text(encoding="utf-8"))
        contracts = json.loads(paths["frame_contracts"].read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Stage 2 handoff source is invalid: {type(exc).__name__}") from exc

    frame_contracts = contracts.get("frame_contracts")
    if not isinstance(frame_contracts, list) or not frame_contracts:
        raise RuntimeError("Stage 2 frame-contract document contains no frame_contracts")
    scene_paths = sorted(path for path in (creative / "scenes").glob("*.md") if path.is_file())
    if not scene_paths:
        raise RuntimeError("Stage 2 handoff requires at least one scene projection")

    projections = {
        "creative_output": _reference(root, paths["creative_output"], "projection"),
        **{
            f"scene:{path.stem}": _reference(root, path, "projection")
            for path in scene_paths
        },
    }
    bundle = Stage2Bundle(
        schema_version="morpheuswire.stage2_bundle.v1",
        stage_key="phase_2_writer",
        stage_contract_hash=get_stage(2).contract_hash,
        run_id=str(run_id or "local"),
        created_at=datetime.now(timezone.utc).isoformat(),
        inputs={
            "outline": _reference(root, paths["outline"], "input"),
            "manifest": _reference(root, paths["manifest"], "input"),
        },
        authored={
            "frame_contracts": _reference(root, paths["frame_contracts"], "authored"),
            "summary": _reference(root, paths["summary"], "authored"),
            "rep_wave": _reference(root, paths["rep_wave"], "authored"),
        },
        projections=projections,
        counts=Stage2Counts(
            scenes=max(1, int(summary.get("scenes") or len(scene_paths))),
            frames=len(frame_contracts),
            cast_bundles=max(0, int(summary.get("cast_bundles") or 0)),
            prop_bundles=max(0, int(summary.get("prop_bundles") or 0)),
        ),
    )
    destination = root / STAGE2_BUNDLE_REL_PATH
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=str(destination.parent),
        prefix="stage2_bundle_",
        suffix=".tmp",
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(bundle.model_dump_json(indent=2))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, destination)
    except BaseException:
        Path(temporary_name).unlink(missing_ok=True)
        raise
    return bundle


def load_stage2_bundle(project_dir: str | Path) -> Stage2Bundle | None:
    path = Path(project_dir) / STAGE2_BUNDLE_REL_PATH
    if not path.is_file():
        return None
    return Stage2Bundle.model_validate_json(path.read_text(encoding="utf-8"))


def validate_stage2_bundle(project_dir: str | Path) -> list[str]:
    root = Path(project_dir).resolve()
    try:
        bundle = load_stage2_bundle(root)
    except Exception as exc:  # noqa: BLE001
        return [f"stage2 bundle schema invalid: {type(exc).__name__}: {exc}"]
    if bundle is None:
        return [f"missing {STAGE2_BUNDLE_REL_PATH.as_posix()}"]
    issues: list[str] = []
    if bundle.stage_contract_hash != get_stage(2).contract_hash:
        issues.append("stage2 bundle contract hash does not match the running code")
    references = {**bundle.inputs, **bundle.authored, **bundle.projections}
    for name, reference in references.items():
        path = root / reference.logical_path
        try:
            resolved = path.resolve()
            resolved.relative_to(root)
        except (OSError, ValueError):
            issues.append(f"{name}: path escapes project root")
            continue
        if not resolved.is_file():
            issues.append(f"{name}: missing {reference.logical_path}")
            continue
        if resolved.stat().st_size != reference.size_bytes:
            issues.append(f"{name}: size changed after Stage 2 commit")
            continue
        if _sha256(resolved) != reference.sha256:
            issues.append(f"{name}: content hash changed after Stage 2 commit")
    return issues


def resolve_stage2_creative_output(project_dir: str | Path) -> Path:
    root = Path(project_dir).resolve()
    bundle = load_stage2_bundle(root)
    if bundle is None:
        required = str(os.getenv("MORPHEUSWIRE_STAGE_CONTRACTS_REQUIRED") or "").strip() == "1"
        if required:
            raise RuntimeError("Stage 3 requires a committed Stage 2 handoff bundle")
        return root / "creative_output" / "creative_output.md"
    issues = validate_stage2_bundle(root)
    required = str(os.getenv("MORPHEUSWIRE_STAGE_CONTRACTS_REQUIRED") or "").strip() == "1"
    if required:
        from pipeline.kernel.transactional_stage import verify_committed_artifact

        issues.extend(
            verify_committed_artifact(
                root,
                stage_key="phase_2_writer",
                logical_path=STAGE2_BUNDLE_REL_PATH.as_posix(),
                run_id=str(os.getenv("MORPHEUSWIRE_RUN_ID") or "").strip() or None,
            )
        )
    if issues:
        raise RuntimeError("Stage 2 handoff verification failed: " + " | ".join(issues[:8]))
    reference = bundle.projections.get("creative_output")
    if reference is None:
        raise RuntimeError("Stage 2 handoff lacks creative_output projection")
    return root / reference.logical_path


__all__ = [
    "STAGE2_BUNDLE_REL_PATH",
    "Stage2ArtifactRef",
    "Stage2Bundle",
    "load_stage2_bundle",
    "publish_stage2_bundle",
    "resolve_stage2_creative_output",
    "validate_stage2_bundle",
]
