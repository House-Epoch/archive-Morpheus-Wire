"""One-time opt-in migration from legacy Wave-9 video planning.

The operator action is intentionally cheap and queue-native: it arms a migration,
marks every old video/export stale, and rewinds phase 6. The existing
``video_generation`` worker then performs the expensive work in its normal
Story Atom Stage-5 child before media rendering:

1. clear only the three fields owned by ``video_prompt_agent``;
2. remove the old generation-package projection so readiness cannot see it;
3. rerun Wave 9 with the currently pinned Story Atom/model;
4. package and validate the new clip-local handoff;
5. stamp the migration complete;
6. continue into the ordinary paid clip renderer, whose spend plan now sees
   every old clip as stale and therefore prices/regenerates the full set.

Old media files remain as inert history until replacements land. They cannot
satisfy readiness because their production rows are stale.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.file_lock import advisory_path_lock
from core.vendor_pins import STORY_ATOM_PINNED_REF, STORY_SUBMODULE, vendors_root
from pipeline.storyatom.adapter import project_scope, stage_video_complete
from pipeline.storyatom.production_state import load_production_state, save_production_state
from pipeline.storyatom.v15_graph import find_sandbox_dir
from web.workspace_state import mark_pipeline_invalidation, rewind_manifest_phases

VIDEO_PLANNING_CONTRACT = "clip-local-v2"
_MIGRATION_REASON = "video_planning_contract_upgrade"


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


def _meta(state: dict[str, Any]) -> dict[str, Any]:
    meta = state.get("meta")
    if not isinstance(meta, dict):
        meta = {}
        state["meta"] = meta
    return meta


def ensure_native_video_planning_contract(project_dir: Path | str) -> bool:
    """Stamp a new unrendered project on a write path, never on GET.

    New projects are encountered by workspace reads before they have a paid
    clip. They must be blessed before their first render so they cannot later
    look like a pre-existing rendered project. A GET staleness probe must not
    be that write.
    """
    root = Path(project_dir)
    state = load_production_state(root)
    meta = _meta(state)
    current = str(meta.get("video_planning_contract") or "").strip()
    requested = str(meta.get("video_planning_migration_requested") or "").strip()
    videos = _video_records(state)
    sandbox = find_sandbox_dir(root)
    try:
        scope = project_scope(root)
    except Exception:
        scope = ""
    if (
        current
        or requested
        or videos
        or sandbox is None
        or scope == "comic"
        or stage_video_complete(root)
    ):
        return False
    meta["video_planning_contract"] = VIDEO_PLANNING_CONTRACT
    meta["video_planning_story_atom_ref"] = STORY_ATOM_PINNED_REF
    meta["video_planning_contract_reason"] = "native_unrendered_project"
    meta["video_planning_contract_at"] = datetime.now(timezone.utc).isoformat()
    save_production_state(root, state)
    return True


def video_plan_update_status(project_dir: Path | str) -> dict[str, Any]:
    """Return whether this legacy rendered project should receive the opt-in.

    Read-only. Native unrendered projects are stamped by
    :func:`ensure_native_video_planning_contract` on a write path.
    """
    root = Path(project_dir)
    state = load_production_state(root)
    meta = _meta(state)
    current = str(meta.get("video_planning_contract") or "").strip()
    requested = str(meta.get("video_planning_migration_requested") or "").strip()
    videos = _video_records(state)
    sandbox = find_sandbox_dir(root)
    try:
        scope = project_scope(root)
    except Exception:
        scope = ""

    available = bool(
        videos
        and sandbox is not None
        and scope != "comic"
        and current != VIDEO_PLANNING_CONTRACT
        and requested != VIDEO_PLANNING_CONTRACT
    )
    return {
        "available": available,
        "inProgress": requested == VIDEO_PLANNING_CONTRACT,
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
    """Clear video-agent fields and remove the obsolete package projection."""
    vendor = vendors_root() / STORY_SUBMODULE
    if not (vendor / "storyatom" / "__init__.py").is_file():
        raise RuntimeError(f"Story Atom vendor unavailable at {vendor}")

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
    env["MW_VIDEO_MIGRATION_PROJECT"] = sandbox.name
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

    # ``stage_video_complete`` reads generation_packages*.json. Leaving the old
    # provider-ready handoff beside the freshly-cleared Store makes Stage 5
    # conclude that Wave 9 is already complete and skip the very migration the
    # operator requested. The package is a projection, not canonical truth, so
    # delete it and let the post-Wave-9 package command rebuild it.
    graph_dir = sandbox / "graph"
    try:
        for path in graph_dir.glob("generation_packages*.json"):
            path.unlink(missing_ok=True)
    except OSError as exc:
        raise RuntimeError(f"could not invalidate old generation package: {exc}") from exc

    try:
        payload = json.loads((proc.stdout or "{}").strip().splitlines()[-1])
        return int(payload.get("changed") or 0)
    except (ValueError, json.JSONDecodeError, IndexError):
        return 0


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
        record["stale_reason"] = _MIGRATION_REASON
        record["stale_at"] = stale_at
        if is_video:
            videos += 1
        if is_export:
            exports += 1

    meta = _meta(state)
    meta["video_planning_migration_requested"] = VIDEO_PLANNING_CONTRACT
    meta["video_planning_migration_requested_at"] = stale_at
    meta["video_planning_story_atom_ref"] = STORY_ATOM_PINNED_REF
    meta["video_planning_forced_full_regeneration"] = True
    save_production_state(project_dir, state)

    # Timeline approval is intentionally preserved. The operator is not changing
    # the edit; they are replacing the video plan and every generated take.
    mark_pipeline_invalidation(
        project_dir,
        6,
        _MIGRATION_REASON,
        source="video_plan_update",
        subject_type="video_plan",
        subject_id=VIDEO_PLANNING_CONTRACT,
        clear_approvals=("videoApprovedAt",),
    )
    rewind_manifest_phases(project_dir, 6, _MIGRATION_REASON, source="video_plan_update")
    return videos, exports


def apply_video_plan_update(project_dir: Path | str) -> dict[str, Any]:
    """Arm the one-time worker migration and force a full paid video rerender.

    No LLM/provider work occurs in this HTTP-triggered path. The normal phase-6
    queue owns that work, including retries, progress, spend authorization and
    failure visibility.
    """
    root = Path(project_dir)
    lock_target = root / "logs" / "video_plan_update"
    with advisory_path_lock(lock_target):
        status = video_plan_update_status(root)
        if not status.get("available"):
            return {
                "applied": False,
                "kind": "video_plan_update",
                "reason": "already_updated_or_in_progress",
                **status,
            }
        stale_videos, stale_exports = _invalidate_all_video_outputs(root)

    return {
        "applied": True,
        "kind": "video_plan_update",
        "contract": VIDEO_PLANNING_CONTRACT,
        "storyAtomRef": STORY_ATOM_PINNED_REF,
        "videosInvalidated": stale_videos,
        "exportsInvalidated": stale_exports,
        "forceFullRegeneration": True,
        "rebill": True,
        "queuedByPipeline": True,
        "persistPaths": [
            "graph/production_state.json",
            "logs/ui_workspace_state.json",
            "project_manifest.json",
        ],
        "summary": (
            f"Video-plan update armed. All {stale_videos} prior video outputs are stale; "
            "the normal video_generation worker will rerun Wave 9 and regenerate the full set at normal cost."
        ),
    }


def prepare_video_plan_update_for_worker(project_dir: Path | str) -> int:
    """Reset Wave 9 at the start of video_generation when migration is armed."""
    root = Path(project_dir)
    state = load_production_state(root)
    meta = _meta(state)
    if str(meta.get("video_planning_migration_requested") or "") != VIDEO_PLANNING_CONTRACT:
        return 0
    sandbox = find_sandbox_dir(root)
    if sandbox is None:
        raise RuntimeError("video-plan migration is armed but Story Atom sandbox is missing")
    changed = _reset_wave9_fields(sandbox)
    meta["video_planning_wave9_reset_at"] = datetime.now(timezone.utc).isoformat()
    meta["video_planning_wave9_reset_count"] = changed
    save_production_state(root, state)
    return changed


def complete_video_plan_update_for_worker(project_dir: Path | str) -> bool:
    """Stamp the new contract only after Wave 9 packages provider-ready clips."""
    root = Path(project_dir)
    state = load_production_state(root)
    meta = _meta(state)
    if str(meta.get("video_planning_migration_requested") or "") != VIDEO_PLANNING_CONTRACT:
        return False
    if not stage_video_complete(root):
        return False
    meta["video_planning_contract"] = VIDEO_PLANNING_CONTRACT
    meta["video_planning_contract_at"] = datetime.now(timezone.utc).isoformat()
    meta["video_planning_contract_reason"] = _MIGRATION_REASON
    meta["video_planning_story_atom_ref"] = STORY_ATOM_PINNED_REF
    meta.pop("video_planning_migration_requested", None)
    meta.pop("video_planning_migration_requested_at", None)
    save_production_state(root, state)
    return True


__all__ = [
    "VIDEO_PLANNING_CONTRACT",
    "apply_video_plan_update",
    "complete_video_plan_update_for_worker",
    "ensure_native_video_planning_contract",
    "prepare_video_plan_update_for_worker",
    "video_plan_update_status",
]
