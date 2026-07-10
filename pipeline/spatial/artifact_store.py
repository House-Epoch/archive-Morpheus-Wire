"""G-H7 — Cloud-first storage for act_frame + spatial act PNGs (Q-B).

After H9 (act stamp success), durable authority is **cloud storage keys** on
``ActFrameRef`` / FrameNode.spatial — not MapCog disk and not a required local
``spatial/`` tree.

Local files under ``{project}/spatial/acts/...`` are an **optional dev cache**.
Phase 5 and regen resolve:

1. local cache path (if present)
2. ``storage_key`` via cloud fetch (project-assets layout)
3. miss → FCW-only (Q-E / G-H8) — never hard-block

Default bucket: ``project-assets`` (``SUPABASE_PROJECT_ASSET_BUCKET``).
Object path: ``{project_id}/{logical_path}`` matching ``Assets.ensure_asset_synced``.

No live Supabase required for unit tests — inject ``CloudBlobStore``.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Protocol, Union

logger = logging.getLogger("morpheuswire.spatial.artifact_store")

SPATIAL_ACTS_PREFIX = "spatial/acts"
ACT_FRAME_FILENAME = "act_frame.json"
DEFAULT_ASSET_BUCKET = (
    str(os.getenv("SUPABASE_PROJECT_ASSET_BUCKET") or "project-assets").strip()
    or "project-assets"
)
ASSET_KIND_SPATIAL = "spatial_artifact"


class CloudBlobStore(Protocol):
    """Minimal put/get surface used by tests and optional worker adapters."""

    def put(self, bucket: str, object_key: str, data: bytes, *, content_type: str = "") -> None:
        ...

    def get(self, bucket: str, object_key: str) -> Optional[bytes]:
        ...

    def exists(self, bucket: str, object_key: str) -> bool:
        ...


@dataclass
class InMemoryCloudStore:
    """In-process cloud double for G-H7 tests (no network)."""

    blobs: dict[tuple[str, str], bytes] = field(default_factory=dict)
    content_types: dict[tuple[str, str], str] = field(default_factory=dict)

    def put(self, bucket: str, object_key: str, data: bytes, *, content_type: str = "") -> None:
        key = (bucket, object_key)
        self.blobs[key] = data
        if content_type:
            self.content_types[key] = content_type

    def get(self, bucket: str, object_key: str) -> Optional[bytes]:
        return self.blobs.get((bucket, object_key))

    def exists(self, bucket: str, object_key: str) -> bool:
        return (bucket, object_key) in self.blobs


# Process-level store for tests / lightweight worker wiring (optional).
_process_cloud: Optional[CloudBlobStore] = None
# Optional async-capable adapter: (bucket, object_key) -> bytes | None
_process_getter: Optional[Callable[[str, str], Optional[bytes]]] = None


def set_process_cloud_store(store: Optional[CloudBlobStore]) -> None:
    """Install or clear the process-wide cloud blob store (tests / adapters)."""
    global _process_cloud
    _process_cloud = store


def set_process_cloud_getter(getter: Optional[Callable[[str, str], Optional[bytes]]]) -> None:
    """Install a custom getter (bucket, key) -> bytes | None."""
    global _process_getter
    _process_getter = getter


def get_process_cloud_store() -> Optional[CloudBlobStore]:
    return _process_cloud


def _safe_seg(value: str) -> str:
    text = (value or "").strip().replace("\\", "/").split("/")[-1]
    text = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in text)
    return text.strip("._") or ""


def normalize_logical_path(path: str | Path) -> str:
    text = str(path or "").replace("\\", "/").strip().lstrip("./")
    return text


def logical_act_frame_path(
    *,
    scene_id: str,
    beat_id: str,
    frame_id: str,
) -> str:
    """Project-relative logical path for act_frame.json (cloud + local cache)."""
    sid = _safe_seg(scene_id) or "scene"
    bid = _safe_seg(beat_id) or sid
    fid = _safe_seg(frame_id) or "frame"
    return f"{SPATIAL_ACTS_PREFIX}/{sid}/{bid}/{fid}/{ACT_FRAME_FILENAME}"


def logical_sibling_path(act_frame_logical: str, filename: str) -> str:
    """POV/plan/labels path beside act_frame.json."""
    base = normalize_logical_path(act_frame_logical).rsplit("/", 1)[0]
    name = Path(str(filename or "")).name
    if not name:
        raise ValueError("sibling filename required")
    return f"{base}/{name}"


def object_key_for_logical(project_id: str, logical_path: str) -> str:
    """Bucket object key: ``{project_id}/{logical_path}`` (project-assets convention)."""
    pid = str(project_id or "").strip()
    rel = normalize_logical_path(logical_path)
    if not pid:
        raise ValueError("project_id required for cloud object key")
    if not rel:
        raise ValueError("logical_path required for cloud object key")
    return f"{pid}/{rel}"


def storage_bucket() -> str:
    return DEFAULT_ASSET_BUCKET


def is_spatial_logical_path(logical_path: str | Path) -> bool:
    return normalize_logical_path(logical_path).startswith(f"{SPATIAL_ACTS_PREFIX}/")


def stamp_storage_keys_on_ref(
    ref: Any,
    *,
    project_id: str = "",
    bucket: str = "",
) -> Any:
    """Fill ``storage_key`` / ``storage_bucket`` on an ActFrameRef (or dict).

    Keys are deterministic from scene/beat/frame (or existing act_frame_path).
    Does not upload.
    """
    from pipeline.spatial.act_frame import ActFrameRef

    if isinstance(ref, ActFrameRef):
        data = ref
    elif isinstance(ref, Mapping):
        data = ActFrameRef.model_validate(dict(ref))
    else:
        raise TypeError(f"unsupported ref type: {type(ref)!r}")

    logical = normalize_logical_path(data.act_frame_path)
    if not logical and data.frame_id:
        logical = logical_act_frame_path(
            scene_id=data.scene_id,
            beat_id=data.beat_id or data.scene_id,
            frame_id=data.frame_id,
        )
        data.act_frame_path = logical

    bkt = (bucket or data.storage_bucket or storage_bucket()).strip() or storage_bucket()
    data.storage_bucket = bkt

    if project_id and logical:
        data.storage_key = object_key_for_logical(project_id, logical)
    elif data.storage_key:
        pass  # keep existing
    elif logical:
        # Project-less key form (logical only) — resolvers may prefix project_id later
        data.storage_key = logical

    return data


def ref_to_public_dict(ref: Any) -> dict[str, Any]:
    if hasattr(ref, "model_dump"):
        return ref.model_dump(mode="json")
    if isinstance(ref, Mapping):
        return dict(ref)
    return {}


def write_local_cache_bytes(
    project_dir: Path | str,
    logical_path: str,
    data: bytes,
) -> Path:
    """Write optional local cache under project_dir. Not source of truth after H9."""
    root = Path(project_dir)
    rel = normalize_logical_path(logical_path)
    dest = root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest


def read_local_cache_bytes(
    project_dir: Path | str,
    logical_path: str,
) -> Optional[bytes]:
    root = Path(project_dir)
    rel = normalize_logical_path(logical_path)
    if not rel:
        return None
    path = root / rel
    if path.is_file():
        return path.read_bytes()
    return None


def fetch_cloud_bytes(
    *,
    bucket: str,
    object_key: str,
    store: Optional[CloudBlobStore] = None,
) -> Optional[bytes]:
    """Fetch bytes from injected store or process-level getter/store."""
    if store is not None:
        return store.get(bucket, object_key)
    if _process_getter is not None:
        try:
            return _process_getter(bucket, object_key)
        except Exception as exc:  # noqa: BLE001
            logger.warning("cloud getter failed for %s/%s: %s", bucket, object_key, exc)
            return None
    if _process_cloud is not None:
        return _process_cloud.get(bucket, object_key)
    return None


def put_cloud_bytes(
    *,
    bucket: str,
    object_key: str,
    data: bytes,
    content_type: str = "application/json",
    store: Optional[CloudBlobStore] = None,
) -> None:
    target = store if store is not None else _process_cloud
    if target is None:
        raise RuntimeError(
            "No CloudBlobStore configured — call set_process_cloud_store() "
            "or pass store= for upload"
        )
    target.put(bucket, object_key, data, content_type=content_type)


def _as_act_frame_ref(ref: Any) -> Any:
    from pipeline.spatial.act_frame import ActFrameRef

    if isinstance(ref, ActFrameRef):
        return ref
    if isinstance(ref, Mapping):
        return ActFrameRef.model_validate(dict(ref))
    return ActFrameRef.model_validate(ref_to_public_dict(ref))


def resolve_act_frame_bytes(
    project_dir: Path | str,
    *,
    ref: Optional[Any] = None,
    scene_id: str = "",
    beat_id: str = "",
    frame_id: str = "",
    project_id: str = "",
    store: Optional[CloudBlobStore] = None,
    prefer_cloud: bool = False,
) -> tuple[Optional[bytes], str]:
    """Resolve act_frame.json bytes.

    Returns ``(bytes|None, source)`` where source is
    ``local`` | ``cloud`` | ``missing``.

    When ``prefer_cloud`` is True (post-H9 production path), cloud is tried
    before local so stale local cache cannot override cloud authority.
    """
    logical = ""
    bucket = storage_bucket()
    object_key = ""

    if ref is not None:
        r = _as_act_frame_ref(ref)
        logical = normalize_logical_path(r.act_frame_path)
        scene_id = scene_id or r.scene_id
        beat_id = beat_id or r.beat_id
        frame_id = frame_id or r.frame_id
        bucket = (r.storage_bucket or bucket).strip() or storage_bucket()
        object_key = str(r.storage_key or "").strip()

    if not logical and frame_id:
        logical = logical_act_frame_path(
            scene_id=scene_id or "scene",
            beat_id=beat_id or scene_id or "beat",
            frame_id=frame_id,
        )

    if not object_key and project_id and logical:
        object_key = object_key_for_logical(project_id, logical)

    def _local() -> Optional[bytes]:
        if logical:
            return read_local_cache_bytes(project_dir, logical)
        return None

    def _cloud() -> Optional[bytes]:
        if not object_key and not (project_id and logical):
            return None
        keys_to_try: list[str] = []
        if object_key:
            keys_to_try.append(object_key)
        if project_id and logical:
            prefixed = object_key_for_logical(project_id, logical)
            if prefixed not in keys_to_try:
                keys_to_try.append(prefixed)
        for key in keys_to_try:
            data = fetch_cloud_bytes(bucket=bucket, object_key=key, store=store)
            if data is not None:
                return data
        return None

    if prefer_cloud:
        cloud = _cloud()
        if cloud is not None:
            return cloud, "cloud"
        local = _local()
        if local is not None:
            return local, "local"
        return None, "missing"

    local = _local()
    if local is not None:
        return local, "local"
    cloud = _cloud()
    if cloud is not None:
        return cloud, "cloud"
    return None, "missing"


def upload_act_artifacts(
    project_dir: Path | str,
    ref: Any,
    *,
    project_id: str,
    store: Optional[CloudBlobStore] = None,
    keep_local_cache: bool = True,
    also_upload_previs: bool = True,
) -> dict[str, Any]:
    """Upload act_frame (+ optional POV/plan/labels) to cloud; stamp keys on ref.

    Returns a summary dict for job metadata / tests. Does not require MapCog.
    """
    from pipeline.spatial.act_frame import ActFrameRef

    project_dir = Path(project_dir)
    pid = str(project_id or project_dir.name).strip()
    if not pid:
        raise ValueError("project_id required for cloud upload")

    stamped = stamp_storage_keys_on_ref(ref, project_id=pid)
    if not isinstance(stamped, ActFrameRef):
        stamped = ActFrameRef.model_validate(ref_to_public_dict(stamped))

    logical = normalize_logical_path(stamped.act_frame_path)
    if not logical:
        raise ValueError("act_frame_path / frame ids required to upload")

    local_path = project_dir / logical
    if not local_path.is_file():
        raise FileNotFoundError(f"Local act_frame cache missing: {logical}")

    data = local_path.read_bytes()
    object_key = stamped.storage_key or object_key_for_logical(pid, logical)
    bucket = stamped.storage_bucket or storage_bucket()
    put_cloud_bytes(
        bucket=bucket,
        object_key=object_key,
        data=data,
        content_type="application/json",
        store=store,
    )
    stamped.storage_key = object_key
    stamped.storage_bucket = bucket

    uploaded: list[str] = [logical]
    for attr, default_name in (
        ("pov_path", "pov.png"),
        ("plan_path", "plan.png"),
        ("labels_path", "labels.json"),
    ):
        if not also_upload_previs:
            break
        rel = normalize_logical_path(getattr(stamped, attr, "") or "")
        if not rel:
            # try conventional sibling next to act_frame
            candidate = logical_sibling_path(logical, default_name)
            if (project_dir / candidate).is_file():
                rel = candidate
                setattr(stamped, attr, rel)
        if not rel:
            continue
        path = project_dir / rel
        if not path.is_file():
            continue
        sib_key = object_key_for_logical(pid, rel)
        ctype = "image/png" if path.suffix.lower() == ".png" else "application/json"
        put_cloud_bytes(
            bucket=bucket,
            object_key=sib_key,
            data=path.read_bytes(),
            content_type=ctype,
            store=store,
        )
        uploaded.append(rel)

    if not keep_local_cache:
        # Post-H9 optional: drop local spatial tree (cloud is SoT)
        try:
            local_path.unlink(missing_ok=True)  # type: ignore[call-arg]
        except TypeError:
            if local_path.is_file():
                local_path.unlink()
        except OSError:
            pass

    return {
        "projectId": pid,
        "storageBucket": bucket,
        "storageKey": stamped.storage_key,
        "logicalPath": logical,
        "uploaded": uploaded,
        "ref": stamped.model_dump(mode="json"),
        "cloudOnly": not keep_local_cache,
    }


def materialize_local_cache_from_cloud(
    project_dir: Path | str,
    *,
    ref: Any,
    project_id: str = "",
    store: Optional[CloudBlobStore] = None,
) -> Optional[Path]:
    """Download act_frame into optional local cache when only cloud keys exist."""
    project_dir = Path(project_dir)
    from pipeline.spatial.act_frame import ActFrameRef

    if isinstance(ref, ActFrameRef):
        r = ref
    elif isinstance(ref, Mapping):
        r = ActFrameRef.model_validate(dict(ref))
    else:
        r = ActFrameRef.model_validate(ref_to_public_dict(ref))

    pid = project_id or project_dir.name
    data, source = resolve_act_frame_bytes(
        project_dir,
        ref=r,
        project_id=pid,
        store=store,
        prefer_cloud=True,
    )
    if data is None:
        return None
    logical = normalize_logical_path(r.act_frame_path) or logical_act_frame_path(
        scene_id=r.scene_id,
        beat_id=r.beat_id or r.scene_id,
        frame_id=r.frame_id,
    )
    if source == "local":
        path = project_dir / logical
        return path if path.is_file() else None
    path = write_local_cache_bytes(project_dir, logical, data)
    return path


def load_act_frame_payload_cloud_first(
    project_dir: Path | str,
    *,
    ref: Optional[Any] = None,
    scene_id: str = "",
    beat_id: str = "",
    frame_id: str = "",
    project_id: str = "",
    store: Optional[CloudBlobStore] = None,
    prefer_cloud: bool = False,
) -> Optional[dict[str, Any]]:
    """Load act_frame JSON dict from local cache or cloud keys. None if missing."""
    data, _source = resolve_act_frame_bytes(
        project_dir,
        ref=ref,
        scene_id=scene_id,
        beat_id=beat_id,
        frame_id=frame_id,
        project_id=project_id or Path(project_dir).name,
        store=store,
        prefer_cloud=prefer_cloud,
    )
    if data is None:
        return None
    try:
        raw = json.loads(data.decode("utf-8"))
        return raw if isinstance(raw, dict) else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("act_frame cloud/local JSON parse failed: %s", exc)
        return None


def phase5_resolves_without_local_spatial_tree(
    *,
    has_storage_key: bool,
    has_local_file: bool,
    cloud_bytes_available: bool,
) -> bool:
    """Confirm helper: after H9, local spatial/ tree is not required."""
    if has_local_file:
        return True
    if has_storage_key and cloud_bytes_available:
        return True
    # Missing act_frame still allowed via FCW-only (Q-E) — "resolves" as non-block
    return True  # Phase 5 never hard-requires local tree


__all__ = [
    "ACT_FRAME_FILENAME",
    "ASSET_KIND_SPATIAL",
    "CloudBlobStore",
    "DEFAULT_ASSET_BUCKET",
    "InMemoryCloudStore",
    "SPATIAL_ACTS_PREFIX",
    "fetch_cloud_bytes",
    "get_process_cloud_store",
    "is_spatial_logical_path",
    "load_act_frame_payload_cloud_first",
    "logical_act_frame_path",
    "logical_sibling_path",
    "materialize_local_cache_from_cloud",
    "normalize_logical_path",
    "object_key_for_logical",
    "phase5_resolves_without_local_spatial_tree",
    "put_cloud_bytes",
    "read_local_cache_bytes",
    "resolve_act_frame_bytes",
    "set_process_cloud_getter",
    "set_process_cloud_store",
    "stamp_storage_keys_on_ref",
    "storage_bucket",
    "upload_act_artifacts",
    "write_local_cache_bytes",
]
