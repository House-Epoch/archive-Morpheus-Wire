"""One-time opt-in migration from legacy Wave-9 video planning.

Existing projects may already have paid video artifacts produced from the old
scene-wide prompt behavior. The clip-local Story Atom contract is materially
better, so this migration intentionally does *not* preserve those renders as
current work:

1. snapshot the Story Atom sandbox;
2. clear only the three fields owned by ``video_prompt_agent``;
3. rerun Wave 9 on the pinned Story Atom vendor and package the result;
4. fail closed and restore the snapshot unless clip packages are provider-ready;
5. mark every existing video and export artifact stale;
6. rewind Morpheus to the paid video stage so normal spend authorization prices
   and regenerates the complete clip set.

The old media files are left on disk/storage as inert history until replacement.
They no longer satisfy readiness because production_state marks them stale.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.file_lock import advisory_path_lock
from core.vendor_pins import STORY_ATOM_PINNED_REF, STORY_SUBMODULE, vendors_root
from pipeline.storyatom.adapter import SubprocessStoryAtomEngine, project_scope, stage_video_complete
from pipeline.storyatom.production_state import load_production_state, save_production_state
from pipeline.storyatom.v15_graph import find_sandbox_dir
from web.workspace_state import mark_pipeline_invalidation, rewind_manifest_phases

VIDEO_PLANNING_CONTRACT = "clip-local-v2"


def _video_records(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    artifacts = state.get("artifacts") if isinstance(state, dict) else None
    if not isinstance(artifacts, dict):
        return {}
    return {
        str(cid): record
        for cid, record in artifacts.items()
        if isinstance(record, dict)
        and (
            bool(str(record.get("video_artifact_id") or "").strip())
            or str(record.get("kind") or "").strip().lower() in {"video", "clip"}
        )
    }


def _stamp_contract_meta(
    project_dir: Path,
    state: dict[str, Any],
    *,
    reason: str,
) -> None:
    meta = state.get("meta")
    if not isinstance(meta, dict):
        meta = {}
        state["meta"] = meta
    meta["video_planning_contract"] = VIDEO_PLANNING_CONTRACT
    meta["video_planning_story_atom_ref"] = STORY_ATOM_PINNED_REF
    meta["video_planning_contract_reason"] = reason
    meta["video_planning_contract_at"] = datetime.now(timezone.utc).isoformat()
    save_production_state(project_dir, state)


def video_plan_update_status(project_dir: Path | str) -> dict[str, Any]:
    """Return whether this project should receive the one-time opt-in banner.

    New projects are stamped before they ever have a completed Wave-9 handoff or
    rendered clip. That makes this genuinely a legacy migration: a project made
    after the new pin cannot render its first good clip and then immediately be
    nagged to "upgrade" it. Existing projects that already have video artifacts
    remain unmarked and receive the explicit opt-in.
    """
    root = Path(project_dir)
    state = load_production_state(root)
    meta = state.get("meta") if isinstance(state.get("meta"), dict) else {}
    current = str(meta.get("video_planning_contract") or "").strip()
    videos = _video_records(state)
    sandbox = find_sandbox_dir(root)
    try:
        scope = project_scope(root)
    except Exception:
        scope = ""

    # Workspace opens throughout onboarding. If this is a fresh Story Atom
    # project with no rendered video and no already-authored provider-ready
    # Wave-9 package, declare it native to the current contract now. Old
    # projects with pre-authored Wave 9 but no media are left unmarked so the
    # old plan is never blessed merely because its render has not happened yet.
    if (
        not current
        and not videos
        and sandbox is not None
        and scope != "comic"
        and not stage_video_complete(root)
    ):
        try:
            _stamp_contract_meta(root, state, reason="native_unrendered_project")
            current = VIDEO_PLANNING_CONTRACT
        except OSError:
            # Read-only replicas can still report status; the writable sidecar
            # will stamp on its next pass.
            pass

    available = bool(
        videos
        and sandbox is not None
        and scope != "comic"
        and current != VIDEO_PLANNING_CONTRACT
    )
    return {
        "available": available,
        "contract": VIDEO_PLANNING_CONTRACT,
        "currentContract": current or None,
        "existingVideoCount": len(videos),
        "storyAtomRef": STORY_ATOM_PINNED_REF,
        "summary": (
            f"A newer clip-local video planner is available. Updating will re-author Wave 9 "
            f"and regenerate all {len(videos)} existing video clip"
            f"{'s' if len(videos) != 1 else ''} at normal video-generation cost."
            if available
            else ""
        ),
    }


def _reset_wave9_fields(sandbox: Path) -> int:
    """Clear only video_prompt_agent-owned fields through the vendor process.

    Morpheus intentionally does not import the vendored package in-process. The
    helper executes inside the pinned Story Atom tree and uses Story Atom's own
    Store mutation API, preserving its version/lock semantics.
    """
    vendor = vendors_root() / STORY_SUBMODULE
    if not (vendor / "storyatom" / "__init__.py").is_file():
        raise RuntimeError(f"Story Atom vendor unavailable at {vendor}")

    project_id = sandbox.name
    script = r'''
import json, os
from pathlib import Path
from storyatom.store.db import Store

sandbox = Path(os.environ["MW_VIDEO_MIGRATION_SANDBOX"])
project_id = os.environ["MW_VIDEO_MIGRATION_PROJECT"]
changed = 0
with Store.open(sandbox, project_id) as store:
    for node in list(store.nodes(prefix="video_")):
        fields = node.fields or {}
        owned = ("video_prompt", "video_extension_prompts", "video_prompt_plan")
        if not any(name in fields and fields.get(name) not in (None, [], "") for name in owned):
            continue
        scope = node.scope
        store.patch_field(node.cid, "video_prompt", None,
                          author="agent:video_plan_migration", run="clip-local-v2", scope=scope)
        store.patch_field(node.cid, "video_extension_prompts", [],
                          author="agent:video_plan_migration", run="clip-local-v2", scope=scope)
        store.patch_field(node.cid, "video_prompt_plan", None,
                          author="agent:video_plan_migration", run="clip-local-v2", scope=scope)
        changed += 1
print(json.dumps({"changed": changed}))
'''
    env = dict(os.environ)
    env["MW_VIDEO_MIGRATION_SANDBOX"] = str(sandbox.resolve())
    env["MW_VIDEO_MIGRATION_PROJECT"] = project_id
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(vendor),
        env=env,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "vendor reset failed").strip()[-2000:]
        raise RuntimeError(f"Story Atom Wave-9 reset failed: {detail}")
    try:
        payload = json.loads((proc.stdout or "{}").strip().splitlines()[-1])
        return int(payload.get("changed") or 0)
    except (ValueError, json.JSONDecodeError, IndexError):
        return 0


def _restore_sandbox(sandbox: Path, backup: Path) -> None:
    if sandbox.exists():
        shutil.rmtree(sandbox)
    shutil.copytree(backup, sandbox)


def _invalidate_all_video_outputs(project_dir: Path) -> tuple[int, int]:
    """Make every prior clip/export non-current while retaining artifact ids."""
    state = load_production_state(project_dir)
    artifacts = state.get("artifacts")
    if not isinstance(artifacts, dict):
        artifacts = {}
        state["artifacts"] = artifacts

    stale_at = datetime.now(timezone.utc).isoformat()
    videos = 0
    exports = 0
    for cid, record in artifacts.items():
        if not isinstance(record, dict):
            continue
        is_video = bool(str(record.get("video_artifact_id") or "").strip()) or str(
            record.get("kind") or ""
        ).strip().lower() in {"video", "clip"}
        is_export = str(cid).startswith("export_") or str(record.get("kind") or "").strip().lower() == "export"
        if not (is_video or is_export):
            continue
        record["status"] = "stale"
        record["stale_reason"] = "video_planning_contract_upgrade"
        record["stale_at"] = stale_at
        record["video_planning_contract"] = VIDEO_PLANNING_CONTRACT
        if is_video:
            videos += 1
        if is_export:
            exports += 1

    meta = state.get("meta")
    if not isinstance(meta, dict):
        meta = {}
        state["meta"] = meta
    meta["video_planning_contract"] = VIDEO_PLANNING_CONTRACT
    meta["video_planning_updated_at"] = stale_at
    meta["video_planning_story_atom_ref"] = STORY_ATOM_PINNED_REF
    meta["video_planning_forced_full_regeneration"] = True
    save_production_state(project_dir, state)

    reason = "video_planning_contract_upgrade"
    # Preserve timeline approval: the user already approved the edit/cut and is
    # opting specifically into a new video plan. Clear only downstream video
    # approval, then return phase 6 to ready so normal paid generation runs.
    mark_pipeline_invalidation(
        project_dir,
        6,
        reason,
        source="video_plan_update",
        subject_type="video_plan",
        subject_id=VIDEO_PLANNING_CONTRACT,
        clear_approvals=("videoApprovedAt",),
    )
    rewind_manifest_phases(project_dir, 6, reason, source="video_plan_update")
    return videos, exports


def apply_video_plan_update(project_dir: Path | str) -> dict[str, Any]:
    """Run the one-time Wave-9 replacement and force a full paid video rerender."""
    root = Path(project_dir)
    status = video_plan_update_status(root)
    if not status.get("available"):
        return {
            "applied": False,
            "kind": "video_plan_update",
            "reason": "not_eligible_or_already_updated",
            **status,
        }

    sandbox = find_sandbox_dir(root)
    if sandbox is None:
        return {"applied": False, "kind": "video_plan_update", "reason": "story_atom_missing"}

    lock_path = root / "logs" / "video_plan_update.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with advisory_path_lock(lock_path):
        # Recheck inside the lock so double-clicks are idempotent.
        status = video_plan_update_status(root)
        if not status.get("available"):
            return {
                "applied": False,
                "kind": "video_plan_update",
                "reason": "already_updated",
                **status,
            }

        with tempfile.TemporaryDirectory(prefix="morpheus-video-plan-") as tmp:
            backup = Path(tmp) / "sandbox"
            shutil.copytree(sandbox, backup)
            try:
                cleared = _reset_wave9_fields(sandbox)
                engine = SubprocessStoryAtomEngine()
                result = engine.run_waves(
                    sandbox_root=sandbox.parent,
                    project_id=sandbox.name,
                    waves=("9",),
                )
                if not result.ok:
                    raise RuntimeError(
                        f"Story Atom Wave 9 failed ({result.returncode}): {result.stderr_tail or result.stdout_tail}"
                    )
                packaged = engine.package(sandbox_root=sandbox.parent, project_id=sandbox.name)
                if not packaged.ok:
                    raise RuntimeError(
                        f"Story Atom package failed ({packaged.returncode}): {packaged.stderr_tail or packaged.stdout_tail}"
                    )
                if not stage_video_complete(root):
                    raise RuntimeError("new Wave-9 handoff is not provider-ready")
            except Exception as exc:
                _restore_sandbox(sandbox, backup)
                return {
                    "applied": False,
                    "kind": "video_plan_update",
                    "reason": "wave9_validation_failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "restored": True,
                }

        stale_videos, stale_exports = _invalidate_all_video_outputs(root)
        persist_paths = [
            "graph/production_state.json",
            "logs/ui_workspace_state.json",
            "project_manifest.json",
        ]
        sandbox_rel = sandbox.relative_to(root).as_posix()
        for rel in (
            "store.db",
            "graph/project_graph.json",
            "graph/generation_packages.json",
        ):
            path = sandbox / rel
            if path.is_file():
                persist_paths.append(f"{sandbox_rel}/{rel}")
        try:
            for path in sorted((sandbox / "graph").glob("generation_packages*.json")):
                rel = path.relative_to(root).as_posix()
                if rel not in persist_paths:
                    persist_paths.append(rel)
        except OSError:
            pass

        return {
            "applied": True,
            "kind": "video_plan_update",
            "contract": VIDEO_PLANNING_CONTRACT,
            "storyAtomRef": STORY_ATOM_PINNED_REF,
            "wave9LeavesCleared": cleared,
            "videosInvalidated": stale_videos,
            "exportsInvalidated": stale_exports,
            "forceFullRegeneration": True,
            "rebill": True,
            "persistPaths": persist_paths,
            "summary": (
                f"Updated video planning to {VIDEO_PLANNING_CONTRACT}; "
                f"{stale_videos} prior video outputs are stale and will be regenerated at normal cost."
            ),
        }


__all__ = [
    "VIDEO_PLANNING_CONTRACT",
    "apply_video_plan_update",
    "video_plan_update_status",
]
