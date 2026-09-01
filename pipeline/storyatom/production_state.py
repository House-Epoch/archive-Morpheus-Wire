"""Morpheus production state keyed by Story Atom cids.

Story Atom owns the authored graph (who, what, where, the picture unit, the
packaged prompts). Morpheus owns render artifacts, status, and style choice —
things SA never mints per cast member or frame as a file path.

This file is the home for that production half once ``narrative_graph.v5.json``
is no longer the authoring target. Every key is a Story Atom ``cid``
(``frame_…``, ``panel_…``, ``cast_…``, ``video_…``, …). Nothing here re-authors
story.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.file_lock import advisory_path_lock
from core.windows_path import path_for_io

LOGGER = logging.getLogger(__name__)

SCHEMA = "morpheus.production_state/v1"
REL_PATH = Path("graph") / "production_state.json"


def _replace_state_file(source: str, destination: Path) -> None:
    """Atomically promote state, tolerating brief Windows reader locks."""
    attempts = 20 if os.name == "nt" else 1
    for attempt in range(attempts):
        try:
            os.replace(os.fspath(path_for_io(source)), os.fspath(path_for_io(destination)))
            return
        except PermissionError:
            if attempt + 1 >= attempts:
                raise
            time.sleep(0.05 * (attempt + 1))


def _row_updated_at(row: dict[str, Any] | None) -> datetime | None:
    raw = str((row or {}).get("updated_at") or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def production_state_path(project_dir: Path | str) -> Path:
    return Path(project_dir) / REL_PATH


def empty_state() -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "revision": 0,
        "media_style": "",
        "media_style_prefix": "",
        "artifacts": {},
        "meta": {},
    }


def _normalized_state(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return empty_state()
    state = empty_state()
    revision = payload.get("revision")
    if isinstance(revision, int) and not isinstance(revision, bool) and revision >= 0:
        state["revision"] = revision
    state["media_style"] = str(payload.get("media_style") or "").strip()
    state["media_style_prefix"] = str(payload.get("media_style_prefix") or "").strip()
    artifacts = payload.get("artifacts")
    if isinstance(artifacts, dict):
        state["artifacts"] = {
            str(k): dict(v) if isinstance(v, dict) else {"value": v}
            for k, v in artifacts.items()
            if str(k).strip()
        }
    meta = payload.get("meta")
    if isinstance(meta, dict):
        state["meta"] = dict(meta)
    return state


def _load_state_file(path: Path) -> dict[str, Any] | None:
    io_path = path_for_io(path)
    if not io_path.is_file():
        return None
    try:
        payload = json.loads(io_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        LOGGER.warning(
            "production_state_unreadable path=%s error=%s: %s",
            path,
            type(exc).__name__,
            exc,
        )
        return None
    return _normalized_state(payload)


def _first_artifact(value: Any) -> str:
    for item in value or []:
        text = str(item or "").strip()
        if text:
            return text
    return ""


def _artifact_fields(
    *,
    kind: str,
    artifact: str,
    status: Any = "",
    storage_object_path: Any = "",
    storage_bucket: Any = "",
    style: str = "",
    style_prefix: str = "",
    video: bool = False,
    **extra: Any,
) -> dict[str, Any]:
    status_text = str(status or "").strip() or ("complete" if artifact else "pending")
    fields: dict[str, Any] = {
        "kind": kind,
        "status": status_text,
        "storage_object_path": str(storage_object_path or artifact or "").strip(),
        "storage_bucket": str(storage_bucket or "").strip(),
        "media_style": style,
        "media_style_prefix": style_prefix,
    }
    fields["video_artifact_id" if video else "image_artifact_id"] = artifact
    fields.update({key: value for key, value in extra.items() if value is not None})
    return fields


def derive_production_state_from_v5(graph: dict[str, Any]) -> dict[str, Any]:
    """Extract Morpheus-owned render facts from one retired v5 payload.

    This is a migration reader, not a workspace projection. It copies paths,
    statuses, storage pointers, and style while leaving authored prose and
    relationships in Story Atom.
    """
    state = empty_state()
    if not isinstance(graph, dict) or int(graph.get("schema_version") or 0) != 5:
        return state

    project = graph.get("project") if isinstance(graph.get("project"), dict) else {}
    style = str(project.get("media_style") or "").strip()
    style_prefix = str(project.get("media_style_prefix") or "").strip()
    state["media_style"] = style
    state["media_style_prefix"] = style_prefix

    def _stamp(cid: Any, **fields: Any) -> None:
        key = str(cid or "").strip()
        if not key:
            return
        existing = get_artifact(state, key)
        merged = {
            name: value
            for name, value in fields.items()
            if value not in (None, "")
        }
        # Specific age/state rows are visited before denormalized cast mirrors.
        # Never let a mirror's base composite replace a state image.
        for name, value in existing.items():
            if value not in (None, "", [], {}):
                merged[name] = value
        stamp_artifact(state, key, **merged)

    for age in graph.get("ages") or []:
        if not isinstance(age, dict):
            continue
        age_cid = str(age.get("source_age_id") or age.get("age_id") or "").strip()
        artifact = _first_artifact(age.get("reference_artifact_ids"))
        _stamp(
            age_cid,
            **_artifact_fields(
                kind="cast_age",
                artifact=artifact,
                status=age.get("status"),
                storage_object_path=age.get("storage_object_path"),
                storage_bucket=age.get("storage_bucket"),
                style=style,
                style_prefix=style_prefix,
                translated_v5_id=str(age.get("age_id") or "").strip(),
                cast_id=str(age.get("cast_id") or "").strip(),
            ),
        )
        for item in age.get("states") or []:
            if not isinstance(item, dict):
                continue
            state_cid = str(item.get("state_id") or "").strip()
            state_artifact = _first_artifact(item.get("reference_artifact_ids"))
            _stamp(
                state_cid,
                **_artifact_fields(
                    kind="cast_state",
                    artifact=state_artifact,
                    status=item.get("status"),
                    storage_object_path=item.get("storage_object_path"),
                    storage_bucket=item.get("storage_bucket"),
                    style=style,
                    style_prefix=style_prefix,
                    cast_id=str(age.get("cast_id") or "").strip(),
                    age_id=age_cid,
                ),
            )

    for cast in graph.get("cast") or []:
        if not isinstance(cast, dict):
            continue
        cast_cid = str(cast.get("cast_id") or "").strip()
        artifact = str(
            cast.get("base_reference_artifact_id")
            or cast.get("uploaded_base_identity")
            or ""
        ).strip()
        if not artifact:
            for item in cast.get("states") or []:
                if isinstance(item, dict):
                    artifact = _first_artifact(item.get("reference_artifact_ids"))
                    if artifact:
                        break
        if not artifact:
            for age in graph.get("ages") or []:
                if not isinstance(age, dict) or str(age.get("cast_id") or "") != cast_cid:
                    continue
                artifact = _first_artifact(age.get("reference_artifact_ids"))
                if artifact:
                    break
        _stamp(
            cast_cid,
            **_artifact_fields(
                kind="cast",
                artifact=artifact,
                status=cast.get("composite_status") or cast.get("status"),
                storage_object_path=cast.get("storage_object_path"),
                storage_bucket=cast.get("storage_bucket"),
                style=style,
                style_prefix=style_prefix,
            ),
        )
        for item in cast.get("states") or []:
            if not isinstance(item, dict):
                continue
            _stamp(
                item.get("state_id"),
                **_artifact_fields(
                    kind="cast_state",
                    artifact=_first_artifact(item.get("reference_artifact_ids")),
                    status=item.get("status"),
                    storage_object_path=item.get("storage_object_path"),
                    storage_bucket=item.get("storage_bucket"),
                    style=style,
                    style_prefix=style_prefix,
                    cast_id=cast_cid,
                    age_id=str(item.get("age_id") or "").strip(),
                ),
            )

    for collection in ("locations", "sublocations"):
        for location in graph.get(collection) or []:
            if not isinstance(location, dict):
                continue
            cid = str(location.get("location_id") or "").strip()
            spatial = (
                location.get("spatial")
                if isinstance(location.get("spatial"), dict)
                else {}
            )
            grid_artifacts = [
                str(item).strip()
                for item in spatial.get("grid_artifact_ids") or []
                if str(item or "").strip()
            ]
            direction_variants: dict[str, dict[str, Any]] = {}
            view_assets: list[str] = []
            for view in location.get("camera_views") or []:
                if not isinstance(view, dict):
                    continue
                rel = str(view.get("asset_path") or "").strip()
                if not rel:
                    continue
                view_assets.append(rel)
                stem = Path(rel).stem
                prefix = f"{cid}_"
                if stem.startswith(prefix):
                    cell = stem[len(prefix) :]
                    if cell and cell not in {"grid", "primary", "ref"}:
                        direction_variants.setdefault(cell, {"media_path": rel})
            artifact = str(location.get("uploaded_base_identity") or "").strip()
            if not artifact:
                artifact = (grid_artifacts or view_assets or [""])[0]
            _stamp(
                cid,
                **_artifact_fields(
                    kind="location",
                    artifact=artifact,
                    status=location.get("image_status") or location.get("status"),
                    storage_object_path=location.get("storage_object_path"),
                    storage_bucket=location.get("storage_bucket"),
                    style=style,
                    style_prefix=style_prefix,
                    grid_artifact_ids=grid_artifacts,
                    direction_variants=direction_variants,
                    camera_views=[
                        dict(item)
                        for item in location.get("camera_views") or []
                        if isinstance(item, dict)
                    ],
                ),
            )

    for prop in graph.get("props") or []:
        if not isinstance(prop, dict):
            continue
        prop_cid = str(prop.get("prop_id") or "").strip()
        artifact = str(
            prop.get("base_reference_artifact_id")
            or prop.get("uploaded_base_identity")
            or ""
        ).strip()
        if not artifact:
            for item in prop.get("states") or []:
                if isinstance(item, dict):
                    artifact = _first_artifact(item.get("reference_artifact_ids"))
                    if artifact:
                        break
        _stamp(
            prop_cid,
            **_artifact_fields(
                kind="prop",
                artifact=artifact,
                status=prop.get("image_status") or prop.get("status"),
                storage_object_path=prop.get("storage_object_path"),
                storage_bucket=prop.get("storage_bucket"),
                style=style,
                style_prefix=style_prefix,
            ),
        )
        for item in prop.get("states") or []:
            if not isinstance(item, dict):
                continue
            _stamp(
                item.get("state_id"),
                **_artifact_fields(
                    kind="prop_state",
                    artifact=_first_artifact(item.get("reference_artifact_ids")),
                    status=item.get("status"),
                    storage_object_path=item.get("storage_object_path"),
                    storage_bucket=item.get("storage_bucket"),
                    style=style,
                    style_prefix=style_prefix,
                    prop_id=prop_cid,
                ),
            )

    for frame in graph.get("frames") or []:
        if not isinstance(frame, dict):
            continue
        artifact = str(frame.get("image_artifact_id") or "").strip()
        _stamp(
            frame.get("frame_id"),
            **_artifact_fields(
                kind="image",
                artifact=artifact,
                status=frame.get("render_status") or frame.get("status"),
                storage_object_path=frame.get("storage_object_path"),
                storage_bucket=frame.get("storage_bucket"),
                style=style,
                style_prefix=style_prefix,
                frame_qc=(
                    dict(frame["frame_qc"])
                    if isinstance(frame.get("frame_qc"), dict)
                    else {}
                ),
            ),
        )

    for clip in graph.get("video_clips") or []:
        if not isinstance(clip, dict):
            continue
        frame_cid = str(clip.get("hero_frame_id") or "").strip()
        artifact = str(clip.get("video_artifact_id") or "").strip()
        _stamp(
            f"video_{frame_cid}" if frame_cid else "",
            **_artifact_fields(
                kind="video",
                artifact=artifact,
                status=clip.get("status"),
                storage_object_path=(
                    clip.get("storage_object_path")
                    or clip.get("video_storage_object_path")
                ),
                storage_bucket=(
                    clip.get("storage_bucket")
                    or clip.get("video_storage_bucket")
                ),
                style=style,
                style_prefix=style_prefix,
                video=True,
                picture_cid=frame_cid,
            ),
        )

    for page in graph.get("pages") or []:
        if not isinstance(page, dict):
            continue
        artifact = str(
            page.get("media_artifact_id")
            or page.get("image_artifact_id")
            or ""
        ).strip()
        _stamp(
            page.get("page_id"),
            **_artifact_fields(
                kind="comic_page",
                artifact=artifact,
                status=page.get("render_status") or page.get("status"),
                storage_object_path=page.get("storage_object_path"),
                storage_bucket=page.get("storage_bucket"),
                style=style,
                style_prefix=style_prefix,
            ),
        )

    state["meta"] = {
        "backfilled_from": "graph/narrative_graph.v5.json",
        "artifact_count": len(state["artifacts"]),
    }
    return state


def backfill_production_state_from_v5(
    project_dir: Path | str,
    *,
    write: bool = True,
) -> dict[str, Any]:
    """Create production state once for a project that still has graph-v5."""
    root = Path(project_dir)
    existing = _load_state_file(production_state_path(root))
    if existing is not None:
        return existing
    graph_path = root / "graph" / "narrative_graph.v5.json"
    if not graph_path.is_file():
        return empty_state()
    try:
        graph = json.loads(graph_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        LOGGER.warning(
            "production_state_backfill_graph_unreadable path=%s error=%s: %s",
            graph_path,
            type(exc).__name__,
            exc,
        )
        return empty_state()
    state = derive_production_state_from_v5(graph)
    if write and state.get("artifacts"):
        try:
            save_production_state(root, state)
        except OSError as exc:
            # A read-only replica can still serve the derived state for this
            # request. The asset overlay will retry the durable write later.
            LOGGER.warning(
                "production_state_backfill_write_failed path=%s error=%s",
                root,
                exc,
            )
    return state


def load_production_state(project_dir: Path | str) -> dict[str, Any]:
    root = Path(project_dir)
    state = _load_state_file(production_state_path(root))
    if state is not None:
        if reconcile_dialogue_audits(root, state):
            try:
                save_production_state(root, state)
                state = _load_state_file(production_state_path(root)) or state
            except OSError as exc:
                LOGGER.warning(
                    "production_state_dialogue_reconcile_write_failed path=%s error=%s",
                    root,
                    exc,
                )
            try:
                from persistence.runtime import schedule_graph_snapshot_sync

                schedule_graph_snapshot_sync(root, reason="dialogue_audit_reconcile")
            except Exception:  # noqa: BLE001 - reconciliation remains valid locally
                LOGGER.warning(
                    "production_state_dialogue_reconcile_sync_schedule_failed path=%s",
                    root,
                    exc_info=True,
                )
        return state
    # Story Atom projects start with an empty Morpheus overlay. Never seed
    # their live production state from the retired translated graph merely
    # because a migration-era v5 file still happens to be on disk.
    from pipeline.storyatom.v15_graph import find_sandbox_dir

    if find_sandbox_dir(root) is not None:
        return empty_state()
    # Reads may run on a read-only web replica. Derive in memory here; the
    # asset-index overlay owns the one-time legacy backfill and Storage sync.
    return backfill_production_state_from_v5(root, write=False)


_DIALOGUE_REVIEW_STATUSES = {
    "dialogue_incomplete",
    "dialogue_unverified",
    "dialogue_check_failed",
    "complete_with_dialogue_verification_warning",
}

_LOCKED_REFERENCE_STATUSES = {
    "user_uploaded",
    "user-upload",
    "uploaded",
    "ui_upload",
    "user_upload",
    "agent_locked",
}


def reconcile_dialogue_audits(project_dir: Path | str, state: dict[str, Any]) -> bool:
    """Reconcile canonical clip status from transcript-extension evidence.

    Older runs stored the Whisper audit and extension artifacts but stamped the
    original two-second head ``complete`` even when the final audit row said
    ``is_green=false``. The audit is authoritative evidence about the spoken
    performance; a successful ffmpeg/provider command is not. Native runs now
    stamp this directly, while this adoption path repairs existing projects.
    """
    root = Path(project_dir)
    audit_dir = root / "video" / "clips" / "transcripts"
    artifacts = state.get("artifacts")
    if not audit_dir.is_dir() or not isinstance(artifacts, dict):
        return False

    changed = False
    for audit_path in audit_dir.glob("*_dialogue_extension.json"):
        try:
            rows = json.loads(audit_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if not isinstance(rows, list) or not rows:
            continue
        last = rows[-1] if isinstance(rows[-1], dict) else {}
        completion = last.get("completion") if isinstance(last.get("completion"), dict) else {}
        transcript_failed = bool(last.get("transcription_failed"))
        is_green = bool(completion.get("is_green"))
        # The audit is evidence about the spoken performance, and it is
        # advisory (docs/Architecture/PIPELINE_RELIABILITY.md rule 2): a
        # non-green audit keeps the durable clip delivered and attaches the
        # verdict as a warning instead of parking the clip in a review state
        # that held the whole project at generating_video.
        if transcript_failed:
            status = "complete_with_dialogue_verification_warning"
            dialogue_status = "dialogue_unverified"
            detail = "transcription_failed"
        elif is_green:
            status = "complete"
            dialogue_status = "complete"
            detail = str(completion.get("status") or "green")
        else:
            status = "complete_with_dialogue_verification_warning"
            dialogue_status = "dialogue_incomplete"
            detail = (
                "no_transcript_progress"
                if last.get("no_progress")
                else str(completion.get("status") or "needs_extension")
            )

        frame_id = audit_path.name.removesuffix("_dialogue_extension.json")
        canonical = f"video/clips/{frame_id}.mp4"
        audit_rel = audit_path.relative_to(root).as_posix()
        for cid, original in list(artifacts.items()):
            if not isinstance(original, dict):
                continue
            rel = Path(str(original.get("video_artifact_id") or "")).as_posix().lstrip("./")
            if rel != canonical:
                continue
            # A green historical audit only clears a dialogue review state; it
            # must not revive an independently stale/invalidated artifact.
            current_status = str(original.get("status") or "").strip().lower()
            if status == "complete" and current_status not in _DIALOGUE_REVIEW_STATUSES:
                continue
            row = dict(original)
            row.update(
                {
                    "status": status,
                    "dialogue_status": dialogue_status,
                    "dialogue_verified": is_green,
                    "dialogue_detail": detail,
                    "dialogue_audit_path": audit_rel,
                    "dialogue_segments": max(len(rows) - 1, 0),
                }
            )
            if row != original:
                artifacts[str(cid)] = row
                changed = True
    return changed


def save_production_state(project_dir: Path | str, state: dict[str, Any]) -> Path:
    path = production_state_path(project_dir)
    io_path = path_for_io(path)
    io_path.parent.mkdir(parents=True, exist_ok=True)
    with advisory_path_lock(path):
        incoming = _normalized_state(state)
        disk = _load_state_file(path) or empty_state()

        # A render worker and the asset-index overlay can both hold a stale copy
        # for minutes. Re-read immediately before every checkpoint and union the
        # durable rows with the live rows so the later writer cannot erase an
        # artifact it never observed. Live fields win for the cid it is saving;
        # disk-only cids and fields survive. The OS lock extends this guarantee
        # across processes and separate sync invocations.
        merged_artifacts = {
            str(cid): dict(row)
            for cid, row in (disk.get("artifacts") or {}).items()
            if isinstance(row, dict)
        }
        for cid, row in (incoming.get("artifacts") or {}).items():
            disk_row = dict(merged_artifacts.get(str(cid)) or {})
            incoming_row = dict(row) if isinstance(row, dict) else {}
            disk_updated = _row_updated_at(disk_row)
            incoming_updated = _row_updated_at(incoming_row)
            disk_wins = bool(
                disk_updated
                and (incoming_updated is None or disk_updated > incoming_updated)
            )
            merged = dict(incoming_row if disk_wins else disk_row)
            if isinstance(row, dict):
                merged.update(disk_row if disk_wins else incoming_row)
                if not disk_wins and _occupancy_explicitly_cleared(row):
                    # Keep empty occupancy keys. Hydrate unions remote then
                    # local; a missing key lets the remote path come back.
                    for name in _OCCUPANCY_FIELDS:
                        merged[name] = ""
                    merged["storage_objects"] = {}
                    merged["status"] = "pending"
            merged_artifacts[str(cid)] = merged

        payload = dict(incoming)
        payload["revision"] = max(
            int(disk.get("revision") or 0),
            int(incoming.get("revision") or 0),
        ) + 1
        payload["artifacts"] = merged_artifacts
        descriptor, temporary = tempfile.mkstemp(
            dir=os.fspath(io_path.parent),
            prefix="production_state_",
            suffix=".tmp",
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, indent=2, ensure_ascii=False)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            _replace_state_file(temporary, path)
        except BaseException:
            path_for_io(temporary).unlink(missing_ok=True)
            raise
    state.clear()
    state.update(payload)
    return path


def remove_production_artifacts(
    project_dir: Path | str, artifact_ids: list[str] | set[str] | tuple[str, ...]
) -> Path:
    """Atomically remove explicitly interrupted artifact rows.

    Normal checkpoints intentionally union stale worker copies, so deletion is
    a separate operation used only when a fatal execution fence proves that a
    running row must not survive.
    """
    path = production_state_path(project_dir)
    io_path = path_for_io(path)
    io_path.parent.mkdir(parents=True, exist_ok=True)
    targets = {str(value).strip() for value in artifact_ids if str(value).strip()}
    with advisory_path_lock(path):
        payload = _load_state_file(path) or empty_state()
        artifacts = payload.setdefault("artifacts", {})
        for artifact_id in targets:
            artifacts.pop(artifact_id, None)
        payload["revision"] = int(payload.get("revision") or 0) + 1
        descriptor, temporary = tempfile.mkstemp(
            dir=os.fspath(io_path.parent), prefix="production_state_", suffix=".tmp"
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, indent=2, ensure_ascii=False)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            _replace_state_file(temporary, path)
        except BaseException:
            path_for_io(temporary).unlink(missing_ok=True)
            raise
    return path


_OCCUPANCY_FIELDS = (
    "image_artifact_id",
    "storage_object_path",
    "storage_bucket",
    "user_uploaded",
    "modified_by",
    "source",
)


def get_artifact(state: dict[str, Any], cid: str) -> dict[str, Any]:
    artifacts = state.get("artifacts") if isinstance(state.get("artifacts"), dict) else {}
    row = artifacts.get(str(cid or "").strip())
    return dict(row) if isinstance(row, dict) else {}


def durable_artifact_exists(
    project_dir: Path | str,
    record: dict[str, Any] | None,
    *,
    rel: str = "",
    field: str = "",
) -> bool:
    """True when the canonical artifact exists on disk or in object storage.

    A missing local file is not proof of absence. Callers must not independently
    ask "is this file on my current filesystem?"
    """
    row = record if isinstance(record, dict) else {}
    pointer = str(rel or "").strip()
    if not pointer:
        pointer = str(
            (row.get(field) if field else "")
            or row.get("image_artifact_id")
            or row.get("video_artifact_id")
            or row.get("storage_object_path")
            or ""
        ).strip()
    if pointer:
        candidate = Path(pointer)
        if not candidate.is_absolute():
            candidate = Path(project_dir) / pointer
        try:
            if candidate.is_file():
                return True
        except OSError:
            pass
    if str(row.get("storage_bucket") or "").strip() and str(
        row.get("storage_object_path") or ""
    ).strip():
        return True
    storage_objects = row.get("storage_objects")
    indexed = (
        storage_objects.get(pointer)
        if isinstance(storage_objects, dict) and pointer
        else None
    )
    return bool(
        isinstance(indexed, dict)
        and str(indexed.get("storage_bucket") or "").strip()
        and str(indexed.get("storage_object_path") or "").strip()
    )


def _occupancy_explicitly_cleared(row: dict[str, Any]) -> bool:
    """True when the live row asked to drop the still, not merely omitted it.

    ``save_production_state`` unions disk into live so a stale worker cannot
    erase occupancy it never observed. That means ``pop`` is not a clear:
    the disk path comes back. An explicit empty ``image_artifact_id`` is the
    signal that this write intends to unoccupy.
    """
    return "image_artifact_id" in row and not str(row.get("image_artifact_id") or "").strip()


def clear_image_artifact(state: dict[str, Any], cid: str) -> dict[str, Any]:
    """Unoccupy a still so the next generate may draw it again.

    The story node stays. Only the image occupancy and upload lock leave.
    Occupancy keys are set to empty (not popped) so a later production-state
    merge cannot revive the disk path.
    """
    key = str(cid or "").strip()
    if not key:
        return {}
    artifacts = state.get("artifacts") if isinstance(state.get("artifacts"), dict) else {}
    row = artifacts.get(key)
    if not isinstance(row, dict):
        return {}
    for name in _OCCUPANCY_FIELDS:
        row[name] = ""
    row["storage_objects"] = {}
    row["status"] = "pending"
    artifacts[key] = row
    state["artifacts"] = artifacts
    return dict(row)


def stamp_package_execution(
    state: dict[str, Any],
    cid: str,
    *,
    package_id: str,
    package_kind: str,
    input_package_hash: str,
    input_authoring_revision: str = "",
    current_authoring_revision: str = "",
    reference_binding_hash: str = "",
    execution_lane: str = "",
    artifact_alias_of: str = "",
    status: str,
    artifact: str = "",
    video: bool = False,
    resolved_artifact_ids: list[str] | None = None,
    provider: str = "",
    model: str = "",
    stale_reason: str = "",
    **extra: Any,
) -> dict[str, Any]:
    """Record one package-native production row. This is not story truth."""
    fields: dict[str, Any] = {
        "kind": package_kind,
        "package_id": package_id,
        "package_kind": package_kind,
        "package_schema": "storyatom.generation_packages.v1",
        "input_authoring_revision": input_authoring_revision,
        "current_authoring_revision": current_authoring_revision,
        "input_package_hash": input_package_hash,
        "reference_binding_hash": reference_binding_hash,
        "execution_lane": execution_lane,
        "artifact_alias_of": artifact_alias_of,
        "status": status,
        "resolved_artifact_ids": list(resolved_artifact_ids or []),
        "stale_reason": stale_reason,
        "provider": provider,
        "model": model,
    }
    if artifact:
        fields["video_artifact_id" if video else "image_artifact_id"] = artifact
        fields["storage_object_path"] = artifact
    fields.update(extra)
    return stamp_artifact(state, cid, **fields)


def stamp_artifact(
    state: dict[str, Any],
    cid: str,
    **fields: Any,
) -> dict[str, Any]:
    """Merge fields onto the artifact row for ``cid``. Returns the row."""
    key = str(cid or "").strip()
    if not key:
        return {}
    artifacts = state.setdefault("artifacts", {})
    if not isinstance(artifacts, dict):
        artifacts = {}
        state["artifacts"] = artifacts
    row = artifacts.get(key)
    if not isinstance(row, dict):
        row = {}
    for name, value in fields.items():
        if value is None:
            continue
        row[name] = value
    row["updated_at"] = datetime.now(timezone.utc).isoformat()
    artifacts[key] = row
    return row


def artifact_rel(state: dict[str, Any], cid: str, field: str = "image_artifact_id") -> str:
    row = get_artifact(state, cid)
    return str(row.get(field) or "").strip()


def ensure_production_style(
    project_dir: Path | str,
    state: dict[str, Any],
) -> tuple[str, str]:
    """Fill the Morpheus style fields without consulting narrative-v5."""
    style = str(state.get("media_style") or "").strip()
    prefix = str(state.get("media_style_prefix") or "").strip()
    if not style and not prefix:
        try:
            from pipeline.project_runtime_config import read_onboarding_config

            config = read_onboarding_config(Path(project_dir)) or {}
            style = str(
                config.get("mediaStyle")
                or config.get("media_style")
                or ""
            ).strip()
            prefix = str(
                config.get("mediaStylePrefix")
                or config.get("media_style_prefix")
                or ""
            ).strip()
        except Exception:  # noqa: BLE001 - style fallback remains deterministic
            LOGGER.debug("production_style_onboarding_read_failed", exc_info=True)
    from pipeline.media_style import resolve_media_style_prefix

    style = style or "live_clear"
    prefix = resolve_media_style_prefix(prefix, style)
    state["media_style"] = style
    state["media_style_prefix"] = prefix
    return style, prefix


def _row_artifact_paths(row: dict[str, Any]) -> set[str]:
    paths = {
        Path(str(row.get(name) or "")).as_posix().lstrip("./")
        for name in (
            "image_artifact_id",
            "video_artifact_id",
            "storage_object_path",
        )
        if str(row.get(name) or "").strip()
    }
    for name in ("artifact_paths", "grid_artifact_ids"):
        paths.update(
            Path(str(item or "")).as_posix().lstrip("./")
            for item in row.get(name) or []
            if str(item or "").strip()
        )
    for value in (row.get("direction_variants") or {}).values():
        if not isinstance(value, dict):
            continue
        for name in ("media_path", "image_path", "storage_object_path"):
            text = Path(str(value.get(name) or "")).as_posix().lstrip("./")
            if text:
                paths.add(text)
    for value in row.get("camera_views") or []:
        if not isinstance(value, dict):
            continue
        for name in ("asset_path", "untagged_asset_path", "storage_object_path"):
            text = Path(str(value.get(name) or "")).as_posix().lstrip("./")
            if text:
                paths.add(text)
    storage_objects = row.get("storage_objects")
    if isinstance(storage_objects, dict):
        paths.update(
            Path(str(key)).as_posix().lstrip("./")
            for key in storage_objects
            if str(key).strip()
        )
    return paths


_NON_PRIMARY_CLIP_MARKERS = (
    "_extended",
    "_continuation",
    "_source",
    "_replaced_",
    "_raw",
)


def _is_video_media_path(path_value: str | Path) -> bool:
    return Path(str(path_value or "")).suffix.lower() in {".mp4", ".mov", ".webm", ".m4v"}


def _is_primary_video_path(path_value: str | Path) -> bool:
    path = Path(str(path_value or ""))
    return (
        _is_video_media_path(path)
        and not any(marker in path.stem.lower() for marker in _NON_PRIMARY_CLIP_MARKERS)
    )


def indexed_asset_cids(
    project_dir: Path | str,
    state: dict[str, Any],
    *,
    asset_kind: str,
    logical_path: str,
    story_atom_graph: dict[str, Any] | None = None,
) -> list[str]:
    """Resolve an indexed media row to Story Atom cids.

    A backfilled state already knows variant/grid paths. For a new SA-native
    project, compare the canonical path templates to authored cids so the
    overlay works without a v5 graph.
    """
    logical = Path(str(logical_path or "")).as_posix().lstrip("./")
    graph = story_atom_graph
    graph_load_attempted = graph is not None

    def _graph() -> dict[str, Any] | None:
        """Load Story Atom at most once while resolving this asset row."""
        nonlocal graph, graph_load_attempted
        if graph_load_attempted:
            return graph
        graph_load_attempted = True
        from pipeline.storyatom.v15_graph import find_sandbox_dir, load_project_graph

        sandbox = find_sandbox_dir(project_dir)
        graph = load_project_graph(sandbox) if sandbox is not None else None
        return graph

    # The retired renderer prefixed a frame's authoritative Story Atom cid
    # with its translated beat/frame id, for example
    # ``frame_beat_01_frame_scene_0001_0001_gen.png``.  Storage retains that
    # paid artifact name, but production state must be keyed by
    # ``frame_scene_0001_0001`` or no socket/UI lookup can ever find it.  Do
    # this before matching old production rows: those rows may already be
    # keyed by the translated name and would otherwise perpetuate the split.
    kind_norm = str(asset_kind or "").strip().lower()
    if (
        logical.startswith("comic/pages/")
        and Path(logical).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    ):
        # ``comic_page`` rows are already a typed, durable claim for the
        # canonical page id encoded in their filename. A cold web replica can
        # have the Storage/index rows while its large Story Atom projection is
        # temporarily unreadable; requiring that graph merely to accept
        # ``comic/pages/page_001.png`` discarded paid pages from production
        # state and left Studio's Pages tab empty. Keep graph validation for
        # ambiguous/legacy rows, but let the typed canonical row self-identify.
        page_id = Path(logical).stem
        if kind_norm == "comic_page" and page_id.startswith("page_"):
            return [page_id]
        try:
            from pipeline.storyatom.v15_graph import _nodes_by_prefix

            graph = _graph()
            if isinstance(graph, dict) and any(
                str(page.get("cid") or page.get("id") or "").strip() == page_id
                for page in _nodes_by_prefix(graph, "page_")
            ):
                return [page_id]
        except Exception:  # noqa: BLE001 - fall through to other descriptors
            LOGGER.warning(
                "production_state_storyatom_page_resolution_failed path=%s kind=%s",
                logical,
                asset_kind,
                exc_info=True,
            )
    if kind_norm == "video_clip" and not _is_primary_video_path(logical):
        # A provider run can leave continuations, raw tails, replaced backups,
        # audio and transcript files beside the finished clip.  They are
        # durable diagnostics, not timeline media, and must never win merely
        # because the asset-index collation returns them first.
        return []
    if kind_norm in {"frame_image", "video_clip"}:
        try:
            from pipeline.storyatom.v15_graph import _nodes_by_prefix

            graph = _graph()
            if isinstance(graph, dict):
                stem = Path(logical).stem
                if kind_norm == "frame_image" and stem.endswith("_gen"):
                    stem = stem[:-4]
                if kind_norm == "video_clip" and stem.endswith("_clip"):
                    stem = stem[:-5]
                pictures = [
                    *_nodes_by_prefix(graph, "frame_"),
                    *_nodes_by_prefix(graph, "panel_"),
                ]
                for picture in pictures:
                    cid = str(picture.get("cid") or picture.get("id") or "").strip()
                    if not cid:
                        continue
                    if stem == cid or stem.endswith(f"_{cid}") or f"_{cid}_" in f"_{stem}_":
                        return [f"video_{cid}" if kind_norm == "video_clip" else cid]
        except Exception:  # noqa: BLE001 - fall through to legacy descriptors
            LOGGER.warning(
                "production_state_storyatom_media_resolution_failed path=%s kind=%s",
                logical,
                asset_kind,
                exc_info=True,
            )

    matched = [
        str(cid)
        for cid, row in (state.get("artifacts") or {}).items()
        if isinstance(row, dict) and logical in _row_artifact_paths(row)
    ]
    if matched:
        return list(dict.fromkeys(matched))

    # A freshly backfilled v5 row may describe its Story Atom identity before
    # it has any media path to compare. Match the canonical path from that
    # identity so the very first asset-index overlay lands on the right cid.
    from media.paths import (
        cast_age_identity_path,
        cast_state_variant_rel,
        location_photo_grid_path,
        location_primary_path,
        location_variant_path,
        prop_image_path,
        prop_state_grid_path,
        prop_variant_path,
    )

    for cid, row in (state.get("artifacts") or {}).items():
        if not isinstance(row, dict):
            continue
        kind = str(row.get("kind") or "")
        cast_id = str(row.get("cast_id") or "").strip()
        age_id = str(row.get("age_id") or "").strip()
        prop_id = str(row.get("prop_id") or "").strip()
        if kind == "cast_age" and cast_id and logical == cast_age_identity_path(cast_id, str(cid)):
            matched.append(str(cid))
        elif kind == "cast_state" and cast_id and logical == cast_state_variant_rel(
            cast_id,
            state_id=str(cid),
            age_id=age_id,
        ):
            matched.append(str(cid))
        elif kind in {"location", "sublocation"}:
            candidates = {
                location_primary_path(str(cid)),
                location_photo_grid_path(str(cid)),
                location_photo_grid_path(str(cid), view_class="interior"),
                location_photo_grid_path(str(cid), view_class="exterior"),
            }
            if logical in candidates or any(
                logical == location_variant_path(str(cid), facing)
                for facing in (
                    "north", "east", "south", "west", "northwest", "northeast",
                    "southwest", "southeast", "wide_high", "wide_eye", "wide_low",
                    "mid_high", "mid_eye", "mid_low", "close_high", "close_eye", "close_low",
                )
            ):
                matched.append(str(cid))
        elif kind == "prop" and logical == prop_image_path(str(cid)):
            matched.append(str(cid))
        elif kind == "prop_state" and prop_id and logical == prop_variant_path(prop_id, str(cid)):
            matched.append(str(cid))

    prop_modes: dict[str, list[str]] = {}
    for cid, row in (state.get("artifacts") or {}).items():
        if isinstance(row, dict) and str(row.get("kind") or "") == "prop_state":
            prop_id = str(row.get("prop_id") or "").strip()
            if prop_id:
                prop_modes.setdefault(prop_id, []).append(str(cid))
    for prop_id, mode_ids in prop_modes.items():
        if logical == prop_state_grid_path(prop_id, mode_ids):
            matched.extend([prop_id, *mode_ids])

    if matched:
        return list(dict.fromkeys(matched))

    from media.paths import entity_descriptor_from_relative_path

    descriptor = entity_descriptor_from_relative_path(logical)
    if descriptor is not None:
        kind, cid = descriptor
        if kind == "video_clip":
            return [f"video_{cid}"]
        return [cid]

    try:
        from pipeline.storyatom.v15_graph import _nodes_by_prefix

        graph = _graph()
        if not isinstance(graph, dict):
            return []

        for age in _nodes_by_prefix(graph, "age_"):
            cid = str(age.get("cid") or "").strip()
            cast_id = str(age.get("cast_id") or "").strip() or next(
                (
                    str(edge.get("to") or "").strip()
                    for edge in age.get("edges") or []
                    if isinstance(edge, dict)
                    and str(edge.get("type") or "").strip() == "belongs_to"
                    and str(edge.get("to") or "").strip().startswith("cast_")
                ),
                "",
            )
            # The Story-Atom-native reference workflow keeps age identities in
            # cast/variants so a following state task can use the image as its
            # base. It intentionally differs from the retained v5 composite
            # path; both are durable reference identities for the age CID.
            native_age_path = f"cast/variants/{cast_id}_{cid}_ref.png"
            if cid and cast_id and logical in {
                cast_age_identity_path(cast_id, cid),
                native_age_path,
            }:
                matched.append(cid)
        for item in _nodes_by_prefix(graph, "state_"):
            cid = str(item.get("cid") or "").strip()
            cast_id = str(item.get("cast_id") or "").strip()
            age_id = str(item.get("age_id") or "").strip()
            if (
                cid
                and cast_id
                and logical
                == cast_state_variant_rel(
                    cast_id,
                    state_id=cid,
                    age_id=age_id,
                )
            ):
                matched.append(cid)
        for prefix in ("loc_", "subloc_"):
            for item in _nodes_by_prefix(graph, prefix):
                cid = str(item.get("cid") or "").strip()
                if not cid:
                    continue
                candidates = {
                    location_primary_path(cid),
                    location_photo_grid_path(cid),
                    location_photo_grid_path(cid, view_class="interior"),
                    location_photo_grid_path(cid, view_class="exterior"),
                }
                if logical in candidates or any(
                    logical == location_variant_path(cid, facing)
                    for facing in (
                        "north",
                        "east",
                        "south",
                        "west",
                        "northwest",
                        "northeast",
                        "southwest",
                        "southeast",
                        "wide_high",
                        "wide_eye",
                        "wide_low",
                        "mid_high",
                        "mid_eye",
                        "mid_low",
                        "close_high",
                        "close_eye",
                        "close_low",
                        "rad_000",
                        "rad_060",
                        "rad_120",
                        "rad_180",
                        "rad_240",
                        "rad_300",
                        "orb_000",
                        "orb_060",
                        "orb_120",
                        "orb_180",
                        "orb_240",
                        "orb_300",
                    )
                ):
                    matched.append(cid)
        modes = {
            str(item.get("cid") or ""): item
            for item in _nodes_by_prefix(graph, "mode_")
        }
        for prop in _nodes_by_prefix(graph, "prop_"):
            cid = str(prop.get("cid") or "").strip()
            # Native reference generation authors one clear prop identity into
            # props/grids/{cid}.png. The object is indexed independently from
            # production_state, so a cold web replica must be able to recover
            # that CID without narrative-v5 or a local worker snapshot.
            if cid and logical == f"props/grids/{cid}.png":
                matched.append(cid)
            mode_ids = [
                str(item.get("cid") or item.get("id") or "")
                if isinstance(item, dict)
                else str(item or "")
                for item in prop.get("modes") or []
            ]
            mode_ids = [item.strip() for item in mode_ids if item.strip()]
            if logical == prop_image_path(cid) or logical == prop_state_grid_path(cid, mode_ids):
                matched.append(cid)
                if logical != prop_image_path(cid):
                    matched.extend(mode_ids)
            for mode_id in mode_ids:
                if mode_id in modes and logical == prop_variant_path(cid, mode_id):
                    matched.append(mode_id)
    except Exception:  # noqa: BLE001 - an unknown media row must not block refresh
        LOGGER.warning(
            "production_state_asset_cid_resolution_failed path=%s kind=%s",
            logical,
            asset_kind,
            exc_info=True,
        )
    return list(dict.fromkeys(cid for cid in matched if cid))


def stamp_indexed_asset(
    state: dict[str, Any],
    cid: str,
    *,
    asset_kind: str,
    logical_path: str,
    storage_bucket: str,
    storage_object_path: str,
) -> bool:
    """Stamp one durable asset-index pointer on a Story Atom production row."""
    logical = Path(str(logical_path or "")).as_posix().lstrip("./")
    before = get_artifact(state, cid)
    row = dict(before)
    style = str(state.get("media_style") or "").strip()
    style_prefix = str(state.get("media_style_prefix") or "").strip()
    video = (
        str(asset_kind or "").strip() == "video_clip"
        or str(cid or "").startswith("video_")
        or Path(logical).suffix.lower() in {".mp4", ".mov", ".webm", ".m4v"}
    )
    artifact_field = "video_artifact_id" if video else "image_artifact_id"
    existing_artifact = str(row.get(artifact_field) or "").strip()
    selecting_primary_clip = (
        video
        and _is_primary_video_path(logical)
        and not _is_primary_video_path(existing_artifact)
    )
    if not existing_artifact or selecting_primary_clip:
        row[artifact_field] = logical
    indexed_kind = (
        "comic_page"
        if logical.startswith("comic/pages/")
        else str(asset_kind or "image")
    )
    if video:
        # An alias stamp (clip mp4 onto a frame row) must not rewrite the
        # row's native kind. Live frames kept package_kind=frame while this
        # assignment flipped kind to video and then let the scalar walk over
        # the PNG pointer.
        if not str(row.get("image_artifact_id") or "").strip():
            row["kind"] = "video"
    elif indexed_kind == "comic_page":
        row["kind"] = indexed_kind
    else:
        row["kind"] = str(row.get("kind") or indexed_kind)
    current_status = str(row.get("status") or "").strip().lower()
    dialogue_status = str(row.get("dialogue_status") or "").strip().lower()
    modified_by = str(row.get("modified_by") or row.get("source") or "").strip().lower()
    locked_reference_status = (
        current_status if current_status in _LOCKED_REFERENCE_STATUSES else ""
    )
    if not locked_reference_status and (
        row.get("user_uploaded")
        or modified_by.startswith("ui_")
        or modified_by == "user_upload"
    ):
        locked_reference_status = "user_uploaded"
    elif not locked_reference_status and (
        modified_by.startswith("morpheus")
        or modified_by.startswith("agent")
    ):
        locked_reference_status = "agent_locked"
    if (
        dialogue_status in _DIALOGUE_REVIEW_STATUSES
        and row.get("dialogue_verified") is not True
    ):
        # Hydrated replicas created before dialogue reconciliation can retain a
        # stale ``status=complete`` alongside the newer dialogue verdict. An
        # indexed MP4 proves availability, not that its authored line fits.
        # The verdict is advisory (docs/Architecture/PIPELINE_RELIABILITY.md
        # rule 2): the delivered clip carries it as a warning. Legacy rows that
        # still say ``dialogue_incomplete`` are lifted the same way so an old
        # project stops being held at generating_video by them.
        row["status"] = "complete_with_dialogue_verification_warning"
    elif locked_reference_status:
        # Storage indexing proves that the bytes are durable, but it does not
        # change who supplied them. Package binding hashes use this status to
        # distinguish immutable user/agent inputs from generated outputs. The
        # provenance repair also heals replicas indexed by older code that
        # had already collapsed this status to ``complete``.
        row["status"] = locked_reference_status
    elif current_status not in _DIALOGUE_REVIEW_STATUSES:
        row["status"] = "complete"
    row["media_style"] = style
    row["media_style_prefix"] = style_prefix
    storage_objects = (
        dict(row.get("storage_objects"))
        if isinstance(row.get("storage_objects"), dict)
        else {}
    )
    storage_objects[logical] = {
        "storage_bucket": str(storage_bucket or "").strip(),
        "storage_object_path": str(storage_object_path or "").strip(),
    }
    row["storage_objects"] = storage_objects
    # The scalar is a vestigial "the object for this row". The map above
    # already records every object. Updating the scalar whenever
    # ``selecting_primary_clip`` is true, or whenever the typed field we
    # *just wrote* equals ``logical``, lets a clip alias walk over a frame
    # row's PNG — the live Sinatra frames kept ``image_artifact_id`` pointing
    # at the still while ``storage_object_path`` named the mp4.
    current_scalar = str(row.get("storage_object_path") or "").strip()
    same_media_class = (not current_scalar) or (
        _is_video_media_path(current_scalar) == video
    )
    if same_media_class and (
        selecting_primary_clip
        or str(row.get(artifact_field) or "").strip() == logical
        or not current_scalar
    ):
        row["storage_bucket"] = str(storage_bucket or "").strip()
        row["storage_object_path"] = str(storage_object_path or "").strip()
    stamp_artifact(state, cid, **row)
    return row != before


__all__ = [
    "SCHEMA",
    "REL_PATH",
    "production_state_path",
    "empty_state",
    "load_production_state",
    "derive_production_state_from_v5",
    "backfill_production_state_from_v5",
    "save_production_state",
    "reconcile_dialogue_audits",
    "get_artifact",
    "durable_artifact_exists",
    "stamp_artifact",
    "artifact_rel",
    "ensure_production_style",
    "indexed_asset_cids",
    "stamp_indexed_asset",
]
