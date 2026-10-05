from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import stat
import tempfile
import time
import unicodedata
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Awaitable, Callable, Mapping, TypedDict
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from uuid import UUID

import httpx

from core.file_lock import advisory_path_lock
from core.windows_path import path_for_io, path_is_file
from media.paths import (
    cast_composites_dir,
    entity_descriptor_from_relative_path,
    frame_composed_dir,
    frame_id_from_frame_image_path,
    frame_id_from_frame_video_path,
    location_primary_dir,
    media_content_type,
    prop_generated_dir,
    video_clips_dir,
)
from persistence.client import SupabaseRequestError
from persistence.economy import Economy
from core.logging import configure_logging, log_event
from core.morpheuswire_contracts import (
    onboarding_selection_recorded,
    reconcile_project_selection,
)

LOGGER = configure_logging("morpheuswire-runtime")

MORPHEUSWIRE_PROJECT_ASSETS_TABLE = "morpheuswire_project_assets"
MORPHEUSWIRE_PROJECT_EXPORTS_TABLE = "morpheuswire_project_exports"


class CompilerAssetStageSpec(TypedDict):
    """Explicit identity for an immutable compiler stage, never an index write."""

    ownerUserId: str
    assetId: str
    assetKind: str
    bucket: str
    contentType: str


def _validate_compiler_stage_spec(
    rel_path: str | Path, spec: CompilerAssetStageSpec, allowed_buckets: set[str],
) -> str:
    rel = rel_path.as_posix() if isinstance(rel_path, Path) else rel_path
    logical = PurePosixPath(rel)
    if (not rel or logical.is_absolute() or ".." in logical.parts or "\\" in rel
            or logical.as_posix() != rel or rel.startswith(("source_files/", "ms/"))):
        raise ValueError("compiler_publication_path_invalid")
    try:
        UUID(spec["ownerUserId"])
        UUID(spec["assetId"])
        if (spec["bucket"] not in allowed_buckets or not spec["assetKind"]
                or not spec["contentType"]):
            raise ValueError("invalid stage identity")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValueError("compiler_publication_identity_invalid") from exc
    return rel


_HYDRATE_LOCKS_MAX_SIZE = 200
_HYDRATE_LOCKS_TTL_SECONDS = 120.0

# Pillar 1.2 C — asset mirror cache integrity.
# Max retry attempts for mirror_remote_asset_to_cache when checksum
# validation fails in flight. First failure wipes the entry and retries
# once; second failure raises AssetCacheCorruption so the caller can
# decide whether to serve a placeholder (HTTP layer) or escalate
# (worker layer). Placeholders are NOT emitted at this layer —
# placeholders are an HTTP concern, never a worker cache concern.
_ASSET_MIRROR_MAX_ATTEMPTS = 2
_ASSET_MIRROR_BACKOFF_BASE_SECONDS = 1.0
_ASSET_MIRROR_BACKOFF_MAX_SECONDS = 10.0

# Supabase recommends its TUS route for files larger than 6 MiB. More
# importantly, hosted Storage enforces a separate standard-upload ceiling;
# a 17-page comic ZIP crossed it and failed with EntityTooLarge after every
# page had rendered. TUS chunks must be exactly 6 MiB except for the tail.
_RESUMABLE_UPLOAD_THRESHOLD_BYTES = 6 * 1024 * 1024
_TUS_CHUNK_SIZE_BYTES = 6 * 1024 * 1024
_TUS_VERSION = "1.0.0"
ASSET_SCAFFOLD_KINDS = (
    "source_file",
    "creative_output",
    "graph_artifact",
    "log_artifact",
    "project_file",
    "review",
)

# Story Atom writes its whole reasoning trail next to its output: one
# prompt/output/usage/problems/prefix file per agent per wave under
# `agents/`, and one markdown page per node under `map/`. None of it is
# read by the workspace snapshot — the snapshot opens
# `story_atom/<slug>/graph/project_graph.json` and reads nodes from there.
#
# `guess_asset_kind` has no prefix for these paths, so they all fall back to
# `project_file`, which IS in ASSET_SCAFFOLD_KINDS. The result measured on
# `short_film_orcids`: 2,203 assets in the scaffold set, of which 2,161 are
# Story Atom scratch — re-downloaded on every refresh tick at concurrency 4,
# which put the workspace fetch past the Studio's 75s deadline and made the
# project impossible to open at all. The snapshot itself builds in 1.58s.
#
# Skip the two heavy subtrees and keep everything else Story Atom writes
# (`graph/`, `wiki/`, `intake/`, `status.json`, `usage.json`, the reports),
# so the sockets still have the graph they read from.
_SCAFFOLD_SKIP_STORY_ATOM_SEGMENTS = ("map", "agents")

# The same shape as the Story Atom scratch above. Packaged reference grids are
# staged under a hidden `.morpheus-staging/` cache beside the producer's output;
# it is rebuilt per run and no read replica opens it. `guess_asset_kind` has no
# prefix for those paths either, so every file lands in `project_file` and rides
# into the scaffold set. Measured on `orchid_short_film_e2e_0820`: 148 rows /
# 20.6 MB, 104 of them PNGs, and because the web read path force-refreshes they
# were all re-fetched on every workspace open — 104 of 183 downloads, ~57% of
# the hydrate, for bytes nothing reads.
#
# Both spellings are listed because `_normalize_rel_path` strips the leading dot
# (`lstrip("./")` drops a character set, not a `./` prefix), so rows registered
# today carry the undotted name while the producer writes the dotted one.
_SCAFFOLD_SKIP_MEDIA_SUFFIXES = frozenset({
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".bmp",
    ".svg",
    ".mp4",
    ".mov",
    ".webm",
    ".avi",
    ".zip",
    ".tar",
    ".gz",
})
_SCAFFOLD_SKIP_ROOT_SEGMENTS = ("morpheus-staging", ".morpheus-staging")
_LEGACY_NARRATIVE_GRAPH_PATHS = frozenset(
    {"graph/narrative_graph.v5.json", "graph/narrative_graph.json"}
)


def _is_story_atom_graph_asset_path(rel_path: str | Path) -> bool:
    """Whether an asset row is an authored Story Atom graph package."""
    rel = _normalize_rel_path(rel_path)
    parts = rel.split("/")
    return (
        len(parts) >= 4
        and parts[0] == "story_atom"
        and parts[-2] == "graph"
        and parts[-1].startswith("project_graph")
        and parts[-1].endswith(".json")
    )


def _is_story_atom_coordination_asset_path(rel_path: str | Path) -> bool:
    """Whether a Story Atom file is a mutable authoring/package contract.

    These JSON files are written together by the authoring subprocess. A web
    force-refresh must not restore an older Storage copy over one of them while
    the subprocess is between authoring and its durable upload. Cold replicas
    still download them, and a genuinely newer remote timestamp still wins.
    """
    rel = _normalize_rel_path(rel_path)
    parts = rel.split("/")
    return (
        len(parts) >= 4
        and parts[0] == "story_atom"
        and parts[-2] == "graph"
        and parts[-1].endswith(".json")
    )


_SA_AUTHORED_PREFIXES = (
    "beat_",
    "page_",
    "panel_",
    "cut_",
    "frame_",
    "evt_",
    "image_",
)


def _authored_counts_from_graph_bytes(raw: bytes) -> dict[str, int]:
    counts = {prefix: 0 for prefix in _SA_AUTHORED_PREFIXES}
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        return counts
    nodes = payload.get("nodes") if isinstance(payload, dict) else None
    if not isinstance(nodes, list):
        return counts
    for node in nodes:
        if not isinstance(node, dict):
            continue
        cid = str(node.get("cid") or node.get("id") or "").strip()
        for prefix in _SA_AUTHORED_PREFIXES:
            if cid.startswith(prefix):
                counts[prefix] += 1
                break
    return counts


def _local_story_atom_graph_is_ahead(target: Path, remote: bytes) -> bool:
    """True when the on-disk SA package has authored nodes Storage lacks."""
    try:
        local = _read_bytes(target) if _path_is_file(target) else b""
    except OSError:
        return False
    if not local:
        return False
    local_counts = _authored_counts_from_graph_bytes(local)
    remote_counts = _authored_counts_from_graph_bytes(remote)
    return any(local_counts[prefix] > remote_counts[prefix] for prefix in local_counts)


def _is_story_atom_graph_file(target: Path) -> bool:
    return (
        target.name.startswith("project_graph")
        and target.name.endswith(".json")
        and target.parent.name == "graph"
        and "story_atom" in target.parts
    )


def _is_story_atom_store_asset_path(rel_path: str | Path) -> bool:
    """Whether ``rel_path`` is Story Atom's canonical SQLite checkpoint.

    Generic SQLite files remain excluded from project persistence because a
    tree sync may race an open writer.  Story Atom is the one deliberate
    exception. Tree-sync callers opt into it only after the authoring subprocess
    has exited; the semantic journal may instead upload a SQLite backup taken
    under Story Atom's store lock before its first paid submission. The
    checkpoint lives in Supabase Object Storage; it is never a durable local
    project store.
    """
    rel = _normalize_rel_path(rel_path)
    parts = rel.split("/")
    return (
        len(parts) == 3
        and parts[0] == "story_atom"
        and bool(parts[1])
        and parts[2] == "store.db"
    )


def _local_story_atom_ready(project_dir: Path) -> bool:
    try:
        from core.storyatom_paths import find_story_atom_sandbox

        return find_story_atom_sandbox(project_dir) is not None
    except Exception:  # noqa: BLE001 - callers safely retain legacy behavior
        return False


def _merge_hydrated_production_state(target: Path, remote: bytes) -> bytes:
    """Union a downloaded production state with the local one, local winning.

    Returns ``remote`` unchanged for every other file, and for anything that
    does not parse as a state — a hydrate that cannot merge must still deliver
    the file rather than fail.

    Local rows win because they are the newer statement of fact: a render or an
    adoption stamped them on this machine since the last sync. Remote rows fill
    in cids the local copy has never seen, which is what makes this a refresh
    rather than a no-op.
    """
    if target.name != "production_state.json" or target.parent.name != "graph":
        return remote
    try:
        remote_state = json.loads(remote.decode("utf-8"))
        local_state = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return remote
    if not isinstance(remote_state, dict) or not isinstance(local_state, dict):
        return remote

    artifacts = {
        str(cid): dict(row)
        for cid, row in (remote_state.get("artifacts") or {}).items()
        if isinstance(row, dict)
    }
    for cid, row in (local_state.get("artifacts") or {}).items():
        if isinstance(row, dict) and str(cid).strip():
            remote_row = dict(artifacts.get(str(cid), {}))
            remote_updated = _parse_iso_timestamp_seconds(
                str(remote_row.get("updated_at") or "")
            )
            local_updated = _parse_iso_timestamp_seconds(
                str(row.get("updated_at") or "")
            )
            remote_wins = bool(
                remote_updated is not None
                and (local_updated is None or remote_updated > local_updated)
            )
            merged_row = (
                {**row, **remote_row}
                if remote_wins
                else {**remote_row, **row}
            )
            dialogue_status = str(merged_row.get("dialogue_status") or "").strip().lower()
            if (
                dialogue_status
                in {
                    "dialogue_incomplete",
                    "dialogue_unverified",
                    "dialogue_check_failed",
                }
                and merged_row.get("dialogue_verified") is not True
            ):
                # A local web replica may still say ``status=complete`` solely
                # because the MP4 exists, while the durable row already carries
                # the newer Whisper verdict. Preserve local media pointers, but
                # never let that stale availability bit erase the verdict and
                # then get uploaded back to Storage. The verdict is advisory
                # (docs/01-architecture/Reliability Contract.md rule 2): the
                # delivered clip carries it as a warning, and a legacy
                # ``dialogue_incomplete`` row is lifted the same way.
                merged_row["status"] = "complete_with_dialogue_verification_warning"
            artifacts[str(cid)] = merged_row

    merged = {**remote_state, **local_state, "artifacts": artifacts}
    logging.getLogger(__name__).info(
        "production_state_hydrate_merged path=%s remote_rows=%d local_rows=%d merged_rows=%d",
        target,
        len(remote_state.get("artifacts") or {}),
        len(local_state.get("artifacts") or {}),
        len(artifacts),
    )
    return json.dumps(merged, ensure_ascii=False, indent=2).encode("utf-8")


def is_scaffold_hydrate_path(rel: str) -> bool:
    """Should `rel` be pulled down on a scaffold-only (web read path) hydrate?

    Only excludes producer scratch: Story Atom's per-agent and per-node trail,
    the staged reference-grid cache, and bulk media binaries that are loaded
    via signed URLs from Supabase CDN. Everything else stays in scope: a
    coordination file that silently stopped arriving is a blank tab with nothing
    logged, which is the failure this whole surface already exists to avoid.
    """
    if not rel:
        return False
    # The worker's full hydrate needs the canonical Story Atom checkpoint to
    # resume later waves. Web/read replicas never open it and must not pull a
    # potentially large SQLite object on every force-refreshed workspace read.
    if _is_story_atom_store_asset_path(rel):
        return False
    if PurePosixPath(rel).suffix.lower() in _SCAFFOLD_SKIP_MEDIA_SUFFIXES:
        return False
    parts = rel.split("/")
    if parts[0] in _SCAFFOLD_SKIP_ROOT_SEGMENTS:
        return False
    # story_atom/<sandbox_slug>/<segment>/...
    if len(parts) > 3 and parts[0] == "story_atom":
        return parts[2] not in _SCAFFOLD_SKIP_STORY_ATOM_SEGMENTS
    return True
