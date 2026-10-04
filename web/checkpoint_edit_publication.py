"""Human edits: verified disposable tree, immutable stage, one SQL publication.

The caller supplies the authority the user observed. It must never be replaced
with a fresh server snapshot. Registered SQL policy remains the final authority.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import re
import shutil
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import UUID

from fastapi import HTTPException

from core.windows_path import path_for_io, path_is_file
from persistence.checkpoint_edits import publish_human_edit, stage_reviewed_asset
from persistence.client import SupabaseRequestError
from web import sidecar_timeline_helpers as helpers
from web.workspace_assets import frame_upload_path
from web.workspace_snapshot import build_workspace_snapshot
from web.workspace_state import load_timeline_overrides


def fail(code: str, status: int = 409) -> None:
    raise HTTPException(status, detail={"code": code})


def require_edit_command(value: str | None) -> str:
    if not value:
        fail("human_edit_command_required", 428)
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        fail("human_edit_command_invalid", 400)


def require_edit_authority(value: str | None) -> dict[str, Any]:
    if not value:
        fail("human_edit_observed_authority_required", 428)
    try:
        if len(value) > 128_000:
            raise ValueError()
        result = json.loads(value)
        publication = result["publication"]
        revision = result["approvalRevision"]
        if (type(revision) is not int or not 0 <= revision <= 2**63 - 1
            or not isinstance(publication, dict)
            or not isinstance(result["sourceAssets"], list)
            or not isinstance(result["sourceContext"], dict)
            or not isinstance(publication["reviewAssets"], list)
            or not isinstance(publication["affectedPublications"], list)
            or "nativeRun" not in publication
            or not all(isinstance(publication[k], str) and publication[k]
                       for k in ("publicationId", "inputRevision", "outputRevision"))):
            raise ValueError()
        UUID(publication["publicationId"])
        return result
    except (KeyError, ValueError, TypeError):
        fail("human_edit_observed_authority_invalid", 400)


def _json(path: Path, default: Any) -> Any:
    return json.loads(path_for_io(path).read_text(encoding="utf-8")) if path_is_file(path) else copy.deepcopy(default)


def _write(path: Path, payload: Any) -> None:
    path_for_io(path.parent).mkdir(parents=True, exist_ok=True)
    path_for_io(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def _path(root: Path, logical_path: str) -> Path:
    rel = PurePosixPath(logical_path)
    if (not logical_path or rel.is_absolute() or ".." in rel.parts or "\\" in logical_path
        or re.search(r'[<>:"|?*\x00-\x1f]', logical_path) or str(rel) != logical_path
        or any(p.endswith((".", " ")) or re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", p) for p in rel.parts)):
        fail("human_edit_index_identity_invalid")
    return path_for_io(root.joinpath(*rel.parts))


@contextmanager
def _disposable_tree(project_id: str):
    temporary = Path(tempfile.mkdtemp(prefix="morpheus_human_edit_")).resolve()
    temp_parent = Path(tempfile.gettempdir()).resolve()
    if temporary.parent != temp_parent or not temporary.name.startswith("morpheus_human_edit_"):
        fail("human_edit_staging_directory_invalid")
    try:
        root = path_for_io(temporary / project_id, force=True)
        root.mkdir()
        yield root
    finally:
        # Only this freshly created, verified disposable directory is removed.
        shutil.rmtree(path_for_io(temporary, force=True))


def _pointer(row: dict[str, Any]) -> dict[str, Any]:
    return dict(logicalPath=row["logical_path"], assetId=row["id"],
        bucket=row["storage_bucket"], objectPath=row["storage_object_path"],
        sha256=row["checksum_sha256"], byteSize=row["byte_size"])


def _find(snapshot: dict[str, Any], collection: str, identifier: str) -> dict[str, Any]:
    row = next((item for item in snapshot.get(collection) or [] if item.get("id") == identifier), None)
    if row is None:
        fail("human_edit_subject_not_found", 404)
    return row


def _expanded_identity(frame_id: str, direction: str, command_id: str) -> str:
    return f"{frame_id}_{direction}_{UUID(command_id).hex}"


def _apply(root: Path, project_id: str, command_id: str, operation: str,
           payload: dict[str, Any], content: bytes | None,
           snapshot_factory: Callable[[str, Path], dict[str, Any]]) -> str | None:
    """Reuse the actual timeline helpers with an isolated filesystem context."""
    root = path_for_io(root, force=True)
    if operation == "frame_batch":
        updates = payload.get("frames")
        if (not isinstance(updates, list) or not 1 <= len(updates) <= 100
            or any(not isinstance(item, dict) or not item.get("frameId") for item in updates)
            or len({item["frameId"] for item in updates}) != len(updates)):
            fail("human_edit_frame_batch_invalid", 400)
        for update in updates:
            _apply(root, project_id, command_id, "frame", update, None, snapshot_factory)
            from web.workspace_state import invalidate_workspace_snapshot_cache
            invalidate_workspace_snapshot_cache(root)
        return None
    snapshot = snapshot_factory(project_id, root)
    overrides = load_timeline_overrides(root)
    context = helpers.TimelineHelperContext(root, _json, lambda pid: snapshot_factory(pid, root))
    key = "beatId" if operation == "hero" else "dialogueId" if operation == "dialogue" else "frameId"
    subject = str(payload.get(key) or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", subject):
        fail("human_edit_subject_invalid", 400)
    frame = _find(snapshot, "timelineFrames", subject) if operation in {"frame", "remove", "expand", "upload"} else None
    if operation == "hero":
        beat = next((x for x in snapshot.get("beatFrameSets") or [] if x.get("beatId") == subject), None)
        if not beat or payload["frameId"] not in (beat.get("frameIds") or []):
            fail("human_edit_hero_not_in_beat", 400)
        hero = _find(snapshot, "timelineFrames", payload["frameId"])
        if hero.get("status") != "complete" or not hero.get("imageUrl"):
            fail("human_edit_hero_unavailable")
        overrides.setdefault("heroFrameByBeat", {})[subject] = payload["frameId"]
    elif operation == "frame":
        prior_dialogue = frame.get("dialogueId")
        next_dialogue = (payload.get("dialogueId") or None) if payload.get("dialogueId") is not None else prior_dialogue
        if prior_dialogue and next_dialogue != prior_dialogue:
            prior = _find(snapshot, "dialogueBlocks", prior_dialogue)
            if len(prior.get("linkedFrameIds") or []) <= 1:
                fail("human_edit_dialogue_requires_link", 400)
        if next_dialogue:
            _find(snapshot, "dialogueBlocks", next_dialogue)
        if payload.get("prompt") is not None:
            helpers.set_timeline_frame_prompt(subject, payload["prompt"], overrides, context=context)
        if payload.get("dialogueId") is not None:
            helpers.set_timeline_frame_dialogue(subject, next_dialogue, overrides)
            _write(root / "logs/ui_timeline_overrides.json", overrides)
            for dialogue_id in dict.fromkeys(x for x in (prior_dialogue, next_dialogue) if x):
                helpers.redistribute_dialogue_frames(project_id, dialogue_id, overrides, context=context)
        if payload.get("duration") is not None:
            if next_dialogue:
                _write(root / "logs/ui_timeline_overrides.json", overrides)
                helpers.redistribute_dialogue_frames(project_id, next_dialogue, overrides, context=context,
                    pinned_frame_id=subject, pinned_duration=payload["duration"])
            else:
                helpers.set_timeline_frame_duration(subject, payload["duration"], overrides, context=context)
        helpers.set_timeline_frame_trim(subject, overrides,
            trim_start=payload.get("trimStart"), trim_end=payload.get("trimEnd"))
    elif operation == "remove":
        dialogue_id = frame.get("dialogueId")
        if dialogue_id and len(_find(snapshot, "dialogueBlocks", dialogue_id).get("linkedFrameIds") or []) <= 1:
            fail("human_edit_dialogue_requires_link", 400)
        expanded = overrides.get("expandedFrames") or []
        overrides["expandedFrames"] = [x for x in expanded if x.get("id") != subject]
        if len(expanded) == len(overrides["expandedFrames"]):
            overrides["hiddenFrameIds"] = sorted(set(overrides.get("hiddenFrameIds") or []) | {subject})
        if dialogue_id:
            _write(root / "logs/ui_timeline_overrides.json", overrides)
            helpers.redistribute_dialogue_frames(project_id, dialogue_id, overrides, context=context)
    elif operation == "expand":
        direction = "before" if str(payload.get("direction")).lower() == "before" else "after"
        subject = _expanded_identity(subject, direction, command_id)
        overrides.setdefault("expandedFrames", []).append(dict(id=subject,
            sourceFrameId=frame.get("sourceFrameId") or frame["id"], storyboardId=frame.get("storyboardId"),
            direction=direction, prompt=frame.get("prompt") or "", duration=frame.get("duration") or 5,
            dialogueId=frame.get("dialogueId"), imageRel=helpers.timeline_image_rel_from_url(frame.get("imageUrl"))))
    elif operation == "dialogue":
        _find(snapshot, "dialogueBlocks", subject)
        for key in ("text", "character", "startFrame", "endFrame", "duration"):
            if payload.get(key) is not None:
                value = max(0.5, float(payload[key])) if key == "duration" else payload[key]
                helpers.set_timeline_dialogue_override(subject, key, value, overrides)
        _write(root / "logs/ui_timeline_overrides.json", overrides)
        if payload.get("duration") is not None:
            helpers.redistribute_dialogue_frames(project_id, subject, overrides, context=context)
    elif operation == "upload":
        if not content or len(content) > 32 * 1024 * 1024:
            fail("human_edit_image_invalid", 400)
        target = frame_upload_path(root, subject, payload.get("filename") or ".png")
        if target.suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
            fail("human_edit_image_invalid", 400)
        from PIL import Image
        try:
            with Image.open(io.BytesIO(content)) as image:
                image.verify()
        except Exception:
            fail("human_edit_image_invalid", 400)
        path_for_io(target.parent).mkdir(parents=True, exist_ok=True)
        path_for_io(target).write_bytes(content)
        rel = target.relative_to(root).as_posix()
        expanded = next((x for x in overrides.get("expandedFrames") or [] if x.get("id") == subject), None)
        if expanded is not None:
            expanded["imageRel"] = rel
        else:
            # Match the production-state image fields, preserving paid facts.
            state_path = root / "graph/production_state.json"
            if not path_is_file(state_path):
                fail("human_edit_production_pointer_missing")
            state = _json(state_path, {})
            row = state.setdefault("artifacts", {}).setdefault(subject, {})
            row.update(image_artifact_id=rel, status="complete", kind="image",
                updated_at=datetime.now(timezone.utc).isoformat())
            state["revision"] = int(state.get("revision") or 0) + 1
            _write(state_path, state)
    else:
        fail("human_edit_operation_unsupported")
    _write(root / "logs/ui_timeline_overrides.json", overrides)
    return subject


@dataclass(frozen=True)
class CheckpointEditPublisher:
    persistence: Any
    owner_user_id: str
    # Only root's reviewed producer registration may supply these policies.
    policy_for_path: Callable[[str], dict[str, str] | None]
    # Must replace local indexed state from SQL, including production_state;
    # generic hydrate merging stale local production state is not sufficient.
    refresh_current: Callable[[str], Awaitable[dict[str, Any]]]
    snapshot_factory: Callable[[str, Path], dict[str, Any]] = build_workspace_snapshot

    async def authority(self, project_id: str) -> dict[str, Any]:
        response = await self.persistence._request("POST", "/rest/v1/rpc/morpheuswire_human_edit_snapshot",
            headers=self.persistence._headers({"content-type": "application/json"}),
            json={"p_project_id": project_id, "p_owner_user_id": self.owner_user_id})
        return response.json()

    async def publish(self, *, project_id: str, command_id: str, operation: str,
                      payload: dict[str, Any], expected_authority: dict[str, Any],
                      content: bytes | None = None) -> dict[str, Any]:
        command_id = require_edit_command(command_id)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", project_id):
            fail("human_edit_project_identity_invalid", 400)
        expected = require_edit_authority(json.dumps(expected_authority, allow_nan=False))
        request = dict(projectId=project_id, operation=operation, payload=payload, authority=expected,
            contentSha256=hashlib.sha256(content).hexdigest() if content is not None else None)
        digest = hashlib.sha256(json.dumps(request, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False).encode()).hexdigest()
        try:
            records = await self.persistence.select_rows("morpheuswire_checkpoint_commands", filters={
                "project_id": f"eq.{project_id}", "command_id": f"eq.{command_id}"})
            if records:
                record = records[0]
                envelope = record.get("evidence") or {}
                if (record.get("action") != "human_edit" or record.get("actor_user_id") != self.owner_user_id
                    or (envelope.get("publication") or {}).get("requestDigest") != digest):
                    fail("human_edit_command_identity_conflict")
                receipt = await publish_human_edit(self.persistence, project_id=project_id,
                    owner_user_id=self.owner_user_id, command_id=command_id,
                    expected_approval_revision=envelope["revision"], expected_publication=envelope["publication"],
                    expected_source_assets=envelope["source_assets"], expected_source_context=envelope["source_context"],
                    changes=envelope["changes"])
            else:
                current = await self.authority(project_id)
                publication = expected["publication"]
                matched = next((p for p in current["publications"] if p["publicationId"] == publication["publicationId"]), None)
                if (current["approvalRevision"] != expected["approvalRevision"]
                    or current["sourceAssets"] != expected["sourceAssets"]
                    or current["sourceContext"] != expected["sourceContext"]
                    or current["nativeRun"] != publication["nativeRun"] or matched is None
                    or any(matched[k] != publication[k] for k in ("inputRevision", "outputRevision", "reviewAssets"))):
                    fail("human_edit_observed_authority_stale")
                rows = await self.persistence.list_project_assets(project_id)
                index = {r["logical_path"]: r for r in rows}
                with _disposable_tree(project_id) as root:
                    before: dict[str, bytes] = {}
                    for rel, row in index.items():
                        # A snapshot needs coordination files; media bytes do
                        # not participate in editing prompt/production JSON.
                        if Path(rel).suffix.lower() not in {".json", ".txt", ".md"}:
                            continue
                        target = _path(root, rel)
                        data = await self.persistence.download_storage_object(row["storage_bucket"], row["storage_object_path"])
                        if (len(data) != row["byte_size"] or hashlib.sha256(data).hexdigest() != row["checksum_sha256"]):
                            fail("human_edit_indexed_bytes_mismatch")
                        path_for_io(target.parent).mkdir(parents=True, exist_ok=True)
                        path_for_io(target).write_bytes(data)
                        before[rel] = data
                    if operation in {"hero", "expand"}:
                        # The real projection checks local media existence
                        # when a production row has no storage hint. Hydrate
                        # the selected indexed image with verified bytes;
                        # placeholder files would fabricate readiness.
                        initial = self.snapshot_factory(project_id, root)
                        selected = _find(initial, "timelineFrames", payload["frameId"])
                        candidates = {helpers.timeline_image_rel_from_url(selected.get(k))
                            for k in ("imagePath", "generatedImagePath", "imageUrl") if selected.get(k)}
                        prefix = f"frames/composed/{payload['frameId']}_"
                        candidates.update(rel for rel in index if rel.startswith(prefix))
                        for rel in sorted(x for x in candidates if x in index):
                            row = index[rel]
                            if Path(rel).suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
                                continue
                            target = _path(root, rel)
                            data = await self.persistence.download_storage_object(row["storage_bucket"], row["storage_object_path"])
                            if len(data) != row["byte_size"] or hashlib.sha256(data).hexdigest() != row["checksum_sha256"]:
                                fail("human_edit_indexed_bytes_mismatch")
                            path_for_io(target.parent).mkdir(parents=True, exist_ok=True)
                            path_for_io(target).write_bytes(data)
                            before[rel] = data
                        from web.workspace_state import invalidate_workspace_snapshot_cache
                        invalidate_workspace_snapshot_cache(root)
                    subject = _apply(root, project_id, command_id, operation, payload, content, self.snapshot_factory)
                    changed = [(p.relative_to(root).as_posix(), path_for_io(p).read_bytes()) for p in path_for_io(root, force=True).rglob("*")
                        if path_is_file(p) and before.get(p.relative_to(root).as_posix()) != path_for_io(p).read_bytes()]
                    if not changed:
                        fail("human_edit_changes_empty", 400)
                    if len(changed) > 100:
                        fail("human_edit_changes_invalid", 400)
                    policies = {rel: self.policy_for_path(rel) for rel, _ in changed}
                    if any(not policy for policy in policies.values()):
                        fail("human_edit_path_unregistered")
                    changes = []
                    for rel, data in sorted(changed):
                        policy = policies[rel]
                        prior = index.get(rel)
                        staged = await stage_reviewed_asset(self.persistence, project_id=project_id,
                            owner_user_id=self.owner_user_id, logical_path=rel, content=data,
                            asset_kind=policy["asset_kind"], bucket=policy["bucket"],
                            content_type=policy["content_type"], asset_id=prior["id"] if prior else None,
                            metadata=copy.deepcopy(prior.get("metadata") or {}) if prior else {})
                        changes.append(dict(logicalPath=rel, prior=_pointer(prior) if prior else None, next=staged))
                    publication = {**publication, "requestDigest": digest}
                    receipt = await publish_human_edit(self.persistence, project_id=project_id,
                        owner_user_id=self.owner_user_id, command_id=command_id,
                        expected_approval_revision=expected["approvalRevision"], expected_publication=publication,
                        expected_source_assets=expected["sourceAssets"], expected_source_context=expected["sourceContext"], changes=changes)
            snapshot = await self.refresh_current(project_id)
            if receipt.get("replayed") and receipt.get("pointersCurrent") is False:
                raise HTTPException(409, detail={"code": "human_edit_replayed_obsolete", "receipt": receipt})
            if operation == "hero":
                value = next((x for x in snapshot.get("beatFrameSets") or [] if x.get("beatId") == payload["beatId"]), None)
            elif operation == "remove":
                value = {"ok": True}
            elif operation == "expand":
                direction = "before" if str(payload.get("direction")).lower() == "before" else "after"
                subject = _expanded_identity(payload["frameId"], direction, command_id)
                value = [x for x in snapshot.get("timelineFrames") or [] if x.get("id") == subject]
            elif operation == "dialogue":
                value = _find(snapshot, "dialogueBlocks", payload["dialogueId"])
            elif operation == "frame_batch":
                value = [_find(snapshot, "timelineFrames", item["frameId"]) for item in payload["frames"]]
            else:
                value = _find(snapshot, "timelineFrames", payload["frameId"])
                if operation == "upload":
                    value = {"imageUrl": value.get("imageUrl") or ""}
            if value is None:
                fail("human_edit_current_projection_unavailable")
            return {"receipt": receipt, "value": value}
        except SupabaseRequestError as exc:
            # Return a typed actionable outcome; never report a staged upload
            # as accepted, nor refresh a rejected edit into the local cache.
            message = str(exc)
            code = next(iter(re.findall(r"(?:human_edit|approval)_[a-z_]+", message)), "human_edit_publication_failed")
            fail(code, 403 if exc.status_code in {401, 403} else 409)