_TRANSFORMABLE_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
_TRANSFORM_RESIZE_MODES = {"cover", "contain", "fill"}


def _env_truthy(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def _positive_int_env(*names: str, default: int) -> int:
    for name in names:
        raw = str(os.getenv(name) or "").strip()
        if not raw:
            continue
        try:
            value = int(raw)
        except ValueError:
            continue
        if value > 0:
            return value
    return default


def _win_long_path(path: Path | str) -> str:
    """Return a Windows extended-length path (``\\\\?\\…``) when needed.

    Owner-scoped project trees under
    ``~/.morpheuswire-local-data/projects/<uuid>/<project_id>/story_atom/...``
    routinely hit the legacy 260-char MAX_PATH limit. Extended paths allow
    atomic hydrate writes past that ceiling when long-path awareness is off.
    """
    raw = str(path)
    if os.name != "nt":
        return raw
    # Already extended / device path.
    if raw.startswith("\\\\?\\") or raw.startswith("\\\\.\\"):
        return raw
    abs_path = os.path.abspath(raw)
    if abs_path.startswith("\\\\"):
        # UNC → \\?\UNC\server\share\...
        return "\\\\?\\UNC\\" + abs_path.lstrip("\\")
    return "\\\\?\\" + abs_path


def _path_exists(path: Path | str) -> bool:
    """``Path.exists`` is false for paths past legacy MAX_PATH on Windows."""
    raw = str(path)
    if os.name != "nt":
        return Path(raw).exists()
    if os.path.exists(raw):
        return True
    try:
        return os.path.exists(_win_long_path(raw))
    except OSError:
        return False


def _path_is_file(path: Path | str) -> bool:
    raw = str(path)
    if os.name != "nt":
        return Path(raw).is_file()
    if os.path.isfile(raw):
        return True
    try:
        return os.path.isfile(_win_long_path(raw))
    except OSError:
        return False


def _read_bytes(path: Path | str) -> bytes:
    """Read a local file, including Windows paths past legacy MAX_PATH."""
    raw = str(path)
    try:
        return Path(raw).read_bytes()
    except OSError:
        if os.name != "nt":
            raise
        with open(_win_long_path(raw), "rb") as handle:
            return handle.read()


def _path_stat_mtime(path: Path | str) -> float | None:
    raw = str(path)
    try:
        return os.stat(raw).st_mtime
    except OSError:
        if os.name != "nt":
            return None
        try:
            return os.stat(_win_long_path(raw)).st_mtime
        except OSError:
            return None


def _makedirs(path: Path | str, *, exist_ok: bool = True) -> None:
    raw = str(path)
    if os.name != "nt":
        Path(raw).mkdir(parents=True, exist_ok=exist_ok)
        return
    try:
        Path(raw).mkdir(parents=True, exist_ok=exist_ok)
        return
    except OSError:
        pass
    os.makedirs(_win_long_path(raw), exist_ok=exist_ok)


def _utime_path(path: Path | str, times: tuple[float, float]) -> None:
    raw = str(path)
    try:
        os.utime(raw, times)
        return
    except OSError:
        if os.name != "nt":
            raise
        os.utime(_win_long_path(raw), times)


def _short_temp_dir() -> str:
    """Prefer the process TMP / local-data tmp so same-volume replace works."""
    for key in ("TMP", "TEMP", "TMPDIR"):
        raw = str(os.getenv(key) or "").strip()
        if raw:
            try:
                Path(raw).mkdir(parents=True, exist_ok=True)
                return raw
            except OSError:
                continue
    return tempfile.gettempdir()


def _write_bytes_atomic(target: Path, content: bytes) -> None:
    """Publish bytes to ``target`` without tripping Windows MAX_PATH.

    Hydration previously used ``.{target.name}.{pid}.tmp``.  On Windows a
    valid 249-character final path therefore became a 260-character temp
    path and failed before ``os.replace`` when long paths were disabled.

    Under deep owner-scoped ``story_atom/...`` trees the *parent* directory
    alone is often ~247 chars, so even a short ``.mw-XXXX.tmp`` name under
    that parent exceeds 260 and ``mkstemp(dir=parent)`` raises
    ``FileNotFoundError``. On Windows we therefore:

    1. Ensure the destination parent with extended-length ``makedirs``.
    2. Create the temp file under a short temp directory (process TMP).
    3. ``os.replace`` via ``\\\\?\\…`` onto the long final path (same volume
       when TMP lives under ``~/.morpheuswire-local-data/tmp``).
    """
    target_mode: int | None = None
    if os.name != "nt":
        try:
            target_mode = stat.S_IMODE(target.stat().st_mode)
        except FileNotFoundError:
            # Keep mkstemp's secure creation mode for a new target.  Applying
            # a hard-coded 0644 here would bypass a restrictive process umask
            # and make hydrated user assets more broadly readable than the
            # write path this helper replaced.
            target_mode = None
    parent = target.parent
    _makedirs(parent, exist_ok=True)

    if os.name == "nt":
        # Never mkstemp under a deep parent: parent+temp name routinely
        # exceeds MAX_PATH even when the final basename alone would fit
        # under an extended-path open.
        temp_dir = _short_temp_dir()
        fd, tmp_name = tempfile.mkstemp(
            dir=temp_dir,
            prefix=".mw-",
            suffix=".tmp",
        )
    else:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(parent),
            prefix=".mw-",
            suffix=".tmp",
        )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(content)
        if os.name != "nt" and target_mode is not None:
            os.chmod(tmp_path, target_mode)
        if os.name == "nt":
            source = _win_long_path(tmp_path)
            destination = _win_long_path(target)
            for attempt in range(20):
                try:
                    os.replace(source, destination)
                    break
                except PermissionError:
                    if attempt == 19:
                        raise
                    time.sleep(0.05 * (attempt + 1))
        else:
            os.replace(tmp_path, target)
        # Successful replace consumes tmp_path; clear so finally is a no-op.
        tmp_path = Path("")
    finally:
        if fd >= 0:
            os.close(fd)
        if tmp_path and str(tmp_path):
            try:
                if os.name == "nt":
                    os.unlink(_win_long_path(tmp_path))
                else:
                    tmp_path.unlink(missing_ok=True)
            except FileNotFoundError:
                pass
            except OSError:
                with suppress(OSError):
                    tmp_path.unlink(missing_ok=True)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AssetCacheCorruption(Exception):
    """Raised when an asset mirror fetch repeatedly fails checksum validation.

    Structured escalation: the mirror cache refuses to serve a
    corrupted byte-string to the pipeline. The caller must decide
    whether to fall back (HTTP placeholder) or propagate (worker
    failure classification). Pillar 1.2 C.
    """

    def __init__(
        self,
        rel_path: str,
        *,
        expected_sha: str,
        actual_sha: str,
        attempts: int,
        cause: BaseException | None = None,
    ) -> None:
        super().__init__(
            f"asset_cache_corruption rel_path={rel_path!r} "
            f"expected_sha={expected_sha[:16]!r} actual_sha={actual_sha[:16]!r} "
            f"attempts={attempts}"
        )
        self.rel_path = rel_path
        self.expected_sha = expected_sha
        self.actual_sha = actual_sha
        self.attempts = attempts
        self.cause = cause


def _parse_iso_timestamp_seconds(value: str) -> float | None:
    """Parse a Postgres/ISO-8601 timestamp into a UNIX epoch float."""
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def _normalize_rel_path(value: str | Path) -> str:
    """Project-relative POSIX path that can be joined onto a project dir.

    A leading dot is significant: producers write hidden scratch beside their
    output (`.pipeline/staging/`, `.morpheus-staging/`). The previous
    `lstrip("./")` stripped a character *set* rather than a `./` prefix, so
    every root-level hidden path was silently renamed — `.morpheus-staging`
    was stored as `morpheus-staging` and restored to a directory the producer
    never reads, and the `.pipeline/staging/` exclusion in
    `should_persist_rel_path` could never match its own normalised input.

    That strip was also the only thing keeping `..` from climbing out of the
    project dir once a stored logical path is joined back on, so resolve the
    traversal explicitly instead. Doing it segment-wise also closes the case
    the old form missed entirely: it only ever looked at the *start* of the
    string, so an interior `a/../b` survived untouched.
    """
    parts: list[str] = []
    # Stored/requested paths may originate on Windows even on a Linux worker.
    # Normalize both separators before applying traversal and ownership rules.
    for part in str(value).replace("\\", "/").split("/"):
        if not part or part == ".":
            continue
        if part == "..":
            # Resolve within the tree; a climb above the root is dropped
            # rather than escaping it.
            if parts:
                parts.pop()
            continue
        parts.append(part)
    return "/".join(parts)


def _stamp_local_production_storage_pointer(
    project_dir: Path,
    logical_path: str,
    asset_row: dict[str, Any],
) -> int:
    """Attach one uploaded object to matching local production artifact rows.

    Persistence deliberately knows nothing about Story Atom node shapes. The
    producer has already authored each CID row and its logical artifact path;
    this boundary only records that those exact bytes reached durable Storage.
    """
    state_path = project_dir / "graph" / "production_state.json"
    if not state_path.is_file():
        return 0
    with advisory_path_lock(state_path):
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return 0
        artifacts = state.get("artifacts")
        if not isinstance(artifacts, dict):
            return 0
        logical = _normalize_rel_path(logical_path)
        bucket = str(asset_row.get("storage_bucket") or "").strip()
        object_path = str(asset_row.get("storage_object_path") or "").strip()
        if not logical or not bucket or not object_path:
            return 0

        changed = 0
        for cid, original in list(artifacts.items()):
            if not isinstance(original, dict):
                continue
            primary_match = any(
                _normalize_rel_path(original.get(field) or "") == logical
                for field in ("image_artifact_id", "video_artifact_id", "artifact_id")
            )
            existing_objects = original.get("storage_objects")
            indexed_match = (
                isinstance(existing_objects, dict) and logical in existing_objects
            )
            if not primary_match and not indexed_match:
                continue
            row = dict(original)
            storage_objects = (
                dict(existing_objects) if isinstance(existing_objects, dict) else {}
            )
            storage_objects[logical] = {
                "storage_bucket": bucket,
                "storage_object_path": object_path,
            }
            row["storage_objects"] = storage_objects
            if primary_match or not str(row.get("storage_object_path") or "").strip():
                row["storage_bucket"] = bucket
                row["storage_object_path"] = object_path
            if row != original:
                artifacts[str(cid)] = row
                changed += 1

        if changed:
            revision = state.get("revision")
            state["revision"] = (
                revision + 1
                if isinstance(revision, int) and not isinstance(revision, bool)
                else 1
            )
            _write_bytes_atomic(
                state_path,
                (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode(
                    "utf-8"
                ),
            )
        return changed


_STORAGE_COMPONENT_UNICODE_ALIASES = {
    "θ": "theta",
    "Θ": "Theta",
}
_STORAGE_COMPONENT_UNSAFE_RE = re.compile(r"[^A-Za-z0-9._=-]+")
_STORAGE_COMPONENT_REPEAT_RE = re.compile(r"_+")


def _storage_safe_component(value: str) -> str:
    text = str(value or "").strip()
    for source, replacement in _STORAGE_COMPONENT_UNICODE_ALIASES.items():
        text = text.replace(source, replacement)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = _STORAGE_COMPONENT_UNSAFE_RE.sub("_", text)
    text = _STORAGE_COMPONENT_REPEAT_RE.sub("_", text).strip("._ ")
    return text or "asset"


def _storage_safe_object_path(value: str | Path) -> str:
    normalized = _normalize_rel_path(value)
    return "/".join(_storage_safe_component(part) for part in normalized.split("/") if part)


def _supports_image_transform(object_path: str) -> bool:
    return Path(object_path).suffix.lower() in _TRANSFORMABLE_IMAGE_SUFFIXES


def _build_transform_payload(
    *,
    width: int | None,
    height: int | None,
    resize: str | None,
    quality: int | None,
    output_format: str | None,
) -> dict[str, Any]:
    transform: dict[str, Any] = {}
    if isinstance(width, int) and width > 0:
        transform["width"] = max(16, min(width, 2048))
    if isinstance(height, int) and height > 0:
        transform["height"] = max(16, min(height, 2048))
    if isinstance(resize, str) and resize.lower() in _TRANSFORM_RESIZE_MODES:
        transform["resize"] = resize.lower()
    if isinstance(quality, int) and 1 <= quality <= 100:
        transform["quality"] = quality
    if isinstance(output_format, str) and output_format.lower() in {"jpeg", "png", "webp"}:
        transform["format"] = output_format.lower()
    return transform


def guess_asset_kind(rel_path: str | Path) -> str:
    rel = _normalize_rel_path(rel_path)
    if rel.startswith("source_files/"):
        return "source_file"
    if rel.startswith("creative_output/"):
        return "creative_output"
    if rel.startswith("graph/"):
        return "graph_artifact"
    if rel.startswith("cast/"):
        return "cast_asset"
    if rel.startswith("locations/"):
        return "location_asset"
    if rel.startswith("props/"):
        return "prop_asset"
    if rel.startswith("comic/pages/") and Path(rel).suffix.lower() in {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
    }:
        return "comic_page"
    if rel.startswith("storyboard/"):
        return "storyboard_asset"
    if rel.startswith(f"{frame_composed_dir()}/"):
        return "frame_image"
    if rel.startswith("frames/composed_video_input/"):
        return "frame_image"
    if rel.startswith("cast/composites_video_input/"):
        return "cast_asset"
    if rel.startswith("frames/prompts/"):
        return "frame_prompt"
    if rel.startswith("frames/ref_packs/"):
        return "frame_prompt"
    if rel.startswith(f"{video_clips_dir()}/"):
        return "video_clip"
    if rel.startswith("video/prompts/"):
        return "video_prompt"
    if rel.startswith("video/export/"):
        return "video_export"
    if rel.startswith("reports/"):
        return "report_artifact"
    if rel.startswith("logs/"):
        return "log_artifact"
    return "project_file"


# Artifact classes whose Supabase upload is best-effort during a tree sync.
# These are derivative / observability files that every run regenerates from
# canonical sources: reference-pack sidecar images (`build_reference_pack`
# rebuilds them per frame from the canonical cast/location/prop composites),
# report artifacts, and log streams. Losing one upload costs an inspection
# artifact, not project state — so a flaky Storage 400/5xx on one of these
# must NOT abort the whole sync pass (which, in the worker, escalates to
# `worker_mid_phase_sync_failed` / kills the partial-output upload after a
# pipeline failure — the D4/G4 coupling that stranded a 36-frame project on
# one ref-pack PUT 400, 2026-07-01 20:4x UTC).
#
# Deliberately NOT in this list (kept fatal on upload failure) because a
# downstream phase or the web pod hydrates them back from Supabase:
# manifest / graph artifacts, creative_output, frames/composed media,
# frames/prompts payloads (phase-5 input), video clips/exports, cast/
# location/prop composites, source files, and project scaffolding.
_NONESSENTIAL_SYNC_REL_PREFIXES = (
    "frames/ref_packs/",
    "video/ref_packs/",
    "reports/",
    "logs/",
)

# Carved back OUT of the `reports/` sweep above. These are spend control-plane
# state, not regenerable reports: the gate voucher is the durable record of the
# operator's consent to spend money, and it is the ONLY input
# `bind_spend_authorization_from_gate_approval` can rebind a drifted plan hash
# against. Swallowing its upload failure let a tree sync report success while
# the paid stage was left unrenderable -- the worker then burned several minutes
# of authoring before dying on SpendAuthorizationError (live 2026-07-27).
_ESSENTIAL_SYNC_REL_PREFIXES = (
    "reports/media_spend_gate_approvals/",
    "reports/media_spend_authorizations/",
)


def is_nonessential_sync_rel(rel_path: str | Path) -> bool:
    rel = _normalize_rel_path(rel_path)
    if rel.startswith(_ESSENTIAL_SYNC_REL_PREFIXES):
        return False
    return rel.startswith(_NONESSENTIAL_SYNC_REL_PREFIXES)


def _is_ephemeral_story_atom_rel_path(rel_path: str | Path) -> bool:
    """Return true for attempt-local Story Atom recovery/control artifacts.

    Recovery directories are deliberately retained on the worker filesystem so
    an operator can inspect or restore a failed migration.  They are not a
    second canonical sandbox and must never be copied into durable project
    storage.  The execution-frontier receipt is likewise scoped to one claimed
    attempt; hydrating an older receipt can overwrite the active claim's exact
    wave suffix and route a retry back onto already-settled work.
    """
    rel = _normalize_rel_path(rel_path)
    parts = tuple(part.lower() for part in rel.split("/") if part)
    if not parts or parts[0] != "story_atom":
        return False
    if parts[-1] == ".morpheuswire_execution_frontier.json":
        return True
    return any(".orphaned-" in part or ".migrating-" in part for part in parts[1:])


def should_persist_rel_path(rel_path: str | Path) -> bool:
    rel = _normalize_rel_path(rel_path)
    if not rel:
        return False
    # CloudArtifacts owns content-addressed production artifacts. Generic sync
    # must never replace their immutable key and provenance with scratch data.
    if rel.startswith("ms/"):
        return False
    if rel.startswith((".cache/", "cache/", "__pycache__/")):
        return False
    # Runtime logs can contain provider/user text from older code paths. Health
    # and lifecycle metadata is persisted through structured database tables;
    # raw log files are never project assets.
    if rel.startswith("logs/"):
        return False
    # Assembled film/trailer MP4s are browser downloads, not project assets.
    # Clips stay durable; the stitch is rebuilt per request.
    if rel.startswith("video/export/"):
        return False
    if rel.startswith(".pipeline/staging/"):
        return False
    # Staged reference grids are rebuilt from the graph on every packaging run
    # and no consumer reads them back, so they are scratch in the same sense as
    # `.pipeline/staging/` above. They were being uploaded (and counted into the
    # web scaffold set) only because normalisation used to erase the leading dot
    # and this rule never saw the path it was written for.
    if rel.startswith((".morpheus-staging/", "morpheus-staging/")):
        return False
    if rel.startswith("dispatch/manifest_queue/"):
        return False
    if rel.startswith("graph/assembly_queue/"):
        return False
    if _is_ephemeral_story_atom_rel_path(rel):
        return False
    # The workflow ledger database is a live local SQLite/WAL set. Uploading a
    # database while a transaction is active can produce a torn remote copy,
    # and web replicas do not need it. Portable JSON/Markdown reports under
    # observability/ remain eligible for project-assets persistence.
    if rel.startswith("observability/workflow_ledger.sqlite3"):
        return False
    basename = rel.rsplit("/", 1)[-1]
    # Atomic-write scratch files are never durable project artifacts.  A tree
    # sync racing a writer must ignore them instead of uploading an incomplete
    # source or holding it open while the writer publishes the final file.
    if basename.lower().endswith((".tmp", ".partial", ".lock")):
        return False
    if basename.endswith((
        ".sqlite", ".sqlite3", ".sqlite-wal", ".sqlite-shm",
        ".sqlite3-wal", ".sqlite3-shm", ".db", ".db-wal", ".db-shm",
    )):
        return False
    if basename in {".gitkeep", "gitkeep"}:
        return False
    return True


class Assets(Economy):
    _IMAGE_TRANSFORM_RETRY_SECONDS = 300.0

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._image_transform_available: bool | None = None
        self._image_transform_retry_at = 0.0
        self._image_transform_probe_lock = asyncio.Lock()
        self._image_transform_failure_logged = False

    async def _create_transformed_signed_url(
        self,
        *,
        bucket: str,
        encoded_path: str,
        object_path: str,
        ttl: int,
        transform: dict[str, Any],
    ) -> str | None:
        """Probe transform support once, then circuit-break repeated failures."""

        async def request_transform() -> str:
            response = await self._request(
                "POST",
                f"/storage/v1/object/sign/{bucket}/{encoded_path}",
                headers=self._headers({"content-type": "application/json"}),
                json={"expiresIn": ttl, "transform": transform},
                suppress_error_log=True,
            )
            data = response.json()
            signed = (
                data.get("signedURL")
                or data.get("signedUrl")
                or data.get("signed_url")
                or (data.get("data") or {}).get("signedURL")
                or (data.get("data") or {}).get("signedUrl")
            )
            if not signed:
                raise RuntimeError("Supabase transform response missing signed URL")
            return self._signed_response_url(str(signed), None)

        now = time.monotonic()
        if self._image_transform_available is False and now < self._image_transform_retry_at:
            return None

        try:
            if self._image_transform_available is True:
                return await request_transform()

            async with self._image_transform_probe_lock:
                now = time.monotonic()
                if self._image_transform_available is False and now < self._image_transform_retry_at:
                    return None
                transformed_url = await request_transform()
                self._image_transform_available = True
                self._image_transform_retry_at = 0.0
                self._image_transform_failure_logged = False
                return transformed_url
        except Exception as exc:
            error_text = str(exc)
            self._image_transform_available = False
            self._image_transform_retry_at = time.monotonic() + self._IMAGE_TRANSFORM_RETRY_SECONDS
            # A live endpoint can fail after an earlier successful probe. Many
            # in-flight image requests then reach this block together; emit one
            # operational signal, not one warning per thumbnail/object path.
            if not self._image_transform_failure_logged:
                self._image_transform_failure_logged = True
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "persistence_image_transform_unavailable_fallback_to_original",
                    bucket=bucket,
                    transform=transform,
                    retry_after_seconds=self._IMAGE_TRANSFORM_RETRY_SECONDS,
                    permanently_disabled=False,
                    error=error_text[:300],
                )
            return None

    async def get_asset_by_rel_path(self, project_id: str, rel_path: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            MORPHEUSWIRE_PROJECT_ASSETS_TABLE,
            filters={
                "project_id": f"eq.{project_id}",
                "logical_path": f"eq.{_normalize_rel_path(rel_path)}",
                "limit": "1",
            },
        )
        return rows[0] if rows else None

    async def delete_asset_by_rel_path(self, project_id: str, rel_path: str) -> dict[str, Any] | None:
        """Delete a single logical asset-index row.

        Used when an entity upload is normalized from JPG/WebP/etc. to the
        canonical PNG path. The Storage object may still exist as an orphan,
        but deleting the index row prevents signed-URL lookup and graph overlay
        from reviving the stale sibling.
        """
        normalized = _normalize_rel_path(rel_path)
        response = await self._request(
            "DELETE",
            f"/rest/v1/{MORPHEUSWIRE_PROJECT_ASSETS_TABLE}",
            params={
                "project_id": f"eq.{project_id}",
                "logical_path": f"eq.{normalized}",
            },
            headers=self._headers({"Prefer": "return=representation"}),
        )
        try:
            data = response.json() if response.content else []
        except Exception:  # noqa: bare-except-ok
            data = []
        return data[0] if isinstance(data, list) and data else None

    async def list_project_assets(
        self,
        project_id: str,
        *,
        asset_kinds: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        filters: dict[str, str] = {
            "project_id": f"eq.{project_id}",
            "order": "logical_path.asc",
        }
        if asset_kinds:
            # PostgREST `in.(...)` filter — narrows the pull so scaffold
            # rehydration skips 100 frame PNGs in the DB round trip itself.
            joined = ",".join(kind.strip() for kind in asset_kinds if kind.strip())
            if joined:
                filters["asset_kind"] = f"in.({joined})"
        # PostgREST caps a single response at its configured max-rows (1000 by
        # default). A project can hold far more asset rows than that once video
        # clips, logs, prompts, and creative output accumulate (1250+ is common),
        # and because rows are ordered by logical_path.asc the alphabetically-late
        # paths — props/, reports/, source_files/, video/clips/, video/prompts/ —
        # are exactly the ones truncated past the cap. That silently dropped every
        # video clip from the featured-demo walkthrough media pool (no signed clip
        # URLs) and from scaffold rehydration (clips never downloaded). Page through
        # with limit/offset so the full asset set is returned for ANY project,
        # whatever its size or which project is declared the walkthrough demo.
        page_size = 1000
        offset = 0
        rows: list[dict[str, Any]] = []
        while True:
            page = await self.select_rows(
                MORPHEUSWIRE_PROJECT_ASSETS_TABLE,
                filters={**filters, "limit": str(page_size), "offset": str(offset)},
            )
            rows.extend(page)
            if len(page) < page_size:
                break
            offset += page_size
        return rows

    # Asset kinds published under content-addressed object keys. Their logical
    # project path is mutable, but each checksum gets a distinct Storage object;
    # that makes year-long immutable CDN caching safe and preserves the prior
    # bytes if the asset-row pointer update fails.
    _IMMUTABLE_ASSET_KINDS = frozenset({
        "frame_image",
        "frame_prompt",
        "video_clip",
        "video_prompt",
        "video_export",
        "cast_asset",
        "location_asset",
        "prop_asset",
        "storyboard_asset",
    })

    @staticmethod
    def _cache_control_for_kind(asset_kind: str) -> str:
        if asset_kind in Assets._IMMUTABLE_ASSET_KINDS:
            return "public, max-age=31536000, immutable"
        return "3600"

    async def _upload_storage_object(
        self,
        bucket: str,
        object_path: str,
        content: bytes,
        *,
        content_type: str,
        cache_control: str = "3600",
    ) -> None:
        # Use PUT, not POST. Supabase Storage's POST endpoint is "create new"
        # semantics — it returns a 400 Bad Request from the edge proxy
        # (HTML, not JSON) on the first write of a path even with
        # `x-upsert: true`, intermittently, and only PUT reliably honours
        # the upsert intent. This was the live "Worker error: Supabase
        # request failed: POST /storage/v1/object/project-assets/...
        # /graph/narrative_graph.json -> 400" symptom on Phase 2 first runs
        # (2026-04-27 reproduction on project verify_10frame_fix_*). Retry
        # of the same row succeeded only because the second call hit
        # update-existing semantics by then. PUT collapses both paths into
        # one idempotent upsert that matches what every caller actually
        # wants.
        bucket = str(bucket or "").strip()
        object_path = str(object_path or "").strip().lstrip("/")
        if not bucket:
            raise ValueError("_upload_storage_object refusing empty storage bucket")
        if not object_path:
            raise ValueError(f"_upload_storage_object refusing empty object path for bucket {bucket}")
        if not content:
            # Empty payloads were the second observed failure mode — Supabase
            # / its WAF rejects 0-byte POST bodies before reaching the storage
            # handler, surfacing as an opaque HTML 400. Treat empty content
            # as a programmer error and surface a clear message instead of a
            # mysterious upstream 400.
            raise ValueError(
                f"_upload_storage_object refusing empty content for "
                f"{bucket}/{object_path}"
            )
        if len(content) > _RESUMABLE_UPLOAD_THRESHOLD_BYTES:
            await self._upload_storage_object_resumable(
                bucket,
                object_path,
                content,
                content_type=content_type,
                cache_control=cache_control,
            )
            return
        encoded = quote(object_path, safe="/")
        await self._request(
            "PUT",
            f"/storage/v1/object/{bucket}/{encoded}",
            headers=self._headers(
                {
                    "x-upsert": "true",
                    "content-type": content_type or "application/octet-stream",
                    "cache-control": cache_control,
                }
            ),
            content=content,
        )

    @staticmethod
    def _tus_upload_metadata(**values: str) -> str:
        return ",".join(
            f"{key} {base64.b64encode(str(value).encode('utf-8')).decode('ascii')}"
            for key, value in values.items()
        )

    async def _upload_storage_object_resumable(
        self,
        bucket: str,
        object_path: str,
        content: bytes,
        *,
        content_type: str,
        cache_control: str,
    ) -> None:
        """Upload one large object through Supabase Storage's TUS protocol.

        A lost PATCH response is ambiguous: the server may already have
        committed that chunk. If the automatic request retry receives a 409,
        or transport retries are exhausted, HEAD the upload URL and continue
        from the server's authoritative offset instead of duplicating bytes.
        """
        metadata = self._tus_upload_metadata(
            bucketName=bucket,
            objectName=object_path,
            contentType=content_type or "application/octet-stream",
            cacheControl=cache_control,
        )
        created = await self._request(
            "POST",
            "/storage/v1/upload/resumable",
            headers=self._headers(
                {
                    "Tus-Resumable": _TUS_VERSION,
                    "Upload-Length": str(len(content)),
                    "Upload-Metadata": metadata,
                    "x-upsert": "true",
                }
            ),
            content=b"",
        )
        location = str(created.headers.get("location") or "").strip()
        if not location:
            raise RuntimeError(
                "Supabase resumable upload created no Location header for "
                f"{bucket}/{object_path}"
            )
        parsed = urlsplit(location)
        upload_path = urlunsplit(("", "", parsed.path, parsed.query, ""))
        if not upload_path.startswith("/storage/v1/upload/resumable/"):
            raise RuntimeError(
                "Supabase resumable upload returned an unexpected Location for "
                f"{bucket}/{object_path}"
            )

        log_event(
            LOGGER,
            logging.INFO,
            "supabase_resumable_upload_started",
            bucket=bucket,
            object_path=object_path,
            byte_size=len(content),
        )
        offset = 0
        recoveries_without_progress = 0
        while offset < len(content):
            chunk = content[offset : offset + _TUS_CHUNK_SIZE_BYTES]
            expected_offset = offset + len(chunk)
            try:
                response = await self._request(
                    "PATCH",
                    upload_path,
                    headers=self._headers(
                        {
                            "Tus-Resumable": _TUS_VERSION,
                            "Upload-Offset": str(offset),
                            "Content-Type": "application/offset+octet-stream",
                            # Supabase's documented TUS client applies its
                            # configured x-upsert header to every request. The
                            # final PATCH performs the object write, so only
                            # sending it on upload creation still 409s when an
                            # export retry replaces an existing object.
                            "x-upsert": "true",
                        }
                    ),
                    content=chunk,
                )
            except (RuntimeError, SupabaseRequestError):
                # The server may have committed the chunk before the response
                # was lost. TUS HEAD is the only safe retry authority.
                head = await self._request(
                    "HEAD",
                    upload_path,
                    headers=self._headers(
                        {"Tus-Resumable": _TUS_VERSION, "x-upsert": "true"}
                    ),
                    suppress_error_log=True,
                )
                remote_offset_text = str(head.headers.get("upload-offset") or "").strip()
                try:
                    remote_offset = int(remote_offset_text)
                except ValueError:
                    remote_offset = -1
                if offset < remote_offset <= expected_offset:
                    offset = remote_offset
                    recoveries_without_progress = 0
                    continue
                if remote_offset == offset and recoveries_without_progress < 1:
                    # The failed PATCH never reached Storage. One more bounded
                    # pass through the normal request retry policy is safe at
                    # the unchanged authoritative offset.
                    recoveries_without_progress += 1
                    continue
                raise

            next_offset_text = str(response.headers.get("upload-offset") or "").strip()
            try:
                next_offset = int(next_offset_text)
            except ValueError as exc:
                raise RuntimeError(
                    "Supabase resumable upload PATCH returned no valid Upload-Offset for "
                    f"{bucket}/{object_path}"
                ) from exc
            if next_offset != expected_offset:
                raise RuntimeError(
                    "Supabase resumable upload offset mismatch for "
                    f"{bucket}/{object_path}: expected {expected_offset}, got {next_offset}"
                )
            offset = next_offset
            recoveries_without_progress = 0

        log_event(
            LOGGER,
            logging.INFO,
            "supabase_resumable_upload_completed",
            bucket=bucket,
            object_path=object_path,
            byte_size=len(content),
        )

    async def _verify_upload_cache_control(
        self,
        bucket: str,
        object_path: str,
        expected: str,
    ) -> None:
        """POST-upload metadata check: confirm the edge received our cache-control.

        Supabase Storage silently ignores malformed ``cache-control`` headers
        and falls back to the bucket default (typically 1 hour). For immutable
        assets (frames, videos, cast composites) that default costs real money
        in repeat-viewer egress. We issue a lightweight info query and WARN if
        the stored metadata disagrees with the value we sent.
        """
        encoded = quote(object_path, safe="/")
        try:
            response = await self._request(
                "GET",
                f"/storage/v1/object/info/{bucket}/{encoded}",
                headers=self._headers(),
                # Best-effort verification only — the upload itself has
                # already succeeded by the time we get here. A 400 / 404
                # from the info endpoint usually means edge propagation
                # delay, not a real failure. Suppress the layer-3
                # supabase_request_failed ERROR event so the Errors UI
                # isn't flooded with one entry per upload during heavy
                # phases (Phase 4 fans out 500+ uploads, Phase 5 fans
                # out per-frame ref packs). The except clause below
                # still demotes the exception to debug.
                suppress_error_log=True,
            )
            data = response.json()
            metadata = data.get("metadata") or {}
            # Info payload shape varies by Supabase edge version — check both
            # nested metadata and top-level keys before treating as mismatch.
            actual = (
                metadata.get("cacheControl")
                or metadata.get("cache_control")
                or data.get("cacheControl")
                or data.get("cache_control")
                or ""
            )
            actual_s = str(actual).strip()
            expected_s = str(expected).strip()
            # Empty actual usually means info endpoint lag / field not exposed —
            # not a confirmed CDN misconfig. Only warn on a positive mismatch.
            if not actual_s:
                return
            if actual_s != expected_s and expected_s not in actual_s:
                LOGGER.warning(
                    "cdn_cache_control_mismatch bucket=%s path=%s expected=%r actual=%r",
                    bucket,
                    object_path,
                    expected,
                    actual,
                )
        except Exception as _exc:
            LOGGER.debug("Cache-control verification query failed: %s", _exc, exc_info=True)

    async def create_signed_urls (
        self,
        bucket: str,
        object_paths: list[str],
        *,
        expires_in: int | None = None,
    ) -> dict[str, str]:
        """Sign N object paths in a single POST.

        Maps to Supabase's bulk-sign endpoint (`POST /storage/v1/object/sign/{bucket}`
        with `{paths: [...]}`) so a project-open that needs 100 thumbnail URLs
        collapses from 100 sequential round-trips to 1. Returns a
        `{object_path: absolute_signed_url}` dict; any per-path errors are
        omitted rather than raising so the caller can fall back to the
        single-URL path for the rest.
        """
        if not object_paths:
            return {}
        response = await self._request(
            "POST",
            f"/storage/v1/object/sign/{bucket}",
            headers=self._headers({"content-type": "application/json"}),
            json={
                "expiresIn": expires_in or self.settings.signed_url_ttl_seconds,
                "paths": object_paths,
            },
        )
        data = response.json()
        items = data if isinstance(data, list) else (data.get("data") or [])
        out: dict[str, str] = {}
        for item in items:
            if not isinstance(item, dict):
                continue
            path = str(item.get("path") or "")
            signed = str(
                item.get("signedURL")
                or item.get("signedUrl")
                or item.get("signed_url")
                or ""
            )
            if not path or not signed:
                continue
            if signed.startswith("http://") or signed.startswith("https://"):
                out[path] = signed
            elif signed.startswith("/storage/"):
                out[path] = f"{self.settings.url}{signed}"
            elif signed.startswith("/object/"):
                out[path] = f"{self.settings.url}/storage/v1{signed}"
            else:
                out[path] = f"{self.settings.url}/storage/v1/{signed.lstrip('/')}"
        return out

    @staticmethod
    def _with_response_content_type(url: str, content_type: str | None) -> str:
        if not content_type:
            return url
        parsed = urlsplit(url)
        query = urlencode({"response-content-type": content_type})
        joined_query = f"{parsed.query}&{query}" if parsed.query else query
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, joined_query, parsed.fragment))

    def _signed_response_url(self, signed: str, response_content_type: str | None) -> str:
        if signed.startswith("http://") or signed.startswith("https://"):
            return self._with_response_content_type(signed, response_content_type)
        if signed.startswith("/storage/"):
            return self._with_response_content_type(f"{self.settings.url}{signed}", response_content_type)
        if signed.startswith("/object/"):
            return self._with_response_content_type(f"{self.settings.url}/storage/v1{signed}", response_content_type)
        return self._with_response_content_type(
            f"{self.settings.url}/storage/v1/{signed.lstrip('/')}",
            response_content_type,
        )

    async def create_signed_url(
        self,
        bucket: str,
        object_path: str,
        *,
        expires_in: int | None = None,
        response_content_type: str | None = None,
        width: int | None = None,
        height: int | None = None,
        resize: str | None = None,
        quality: int | None = None,
        output_format: str | None = None,
    ) -> str:
        encoded = quote(object_path, safe="/")
        ttl = expires_in or self.settings.signed_url_ttl_seconds
        payload: dict[str, Any] = {"expiresIn": ttl}
        if response_content_type:
            payload["options"] = {"response-content-type": response_content_type}
        transform = _build_transform_payload(
            width=width,
            height=height,
            resize=resize,
            quality=quality,
            output_format=output_format,
        )
        if transform and _supports_image_transform(object_path):
            transformed_url = await self._create_transformed_signed_url(
                bucket=bucket,
                encoded_path=encoded,
                object_path=object_path,
                ttl=ttl,
                transform=transform,
            )
            if transformed_url:
                return transformed_url

        response = await self._request(
            "POST",
            f"/storage/v1/object/sign/{bucket}/{encoded}",
            headers=self._headers({"content-type": "application/json"}),
            json=payload,
        )
        data = response.json()
        signed = (
            data.get("signedURL")
            or data.get("signedUrl")
            or data.get("signed_url")
            or (data.get("data") or {}).get("signedURL")
            or (data.get("data") or {}).get("signedUrl")
        )
        if not signed:
            raise RuntimeError(f"Supabase sign URL response missing signed URL for {bucket}/{object_path}")
        return self._signed_response_url(str(signed), response_content_type)

    async def download_storage_object(self, bucket: str, object_path: str) -> bytes:
        encoded = quote(object_path, safe="/")
        # Project coordination objects are mutable at stable logical paths.
        # Supabase's Storage edge can otherwise return the previous object
        # immediately after a successful overwrite even though the asset row
        # already advertises the new checksum. That split-brain response let a
        # fresh pod hydrate stale production_state.json and write old lineage
        # back over a newer export. Every authenticated server-side download
        # therefore gets a unique cache key and explicit revalidation headers.
        cache_bust = str(time.time_ns())
        response = await self._request(
            "GET",
            f"/storage/v1/object/authenticated/{bucket}/{encoded}?cache_bust={cache_bust}",
            headers={
                **self._headers(),
                "Cache-Control": "no-cache, no-store, max-age=0",
                "Pragma": "no-cache",
            },
        )
        return response.content

    async def ensure_asset_synced(
        self,
        project_dir: Path,
        rel_path: str | Path,
        *,
        local_path: Path | None = None,
        metadata: dict[str, Any] | None = None,
        stage_only: CompilerAssetStageSpec | None = None,
        _skip_ensure_project: bool = False,
    ) -> dict[str, Any]:
        """Sync an asset, or explicitly stage compiler bytes without publication.

        ``stage_only`` requires the owner and stable asset UUID chosen by the
        compiler publication caller. It returns only a verified staging identity;
        the caller must include it in the final SQL publication batch. Omitted
        options retain the legacy upload/index behavior.
        """
        if stage_only is not None:
            # This branch must precede project registration, indexed reads,
            # mutable uploads, reference events and export publication.
            rel = _validate_compiler_stage_spec(
                rel_path, stage_only,
                {self.settings.asset_bucket, self.settings.export_bucket},
            )
            root = path_for_io(project_dir, force=True).resolve(strict=True)
            source = path_for_io(local_path or (root / rel), force=True).resolve(strict=True)
            if not source.is_relative_to(root) or not path_is_file(source):
                raise ValueError("compiler_publication_path_invalid")
            content = _read_bytes(source)
            from persistence.checkpoint_edits import stage_reviewed_asset

            return await stage_reviewed_asset(
                self, project_id=project_dir.name,
                owner_user_id=stage_only["ownerUserId"], logical_path=rel,
                content=content, asset_kind=stage_only["assetKind"],
                bucket=stage_only["bucket"], content_type=stage_only["contentType"],
                mode="compiler", metadata=metadata, asset_id=stage_only["assetId"],
            )
        normalized_rel = _normalize_rel_path(rel_path)
        if normalized_rel.startswith("ms/"):
            raise ValueError("Production artifacts must be written through CloudArtifacts")
        if not _skip_ensure_project:
            # ensure_project() itself calls back into ensure_asset_synced() for
            # a project's exportPath once that file exists on disk (see
            # persistence/projects.py:Projects.ensure_project). Without this
            # guard, that call re-enters here, sees the same export file, and
            # calls ensure_project() again -- infinite mutual recursion,
            # reproduced live 2026-07-01: every project that finishes its
            # export crashes its manifest sync with RecursionError. The
            # caller already upserted the project row moments earlier in the
            # same call, so re-verifying it here is redundant, not just
            # broken.
            await self.ensure_project(project_dir)
        row = await self.get_asset_by_rel_path(project_dir.name, normalized_rel)
        resolved_local = local_path or (project_dir / normalized_rel)
        if not _path_exists(resolved_local):
            if row is not None:
                return row
            raise FileNotFoundError(f"Local asset not found and no remote row exists for {normalized_rel}")

        content = _read_bytes(resolved_local)
        checksum = hashlib.sha256(content).hexdigest()
        byte_size = len(content)

        asset_kind = guess_asset_kind(normalized_rel)
        bucket = self.settings.export_bucket if asset_kind == "video_export" else self.settings.asset_bucket
        if asset_kind in self._IMMUTABLE_ASSET_KINDS and not is_nonessential_sync_rel(
            normalized_rel
        ):
            suffix = resolved_local.suffix.lower()
            object_path = _storage_safe_object_path(
                f"{project_dir.name}/.objects/{asset_kind}/{checksum}{suffix}"
            )
        else:
            object_path = _storage_safe_object_path(f"{project_dir.name}/{normalized_rel}")
        content_type = media_content_type(resolved_local)
        if (
            row
            and str(row.get("checksum_sha256") or "") == checksum
            and int(row.get("byte_size") or 0) == byte_size
            and str(row.get("content_type") or "") == content_type
        ):
            # A retry may arrive after the Storage object and metadata row were
            # committed but before its durable progressive event was appended.
            # Re-publish the deterministic event here as well; the RPC makes
            # that recovery idempotent.
            await self._publish_reference_asset_event(project_dir, normalized_rel, row)
            return row

        expected_cache_control = self._cache_control_for_kind(asset_kind)
        try:
            await self._upload_storage_object(
                bucket,
                object_path,
                content,
                content_type=content_type,
                cache_control=expected_cache_control,
            )
        except SupabaseRequestError as exc:
            # Storage 400s have two known causes: a half-written source file
            # captured mid-write by a concurrent sync pass (the pipeline
            # subprocess and the worker's mid-phase sync share the project
            # dir), and an intermittent edge-proxy rejection (see the PUT
            # rationale in _upload_storage_object). Both are best answered
            # by ONE re-read of the file from disk + one more PUT; a second
            # 400 is treated as persistent and propagates. 5xx/timeouts/
            # connection errors are already retried inside
            # SupabaseClient._request and arrive here exhausted — re-raise.
            if exc.status_code != 400:
                raise
            log_event(
                LOGGER,
                logging.WARNING,
                "storage_upload_400_reread_retry",
                project_id=project_dir.name,
                rel=normalized_rel,
                bucket=bucket,
                object_path=object_path,
                attempt=2,
                error=str(exc)[:300],
            )
            content = _read_bytes(resolved_local)
            checksum = hashlib.sha256(content).hexdigest()
            byte_size = len(content)
            await self._upload_storage_object(
                bucket,
                object_path,
                content,
                content_type=content_type,
                cache_control=expected_cache_control,
            )
        await self._verify_upload_cache_control(
            bucket,
            object_path,
            expected=expected_cache_control,
        )

        asset_payload = {
            "project_id": project_dir.name,
            "logical_path": normalized_rel,
            "storage_bucket": bucket,
            "storage_object_path": object_path,
            "asset_kind": asset_kind,
            "file_name": resolved_local.name,
            "content_type": content_type,
            "byte_size": byte_size,
            "checksum_sha256": checksum,
            "metadata": metadata or {},
            "updated_at": _utc_now(),
        }
        rows = await self.upsert_rows(MORPHEUSWIRE_PROJECT_ASSETS_TABLE, asset_payload, on_conflict="project_id,logical_path")
        asset_row = rows[0] if rows else asset_payload

        # This is the first boundary at which both the Storage bytes and their
        # authoritative project_assets pointer are known committed. Never use
        # local filesystem watcher/sentinel notifications as durable evidence.
        await self._publish_reference_asset_event(project_dir, normalized_rel, asset_row)

        if asset_kind == "video_export":
            export_payload = {
                "project_id": project_dir.name,
                "logical_path": normalized_rel,
                "asset_id": asset_row.get("id"),
                "storage_bucket": bucket,
                "storage_object_path": object_path,
                "status": "available",
                "file_name": resolved_local.name,
                "export_format": resolved_local.suffix.lstrip(".").lower(),
                "metadata": metadata or {},
                "updated_at": _utc_now(),
            }
            await self.upsert_rows(MORPHEUSWIRE_PROJECT_EXPORTS_TABLE, export_payload, on_conflict="project_id,logical_path")

        return asset_row

    async def _publish_reference_asset_event(
        self, project_dir: Path, logical_path: str, asset_row: dict[str, Any]
    ) -> None:
        """Append a durable event for a published cast/location/prop image.

        Event ownership comes from the authoritative user_projects row, not
        project-directory layout, manifest content, or a caller-provided id.
        """
        descriptor = entity_descriptor_from_relative_path(logical_path)
        normalized = _normalize_rel_path(logical_path)
        parts = normalized.split("/")
        if (
            len(parts) == 3
            and descriptor
            and descriptor[0] in {"cast_asset", "location_asset", "prop_asset"}
        ):
            asset_kind, entity_id = descriptor
        elif (
            len(parts) == 3
            and parts[0] == "cast"
            and parts[1] == "variants"
            and Path(normalized).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        ):
            asset_kind, entity_id = "cast_asset", ""
        elif (
            len(parts) == 3
            and parts[0] == "props"
            and parts[1] == "variants"
            and Path(normalized).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        ):
            asset_kind, entity_id = "prop_asset", ""
        else:
            return
        bucket = str(asset_row.get("storage_bucket") or "").strip()
        object_path = str(asset_row.get("storage_object_path") or "").strip()
        checksum = str(asset_row.get("checksum_sha256") or "").strip()
        if not bucket or not object_path or not checksum:
            raise RuntimeError("durable reference event requires a complete project asset row")

        owner_rows = await self.select_rows(
            "user_projects",
            filters={"id": f"eq.{project_dir.name}", "limit": "1"},
            columns="id,owner_user_id",
        )
        owner_user_id = str(
            (owner_rows[0] if owner_rows else {}).get("owner_user_id") or ""
        ).strip()
        if not owner_user_id:
            raise RuntimeError("durable reference event requires authoritative project ownership")

        await self.rpc(
            "morpheuswire_append_progressive_project_event",
            {
                "p_project_id": project_dir.name,
                "p_owner_user_id": owner_user_id,
                "p_event_id": f"reference_asset:{logical_path}:{checksum}",
                "p_kind": "reference_asset",
                "p_artifact_id": normalized,
                "p_artifact_reference": {
                    "bucket": bucket,
                    "objectPath": object_path,
                    "checksumSha256": checksum,
                },
                "p_metadata": {
                    "assetKind": asset_kind,
                    "logicalPath": logical_path,
                    **({"entityId": entity_id} if entity_id else {}),
                },
            },
        )

    async def get_signed_url_for_rel_path(self, project_dir: Path, rel_path: str | Path) -> str:
        normalized_rel = _normalize_rel_path(rel_path)
        local_path = project_dir / normalized_rel
        row = await self.get_asset_by_rel_path(project_dir.name, normalized_rel)
        if row is None:
            raise FileNotFoundError(normalized_rel)
        return await self.create_signed_url(
            str(row["storage_bucket"]),
            str(row["storage_object_path"]),
            response_content_type=str(row.get("content_type") or "") or None,
        )

    @staticmethod
    def _mirror_cache_sidecar(cache_path: Path) -> Path:
        """Path to the sha256 sidecar for a mirror-cache entry.

        Persisted alongside the cached file so every read can verify
        integrity locally (catches bit-rot, half-written files, and
        mid-download interruptions). Pillar 1.2 C.
        """
        return cache_path.with_name(cache_path.name + ".sha256")

    @staticmethod
    def _mirror_cache_partial(cache_path: Path) -> Path:
        """Temp-file path used by the temp-then-rename write discipline.

        An orphan ``.partial`` file means a download was interrupted
        between the ``write_bytes`` and the ``os.replace`` — treat it as
        corruption and wipe the entry on the next read (Pillar 1.2 C).
        """
        return cache_path.with_name(cache_path.name + ".partial")

    @staticmethod
    def _wipe_mirror_cache_entry(
        cache_path: Path,
        *,
        rel_path: str,
        reason: str,
    ) -> None:
        """Atomically remove a corrupted cache entry and its sidecar / partial.

        Best-effort: each unlink is independent so a failure on one
        doesn't leave a stale companion. Logged at WARNING so operators
        can correlate a cache miss to the upstream cause.
        """
        sidecar = Assets._mirror_cache_sidecar(cache_path)
        partial = Assets._mirror_cache_partial(cache_path)
        for path in (cache_path, sidecar, partial):
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                # Leave the stray file; the next read-path pass will
                # re-classify it as corrupt and retry the wipe.
                pass
        log_event(
            LOGGER,
            logging.WARNING,
            "asset_cache_entry_wiped",
            rel_path=rel_path,
            cache_path=str(cache_path),
            reason=reason,
        )

    async def mirror_remote_asset_to_cache(self, project_dir: Path, rel_path: str | Path) -> Path:
        """Mirror a Supabase Storage object into the local on-demand cache.

        Pillar 1.2 C — corrupted partial-download handling:

        * Writes are atomic (temp + ``os.replace``). An orphan
          ``.partial`` file or a cache entry whose ``.sha256`` sidecar
          is missing is treated as corruption and wiped before refetch.
        * Every cached file has a sha256 sidecar persisted alongside it.
          Every read verifies the sidecar; mismatch wipes the entry and
          refetches exactly once with exponential backoff.
        * On a second failure the mirror raises
          :class:`AssetCacheCorruption`. Placeholders are an HTTP-layer
          concern; the worker cache never hands poisoned bytes to the
          pipeline.

        Behavior is unchanged for the happy path: existing callers that
        only check the return value still get a valid on-disk path.
        """
        normalized_rel = _normalize_rel_path(rel_path)
        local_path = project_dir / normalized_rel
        if local_path.exists():
            return local_path

        cache_path = project_dir / ".cache" / "supabase_mirror" / normalized_rel
        sidecar_path = self._mirror_cache_sidecar(cache_path)
        partial_path = self._mirror_cache_partial(cache_path)

        # ── Read-path integrity guard ──────────────────────────────
        if cache_path.exists():
            if partial_path.exists():
                # A previous write crashed between `write_bytes` and
                # `os.replace` — treat as corruption.
                self._wipe_mirror_cache_entry(
                    cache_path,
                    rel_path=normalized_rel,
                    reason="orphan_partial_file",
                )
            elif not sidecar_path.exists():
                # Legacy cache entry or mid-write crash: no integrity
                # proof. Refuse to serve; re-fetch with the sidecar.
                self._wipe_mirror_cache_entry(
                    cache_path,
                    rel_path=normalized_rel,
                    reason="missing_sidecar",
                )
            else:
                try:
                    expected_local = sidecar_path.read_text(encoding="utf-8").strip()
                    actual_local = hashlib.sha256(cache_path.read_bytes()).hexdigest()
                except OSError as exc:
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "asset_cache_read_failed",
                        rel_path=normalized_rel,
                        cache_path=str(cache_path),
                        error_type=type(exc).__name__,
                        error=str(exc)[:200],
                    )
                    self._wipe_mirror_cache_entry(
                        cache_path,
                        rel_path=normalized_rel,
                        reason="cache_read_error",
                    )
                else:
                    if expected_local and actual_local == expected_local:
                        return cache_path
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "asset_cache_corruption_detected",
                        rel_path=normalized_rel,
                        cache_path=str(cache_path),
                        expected_sha=expected_local,
                        actual_sha=actual_local,
                        detection="sidecar_mismatch",
                    )
                    self._wipe_mirror_cache_entry(
                        cache_path,
                        rel_path=normalized_rel,
                        reason="sidecar_checksum_mismatch",
                    )

        # ── Fetch-and-write path, with single retry on corruption ──
        row = await self.get_asset_by_rel_path(project_dir.name, normalized_rel)
        if row is None:
            raise FileNotFoundError(normalized_rel)
        bucket = str(row["storage_bucket"])
        object_path = str(row["storage_object_path"])
        expected_remote_sha = str(row.get("checksum_sha256") or "").strip().lower()

        last_exc: BaseException | None = None
        last_actual_sha = ""
        for attempt in range(1, _ASSET_MIRROR_MAX_ATTEMPTS + 1):
            if attempt > 1:
                delay = min(
                    _ASSET_MIRROR_BACKOFF_MAX_SECONDS,
                    _ASSET_MIRROR_BACKOFF_BASE_SECONDS * (2 ** (attempt - 2)),
                )
                await asyncio.sleep(delay)

            try:
                content = await self.download_storage_object(bucket, object_path)
            except Exception as exc:  # network / transport failure
                last_exc = exc
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "asset_cache_fetch_failed",
                    rel_path=normalized_rel,
                    cache_path=str(cache_path),
                    attempt=attempt,
                    error_type=type(exc).__name__,
                    error=str(exc)[:200],
                )
                continue

            actual_sha = hashlib.sha256(content).hexdigest()
            last_actual_sha = actual_sha

            if expected_remote_sha and actual_sha != expected_remote_sha:
                # In-flight corruption (packet loss, truncated body, etc.)
                # Wipe anything we may have half-landed and retry.
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "asset_cache_corruption_detected",
                    rel_path=normalized_rel,
                    cache_path=str(cache_path),
                    expected_sha=expected_remote_sha,
                    actual_sha=actual_sha,
                    detection="in_flight_mismatch",
                    attempt=attempt,
                )
                self._wipe_mirror_cache_entry(
                    cache_path,
                    rel_path=normalized_rel,
                    reason="in_flight_checksum_mismatch",
                )
                continue

            # ── Atomic write: temp → rename, then sidecar ──────────
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                partial_path.write_bytes(content)
                os.replace(partial_path, cache_path)
                sidecar_tmp = sidecar_path.with_name(sidecar_path.name + ".tmp")
                sidecar_tmp.write_text(actual_sha, encoding="utf-8")
                os.replace(sidecar_tmp, sidecar_path)
            except OSError as exc:
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "asset_cache_write_failed",
                    rel_path=normalized_rel,
                    cache_path=str(cache_path),
                    error_type=type(exc).__name__,
                    error=str(exc)[:200],
                )
                self._wipe_mirror_cache_entry(
                    cache_path,
                    rel_path=normalized_rel,
                    reason="cache_write_error",
                )
                last_exc = exc
                continue

            return cache_path

        raise AssetCacheCorruption(
            normalized_rel,
            expected_sha=expected_remote_sha,
            actual_sha=last_actual_sha,
            attempts=_ASSET_MIRROR_MAX_ATTEMPTS,
            cause=last_exc,
        )

    # Kinds whose local copy is safe to unlink after a successful Supabase
    # upload. These are the big, immutable, generation-output files — the
    # worker produces them, mirrors them to Storage, and never reads them
    # again locally. Small artifacts (manifest, graph JSON, prompts, logs)
    # stay on disk because downstream phases + the UI workspace snapshot
    # still read them synchronously.
    _UNLINK_AFTER_SYNC_KINDS = frozenset({
        "frame_image",
        "video_clip",
        "video_export",
        "cast_asset",
        "location_asset",
        "prop_asset",
        "storyboard_asset",
    })

    async def sync_project_tree(
        self,
        project_dir: Path,
        *,
        unlink_uploaded: bool = False,
        include_story_atom_store: bool = False,
        concurrency: int | None = None,
        heartbeat: Callable[[dict[str, int]], Awaitable[None]] | None = None,
        heartbeat_interval_seconds: float = 45.0,
        exclude_rel_paths: set[str] | frozenset[str] | tuple[str, ...] | None = None,
        checkpoint_stage_map: Mapping[str, CompilerAssetStageSpec] | None = None,
        _skip_ensure_project: bool = False,
    ) -> dict[str, int]:
        """Walk project_dir, push every persistable file to Supabase.

        When `unlink_uploaded=True`, media files whose `asset_kind` is in
        `_UNLINK_AFTER_SYNC_KINDS` are deleted locally after successful
        upload. This is the worker's primary volume-control mechanism — a
        100-frame pipeline run writes ~2 GB of 4K PNGs + MP4s into
        `project_dir`, which can blow past the container's ephemeral disk
        quota during a long phase-5 video sweep. Deleting-after-sync keeps
        the local footprint bounded to "files in-flight right now" rather
        than "files produced this run".

        Uploads fan out through an asyncio.Semaphore bounded by `concurrency`
        (defaults to MORPHEUSWIRE_SYNC_CONCURRENCY or 16) so the tree finishes
        in tens of seconds instead of minutes. Sequential uploads were a
        live bug on Railway: 400+ files × ~200 ms each overran the 5-minute
        claim_morpheuswire_pipeline_job reclaim window, so the RPC reclaimed
        the job mid-sync and a fresh subprocess ran the pipeline again.

        ``include_story_atom_store`` is reserved for the terminal worker sync,
        after the Story Atom subprocess has closed SQLite. Mid-run syncs leave
        it false so they cannot upload a torn database. The resulting object is
        the durable authoring checkpoint hydrated by the next worker pod.

        Pass `heartbeat` to receive an interim progress dict every
        `heartbeat_interval_seconds` while the walk is in flight. Workers
        use this to bump `morpheuswire_pipeline_jobs.updated_at` so the
        reclaim window can't fire while the tree is draining.

        ``checkpoint_stage_map`` is the complete reviewed-path exclusion map
        for a compiler publication. This pass skips those files, both legacy
        graph aliases, project registration and graph snapshot publication.
        The caller separately stages the bounded batch with checkpoint_edits;
        this method never accepts or stages the mapped files. Legacy callers
        that omit the map retain their existing mutable upload behavior.
        """
        protected_pass = checkpoint_stage_map is not None
        protected = set()
        if protected_pass:
            if not checkpoint_stage_map:
                raise ValueError("compiler_publication_artifacts_invalid")
            protected = {
                _validate_compiler_stage_spec(
                    rel, spec, {self.settings.asset_bucket, self.settings.export_bucket},
                )
                for rel, spec in checkpoint_stage_map.items()
            }
        excluded = {
            _normalize_rel_path(rel)
            for rel in (exclude_rel_paths or ())
            if _normalize_rel_path(rel)
        }
        if protected_pass:
            excluded.update(protected)
            # Graph snapshots and legacy aliases represent the same mutable
            # projection; neither may escape a protected compiler sync.
            excluded.update(_LEGACY_NARRATIVE_GRAPH_PATHS)
        story_atom_ready = _local_story_atom_ready(project_dir)
        if not _skip_ensure_project and not protected_pass:
            await self.ensure_project(
                project_dir,
                include_graph_snapshot=not story_atom_ready,
            )

        if concurrency is None:
            # Default 8 (was 16): Supabase shared-pooler tiers (free,
            # small) hit DatabaseConnectionLimit at ~12+ parallel storage
            # PUTs because each upload chains a metadata insert into
            # morpheuswire_project_assets through the pgbouncer pool.
            # Live evidence: InterKnotted-REP-TEST Phase 4 fan-out at
            # concurrency=16 burned through the connection slots and
            # surfaced as 400-wrapped 503s on a single variant PUT.
            # Tunable up via env when running on a dedicated tier.
            concurrency = max(
                1, int(os.environ.get("MORPHEUSWIRE_SYNC_CONCURRENCY", "8"))
            )

        stats = {
            "synced": 0,
            "skipped": 0,
            "unlinked": 0,
            "freed_bytes": 0,
            "failed_nonessential": 0,
        }
        stats_lock = asyncio.Lock()
        production_state_lock = asyncio.Lock()
        semaphore = asyncio.Semaphore(concurrency)

        paths_to_sync: list[tuple[Path, str]] = []
        for path in sorted(project_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(project_dir).as_posix()
            if rel in excluded:
                stats["skipped"] += 1
                continue
            if story_atom_ready and rel in _LEGACY_NARRATIVE_GRAPH_PATHS:
                stats["skipped"] += 1
                continue
            if not should_persist_rel_path(rel) and not (
                include_story_atom_store and _is_story_atom_store_asset_path(rel)
            ):
                stats["skipped"] += 1
                continue
            paths_to_sync.append((path, rel))

        # Upsert the narrative graph snapshot first — the hydrate path on
        # the web pod reads it eagerly, and we don't want the heavy file
        # uploads to delay it by the life of the fan-out. Prefer v5 when
        # present (ensemble / Story Atom); fall back to legacy path.
        if not story_atom_ready and not protected_pass:
            for _path, rel in paths_to_sync:
                if rel in _LEGACY_NARRATIVE_GRAPH_PATHS:
                    await self.upsert_graph_snapshot(project_dir, reason="tree_sync")
                    break

        async def upload_one(path: Path, rel: str) -> None:
            async with semaphore:
                try:
                    if path.stat().st_size == 0:
                        # A 0-byte body can never land: _upload_storage_object
                        # refuses empty content because Supabase's edge rejects
                        # it with an opaque 400 anyway. Empty files are
                        # legitimate on disk — the normalized text artifact for
                        # a binary source declared in sourceFiles (e.g. an
                        # image reference from intake) is intentionally empty.
                        # Reproduced live 2026-07-28: intake reference lyra.jpg
                        # produced source_files/.normalized/lyra_*.txt (0
                        # bytes) and the ValueError aborted atom_outline at
                        # 99%. Skip it; don't kill the phase.
                        log_event(
                            LOGGER,
                            logging.INFO,
                            "sync_project_tree_empty_file_skipped",
                            project_id=project_dir.name,
                            rel=rel,
                        )
                        async with stats_lock:
                            stats["skipped"] += 1
                        return
                    asset_row = await self.ensure_asset_synced(
                        project_dir,
                        rel,
                        local_path=path,
                        _skip_ensure_project=True,
                    )
                except FileNotFoundError:
                    # Race: the file existed when `rglob` enumerated the
                    # tree but was unlinked by the pipeline subprocess
                    # before we got to `read_bytes`. This used to propagate
                    # out through `gather(return_exceptions=False)` and
                    # abort the whole mid-phase sync, which in the
                    # pipeline worker is surfaced as
                    # `worker_mid_phase_sync_failed` and terminates the
                    # job. Transient scratch files (agent system-prompt
                    # temp files, partial writes, etc.) aren't worth
                    # killing Phase 2 over — log and skip.
                    log_event(
                        LOGGER,
                        logging.DEBUG,
                        "sync_project_tree_file_vanished",
                        project_id=project_dir.name,
                        rel=rel,
                    )
                    async with stats_lock:
                        stats["skipped"] += 1
                    return
                except ValueError as exc:
                    # A writer can truncate an already-enumerated file between
                    # the size check above and ensure_asset_synced reading it.
                    # Treat the storage guard's exact empty-body rejection as
                    # the same harmless race as a vanished scratch file.
                    if "refusing empty content" not in str(exc):
                        raise
                    log_event(
                        LOGGER,
                        logging.INFO,
                        "sync_project_tree_empty_file_skipped",
                        project_id=project_dir.name,
                        rel=rel,
                    )
                    async with stats_lock:
                        stats["skipped"] += 1
                    return
                except Exception as exc:
                    # One flaky upload of a NON-ESSENTIAL artifact (ref-pack
                    # sidecar images, report/log artifacts) must not abort
                    # the whole tree sync: the abort surfaced in the worker
                    # as `worker_mid_phase_sync_failed`, blocked the
                    # partial-output upload after a pipeline failure, and
                    # contributed to dead-lettering an otherwise healthy
                    # 36-frame project (G4/D4, 2026-07-01). Degrade those
                    # classes to one WARNING and keep draining the tree.
                    # Essential artifacts (manifest, graph, media primaries,
                    # prompts, creative output) still raise — silently
                    # dropping those would hand downstream phases a
                    # incomplete cloud state.
                    if not is_nonessential_sync_rel(rel):
                        raise
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "sync_project_tree_nonessential_upload_failed",
                        project_id=project_dir.name,
                        rel=rel,
                        asset_kind=guess_asset_kind(rel),
                        error_type=type(exc).__name__,
                        error=str(exc)[:300],
                    )
                    async with stats_lock:
                        stats["failed_nonessential"] += 1
                    return
                asset_kind = guess_asset_kind(rel)
                local_unlinked = 0
                local_freed = 0
                if (story_atom_ready and "graph/production_state.json" not in excluded
                        and asset_kind in {
                    "frame_image",
                    "video_clip",
                    "cast_asset",
                    "location_asset",
                    "prop_asset",
                }):
                    # The media upload and production-state upload fan out in
                    # parallel. Stamp the returned durable pointer before the
                    # worker unlinks the local bytes; otherwise the completion
                    # gate runs with neither a local file nor a Storage pointer
                    # and leaves a successful project stuck in "generating".
                    # Serialize the JSON updates inside this sync pass, then
                    # re-upload the converged state after the fan-out below.
                    async with production_state_lock:
                        _stamp_local_production_storage_pointer(
                            project_dir,
                            rel,
                            asset_row,
                        )
                if unlink_uploaded and asset_kind in self._UNLINK_AFTER_SYNC_KINDS:
                    try:
                        size = path.stat().st_size
                        path.unlink(missing_ok=True)
                        local_unlinked = 1
                        local_freed = size
                    except OSError as exc:
                        log_event(
                            LOGGER,
                            logging.DEBUG,
                            "sync_project_tree_unlink_failed",
                            rel=rel,
                            error=str(exc),
                        )
                async with stats_lock:
                    stats["synced"] += 1
                    stats["unlinked"] += local_unlinked
                    stats["freed_bytes"] += local_freed

        upload_tasks = [
            asyncio.create_task(upload_one(path, rel))
            for path, rel in paths_to_sync
        ]
        gather_task = asyncio.gather(*upload_tasks, return_exceptions=False)

        if heartbeat is None:
            await gather_task
        else:
            heartbeat_stop = asyncio.Event()

            heartbeat_failure: list[BaseException] = []

            async def _heartbeat_loop() -> None:
                while not heartbeat_stop.is_set():
                    try:
                        await asyncio.wait_for(
                            heartbeat_stop.wait(),
                            timeout=heartbeat_interval_seconds,
                        )
                        return
                    except asyncio.TimeoutError:
                        pass
                    snapshot = {
                        "synced": stats["synced"],
                        "skipped": stats["skipped"],
                        "unlinked": stats["unlinked"],
                        "freed_bytes": stats["freed_bytes"],
                        "failed_nonessential": stats["failed_nonessential"],
                        "total": len(paths_to_sync),
                    }
                    try:
                        await heartbeat(snapshot)
                    except BaseException as exc:  # propagate ownership loss
                        heartbeat_failure.append(exc)
                        for task in upload_tasks:
                            task.cancel()
                        return

            hb_task = asyncio.create_task(_heartbeat_loop())
            try:
                try:
                    await gather_task
                except asyncio.CancelledError:
                    if heartbeat_failure:
                        raise heartbeat_failure[0]
                    raise
            finally:
                heartbeat_stop.set()
                with suppress(BaseException):
                    await hb_task
            if heartbeat_failure:
                raise heartbeat_failure[0]

        # Asset uploads patch `storage_object_path` / `storage_bucket` onto
        # graph frame and entity nodes after the initial `tree_sync` graph
        # snapshot was uploaded. Push the updated graph so web pods that
        # rehydrate from Supabase see the canonical Storage pointers instead
        # of stale local-only media paths. Previously this only ran when the
        # unlink path fired (and only for unlinked-kind assets), which left
        # any local-dev run or `unlink_uploaded=False` worker path with a
        # cloud snapshot that disagreed with the on-disk graph — the root
        # cause behind locations/props losing their `storage_object_path`
        # while cast composites kept theirs.
        if not story_atom_ready and not excluded.intersection(
            _LEGACY_NARRATIVE_GRAPH_PATHS
        ):
            await self.upsert_graph_snapshot(
                project_dir,
                reason="tree_sync_storage_pointers",
            )

        # Re-upload graph storage objects so morpheuswire_project_assets matches
        # the snapshot table we just pushed. Fan-out upload order is
        # non-deterministic under concurrency, so the storage copy may have
        # been uploaded before in-memory storage_object_path patches landed.
        # Prefer dual-write of v5 + legacy so hydrate on either path stays
        # consistent (atom_outline writes v5 first).
        from persistence.graph_snapshots import resolve_local_graph_path

        for rel in (() if story_atom_ready else _LEGACY_NARRATIVE_GRAPH_PATHS):
            if rel in excluded:
                continue
            graph_path = project_dir / rel
            if not (graph_path.exists() and graph_path.is_file()):
                continue
            try:
                await self.ensure_asset_synced(
                    project_dir,
                    rel,
                    local_path=graph_path,
                )
            except Exception as exc:
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "tree_sync_graph_object_resync_failed",
                    project_id=project_dir.name,
                    rel=rel,
                    error_type=type(exc).__name__,
                    error=str(exc)[:200],
                )
        if story_atom_ready and "graph/production_state.json" not in excluded:
            # graph/production_state.json may have been uploaded before some
            # concurrent media tasks stamped their Storage pointers. Publish
            # the converged CID map last so a cold web pod and the completion
            # checkpoint both see the same durable production facts.
            production_path = project_dir / "graph" / "production_state.json"
            if production_path.is_file():
                await self.ensure_asset_synced(
                    project_dir,
                    "graph/production_state.json",
                    local_path=production_path,
                    _skip_ensure_project=True,
                )

        return dict(stats)

    # Asset kinds that the web backend reads synchronously and therefore
    # need to exist on local disk. Everything else stays on Supabase
    # Storage and loads via signed URLs direct from the browser.
    _SCAFFOLD_ASSET_KINDS = ASSET_SCAFFOLD_KINDS

    async def hydrate_project_tree(
        self,
        project_id: str,
        projects_root: Path,
        *,
        scaffold_only: bool = False,
        asset_kinds: tuple[str, ...] | list[str] | None = None,
        force_refresh: bool = False,
    ) -> Path:
        """Mirror Supabase `morpheuswire_project_assets` rows into a local dir.

        When `scaffold_only=True`, narrows the DB read (and therefore the
        download set) to small coordination files only. Bulk media —
        frame_image, video_clip, cast_asset, etc. — is skipped; the
        browser loads those via signed URLs direct from the Supabase CDN.
        This is the default for web-side callers so the Railway volume
        on `web` stays small enough to detach.

        When `asset_kinds` is provided, it overrides both ``scaffold_only``
        and the full-download default — only the listed kinds are fetched.
        Used by cover regeneration to pull creative-output files and entity
        reference images without downloading frames or video clips.

        When `force_refresh=True`, re-downloads scaffold files even when
        they already exist on disk. Used on the web read path so every
        `/api/projects/{id}/workspace` call reflects the worker's most
        recent manifest / graph writes instead of the frozen snapshot
        captured at project-open time. Kept off by default so cold-start
        hydrate and worker bootstrap still exit early on the
        `target.exists()` fast path.

        Concurrency: callers that race on the same `project_id` are
        serialized through a per-project asyncio.Lock. The first call
        performs the full download pass; subsequent callers wait and
        then observe the already-hydrated files on disk, exiting the
        per-asset loop via the `target.exists()` fast path without
        re-downloading anything. This prevents the 20+ concurrent
        duplicate Storage pulls that the prod logs were showing under
        load (see CONCURRENCY_ROADMAP.md post-mortem).
        """
        lock_key = f"{project_id}::{int(scaffold_only)}"
        now = time.monotonic()
        async with self._hydrate_registry_lock:
            entry = self._hydrate_locks.get(lock_key)
            if entry is None:
                lock = asyncio.Lock()
            else:
                lock, _ = entry
            self._hydrate_locks[lock_key] = (lock, now)
            # Prune stale, unlocked entries when registry is over capacity.
            if len(self._hydrate_locks) > _HYDRATE_LOCKS_MAX_SIZE:
                stale_cutoff = now - _HYDRATE_LOCKS_TTL_SECONDS
                stale = [
                    k for k, (lk, ts) in self._hydrate_locks.items()
                    if k != lock_key and not lk.locked() and ts < stale_cutoff
                ]
                for k in stale:
                    del self._hydrate_locks[k]

        async with lock:
            project_dir = projects_root / project_id
            project_dir.mkdir(parents=True, exist_ok=True)
            if asset_kinds is not None:
                kinds = list(asset_kinds)
            elif scaffold_only:
                kinds = list(self._SCAFFOLD_ASSET_KINDS)
            else:
                kinds = None
            # Explicit media-kind hydration is a worker input request, not a
            # web scaffold refresh.  The old condition keyed on
            # ``asset_kinds is not None`` and consequently filtered
            # cast/location/prop rows through ``is_scaffold_hydrate_path``.
            # Those paths all look non-scaffold by design, so the media CLI's
            # targeted hydrate downloaded zero references and comic pages
            # rendered from prose alone.  Keep scratch suppression only when
            # every requested kind belongs to the scaffold family.
            requested_kind_set = {
                str(kind or "").strip() for kind in (kinds or []) if str(kind or "").strip()
            }
            narrow_scaffold_paths = bool(
                scaffold_only
                or (
                    asset_kinds is not None
                    and requested_kind_set
                    and requested_kind_set.issubset(set(self._SCAFFOLD_ASSET_KINDS))
                )
            )
            assets = await self.list_project_assets(project_id, asset_kinds=kinds)
            story_atom_ready = _local_story_atom_ready(project_dir) or any(
                _is_story_atom_graph_asset_path(asset.get("logical_path") or "")
                for asset in assets
                if isinstance(asset, dict)
            )

            # Parallelize the downloads. Scaffold hydrate for an in-flight
            # project touches 60-80 small JSON coordination files; doing
            # them serially at ~300ms/RTT used to burn 18-24s of cold-start.
            # Bounded by a small semaphore to stay polite to Supabase's
            # Storage tier and avoid exhausting the httpx connection pool.
            pending: list[tuple[Path, str, str, str]] = []
            skipped_scratch = 0
            for asset in assets:
                rel = str(asset.get("logical_path") or "").strip()
                bucket = str(asset.get("storage_bucket") or "").strip()
                object_path = str(asset.get("storage_object_path") or "").strip()
                if not rel or not bucket or not object_path:
                    continue
                if _normalize_rel_path(rel).startswith("ms/"):
                    # Production consumers hydrate explicit verified artifacts.
                    # They do not belong in the mutable workspace tree.
                    skipped_scratch += 1
                    continue
                if _is_ephemeral_story_atom_rel_path(rel):
                    skipped_scratch += 1
                    continue
                if story_atom_ready and rel in _LEGACY_NARRATIVE_GRAPH_PATHS:
                    continue
                # Every narrowed web-scaffold hydrate, whether selected by
                # `scaffold_only` or by an explicit `asset_kinds` list — the
                # gateway's replica pull passes the latter. Explicit media
                # kinds are excluded because those calls restore provider
                # inputs such as cast plates.
                #
                # The worker's full hydrate (`scaffold_only=False` and no
                # `asset_kinds`) still takes everything: it is what rebuilds
                # the per-agent usage rollup that turns provider spend into
                # credits, and that genuinely reads `agents/*/main.usage.json`.
                if narrow_scaffold_paths and not is_scaffold_hydrate_path(rel):
                    skipped_scratch += 1
                    continue
                # Versioned artifacts (graph/cast_bible/versions/*.json,
                # storyboard version snapshots, etc.) are immutable by name
                # — the worker writes a new filename on every revision and
                # keeps a mutable `latest.json` alongside. Once a versioned
                # file is hydrated to disk it never needs to be re-fetched,
                # even in force_refresh mode. Skipping them here collapses
                # the scaffold refresh for a mature project from ~200 HTTP
                # GETs per TTL tick down to the handful of mutable files
                # (project_manifest.json, latest.json, log stream jsonl)
                # the workspace snapshot actually reads from.
                if "/versions/" in rel:
                    target = project_dir / rel
                    if not target.exists():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        pending.append((target, bucket, object_path, ""))
                    continue
                target = project_dir / rel
                # DB-updated_at vs. local-mtime freshness for mutable
                # coordination files (graph, workspace state, manifests).
                # Previously `not force_refresh and exists` skipped forever, so
                # mid-job graph stamps (reference_artifact_ids / image_artifact_id)
                # never reached the web pod after the first hydrate — Studio
                # tabs stayed blank until full refresh or job completion while
                # Storage already held the images. Always honor remote
                # updated_at when present; only use the blind exists-skip when
                # the asset row has no timestamp.
                updated_at_raw = str(asset.get("updated_at") or "").strip()
                if _path_exists(target) and _path_is_file(target):
                    # `force_refresh` did not reach the timestamp branch, so it
                    # only ever overrode the no-timestamp case -- for every
                    # asset row that carries `updated_at` (which is all of
                    # them) it was inert, and the caller's documented promise
                    # above ("re-downloads scaffold files even when they
                    # already exist") was not kept.
                    #
                    # The comparison it fell through to is sound for hydration
                    # alone -- the fetch below stamps the local mtime to the
                    # row's `updated_at`, so a newer remote row still wins. It
                    # is not sound once anything LOCAL writes the file. The
                    # asset-index overlay rewrites the graph in place on every
                    # scaffold refresh, which bumps mtime to wall-clock now;
                    # from that moment `local_mtime >= remote_ts` is
                    # permanently true and the pod is pinned to its own copy,
                    # no matter what the worker uploads afterwards. It then
                    # pushes that pinned copy back with `ensure_asset_synced`.
                    # `force_refresh` is exactly the caller saying "do not
                    # infer freshness, go and look".
                    #
                    # Live on `Interknotted Issue 1` 2026-08-07: the worker
                    # authored 88 panels across 30 pages and its
                    # `narrative_graph.json` mirror in Storage carries them,
                    # while the canonical `narrative_graph.v5.json` object sat
                    # frozen at the pre-stage-4 revision -- 0 frames, 0
                    # panelled pages. Every reader gates on the canonical file,
                    # so the comic could never advance past `generating_frames`
                    # no matter how often phase 5 re-ran.
                    if (
                        _is_story_atom_coordination_asset_path(rel)
                        or _is_story_atom_store_asset_path(rel)
                    ):
                        # Story Atom's checkpoint can be locally ahead of the
                        # last uploaded row. On a shared local-dev tree the
                        # sidecar's force_refresh poll restored the outline
                        # ``project_graph.json`` over a wave-5 store that had
                        # just authored beats (Ages Upload, 2026-08-13), and
                        # the worker gate then read the smashed projection.
                        # A newer remote row still wins; force_refresh does
                        # not roll a newer local SA graph/store backwards.
                        if updated_at_raw:
                            local_mtime = _path_stat_mtime(target)
                            remote_ts = _parse_iso_timestamp_seconds(updated_at_raw)
                            if (
                                local_mtime is not None
                                and remote_ts is not None
                                and local_mtime >= remote_ts
                            ):
                                continue
                        else:
                            continue
                    elif force_refresh:
                        pass  # the caller wants the producer's copy; take it
                    elif updated_at_raw:
                        local_mtime = _path_stat_mtime(target)
                        remote_ts = _parse_iso_timestamp_seconds(updated_at_raw)
                        if (
                            local_mtime is not None
                            and remote_ts is not None
                            and local_mtime >= remote_ts
                        ):
                            continue
                    else:
                        continue
                # Windows MAX_PATH (~260) breaks deep story_atom/* trees under
                # owner-scoped project ids. Skip mkdir failures per-asset so one
                # long path cannot fail the entire Supabase hydrate pass.
                try:
                    _makedirs(target.parent, exist_ok=True)
                except OSError as exc:
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "hydrate_mkdir_failed",
                        project_id=project_id,
                        logical_path=rel,
                        error_type=type(exc).__name__,
                        error=str(exc)[:200],
                    )
                    continue
                pending.append((target, bucket, object_path, updated_at_raw))

            if skipped_scratch:
                # Say what was left behind. A bounded download that reports
                # nothing reads as "everything is here" the day someone needs
                # one of these files.
                log_event(
                    LOGGER,
                    logging.INFO,
                    "hydrate_skipped_story_atom_scratch",
                    project_id=project_id,
                    skipped=skipped_scratch,
                    fetching=len(pending),
                )

            if pending:
                hydrate_env_names = (
                    ("SUPABASE_SCAFFOLD_HYDRATE_CONCURRENCY", "SUPABASE_HYDRATE_CONCURRENCY")
                    if scaffold_only
                    else ("SUPABASE_HYDRATE_CONCURRENCY",)
                )
                hydrate_concurrency = _positive_int_env(
                    *hydrate_env_names,
                    default=4 if scaffold_only else 8,
                )
                sem = asyncio.Semaphore(hydrate_concurrency)

                async def _fetch(
                    target: Path,
                    bucket: str,
                    object_path: str,
                    updated_at_raw: str,
                ) -> None:
                    async with sem:
                        # Per-asset timeout. Without it a single slow object
                        # would burn the frontend's 75s workspace-fetch
                        # ceiling, then retry on the next tick, then again —
                        # the user sees a 5-minute "loading" spinner with no
                        # signal. 12s/asset is generous for a small JSON on
                        # Supabase Storage and tight enough that a hung pull
                        # surfaces inside one hydrate pass.
                        try:
                            content = await asyncio.wait_for(
                                self.download_storage_object(bucket, object_path),
                                timeout=12.0,
                            )
                        except asyncio.TimeoutError:
                            # One isolated Storage timeout should not leave a
                            # different scaffold file missing on every refresh.
                            # The retry is short and remains inside the outer
                            # 20-second cold-hydrate budget; warm hydrates run
                            # off the foreground workspace request.
                            content = await asyncio.wait_for(
                                self.download_storage_object(bucket, object_path),
                                timeout=6.0,
                            )
                        # Temp-file + os.replace so a crash mid-write never
                        # leaves a truncated file behind the final name —
                        # a truncated project_manifest.json would pass the
                        # exists() fast path forever. Mirrors the atomic
                        # pattern in handlers/base.py:download_output.
                        # Morpheus's production state is the one hydrated file
                        # that is written locally between syncs, so replacing it
                        # wholesale destroys work rather than refreshing it.
                        #
                        # Every render stamps it (which artifact belongs to
                        # which Story Atom cid, and the input fingerprint that
                        # says whether it is current). Scaffold refresh
                        # force-hydrates before the overlay runs, and a sidecar
                        # restart resets the refresh TTL — so the first
                        # workspace read after any restart pulled an older copy
                        # over the local one and silently discarded every stamp
                        # written since the last sync. Observed live: 34 adopted
                        # frames and 2 clips vanished between one verification
                        # and the next, and the overlay then synced the emptied
                        # file back up, making the loss durable.
                        #
                        # `save_production_state` already unions on write for
                        # exactly this reason; a raw byte replacement bypasses
                        # it. Local rows win, remote fills in what local has
                        # never seen.
                        if (
                            target.name == "production_state.json"
                            and target.parent.name == "graph"
                        ):
                            # Merge and replacement are one cross-process
                            # transaction with render and tree-sync writers.
                            # In a thread: the lock polls with time.sleep and
                            # the merge parses multi-MB JSON, which on the
                            # gateway loop stalled every request for as long
                            # as it ran (2026-09-04 audit, S-2).
                            def _merge_under_lock(path: Path = target, remote: bytes = content) -> bytes:
                                with advisory_path_lock(path):
                                    merged_bytes = _merge_hydrated_production_state(path, remote)
                                    _write_bytes_atomic(path, merged_bytes)
                                    return merged_bytes

                            merged = await asyncio.to_thread(_merge_under_lock)
                        elif (
                            _is_story_atom_graph_file(target)
                            and _local_story_atom_graph_is_ahead(target, content)
                        ):
                            # The packaged JSON is a projection of store.db.
                            # Replacing a richer local export with the last
                            # uploaded outline is the live 2026-08-13 failure:
                            # 11 beats on disk, 0 beats after sidecar hydrate.
                            merged = _read_bytes(target)
                        else:
                            merged = content
                            _write_bytes_atomic(target, merged)
                        # Stamp the local mtime to match the DB row so the
                        # next TTL tick can short-circuit via the mtime
                        # comparison above without re-reading the file.
                        # Skipped when the content was merged: the file on disk
                        # is then newer than the row it came from, and claiming
                        # otherwise would let the next tick pull over it again.
                        if updated_at_raw and merged == content:
                            remote_ts = _parse_iso_timestamp_seconds(updated_at_raw)
                            if remote_ts is not None:
                                try:
                                    _utime_path(target, (remote_ts, remote_ts))
                                except OSError:
                                    pass

                # Partial-success tolerance. The previous
                # `return_exceptions=False` meant one bad object (a 404
                # from an asset row whose Storage bytes got garbage-
                # collected, a transient 5xx that slipped past the
                # _request retry envelope) would fail the whole
                # hydrate — the caller surfaced that as
                # `assets_hydrate_on_spawn_failed` on every project
                # open. A scaffold set of 60-200 small JSONs does not
                # need to be all-or-nothing: the UI can render from
                # whatever landed, and the next TTL tick will re-pull
                # the missing ones. Log each individual failure with
                # structured fields so ops can spot systemic issues
                # (e.g. a single asset row pointing at a deleted
                # bucket object) without the noise of the aggregate
                # warning.
                results = await asyncio.gather(
                    *(_fetch(t, b, o, u) for t, b, o, u in pending),
                    return_exceptions=True,
                )
                failed_count = 0
                for (t, b, o, _u), res in zip(pending, results):
                    if isinstance(res, BaseException):
                        failed_count += 1
                        log_event(
                            LOGGER,
                            logging.WARNING,
                            "hydrate_asset_failed",
                            project_id=project_id,
                            object_path=o,
                            bucket=b,
                            error_type=type(res).__name__,
                            error=str(res)[:200],
                        )
                if failed_count:
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "hydrate_partial_success",
                        project_id=project_id,
                        scaffold_only=scaffold_only,
                        total=len(pending),
                        failed=failed_count,
                        succeeded=len(pending) - failed_count,
                    )

            # Phase-3 loop fix D (2026-04-24): assert that queued-job-
            # critical scaffolds actually landed on disk. Previously the
            # "partial success" tolerance above meant a pipeline worker
            # could start running against a project whose
            # `project_manifest.json` / `onboarding_config.json` failed to
            # download — leading to Phase 3 looping on a silently-missing
            # config and burning the attempt_count cap without logging a
            # useful cause. Re-download once directly by logical_path (the
            # kind-filtered list_project_assets query may have missed the
            # row), then surface `worker_hydrate_incomplete` if anything
            # is still missing so the dead-letter path is deterministic.
            required_scaffolds = (
                "project_manifest.json",
                "source_files/onboarding_config.json",
            )
            still_missing: list[str] = []
            for rel in required_scaffolds:
                target = project_dir / rel
                if target.exists():
                    continue
                await self._rehydrate_asset_by_logical_path(
                    project_id=project_id,
                    project_dir=project_dir,
                    rel=rel,
                )
                if not target.exists():
                    still_missing.append(rel)

            if still_missing:
                log_event(
                    LOGGER,
                    logging.ERROR,
                    "worker_hydrate_incomplete",
                    project_id=project_id,
                    scaffold_only=scaffold_only,
                    missing=still_missing,
                )

            await self._restore_onboarding_selection(project_id, project_dir)

            return project_dir

    async def _restore_onboarding_selection(
        self,
        project_id: str,
        project_dir: Path,
    ) -> bool:
        """Put the wizard's selection back on disk when Storage lost it.

        Storage is not a reliable record of the onboarding choice. POST
        /concept writes onboarding_config.json, syncs it, and patches
        ``user_projects.concept`` — but only the row write is transactional
        with the request. Live on 2026-08-05, a project whose row read ``comic``
        hydrated a config reading ``film`` on every pod, which is the creation
        scaffold (``scripts/create_project.py`` stamps ``projectScope`` from
        ``--scopes``, defaulting to film because the Studio deliberately sends
        no scope until the wizard runs).

        Every consumer of that file then runs the wrong project: the workspace
        snapshot hands the Studio a film scope, so a comic gets the Frames and
        Video tabs it renders nothing into and no Pages tab at all, and the
        worker picks the film phase plan (``adapter._SCOPE_STAGE_PHASES``), so
        stage 3 authors ``beats`` instead of ``pages``.

        Runs after the required-scaffold pass, so the file is present when it
        can be. Best-effort: a failed row read leaves disk untouched rather
        than blocking the hydrate its callers depend on.
        """
        # Deferred: persistence.projects imports back through this package.
        from persistence.projects import USER_PROJECTS_TABLE

        config_path = project_dir / "source_files" / "onboarding_config.json"
        try:
            local = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not isinstance(local, dict) or onboarding_selection_recorded(local):
            return False

        try:
            rows = await self.select_rows(
                USER_PROJECTS_TABLE,
                filters={"id": f"eq.{project_id}", "limit": "1"},
                columns="id,concept",
            )
        except Exception as exc:  # noqa: BLE001 - restore is advisory
            log_event(
                LOGGER,
                logging.WARNING,
                "onboarding_selection_restore_lookup_failed",
                project_id=project_id,
                error_type=type(exc).__name__,
                error=str(exc)[:200],
            )
            return False

        durable = (rows[0].get("concept") if rows else None) or {}
        restored = reconcile_project_selection(local, durable)
        if restored is local or restored == local:
            return False

        _write_bytes_atomic(
            config_path,
            (json.dumps(restored, indent=2) + "\n").encode("utf-8"),
        )
        log_event(
            LOGGER,
            logging.WARNING,
            "onboarding_selection_restored_from_row",
            project_id=project_id,
            scope=restored.get("projectScope"),
            scopes=restored.get("projectScopes"),
        )
        return True

    async def _rehydrate_asset_by_logical_path(
        self,
        *,
        project_id: str,
        project_dir: Path,
        rel: str,
    ) -> bool:
        """Re-download a single asset by its logical_path.

        Used by hydrate_project_tree's Phase-3 loop fix D retry pass. The
        scaffold-kind filter in list_project_assets can miss a row when
        the asset_kind column is NULL / stale, yet the bytes are still
        reachable via the exact logical_path. Looking up by logical_path
        directly is a deterministic second chance.

        Returns True on a successful download, False otherwise. Exceptions
        are swallowed and logged as structured events so the caller can
        continue its best-effort loop and surface a single consolidated
        `worker_hydrate_incomplete` if anything remains missing.
        """
        normalized = _normalize_rel_path(rel)
        try:
            rows = await self.select_rows(
                MORPHEUSWIRE_PROJECT_ASSETS_TABLE,
                filters={
                    "project_id": f"eq.{project_id}",
                    "logical_path": f"eq.{normalized}",
                    "limit": "1",
                },
            )
        except Exception as exc:
            log_event(
                LOGGER,
                logging.WARNING,
                "hydrate_rehydrate_lookup_failed",
                project_id=project_id,
                logical_path=normalized,
                error_type=type(exc).__name__,
                error=str(exc)[:200],
            )
            return False
        if not rows:
            return False
        row = rows[0]
        bucket = str(row.get("storage_bucket") or "").strip()
        object_path = str(row.get("storage_object_path") or "").strip()
        if not bucket or not object_path:
            return False
        target = project_dir / normalized
        try:
            _makedirs(target.parent, exist_ok=True)
        except OSError as exc:
            log_event(
                LOGGER,
                logging.WARNING,
                "hydrate_rehydrate_mkdir_failed",
                project_id=project_id,
                logical_path=normalized,
                error_type=type(exc).__name__,
                error=str(exc)[:200],
            )
            return False
        try:
            content = await self.download_storage_object(bucket, object_path)
            _write_bytes_atomic(target, content)
            return True
        except Exception as exc:
            log_event(
                LOGGER,
                logging.WARNING,
                "hydrate_rehydrate_download_failed",
                project_id=project_id,
                logical_path=normalized,
                bucket=bucket,
                object_path=object_path,
                error_type=type(exc).__name__,
                error=str(exc)[:200],
            )
            return False



__all__ = [
    "ASSET_SCAFFOLD_KINDS",
    "AssetCacheCorruption",
    "Assets",
    "MORPHEUSWIRE_PROJECT_ASSETS_TABLE",
    "MORPHEUSWIRE_PROJECT_EXPORTS_TABLE",
    "guess_asset_kind",
    "is_nonessential_sync_rel",
    "should_persist_rel_path",
    "_normalize_rel_path",
    "_parse_iso_timestamp_seconds",
    "_write_bytes_atomic",
]
