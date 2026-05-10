from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import tempfile
import time
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

import httpx

from media_paths import (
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
from runtime_logging import configure_logging, log_event, log_exception

LOGGER = configure_logging("screenwire-runtime")

_HYDRATE_LOCKS_MAX_SIZE = 200
_HYDRATE_LOCKS_TTL_SECONDS = 120.0  # Prune idle, unlocked entries after 2 minutes

SCREENWIRE_PROJECTS_TABLE = "screenwire_projects"
USER_PROJECTS_TABLE = "user_projects"
# Sentinel project_id for system-scoped events (boot failures, auth errors,
# gateway-wide issues) so they remain queryable in screenwire_pipeline_events
# instead of being silently dropped by the sink drain.
SYSTEM_SCOPE_PROJECT_ID = "__system__"
SCREENWIRE_PROJECT_MEMBERSHIPS_TABLE = "screenwire_project_memberships"
SCREENWIRE_PROJECT_ASSETS_TABLE = "screenwire_project_assets"
SCREENWIRE_PROJECT_EXPORTS_TABLE = "screenwire_project_exports"
SCREENWIRE_PIPELINE_JOBS_TABLE = "screenwire_pipeline_jobs"
SCREENWIRE_PIPELINE_EVENTS_TABLE = "screenwire_pipeline_events"
SCREENWIRE_GRAPH_SNAPSHOTS_TABLE = "screenwire_project_graph_snapshots"
SCREENWIRE_GRAPH_OPS_TABLE = "screenwire_project_graph_ops"
SCREENWIRE_CLAIM_PIPELINE_JOB_RPC = "claim_screenwire_pipeline_job"


def _strip_null_bytes(obj: Any) -> Any:
    """Recursively remove null bytes from strings in a JSON-serializable structure."""
    if isinstance(obj, str):
        return obj.replace("\x00", "")
    if isinstance(obj, dict):
        return {k: _strip_null_bytes(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_strip_null_bytes(v) for v in obj]
    return obj


def _lift_world_lock_pre_persist(project_dir: Path) -> None:
    """Compatibility no-op for the simplified PromptNode schema."""
    return
USER_PROJECT_APPROVAL_COLUMNS = {
    "skeletonApprovedAt": "skeleton_approved_at",
    "preAssetsApprovedAt": "pre_assets_approved_at",
    "referencesApprovedAt": "references_approved_at",
    "timelineApprovedAt": "timeline_approved_at",
    "videoApprovedAt": "video_approved_at",
}
# Disabled-until timestamp: set when the table is missing (migration not yet
# applied) so we skip writes for a short cooldown window rather than
# spamming 404s. Re-checks every 5 minutes so the sink self-heals once the
# migration lands without needing a process restart.
_PIPELINE_EVENTS_DISABLED_UNTIL: float = 0.0
_PIPELINE_EVENTS_COOLDOWN_SECONDS = 300
_PIPELINE_EVENTS_MAX_DETAILS_LEN = 4000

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


def _env_truthy(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def _current_service_build_revision() -> str:
    return (
        str(
            os.getenv("SCREENWIRE_BUILD_REVISION")
            or os.getenv("RAILWAY_GIT_COMMIT_SHA")
            or os.getenv("GIT_COMMIT_SHA")
            or os.getenv("SOURCE_COMMIT")
            or ""
        ).strip()[:12]
        or "dev"
    )


def _pipeline_payload_revision(payload: dict[str, Any]) -> str:
    return str(payload.get("dispatch_revision") or payload.get("dispatchRevision") or "").strip()[:12]


_PIPELINE_PAYLOAD_PRESERVED_KEYS = (
    "correlation_id",
    "correlationId",
    "dispatch_revision",
    "dispatchRevision",
    "required_worker_revision",
    "requiredWorkerRevision",
    "worker_origin",
    "workerOrigin",
    "target_frames",
    "targetFrames",
    "operator_patch",
    "operatorPatch",
    "rebuild_source",
    "rebuildSource",
)


def _preserve_pipeline_payload_metadata(existing: Any, payload_out: dict[str, Any]) -> None:
    if not isinstance(existing, dict):
        return
    for key in _PIPELINE_PAYLOAD_PRESERVED_KEYS:
        if key in payload_out:
            continue
        value = existing.get(key)
        if value is None or value == "":
            continue
        payload_out[key] = value


def allow_local_asset_backfill_on_read() -> bool:
    """Opt-in compatibility switch for legacy local-only assets.

    Production reads must not make local disk authoritative. Generation paths
    still upload via ensure_asset_synced explicitly; this guard only blocks
    opportunistic "read a URL, silently upload a local file" behavior.
    """
    return _env_truthy("MORPHEUSWIRE_ALLOW_LOCAL_ASSET_BACKFILL_ON_READ")


class _Unset:
    """Sentinel class distinguishing "caller did not pass this kwarg" from
    "caller explicitly passed None". Used by update_pipeline_job to support
    nullable columns like next_eligible_at where None is a valid value we
    want to write, separate from "don't touch this column"."""

    __slots__ = ()


_UNSET = _Unset()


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
DEFAULT_GRAPH_SYNC_TTL_SECONDS = max(0, int(os.getenv("SCREENWIRE_GRAPH_SYNC_TTL_SECONDS") or "5"))
_GRAPH_SYNC_CACHE: dict[str, dict[str, Any]] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso_timestamp_seconds(value: str) -> float | None:
    """Parse a Postgres/ISO-8601 timestamp into a UNIX epoch float.

    Accepts trailing 'Z' and microsecond fractions. Returns None when the
    string cannot be parsed so callers can fall back to the safe-but-slow
    path (unconditional download).
    """
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def _read_json(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: bare-except-ok
        return fallback


def _project_phase_status(manifest: dict[str, Any]) -> str:
    phases = manifest.get("phases") or {}
    if not isinstance(phases, dict):
        return "draft"
    for phase_number in range(0, 7):
        phase = phases.get(f"phase_{phase_number}") or {}
        status = str(phase.get("status") or "").strip().lower()
        if status != "complete":
            return status or "draft"
    return "complete"


def _normalize_rel_path(value: str | Path) -> str:
    return Path(value).as_posix().lstrip("./")


def _preview_text(value: Any, *, limit: int = 800) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit]}...<truncated {len(text) - limit} chars>"


def prefer_remote_graph_source() -> bool:
    mode = str(os.getenv("SCREENWIRE_GRAPH_SOURCE") or "auto").strip().lower()
    if mode in {"local", "filesystem"}:
        return False
    if mode in {"remote", "supabase", "sql"}:
        return True
    if SupabaseSettings.from_env() is None:
        return False
    if not str(os.getenv("PROJECT_DIR") or "").strip():
        return True
    # Hosted per-user sidecar mode: PROJECT_DIR is set (per-project
    # sidecar) AND the gateway stamped SCREENWIRE_OWNER_USER_ID on
    # spawn. The worker writes the authoritative graph to its own
    # flat layout + pushes to Supabase Storage; the sidecar lives at
    # a per-user path and would otherwise serve a frozen local graph
    # that never reflects worker Phase N output (the UI symptom:
    # frames compose successfully in Supabase but stay "Click to
    # upload" on the timeline).
    return bool(str(os.getenv("SCREENWIRE_OWNER_USER_ID") or "").strip())


def _request_debug_fields(kwargs: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    params = kwargs.get("params")
    json_payload = kwargs.get("json")
    content = kwargs.get("content")
    if params is not None:
        fields["params"] = params
    if isinstance(json_payload, dict):
        fields["json_keys"] = sorted(str(key) for key in json_payload.keys())
        project_id = json_payload.get("project_id")
        if project_id:
            fields["project_id"] = str(project_id)
    elif isinstance(json_payload, list):
        fields["json_item_count"] = len(json_payload)
        if json_payload and isinstance(json_payload[0], dict):
            fields["json_keys"] = sorted(str(key) for key in json_payload[0].keys())
            project_id = json_payload[0].get("project_id")
            if project_id:
                fields["project_id"] = str(project_id)
    elif json_payload is not None:
        fields["json_type"] = type(json_payload).__name__
    if content is not None:
        fields["content_length"] = len(content) if hasattr(content, "__len__") else None
    return fields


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
    if rel.startswith("storyboard/"):
        return "storyboard_asset"
    if rel.startswith(f"{frame_composed_dir()}/"):
        return "frame_image"
    # r2v retroactive downsample siblings — bulk media, not scaffold.
    # See media/downsample.py + POST /api/projects/{id}/r2v/downsample.
    # Without an explicit kind these would default to `project_file`,
    # which IS a scaffold kind, and the web pod would re-pull every
    # downsampled JPEG on each scaffold refresh tick.
    if rel.startswith("frames/composed_video_input/"):
        return "frame_image"
    if rel.startswith("cast/composites_video_input/"):
        return "cast_asset"
    if rel.startswith("frames/prompts/"):
        return "frame_prompt"
    # Per-frame generation metadata — shot packets + reference pack
    # manifests. Classified as frame_prompt so the scaffold-only
    # hydrate on the web pod doesn't pull 100+ of these per project.
    # Only the pipeline subprocess (run on the worker, full-tree
    # hydrated) needs them locally.
    if rel.startswith("frames/shot_packets/") or rel.startswith("frames/ref_packs/"):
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


def should_persist_rel_path(rel_path: str | Path) -> bool:
    rel = _normalize_rel_path(rel_path)
    if not rel:
        return False
    if rel.startswith((".cache/", "cache/", "__pycache__/")):
        return False
    if rel.startswith("dispatch/manifest_queue/"):
        return False
    if rel.startswith("graph/assembly_queue/"):
        return False
    # `.gitkeep` is a git directory-placeholder convention — a zero-byte
    # file whose only job is to make an otherwise-empty directory
    # appear in `git ls-files`. The project scaffolder writes them
    # under `creative_output/scenes/`, `frames/composed/`, etc. so the
    # tree exists before the pipeline starts dropping artifacts. They
    # are never meaningful payloads and uploading them collides with
    # the empty-content guard in `_upload_storage_object` (added in
    # dce94c1), causing `_spawn_pipeline_phase_job` to 503 on every
    # fresh project's first skeleton-generate (live symptom on
    # `interknotted_1777348101659`, 2026-04-28). Skipping them upstream
    # fixes the spawn AND avoids polluting `screenwire_project_assets`
    # with rows for files that never carry data.
    #
    # Note on the `gitkeep` (no leading dot) case: `_normalize_rel_path`
    # uses `lstrip("./")` which strips leading `.` characters one-by-one,
    # so a top-level `.gitkeep` arrives here as `gitkeep`. Both forms
    # are checked so a stray scaffolder write can't slip through.
    basename = rel.rsplit("/", 1)[-1]
    if basename in {".gitkeep", "gitkeep"}:
        return False
    return True


def project_metadata_from_dir(project_dir: Path) -> dict[str, Any]:
    manifest = _read_json(project_dir / "project_manifest.json", {})
    onboarding = _read_json(project_dir / "source_files" / "onboarding_config.json", {})
    name = str(manifest.get("projectName") or onboarding.get("projectName") or project_dir.name)
    slug = str(manifest.get("slug") or project_dir.name)
    return {
        "id": project_dir.name,
        "slug": slug,
        "name": name,
        "manifest_project_id": str(manifest.get("projectId") or ""),
        "status": _project_phase_status(manifest),
        "storage_prefix": project_dir.name,
        "metadata": {
            "frameBudget": onboarding.get("frameBudget"),
            "mediaStyle": onboarding.get("mediaStyle"),
            "creativeFreedom": onboarding.get("creativeFreedom"),
            "aspectRatio": onboarding.get("aspectRatio"),
            "pipeline": onboarding.get("pipeline"),
            "sourceFiles": onboarding.get("sourceFiles") or [],
        },
    }


def stable_project_slug(base_slug: str, project_id: str) -> str:
    def _slugify(value: str) -> str:
        normalized = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower())
        normalized = re.sub(r"-+", "-", normalized).strip("-")
        return normalized or "project"

    base = _slugify(base_slug)
    scoped = _slugify(project_id)
    if base == scoped or base.endswith(f"-{scoped}"):
        return base
    if scoped.startswith(f"{base}-"):
        return scoped
    return f"{base}-{scoped}"


def is_screenwire_project_slug_conflict(exc: BaseException) -> bool:
    text = str(exc)
    return "screenwire_projects_slug_key" in text or ('Key (slug)=' in text and "screenwire_projects" in text)


@dataclass(slots=True)
class SupabaseSettings:
    url: str
    service_role_key: str
    asset_bucket: str
    export_bucket: str
    signed_url_ttl_seconds: int

    @classmethod
    def from_env(cls) -> "SupabaseSettings | None":
        url = str(os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
        service_role_key = str(os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
        if not url or not service_role_key:
            return None
        return cls(
            url=url,
            service_role_key=service_role_key,
            asset_bucket=str(os.getenv("SUPABASE_PROJECT_ASSET_BUCKET") or "project-assets").strip() or "project-assets",
            export_bucket=str(os.getenv("SUPABASE_PROJECT_EXPORT_BUCKET") or "project-exports").strip() or "project-exports",
            signed_url_ttl_seconds=max(60, int(os.getenv("SUPABASE_SIGNED_URL_TTL_SECONDS") or "3600")),
        )


class SupabasePersistence:
    def __init__(self, settings: SupabaseSettings, *, http_client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._http_client = http_client
        self._owns_client = http_client is None
        # Per-project hydration lock. When N concurrent callers all try
        # to hydrate the same project before the directory exists,
        # they each see `project_dir.exists() == False`, fall through
        # to the download loop, and each pulls every asset from Supabase
        # Storage — so prod logs show the same shot_packet JSON being
        # fetched 20+ times in a <100ms window. Holding a per-project
        # asyncio.Lock around hydrate_project_tree collapses that
        # fan-out into a single download pass.
        # Each entry: (lock, last_used_monotonic). Idle, unlocked entries
        # older than _HYDRATE_LOCKS_TTL_SECONDS are pruned when the registry
        # grows beyond _HYDRATE_LOCKS_MAX_SIZE.
        self._hydrate_locks: dict[str, tuple[asyncio.Lock, float]] = {}
        self._hydrate_registry_lock = asyncio.Lock()

    @property
    def enabled(self) -> bool:
        return bool(self.settings.url and self.settings.service_role_key)

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.settings.service_role_key,
            "Authorization": f"Bearer {self.settings.service_role_key}",
        }
        if extra:
            headers.update(extra)
        return headers

    @property
    def client(self) -> httpx.AsyncClient:
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(timeout=120.0)
            self._owns_client = True
        return self._http_client

    async def aclose(self) -> None:
        if self._owns_client and self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None

    # Retry config for transient Supabase failures. The prod incident the
    # user surfaced in their log dump included
    #   `GET /rest/v1/screenwire_project_assets -> 502 <!DOCTYPE ...`
    # — PostgREST in front of the Cloudflare edge occasionally returns
    # 502/503/504 while the pool is cold or the pooler is rotating
    # connections. The caller doesn't want to see that: it's not a real
    # failure, it's a blip. Retry in-process with exponential backoff +
    # jitter so transient edge blips don't bubble up as "queue_enqueue_failed"
    # etc. 4xx is not retried (it's a correctness error, not transient).
    _RETRY_STATUS = (502, 503, 504)
    _RETRY_MAX_ATTEMPTS = 5
    _RETRY_BASE_DELAY_SECONDS = 0.5
    # Supabase Storage wraps pooler-saturation errors as HTTP 400 with a
    # JSON body of the shape:
    #   {"statusCode":"503","error":"DatabaseConnectionLimit","message":"..."}
    # The wrapper status (400) does not match the inner status (503) so
    # the standard _RETRY_STATUS check would not retry. Detect the inner
    # transient signature in the body so these uploads can be retried
    # like any other 5xx blip. Live evidence: InterKnotted-REP-TEST
    # Phase 4 fan-out hit this on a single location-variant PUT and
    # bubbled the failure up through the worker.
    _BODY_RETRY_MARKERS = (
        "DatabaseConnectionLimit",
        '"statusCode":"503"',
        '"statusCode": "503"',
        "PoolTimeout",
        "too many connections",
        "remaining connection slots are reserved",
    )
    _BODY_RETRY_STATUS = (400, 429)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        suppress_error_log: bool = False,
        **kwargs: Any,
    ) -> httpx.Response:
        # ``suppress_error_log`` lets best-effort callers (e.g. the
        # post-upload cache-control verification GET to
        # /storage/v1/object/info/...) opt out of the structured
        # supabase_request_failed ERROR-level event. Those calls are
        # wrapped in try/except by the caller so the pipeline never
        # propagates the failure, but the layer-3 error log still
        # floods the Errors UI with one entry per upload. With this
        # flag set, transport errors and HTTP 4xx still raise (the
        # caller's except handles them), they just no longer emit
        # the noisy structured event.
        debug_fields = _request_debug_fields(dict(kwargs))
        log_event(
            LOGGER,
            logging.DEBUG,
            "supabase_request",
            method=method,
            path=path,
            **debug_fields,
        )

        last_transport_exc: Exception | None = None
        last_status_exc: httpx.HTTPStatusError | None = None
        last_details: str = ""
        last_response: httpx.Response | None = None

        for attempt in range(1, self._RETRY_MAX_ATTEMPTS + 1):
            try:
                response = await self.client.request(
                    method, f"{self.settings.url}{path}", **kwargs
                )
            except httpx.HTTPError as exc:
                last_transport_exc = exc
                if attempt >= self._RETRY_MAX_ATTEMPTS:
                    log_exception(
                        LOGGER,
                        "supabase_request_transport_failed",
                        exc,
                        method=method,
                        path=path,
                        attempts=attempt,
                        **debug_fields,
                    )
                    raise RuntimeError(
                        f"Supabase request transport failed: {method} {path}: {exc}"
                    ) from exc
                # Retry transport-level errors (DNS blip, TCP reset,
                # SSL handshake stall) with the same backoff as 5xx.
                await self._sleep_with_backoff(attempt)
                continue

            last_response = response
            # Body-aware transient detection: Supabase Storage wraps
            # pooler saturation as HTTP 400 with a 503-shaped JSON body.
            # If the wrapper status is 400/429 AND the body carries one
            # of the transient markers, treat as 5xx-equivalent and
            # retry. Cheap test: substring match on the response text
            # without a full JSON parse (wrapper bodies are tiny).
            wrapped_transient = False
            if (
                response.status_code in self._BODY_RETRY_STATUS
                and attempt < self._RETRY_MAX_ATTEMPTS
            ):
                try:
                    body_preview = response.text[:1024]
                except Exception:  # noqa: bare-except-ok
                    body_preview = ""
                if body_preview and any(
                    marker in body_preview for marker in self._BODY_RETRY_MARKERS
                ):
                    wrapped_transient = True
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "supabase_request_retry_wrapped",
                        method=method,
                        path=path,
                        outer_status_code=response.status_code,
                        inner_signature=next(
                            (
                                m
                                for m in self._BODY_RETRY_MARKERS
                                if m in body_preview
                            ),
                            "",
                        ),
                        attempt=attempt,
                        next_attempt_in_seconds=round(
                            self._RETRY_BASE_DELAY_SECONDS * (2 ** (attempt - 1)),
                            2,
                        ),
                        **debug_fields,
                    )
            if (
                response.status_code in self._RETRY_STATUS
                and attempt < self._RETRY_MAX_ATTEMPTS
            ) or wrapped_transient:
                if not wrapped_transient:
                    log_event(
                        LOGGER,
                        logging.WARNING,
                        "supabase_request_retry",
                        method=method,
                        path=path,
                        status_code=response.status_code,
                        attempt=attempt,
                        next_attempt_in_seconds=round(
                            self._RETRY_BASE_DELAY_SECONDS * (2 ** (attempt - 1)), 2
                        ),
                        **debug_fields,
                    )
                await self._sleep_with_backoff(attempt)
                continue

            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                last_status_exc = exc
                last_details = response.text.strip()
                if not suppress_error_log:
                    log_exception(
                        LOGGER,
                        "supabase_request_failed",
                        exc,
                        method=method,
                        path=path,
                        status_code=response.status_code,
                        attempts=attempt,
                        response_preview=_preview_text(last_details),
                        **debug_fields,
                    )
                raise RuntimeError(
                    f"Supabase request failed: {method} {path} -> {response.status_code} {last_details}"
                ) from exc
            return response

        # Retry loop exhausted on transient 5xx — raise the last response's
        # status error so callers still see a RuntimeError shape.
        if last_response is not None:
            details = last_response.text.strip()
            log_exception(
                LOGGER,
                "supabase_request_failed",
                RuntimeError(f"{last_response.status_code}"),
                method=method,
                path=path,
                status_code=last_response.status_code,
                attempts=self._RETRY_MAX_ATTEMPTS,
                response_preview=_preview_text(details),
                **debug_fields,
            )
            raise RuntimeError(
                f"Supabase request failed after {self._RETRY_MAX_ATTEMPTS} attempts: "
                f"{method} {path} -> {last_response.status_code} {details}"
            )
        if last_transport_exc is not None:
            raise RuntimeError(
                f"Supabase request transport failed after {self._RETRY_MAX_ATTEMPTS} attempts: "
                f"{method} {path}: {last_transport_exc}"
            ) from last_transport_exc
        raise RuntimeError(f"Supabase request failed: {method} {path}")

    async def _sleep_with_backoff(self, attempt: int) -> None:
        """Exponential backoff with equal-jitter. attempt is 1-indexed."""
        import random
        base = self._RETRY_BASE_DELAY_SECONDS * (2 ** (attempt - 1))
        jitter = random.uniform(0, base / 2)
        await asyncio.sleep(base + jitter)

    async def upsert_rows(self, table: str, payload: dict[str, Any] | list[dict[str, Any]], *, on_conflict: str) -> list[dict[str, Any]]:
        headers = self._headers({"Prefer": "resolution=merge-duplicates,return=representation"})
        response = await self._request(
            "POST",
            f"/rest/v1/{table}",
            params={"on_conflict": on_conflict},
            headers=headers,
            json=payload,
        )
        data = response.json()
        return data if isinstance(data, list) else [data]

    async def select_rows(self, table: str, *, filters: dict[str, str], columns: str = "*") -> list[dict[str, Any]]:
        params = {"select": columns}
        params.update(filters)
        response = await self._request(
            "GET",
            f"/rest/v1/{table}",
            params=params,
            headers=self._headers(),
        )
        data = response.json()
        return data if isinstance(data, list) else []

    async def rpc(self, function_name: str, payload: dict[str, Any] | None = None) -> Any:
        response = await self._request(
            "POST",
            f"/rest/v1/rpc/{function_name}",
            headers=self._headers({"content-type": "application/json"}),
            json=payload or {},
        )
        return response.json()

    async def ensure_project(self, project_dir: Path, *, include_graph_snapshot: bool = False) -> dict[str, Any]:
        payload = project_metadata_from_dir(project_dir)
        existing = await self.fetch_project(payload["id"])
        existing_slug = str((existing or {}).get("slug") or "").strip()
        if existing_slug:
            payload["slug"] = existing_slug
        try:
            rows = await self.upsert_rows(SCREENWIRE_PROJECTS_TABLE, payload, on_conflict="id")
        except RuntimeError as exc:
            if not is_screenwire_project_slug_conflict(exc):
                raise
            fallback_slug = stable_project_slug(str(payload.get("slug") or project_dir.name), project_dir.name)
            if fallback_slug == str(payload.get("slug") or ""):
                raise
            log_event(
                LOGGER,
                logging.WARNING,
                "ensure_project_slug_conflict_retry",
                project_id=project_dir.name,
                original_slug=payload.get("slug"),
                fallback_slug=fallback_slug,
            )
            payload["slug"] = fallback_slug
            rows = await self.upsert_rows(SCREENWIRE_PROJECTS_TABLE, payload, on_conflict="id")
        if include_graph_snapshot and (project_dir / "graph" / "narrative_graph.json").exists():
            await self.upsert_graph_snapshot(project_dir, reason="project_ensure")
        manifest = _read_json(project_dir / "project_manifest.json", {})
        export_rel = str(manifest.get("exportPath") or "").strip()
        if export_rel:
            export_path = project_dir / export_rel
            if export_path.exists():
                await self.ensure_asset_synced(project_dir, export_rel, local_path=export_path)
        return rows[0] if rows else payload

    async def fetch_project(self, project_id: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            SCREENWIRE_PROJECTS_TABLE,
            filters={"id": f"eq.{project_id}", "limit": "1"},
        )
        return rows[0] if rows else None

    async def fetch_user_project_approvals(self, project_id: str) -> dict[str, str] | None:
        """Read durable gate approvals from `user_projects` and return them
        in the same key shape as `logs/ui_workspace_state.json::approvals`.

        The web gateway already overlays this data via
        `workspace_state_with_user_project_row` when running
        `derive_workflow_status`. The sidecar doesn't do that overlay, so a
        project hydrated from Storage scaffold-only (A4) without a fresh
        `ui_workspace_state.json` snapshot reports a status one or two
        phases behind what the DB says — surfacing as a HomeScreen vs
        ProjectWorkspace status disagreement (e.g. "Rendering Film" on the
        card vs "Generating References" inside the project). The catchup
        path on the sidecar uses this to back-fill the local cache.

        Returns ``None`` when the row is missing or the table is unreachable
        so callers can leave the local file untouched.
        """
        project_id_clean = str(project_id or "").strip()
        if not project_id_clean:
            return None
        columns = ",".join(USER_PROJECT_APPROVAL_COLUMNS.values())
        rows = await self.select_rows(
            USER_PROJECTS_TABLE,
            filters={"id": f"eq.{project_id_clean}", "limit": "1"},
            columns=columns,
        )
        if not rows:
            return None
        row = rows[0]
        approvals: dict[str, str] = {}
        for key, column in USER_PROJECT_APPROVAL_COLUMNS.items():
            value = row.get(column)
            if value:
                approvals[key] = str(value)
        return approvals

    async def update_user_project_checkpoint_state(
        self,
        project_id: str,
        approvals: dict[str, Any] | None,
        *,
        current_gate: str | None,
    ) -> None:
        """Persist the approval cache fields used by the web checkpoint UI.

        The sidecar keeps writing logs/ui_workspace_state.json for local
        compatibility. This mirror makes the same gate state durable and
        queryable from the gateway's public.user_projects listing row.
        """
        project_id_clean = str(project_id or "").strip()
        if not project_id_clean:
            return
        approvals = approvals if isinstance(approvals, dict) else {}
        row: dict[str, Any] = {
            column: approvals.get(key) or None
            for key, column in USER_PROJECT_APPROVAL_COLUMNS.items()
        }
        row["current_gate"] = (str(current_gate).strip() or None) if current_gate is not None else None
        await self._request(
            "PATCH",
            f"/rest/v1/{USER_PROJECTS_TABLE}",
            params={"id": f"eq.{project_id_clean}"},
            headers=self._headers({"Prefer": "return=minimal"}),
            json=row,
        )

    async def fetch_graph_snapshot(
        self,
        project_id: str,
        *,
        snapshot_kind: str = "current",
    ) -> dict[str, Any] | None:
        rows = await self.select_rows(
            SCREENWIRE_GRAPH_SNAPSHOTS_TABLE,
            filters={
                "project_id": f"eq.{project_id}",
                "snapshot_kind": f"eq.{snapshot_kind}",
                "limit": "1",
            },
            columns="project_id,snapshot_kind,graph,graph_checksum,metadata,updated_at",
        )
        return rows[0] if rows else None

    async def upsert_graph_snapshot(self, project_dir: Path, *, reason: str) -> dict[str, Any] | None:
        graph_path = project_dir / "graph" / "narrative_graph.json"
        if not graph_path.exists():
            return None
        # Lift any pending world-lock fields from outline → graph before
        # we read the bytes that go into the snapshot table. Without
        # this, every snapshot upsert from any code path (worker
        # tree-sync, web overlay, schema-refresh, worker-complete) can
        # propagate an era-less graph and clobber a freshly-patched
        # snapshot from a different pod.
        _lift_world_lock_pre_persist(project_dir)
        raw = graph_path.read_text(encoding="utf-8")
        try:
            graph_payload = _strip_null_bytes(json.loads(raw))
        except Exception:  # noqa: bare-except-ok
            graph_payload = {}
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        payload = {
            "project_id": project_dir.name,
            "snapshot_kind": "current",
            "graph": graph_payload,
            "graph_checksum": digest,
            "metadata": {
                "reason": reason,
                "sourcePath": graph_path.relative_to(project_dir).as_posix(),
            },
            "updated_at": _utc_now(),
        }
        rows = await self.upsert_rows(SCREENWIRE_GRAPH_SNAPSHOTS_TABLE, payload, on_conflict="project_id,snapshot_kind")
        return rows[0] if rows else payload

    async def record_graph_op(
        self,
        *,
        project_id: str,
        operation: str,
        node_type: str,
        node_id: str,
        actor: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        response = await self._request(
            "POST",
            f"/rest/v1/{SCREENWIRE_GRAPH_OPS_TABLE}",
            headers=self._headers({"Prefer": "return=representation"}),
            json={
                "project_id": project_id,
                "operation": operation,
                "node_type": node_type,
                "node_id": node_id,
                "actor": actor,
                "payload": payload or {},
                "created_at": _utc_now(),
            },
        )
        data = response.json()
        return data[0] if isinstance(data, list) and data else data

    async def get_asset_by_rel_path(self, project_id: str, rel_path: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            SCREENWIRE_PROJECT_ASSETS_TABLE,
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
            f"/rest/v1/{SCREENWIRE_PROJECT_ASSETS_TABLE}",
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
        return await self.select_rows(SCREENWIRE_PROJECT_ASSETS_TABLE, filters=filters)

    # Asset kinds whose bytes never change once written. Frames are keyed by
    # frame_id, video clips by frame_id, cast/prop/location composites by
    # entity_id — any change produces a new filename. Telling Supabase Storage
    # + its CDN that these are immutable lets the edge cache them for a year
    # instead of the 1-hour default, which is a big win for repeat viewers.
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
        if asset_kind in SupabasePersistence._IMMUTABLE_ASSET_KINDS:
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
            actual = metadata.get("cacheControl") or metadata.get("cache_control") or ""
            if actual != expected:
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

    async def create_signed_url(
        self,
        bucket: str,
        object_path: str,
        *,
        expires_in: int | None = None,
        response_content_type: str | None = None,
    ) -> str:
        encoded = quote(object_path, safe="/")
        payload: dict[str, Any] = {"expiresIn": expires_in or self.settings.signed_url_ttl_seconds}
        if response_content_type:
            payload["options"] = {"response-content-type": response_content_type}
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
        if str(signed).startswith("http://") or str(signed).startswith("https://"):
            return self._with_response_content_type(str(signed), response_content_type)
        if str(signed).startswith("/storage/"):
            return self._with_response_content_type(f"{self.settings.url}{signed}", response_content_type)
        if str(signed).startswith("/object/"):
            return self._with_response_content_type(f"{self.settings.url}/storage/v1{signed}", response_content_type)
        return self._with_response_content_type(
            f"{self.settings.url}/storage/v1/{str(signed).lstrip('/')}",
            response_content_type,
        )

    async def download_storage_object(self, bucket: str, object_path: str) -> bytes:
        encoded = quote(object_path, safe="/")
        response = await self._request(
            "GET",
            f"/storage/v1/object/authenticated/{bucket}/{encoded}",
            headers=self._headers(),
        )
        return response.content

    async def ensure_asset_synced(
        self,
        project_dir: Path,
        rel_path: str | Path,
        *,
        local_path: Path | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        normalized_rel = _normalize_rel_path(rel_path)
        await self.ensure_project(project_dir)
        # Compatibility no-op for older graph persistence hooks.
        if normalized_rel == "graph/narrative_graph.json":
            _lift_world_lock_pre_persist(project_dir)
        row = await self.get_asset_by_rel_path(project_dir.name, normalized_rel)
        resolved_local = local_path or (project_dir / normalized_rel)
        if not resolved_local.exists():
            if row is not None:
                return row
            raise FileNotFoundError(f"Local asset not found and no remote row exists for {normalized_rel}")

        content = resolved_local.read_bytes()
        checksum = hashlib.sha256(content).hexdigest()
        byte_size = len(content)

        asset_kind = guess_asset_kind(normalized_rel)
        bucket = self.settings.export_bucket if asset_kind == "video_export" else self.settings.asset_bucket
        object_path = f"{project_dir.name}/{normalized_rel}"
        content_type = media_content_type(resolved_local)
        if (
            row
            and str(row.get("checksum_sha256") or "") == checksum
            and int(row.get("byte_size") or 0) == byte_size
            and str(row.get("content_type") or "") == content_type
        ):
            return row

        expected_cache_control = self._cache_control_for_kind(asset_kind)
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
        rows = await self.upsert_rows(SCREENWIRE_PROJECT_ASSETS_TABLE, asset_payload, on_conflict="project_id,logical_path")
        asset_row = rows[0] if rows else asset_payload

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
            await self.upsert_rows(SCREENWIRE_PROJECT_EXPORTS_TABLE, export_payload, on_conflict="project_id,logical_path")

        return asset_row

    async def get_signed_url_for_rel_path(self, project_dir: Path, rel_path: str | Path) -> str:
        normalized_rel = _normalize_rel_path(rel_path)
        local_path = project_dir / normalized_rel
        if (
            allow_local_asset_backfill_on_read()
            and local_path.exists()
            and should_persist_rel_path(normalized_rel)
        ):
            row = await self.ensure_asset_synced(project_dir, normalized_rel, local_path=local_path)
        else:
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
        sidecar = SupabasePersistence._mirror_cache_sidecar(cache_path)
        partial = SupabasePersistence._mirror_cache_partial(cache_path)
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

    @staticmethod
    def _patch_frame_storage_path(
        project_dir: Path,
        asset_kind: str,
        rel: str,
        asset_row: dict[str, Any],
    ) -> None:
        """Persist Supabase Storage keys into the on-disk graph JSON after unlink.

        Called immediately after a frame_image or video_clip file is unlinked
        so that the web pod (which hydrates with scaffold_only=True and therefore
        never downloads the media bytes) can still discover the object key and
        have the server sign-redirect requests for it.

        Uses raw JSON patch + atomic rename to avoid importing GraphStore here
        and to stay consistent with the store's own write discipline.  Only
        updates existing frame nodes — silently ignores unknown frame_ids.
        """
        graph_path = project_dir / "graph" / "narrative_graph.json"
        if not graph_path.exists():
            return

        storage_object_path = str(asset_row.get("storage_object_path") or "").strip()
        storage_bucket = str(asset_row.get("storage_bucket") or "").strip()
        if not storage_object_path:
            return

        descriptor = entity_descriptor_from_relative_path(rel)
        if descriptor is None or descriptor[0] != asset_kind:
            return
        frame_id = descriptor[1]
        if asset_kind == "frame_image":
            obj_key = "storage_object_path"
            bucket_key = "storage_bucket"
        elif asset_kind == "video_clip":
            obj_key = "video_storage_object_path"
            bucket_key = "video_storage_bucket"
        else:
            return  # Other kinds not yet implemented

        try:
            raw = json.loads(graph_path.read_text(encoding="utf-8"))
            frames = raw.get("frames")
            if not isinstance(frames, dict) or frame_id not in frames:
                return
            node = frames[frame_id]
            if not isinstance(node, dict):
                return
            node[obj_key] = storage_object_path
            node[bucket_key] = storage_bucket

            # Atomic write: write to a sibling temp file then rename.
            fd, tmp_path = tempfile.mkstemp(
                dir=str(graph_path.parent), suffix=".tmp", prefix="graph_"
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(raw, fh, indent=2)
                    fh.write("\n")
                os.replace(tmp_path, str(graph_path))
            except Exception:
                try:
                    Path(tmp_path).unlink(missing_ok=True)
                except OSError:
                    pass
                raise
        except Exception as exc:
            log_event(
                LOGGER,
                logging.DEBUG,
                "patch_frame_storage_path_failed",
                asset_kind=asset_kind,
                rel=rel,
                frame_id=frame_id,
                error=str(exc),
            )

    @staticmethod
    def _patch_entity_storage_path(
        project_dir: Path,
        asset_kind: str,
        rel: str,
        asset_row: dict[str, Any],
    ) -> None:
        """Persist Supabase Storage keys into the entity node in narrative_graph.json after unlink.

        Mirrors _patch_frame_storage_path for cast/location/prop entity nodes so
        that the web pod (which never downloads media bytes) can still resolve
        imageUrl for entity cards via signed-URL redirect.

        Only patches the canonical composite image — skips JSON metadata, prompts,
        and any files that don't land in the entity's primary image subfolder.
        """
        _REGISTRY_KEYS: dict[str, str] = {
            "cast_asset": "cast",
            "location_asset": "locations",
            "prop_asset": "props",
        }

        if asset_kind not in _REGISTRY_KEYS:
            return

        # `entity_descriptor_from_relative_path` is the single source of
        # truth for both subfolder-gating and entity_id extraction. The
        # overlay layer in server.py uses the same helper, so the patcher
        # and the recovery path can never disagree on the canonical id.
        descriptor = entity_descriptor_from_relative_path(rel)
        if descriptor is None or descriptor[0] != asset_kind:
            # Not the canonical image subfolder — skip JSON metadata, etc.
            return
        _, entity_id = descriptor

        graph_path = project_dir / "graph" / "narrative_graph.json"
        if not graph_path.exists():
            return

        storage_object_path = str(asset_row.get("storage_object_path") or "").strip()
        storage_bucket = str(asset_row.get("storage_bucket") or "").strip()
        if not storage_object_path:
            return

        registry_key = _REGISTRY_KEYS[asset_kind]

        try:
            raw = json.loads(graph_path.read_text(encoding="utf-8"))
            registry = raw.get(registry_key)
            if not isinstance(registry, dict) or entity_id not in registry:
                log_event(
                    LOGGER,
                    logging.DEBUG,
                    "patch_entity_storage_path_entity_not_found",
                    asset_kind=asset_kind,
                    registry_key=registry_key,
                    entity_id=entity_id,
                )
                return
            node = registry[entity_id]
            if not isinstance(node, dict):
                return
            path_field = {
                "cast_asset": "composite_path",
                "location_asset": "primary_image_path",
                "prop_asset": "image_path",
            }.get(asset_kind)
            canonical_rel = str(node.get(path_field) or "").strip() if path_field else ""
            if canonical_rel and _normalize_rel_path(canonical_rel) != _normalize_rel_path(rel):
                log_event(
                    LOGGER,
                    logging.DEBUG,
                    "patch_entity_storage_path_skip_noncanonical",
                    asset_kind=asset_kind,
                    entity_id=entity_id,
                    rel=rel,
                    canonical_rel=canonical_rel,
                )
                return
            node["storage_object_path"] = storage_object_path
            node["storage_bucket"] = storage_bucket

            # Atomic write: write to a sibling temp file then rename.
            fd, tmp_path = tempfile.mkstemp(
                dir=str(graph_path.parent), suffix=".tmp", prefix="graph_"
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(raw, fh, indent=2)
                    fh.write("\n")
                os.replace(tmp_path, str(graph_path))
            except Exception:
                try:
                    Path(tmp_path).unlink(missing_ok=True)
                except OSError:
                    pass
                raise
        except Exception as exc:
            log_event(
                LOGGER,
                logging.DEBUG,
                "patch_entity_storage_path_failed",
                asset_kind=asset_kind,
                rel=rel,
                entity_id=entity_id,
                error=str(exc),
            )

    async def sync_project_tree(
        self,
        project_dir: Path,
        *,
        unlink_uploaded: bool = False,
        concurrency: int | None = None,
        heartbeat: Callable[[dict[str, int]], Awaitable[None]] | None = None,
        heartbeat_interval_seconds: float = 45.0,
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
        claim_screenwire_pipeline_job reclaim window, so the RPC reclaimed
        the job mid-sync and a fresh subprocess ran the pipeline again.

        Pass `heartbeat` to receive an interim progress dict every
        `heartbeat_interval_seconds` while the walk is in flight. Workers
        use this to bump `screenwire_pipeline_jobs.updated_at` so the
        reclaim window can't fire while the tree is draining.
        """
        await self.ensure_project(project_dir, include_graph_snapshot=True)

        if concurrency is None:
            # Default 8 (was 16): Supabase shared-pooler tiers (free,
            # small) hit DatabaseConnectionLimit at ~12+ parallel storage
            # PUTs because each upload chains a metadata insert into
            # screenwire_project_assets through the pgbouncer pool.
            # Live evidence: InterKnotted-REP-TEST Phase 4 fan-out at
            # concurrency=16 burned through the connection slots and
            # surfaced as 400-wrapped 503s on a single variant PUT.
            # Tunable up via env when running on a dedicated tier.
            concurrency = max(
                1, int(os.environ.get("MORPHEUSWIRE_SYNC_CONCURRENCY", "8"))
            )

        stats = {"synced": 0, "skipped": 0, "unlinked": 0, "freed_bytes": 0}
        stats_lock = asyncio.Lock()
        semaphore = asyncio.Semaphore(concurrency)

        paths_to_sync: list[tuple[Path, str]] = []
        for path in sorted(project_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(project_dir).as_posix()
            if not should_persist_rel_path(rel):
                stats["skipped"] += 1
                continue
            paths_to_sync.append((path, rel))

        # Upsert the narrative graph snapshot first — the hydrate path on
        # the web pod reads it eagerly, and we don't want the heavy file
        # uploads to delay it by the life of the fan-out.
        for _path, rel in paths_to_sync:
            if rel == "graph/narrative_graph.json":
                await self.upsert_graph_snapshot(project_dir, reason="tree_sync")
                break

        async def upload_one(path: Path, rel: str) -> None:
            async with semaphore:
                try:
                    asset_row = await self.ensure_asset_synced(
                        project_dir, rel, local_path=path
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
                asset_kind = guess_asset_kind(rel)
                local_unlinked = 0
                local_freed = 0
                # Patch storage pointers onto the local graph regardless of
                # whether we're about to unlink the local file. Previously
                # this ran only on the unlink path, which meant local-dev
                # runs (no unlink) and any failed/skipped unlink left the
                # graph nodes without `storage_object_path`. Web pods then
                # rehydrating from the cloud snapshot saw missing pointers
                # for locations/props and surfaced incorrect "pending"
                # entity statuses, blocking the references gate.
                if asset_kind in ("frame_image", "video_clip"):
                    self._patch_frame_storage_path(
                        project_dir, asset_kind, rel, asset_row
                    )
                elif asset_kind in (
                    "cast_asset",
                    "location_asset",
                    "prop_asset",
                ):
                    self._patch_entity_storage_path(
                        project_dir, asset_kind, rel, asset_row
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
                        "total": len(paths_to_sync),
                    }
                    try:
                        await heartbeat(snapshot)
                    except Exception as exc:
                        log_event(
                            LOGGER,
                            logging.DEBUG,
                            "sync_project_tree_heartbeat_failed",
                            error=str(exc),
                        )

            hb_task = asyncio.create_task(_heartbeat_loop())
            try:
                await gather_task
            finally:
                heartbeat_stop.set()
                with suppress(Exception):
                    await hb_task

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
        await self.upsert_graph_snapshot(
            project_dir,
            reason="tree_sync_storage_pointers",
        )

        # Re-upload `graph/narrative_graph.json` as a storage object so the
        # raw file in `screenwire_project_assets` matches the snapshot table
        # we just pushed. The fan-out above uploaded the file alongside other
        # assets — but with `concurrency=16` ordering is non-deterministic,
        # so the storage-object copy may have been uploaded BEFORE the
        # per-entity patches landed in memory. The next worker (e.g. Phase
        # 4 frame_generation) hydrates from the storage object, not from
        # the snapshot table, so it would otherwise start with a graph that
        # is missing every entity / frame storage_object_path. When that
        # worker finishes (success or failure) it calls
        # `ensure_project(include_graph_snapshot=True)`, which clobbers the
        # snapshot table back to the pre-patch state. Re-uploading the
        # storage object here closes that race.
        graph_path = project_dir / "graph" / "narrative_graph.json"
        if graph_path.exists() and graph_path.is_file():
            try:
                await self.ensure_asset_synced(
                    project_dir,
                    "graph/narrative_graph.json",
                    local_path=graph_path,
                )
            except Exception as exc:
                log_event(
                    LOGGER,
                    logging.WARNING,
                    "tree_sync_graph_object_resync_failed",
                    project_id=project_dir.name,
                    error_type=type(exc).__name__,
                    error=str(exc)[:200],
                )

        return dict(stats)

    # Asset kinds that the web backend reads synchronously and therefore
    # need to exist on local disk. Everything else stays on Supabase
    # Storage and loads via signed URLs direct from the browser.
    _SCAFFOLD_ASSET_KINDS = (
        "source_file",
        "creative_output",
        "graph_artifact",
        "log_artifact",
        "project_file",
    )

    async def hydrate_project_tree(
        self,
        project_id: str,
        projects_root: Path,
        *,
        scaffold_only: bool = False,
        force_refresh: bool = False,
    ) -> Path:
        """Mirror Supabase `screenwire_project_assets` rows into a local dir.

        When `scaffold_only=True`, narrows the DB read (and therefore the
        download set) to small coordination files only. Bulk media —
        frame_image, video_clip, cast_asset, etc. — is skipped; the
        browser loads those via signed URLs direct from the Supabase CDN.
        This is the default for web-side callers so the Railway volume
        on `web` stays small enough to detach.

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
            kinds = list(self._SCAFFOLD_ASSET_KINDS) if scaffold_only else None
            assets = await self.list_project_assets(project_id, asset_kinds=kinds)

            # Parallelize the downloads. Scaffold hydrate for an in-flight
            # project touches 60-80 small JSON coordination files; doing
            # them serially at ~300ms/RTT used to burn 18-24s of cold-start.
            # Bounded by a 16-wide semaphore to stay polite to Supabase's
            # Storage tier and avoid exhausting the httpx connection pool.
            pending: list[tuple[Path, str, str, str]] = []
            for asset in assets:
                rel = str(asset.get("logical_path") or "").strip()
                bucket = str(asset.get("storage_bucket") or "").strip()
                object_path = str(asset.get("storage_object_path") or "").strip()
                if not rel or not bucket or not object_path:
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
                # DB-updated_at vs. local-mtime freshness check:
                # force_refresh is on so the `target.exists()` shortcut
                # cannot be used alone, but the asset row carries the
                # server-side updated_at. If the local file is at least as
                # fresh as the DB row (mtime >= updated_at) we already have
                # the current bytes and can skip the GET. This turns the
                # per-tick cost from O(scaffold_files) HTTP GETs into
                # O(changed_files). Fall through to unconditional download
                # when we cannot parse updated_at.
                updated_at_raw = str(asset.get("updated_at") or "").strip()
                if force_refresh and target.exists() and target.is_file() and updated_at_raw:
                    local_mtime = target.stat().st_mtime
                    remote_ts = _parse_iso_timestamp_seconds(updated_at_raw)
                    if remote_ts is not None and local_mtime >= remote_ts:
                        continue
                elif not force_refresh and target.exists() and target.is_file():
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                pending.append((target, bucket, object_path, updated_at_raw))

            if pending:
                sem = asyncio.Semaphore(16)

                async def _fetch(
                    target: Path,
                    bucket: str,
                    object_path: str,
                    updated_at_raw: str,
                ) -> None:
                    async with sem:
                        content = await self.download_storage_object(bucket, object_path)
                        target.write_bytes(content)
                        # Stamp the local mtime to match the DB row so the
                        # next TTL tick can short-circuit via the mtime
                        # comparison above without re-reading the file.
                        if updated_at_raw:
                            remote_ts = _parse_iso_timestamp_seconds(updated_at_raw)
                            if remote_ts is not None:
                                try:
                                    os.utime(target, (remote_ts, remote_ts))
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

            return project_dir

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
                SCREENWIRE_PROJECT_ASSETS_TABLE,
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
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            content = await self.download_storage_object(bucket, object_path)
            target.write_bytes(content)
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

    async def claim_pipeline_job(
        self,
        worker_name: str,
        *,
        worker_origin: str | None = None,
        worker_revision: str | None = None,
    ) -> dict[str, Any] | None:
        # `worker_origin` maps to the `p_worker_origin` arg added in
        # migration 20260429030000_claim_rpc_worker_origin_filter.sql and
        # refined by 20260506235500_claim_rpc_deploy_origin_alias.sql. When
        # non-null, the RPC only returns same-lane rows; deploy aliases
        # (`deploy`, `deploy-hermetic-v2`, or historical untagged rows) stay
        # together while local-dev remains isolated.
        # Passing null (the default) preserves the pre-filter behaviour for
        # older callers and test fixtures that don't care about origin
        # routing.
        args: dict[str, Any] = {"target_worker": worker_name}
        if worker_origin is not None:
            args["p_worker_origin"] = worker_origin
        if worker_revision is not None:
            args["p_worker_revision"] = str(worker_revision or "").strip()[:12]
        data = await self.rpc(SCREENWIRE_CLAIM_PIPELINE_JOB_RPC, args)
        if isinstance(data, list):
            return data[0] if data else None
        return data or None

    async def list_pipeline_jobs(self, project_id: str, *, include_terminal: bool = True) -> list[dict[str, Any]]:
        if include_terminal:
            status_filter = "in.(queued,running,complete,error,cancel_requested)"
        else:
            status_filter = "in.(queued,running)"
        return await self.select_rows(
            SCREENWIRE_PIPELINE_JOBS_TABLE,
            filters={
                "project_id": f"eq.{project_id}",
                "status": status_filter,
                "order": "created_at.desc",
            },
        )

    async def get_pipeline_job(self, project_id: str, job_key: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            SCREENWIRE_PIPELINE_JOBS_TABLE,
            filters={
                "project_id": f"eq.{project_id}",
                "job_key": f"eq.{job_key}",
                "limit": "1",
            },
        )
        return rows[0] if rows else None

    async def find_pipeline_job_by_key(self, job_key: str) -> dict[str, Any] | None:
        rows = await self.select_rows(
            SCREENWIRE_PIPELINE_JOBS_TABLE,
            filters={
                "job_key": f"eq.{job_key}",
                "limit": "1",
            },
        )
        return rows[0] if rows else None

    async def update_pipeline_job(
        self,
        *,
        project_id: str,
        job_key: str,
        status: str,
        progress: int,
        message: str,
        active_phase: int | None = None,
        target_phase: int | None = None,
        cancel_requested: bool | None = None,
        payload: dict[str, Any] | None = None,
        result: dict[str, Any] | None = None,
        worker_name: str | None = None,
        owner_user_id: str | None = None,
        owner_email: str | None = None,
        attempt_count: int | None = None,
        next_eligible_at: str | None | _Unset = _UNSET,
    ) -> dict[str, Any]:
        # Fresh requeue: transitioning to status='queued' is *always* a new
        # attempt, regardless of whether the prior run errored or completed.
        # The claim RPC unconditionally increments attempt_count on every
        # queued→running transition (see migration
        # 20260424014518_pipeline_job_reclaim_hardening.sql), so without
        # this reset a requeued row inherits the prior run's count and
        # dead-letters at cap 5 on first claim — exactly the symptom seen
        # on interknotted_1777018469798 (reclaimed 6 times over 7 h, each
        # fresh run from a UI re-open tipped the counter past the cap
        # *before* the pipeline subprocess ever started).
        #
        # If the caller passed `payload` explicitly we still honour it for
        # every field they set, but strip the `dead_lettered`/
        # `dead_lettered_at`/`dead_lettered_by` sentinels so the UI
        # doesn't render a cleared row as still-failed.
        payload_out: dict[str, Any] = dict(payload or {})
        write_payload = payload is not None or status == "queued"
        if status == "queued":
            for key in ("dead_lettered", "dead_lettered_at", "dead_lettered_by", "prior_failure_cause"):
                payload_out.pop(key, None)
            dispatch_revision = _pipeline_payload_revision(payload_out)
            if dispatch_revision:
                payload_out.setdefault("dispatch_revision", dispatch_revision)
            else:
                payload_out["dispatch_revision"] = _current_service_build_revision()
        elif payload is not None:
            try:
                existing_rows = await self.select_rows(
                    SCREENWIRE_PIPELINE_JOBS_TABLE,
                    columns="payload",
                    filters={
                        "project_id": f"eq.{project_id}",
                        "job_key": f"eq.{job_key}",
                        "limit": "1",
                    },
                )
            except Exception:  # noqa: bare-except-ok
                existing_rows = []
            if existing_rows:
                _preserve_pipeline_payload_metadata(existing_rows[0].get("payload"), payload_out)

        row = {
            "project_id": project_id,
            "job_key": job_key,
            "status": status,
            "progress": progress,
            "message": message,
            "active_phase": active_phase,
            "target_phase": target_phase,
            "result": result or {},
            "worker_name": worker_name,
            "claimed_by": worker_name,
            "completed_at": _utc_now() if status in {"complete", "error"} else None,
            "updated_at": _utc_now(),
        }
        if write_payload:
            row["payload"] = payload_out
        if cancel_requested is not None or status in {"queued", "complete", "error"}:
            row["cancel_requested"] = bool(cancel_requested) if cancel_requested is not None else False
        if status == "queued":
            # Unbounded-climb fix (origin/main 6079e4e): zero the attempt
            # counter on every queued transition so a fresh user-driven
            # requeue (or PipelineCatchup enqueue) gets the full retry
            # budget again. The claim RPC post-increments this to 1 on
            # the first claim. Also clear backoff/started/completed
            # timestamps so the worker can pick the row up immediately.
            row["attempt_count"] = 0
            row["next_eligible_at"] = None
            row["started_at"] = None
            row["completed_at"] = None
        # Phase-3 loop fix (2026-04-24): allow the web runtime to explicitly
        # override attempt_count / next_eligible_at regardless of status.
        # `clear_worker_failure` calls this with status='error' + attempt_count=0
        # to reset the counter without flipping the row to queued (the operator
        # must still POST /retry explicitly). The explicit override wins over
        # the queued-transition auto-reset above.
        if attempt_count is not None:
            row["attempt_count"] = int(attempt_count)
        if not isinstance(next_eligible_at, _Unset):
            row["next_eligible_at"] = next_eligible_at
        # Owner attribution (CONCURRENCY_ROADMAP A3 / migration
        # 20260422040000_pipeline_owner_attribution.sql). Only stamp
        # non-empty values so a worker-initiated update doesn't blow
        # away owner context that the sidecar previously wrote.
        owner_user_id_clean = (owner_user_id or "").strip() or None
        owner_email_clean = (owner_email or "").strip() or None
        # Fallback: derive owner from the durable user_projects row when
        # the caller didn't pass one. The sidecar's request-bound
        # contextvar resolves correctly for user-clicked actions, but
        # background paths (PipelineCatchup auto-spawn before headers
        # are forwarded, worker-side requeues, asyncio tasks that
        # outlive the request) end up with empty context and used to
        # stamp NULL. NULL owner_user_id breaks RLS, multi-tenant
        # isolation, and per-user worker routing — every write to a
        # pipeline_jobs row should carry the project's owner. Cache
        # the lookup per (process, project) for 5 minutes to avoid
        # one extra Supabase round-trip on every update_pipeline_job
        # call during a hot REP loop.
        if owner_user_id_clean is None or owner_email_clean is None:
            fallback = await self._project_owner_fallback(project_id)
            if fallback:
                owner_user_id_clean = owner_user_id_clean or fallback.get("owner_user_id")
                owner_email_clean = owner_email_clean or fallback.get("owner_email")
        if owner_user_id_clean:
            row["owner_user_id"] = owner_user_id_clean
        if owner_email_clean:
            row["owner_email"] = owner_email_clean
        rows = await self.upsert_rows(SCREENWIRE_PIPELINE_JOBS_TABLE, row, on_conflict="project_id,job_key")
        return rows[0] if rows else row

    _PROJECT_OWNER_CACHE_TTL_SECONDS = 300.0

    async def _project_owner_fallback(self, project_id: str) -> dict[str, str] | None:
        """Look up owner_user_id/owner_email from user_projects with a
        small in-process TTL cache. Returns None if Supabase isn't
        configured, the project row is missing, or the row's owner_*
        fields are empty. Used to backfill pipeline_jobs.owner_*
        whenever the caller path can't supply them through the
        request contextvar.
        """
        if not project_id:
            return None
        cache = getattr(self, "_project_owner_cache", None)
        if cache is None:
            cache = {}
            self._project_owner_cache = cache
        now = time.monotonic()
        cached = cache.get(project_id)
        if cached and (now - cached[0]) < self._PROJECT_OWNER_CACHE_TTL_SECONDS:
            return cached[1]
        try:
            rows = await self.select_rows(
                USER_PROJECTS_TABLE,
                columns="owner_user_id,owner_email",
                filters={"id": f"eq.{project_id}", "limit": "1"},
            )
        except Exception:  # noqa: bare-except-ok
            cache[project_id] = (now, None)
            return None
        if not rows:
            cache[project_id] = (now, None)
            return None
        row = rows[0]
        owner_uid = (row.get("owner_user_id") or "").strip() or None
        owner_email = (row.get("owner_email") or "").strip() or None
        if owner_uid is None and owner_email is None:
            cache[project_id] = (now, None)
            return None
        result = {"owner_user_id": owner_uid, "owner_email": owner_email}
        cache[project_id] = (now, result)
        return result

    async def insert_pipeline_report(
        self,
        *,
        project_id: str,
        job_key: str,
        phase_completed: int | None,
        report_path: str,
        report_kind: str = "phase_translation_audit",
        findings_summary: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Insert a pipeline completion audit report record."""
        row: dict[str, Any] = {
            "project_id": project_id,
            "job_key": job_key,
            "report_path": report_path,
            "report_kind": report_kind,
            "findings_summary": findings_summary or {},
        }
        if phase_completed is not None:
            row["phase_completed"] = phase_completed
        try:
            rows = await self.upsert_rows(
                "screenwire_pipeline_reports",
                row,
                on_conflict="project_id,job_key",
            )
            return rows[0] if rows else row
        except Exception:  # noqa: bare-except-ok
            # Reports are best-effort; never let report insertion break the pipeline.
            return None

    # ------------------------------------------------------------------
    # Structured pipeline event log. Append-only table that doubles as a
    # queryable ops surface for "why did this project fail?" and an
    # audit trail for per-asset work across runs.
    #
    # Events are buffered and flushed in batches (up to 20 rows per
    # POST) to reduce Supabase round-trips during burst phases. The
    # buffer auto-flushes every 2 seconds or when it reaches 20 rows,
    # whichever comes first. Callers still fire-and-forget.
    # ------------------------------------------------------------------

    _EVENT_BUFFER: list[dict[str, Any]] = []
    _EVENT_BUFFER_MAX = 20
    _EVENT_FLUSH_INTERVAL = 2.0  # seconds
    _EVENT_FLUSH_TASK: asyncio.Task[None] | None = None

    async def _flush_event_buffer(self) -> None:
        """Drain buffered pipeline events in a single batch POST."""
        if not self._EVENT_BUFFER:
            return
        batch = self._EVENT_BUFFER[:self._EVENT_BUFFER_MAX]
        self._EVENT_BUFFER = self._EVENT_BUFFER[self._EVENT_BUFFER_MAX:]
        try:
            await self._request(
                "POST",
                f"/rest/v1/{SCREENWIRE_PIPELINE_EVENTS_TABLE}",
                headers=self._headers({"Prefer": "return=minimal"}),
                json=batch,
            )
        except RuntimeError as exc:
            text = str(exc)
            if "relation" in text and SCREENWIRE_PIPELINE_EVENTS_TABLE in text:
                global _PIPELINE_EVENTS_DISABLED_UNTIL
                _PIPELINE_EVENTS_DISABLED_UNTIL = time.monotonic() + _PIPELINE_EVENTS_COOLDOWN_SECONDS
                LOGGER.warning(
                    "screenwire_pipeline_events table missing; pausing event "
                    "log writes for %ds (self-heals after migration).",
                    _PIPELINE_EVENTS_COOLDOWN_SECONDS,
                )
                self._EVENT_BUFFER.clear()
                return
            LOGGER.debug("flush_pipeline_events_failed: %s", text)
        except Exception as exc:  # noqa: bare-except-ok
            LOGGER.debug("flush_pipeline_events_exception: %s", exc)

    async def _schedule_event_flush(self) -> None:
        """Background task that flushes the buffer after the interval."""
        await asyncio.sleep(self._EVENT_FLUSH_INTERVAL)
        await self._flush_event_buffer()
        self._EVENT_FLUSH_TASK = None

    def _ensure_flush_scheduled(self) -> None:
        """Ensure a flush task is pending. No-op if one is already running."""
        if self._EVENT_FLUSH_TASK is not None and not self._EVENT_FLUSH_TASK.done():
            return
        try:
            loop = asyncio.get_running_loop()
            self._EVENT_FLUSH_TASK = loop.create_task(self._schedule_event_flush())
        except RuntimeError:
            pass

    async def append_pipeline_event(
        self,
        *,
        project_id: str,
        event: str,
        level: str = "info",
        job_key: str | None = None,
        run_id: str | None = None,
        phase: str | None = None,
        stage: str | None = None,
        kind: str | None = None,
        item_id: str | None = None,
        message: str | None = None,
        error_type: str | None = None,
        details: dict[str, Any] | None = None,
        owner_user_id: str | None = None,
        owner_email: str | None = None,
        repeat_count: int | None = None,
        last_seen_at: str | None = None,
        dedup_key: str | None = None,
    ) -> None:
        """Write one structured event. Fire-and-forget — callers should
        never block on persistence. We intentionally swallow errors here
        rather than bubbling them: a logging failure must not cause the
        pipeline/handler/worker that emitted it to fail.
        """
        global _PIPELINE_EVENTS_DISABLED_UNTIL
        now_monotonic = time.monotonic()
        if now_monotonic < _PIPELINE_EVENTS_DISABLED_UNTIL:
            return
        if not project_id or not event:
            return
        level_norm = (level or "info").lower()
        if level_norm not in {"debug", "info", "warning", "error", "critical"}:
            level_norm = "info"
        safe_details = details if isinstance(details, dict) else {}
        # Bound details size so one runaway stack trace can't fill JSONB.
        try:
            serialised = json.dumps(safe_details, default=str)
        except Exception:  # noqa: bare-except-ok
            serialised = "{}"
        if len(serialised) > _PIPELINE_EVENTS_MAX_DETAILS_LEN:
            safe_details = {
                "_truncated": True,
                "_original_len": len(serialised),
                "preview": serialised[:_PIPELINE_EVENTS_MAX_DETAILS_LEN],
            }
        owner_user_id_clean = (owner_user_id or "").strip() or None
        owner_email_clean = (owner_email or "").strip() or None
        row = {
            "project_id": project_id,
            "job_key": job_key,
            "run_id": run_id,
            "phase": phase,
            "stage": stage,
            "event": event[:200],
            "level": level_norm,
            "kind": kind,
            "item_id": item_id,
            "message": (message or "")[:2000] or None,
            "error_type": error_type,
            "details": safe_details,
            "owner_user_id": owner_user_id_clean,
            "owner_email": owner_email_clean,
            "repeat_count": int(repeat_count) if repeat_count is not None and int(repeat_count) > 1 else None,
            "last_seen_at": str(last_seen_at) if last_seen_at else None,
            "dedup_key": str(dedup_key)[:200] if dedup_key else None,
        }

        self._EVENT_BUFFER.append(row)
        if len(self._EVENT_BUFFER) >= self._EVENT_BUFFER_MAX:
            await self._flush_event_buffer()
        else:
            self._ensure_flush_scheduled()

    async def list_pipeline_events(
        self,
        project_id: str,
        *,
        level: str | None = None,
        event: str | None = None,
        since: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Read recent events for a project. Backs the /api/projects/{id}/events
        UI endpoint. Silently returns [] when the table is missing so the
        UI degrades gracefully during rollout."""
        if not project_id:
            return []
        if time.monotonic() < _PIPELINE_EVENTS_DISABLED_UNTIL:
            return []
        filters: dict[str, str] = {
            "project_id": f"eq.{project_id}",
            "order": "created_at.desc",
            "limit": str(max(1, min(int(limit or 50), 500))),
        }
        if level:
            lvl = level.lower()
            if lvl in {"debug", "info", "warning", "error", "critical"}:
                filters["level"] = f"eq.{lvl}"
        if event:
            filters["event"] = f"eq.{event}"
        if since:
            filters["created_at"] = f"gte.{since}"
        try:
            return await self.select_rows(
                SCREENWIRE_PIPELINE_EVENTS_TABLE,
                filters=filters,
            )
        except RuntimeError as exc:
            if "relation" in str(exc) and SCREENWIRE_PIPELINE_EVENTS_TABLE in str(exc):
                globals()["_PIPELINE_EVENTS_DISABLED_UNTIL"] = (
                    time.monotonic() + _PIPELINE_EVENTS_COOLDOWN_SECONDS
                )
            return []
        except Exception:  # noqa: bare-except-ok
            return []


_PERSISTENCE: SupabasePersistence | None = None


# ----------------------------------------------------------------------
# Event-log sink: a lock-free asyncio.Queue + a single drain task that
# forwards payloads from runtime_logging.log_event / log_exception into
# SupabasePersistence.append_pipeline_event. Runs in whichever event loop
# install_pipeline_event_sink() was called from (worker main loop or
# web_gateway startup). Bounded so a log storm can't balloon memory.
# ----------------------------------------------------------------------

_EVENT_SINK_QUEUE: asyncio.Queue[dict[str, Any]] | None = None
_EVENT_SINK_TASK: asyncio.Task[None] | None = None
_EVENT_SINK_LOOP: asyncio.AbstractEventLoop | None = None

# Tracks events silently dropped when the sink queue is full.
# Exposed for the health endpoint via get_events_dropped_count().
_events_dropped: int = 0
_events_dropped_last_logged: float = 0.0  # monotonic seconds of last WARNING
_EVENTS_DROPPED_LOG_INTERVAL: float = 60.0  # log at most once per 60 s

_sink_logger = logging.getLogger("supabase_persistence.sink")


async def _event_sink_drain(persistence: SupabasePersistence, queue: asyncio.Queue) -> None:
    while True:
        try:
            payload = await queue.get()
        except asyncio.CancelledError:
            return
        try:
            fields = payload.get("fields") or {}
            if not isinstance(fields, dict):
                fields = {"value": fields}
            project_id = payload.get("project_id") or fields.get("project_id") or ""
            if not project_id:
                # System-scoped events (boot failures, auth errors, config
                # problems, gateway-wide issues) carry no project_id. Persist
                # them under a sentinel so they remain queryable from the
                # `screenwire_pipeline_events` table — operators can filter
                # via `WHERE project_id = '__system__'`. The previous behavior
                # silently dropped them, leaving Railway stdout as the only
                # surface (no SQL search, no Worker Overlay deep-link).
                project_id = SYSTEM_SCOPE_PROJECT_ID
            details = {k: v for k, v in fields.items() if k not in {"message", "project_id"}}
            await persistence.append_pipeline_event(
                project_id=str(project_id),
                event=str(payload.get("event") or ""),
                level=str(payload.get("level") or "info"),
                job_key=str(fields.get("job_key") or "") or None,
                run_id=str(fields.get("run_id") or "") or None,
                phase=str(fields.get("phase") or "") or None,
                stage=str(fields.get("stage") or "") or None,
                kind=str(fields.get("kind") or "") or None,
                item_id=str(fields.get("item_id") or fields.get("frame_id") or fields.get("asset_id") or "") or None,
                message=str(payload.get("message") or "")[:2000] or None,
                error_type=str(payload.get("error_type") or "") or None,
                details=details,
                repeat_count=payload.get("repeat_count"),
                last_seen_at=payload.get("last_seen_at"),
                dedup_key=payload.get("dedup_key"),
            )
        except Exception:  # noqa: bare-except-ok
            # Observability path — never let a persistence failure bubble.
            pass
        finally:
            with suppress_exception():
                queue.task_done()


class suppress_exception:
    """Tiny re-implementation of contextlib.suppress(Exception) so we don't
    import contextlib just for one use in the event-sink drain.

    Suppresses Exception subclasses only — KeyboardInterrupt and SystemExit
    inherit from BaseException directly and must propagate so a Ctrl-C or
    `sys.exit()` from a nested context still terminates the process. The
    previous `return True` swallowed *everything*, including operator
    interrupts, which made the worker hang on shutdown.
    """

    def __enter__(self) -> None:
        return None

    def __exit__(self, exc_type, exc, tb) -> bool:
        return exc_type is not None and issubclass(exc_type, Exception)


def install_pipeline_event_sink(
    loop: asyncio.AbstractEventLoop | None = None,
    *,
    max_queued: int = 512,
) -> None:
    """Wire runtime_logging -> SupabasePersistence.append_pipeline_event.

    Safe to call multiple times; later calls are no-ops. The sink drains on
    whichever event loop is running (or supplied). Logs above WARNING get
    forwarded; DEBUG/INFO stay in stdout only.
    """
    global _EVENT_SINK_QUEUE, _EVENT_SINK_TASK, _EVENT_SINK_LOOP
    if _EVENT_SINK_TASK is not None and not _EVENT_SINK_TASK.done():
        return
    persistence = get_supabase_persistence()
    if persistence is None:
        return
    resolved_loop = loop or asyncio.get_event_loop()
    _EVENT_SINK_LOOP = resolved_loop
    _EVENT_SINK_QUEUE = asyncio.Queue(maxsize=max_queued)
    _EVENT_SINK_TASK = resolved_loop.create_task(
        _event_sink_drain(persistence, _EVENT_SINK_QUEUE)
    )

    # runtime_logging is imported at the top of this module; reach back in
    # and register the sink closure. The closure pushes into the queue
    # without awaiting, so log_event stays non-blocking for callers.
    from runtime_logging import set_persistent_event_sink

    def _sink(payload: dict[str, Any]) -> None:
        queue = _EVENT_SINK_QUEUE
        target_loop = _EVENT_SINK_LOOP
        if queue is None or target_loop is None:
            return
        try:
            # put_nowait is safe because we never await here. Drop the event
            # if the queue is full — that's the bounded-memory guarantee.
            queue.put_nowait(payload)
        except asyncio.QueueFull:
            import time as _time
            global _events_dropped, _events_dropped_last_logged
            _events_dropped += 1
            now = _time.monotonic()
            if now - _events_dropped_last_logged >= _EVENTS_DROPPED_LOG_INTERVAL:
                _events_dropped_last_logged = now
                _sink_logger.warning(
                    "Event sink queue full — %d event(s) dropped so far. "
                    "Last dropped event type: %s",
                    _events_dropped,
                    payload.get("event_type", "<unknown>"),
                )
            return
        except RuntimeError:
            # Loop is closed or this callback ran on the wrong thread. Let
            # call_soon_threadsafe do the handoff in that case.
            try:
                target_loop.call_soon_threadsafe(_safe_put, queue, payload)
            except Exception as _exc:
                LOGGER.debug("call_soon_threadsafe handoff failed: %s", _exc, exc_info=True)

    set_persistent_event_sink(_sink)


def _safe_put(queue: asyncio.Queue, payload: dict[str, Any]) -> None:
    try:
        queue.put_nowait(payload)
    except Exception as _exc:
        LOGGER.debug("Event sink queue put failed: %s", _exc, exc_info=True)


def get_events_dropped_count() -> int:
    """Return the cumulative count of events dropped due to a full sink queue."""
    return _events_dropped


def get_supabase_persistence(http_client: httpx.AsyncClient | None = None) -> SupabasePersistence | None:
    global _PERSISTENCE
    settings = SupabaseSettings.from_env()
    if settings is None:
        return None
    if _PERSISTENCE is None:
        _PERSISTENCE = SupabasePersistence(settings, http_client=http_client)
        return _PERSISTENCE
    if http_client is not None and _PERSISTENCE.client is not http_client:
        _PERSISTENCE = SupabasePersistence(settings, http_client=http_client)
    return _PERSISTENCE


def fetch_graph_snapshot_sync(
    project_id: str,
    *,
    snapshot_kind: str = "current",
) -> dict[str, Any] | None:
    settings = SupabaseSettings.from_env()
    if settings is None:
        return None
    headers = {
        "apikey": settings.service_role_key,
        "Authorization": f"Bearer {settings.service_role_key}",
    }
    params = {
        "project_id": f"eq.{project_id}",
        "snapshot_kind": f"eq.{snapshot_kind}",
        "select": "project_id,snapshot_kind,graph,graph_checksum,metadata,updated_at",
        "limit": "1",
    }
    with httpx.Client(timeout=30.0) as client:
        response = client.get(
            f"{settings.url}/rest/v1/{SCREENWIRE_GRAPH_SNAPSHOTS_TABLE}",
            params=params,
            headers=headers,
        )
        response.raise_for_status()
        rows = response.json()
    return rows[0] if isinstance(rows, list) and rows else None


def sync_graph_snapshot_to_local(project_dir: Path, *, force: bool = False) -> bool:
    if not prefer_remote_graph_source():
        return False

    graph_path = project_dir / "graph" / "narrative_graph.json"
    cache_key = str(project_dir.resolve())
    cache_entry = _GRAPH_SYNC_CACHE.get(cache_key) or {}
    if (
        not force
        and graph_path.exists()
        and cache_entry
        and (time.monotonic() - float(cache_entry.get("fetched_at") or 0.0)) < DEFAULT_GRAPH_SYNC_TTL_SECONDS
    ):
        return False

    try:
        snapshot = fetch_graph_snapshot_sync(project_dir.name)
    except Exception as exc:
        log_exception(
            LOGGER,
            "supabase_graph_snapshot_sync_failed",
            exc,
            project_id=project_dir.name,
        )
        return False

    if not snapshot:
        return False

    graph_payload = snapshot.get("graph")
    if not isinstance(graph_payload, dict):
        return False

    raw = json.dumps(graph_payload, indent=2) + "\n"
    checksum = str(snapshot.get("graph_checksum") or hashlib.sha256(raw.encode("utf-8")).hexdigest())
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    if graph_path.exists():
        existing_raw = graph_path.read_text(encoding="utf-8")
        existing_checksum = hashlib.sha256(existing_raw.encode("utf-8")).hexdigest()
        if existing_checksum == checksum:
            _GRAPH_SYNC_CACHE[cache_key] = {
                "checksum": checksum,
                "fetched_at": time.monotonic(),
            }
            return False

    graph_path.write_text(raw, encoding="utf-8")
    _GRAPH_SYNC_CACHE[cache_key] = {
        "checksum": checksum,
        "fetched_at": time.monotonic(),
    }
    return True


# ---------------------------------------------------------------------------
# Background event loop for fire-and-forget persistence from synchronous
# pipeline code. The pipeline subprocess runs blocking helpers (store.save,
# checkpoint writes) many times per phase; blocking each one on
# asyncio.run(...) of a Supabase round-trip would add minutes to a long
# phase. A single long-lived daemon loop lets us schedule the round-trip
# without blocking the caller. Tasks still run in order of submission per
# project because httpx's async client pipelines per connection.
# ---------------------------------------------------------------------------
import threading as _bg_threading

_background_loop: "asyncio.AbstractEventLoop | None" = None
_background_loop_lock = _bg_threading.Lock()
# Set True from shutdown_persistence() before the host loop closes.
# Once True, _fire_and_forget becomes a no-op so we don't try to
# schedule new HTTP work on an executor that's tearing down — the
# observed RuntimeError("cannot schedule new futures after shutdown")
# came from a checkpoint sync racing the worker's asyncio.run() exit.
# All callers (schedule_graph_snapshot_sync / schedule_manifest_sync /
# schedule_checkpoint_sync) are best-effort observability; the next
# worker run's periodic sync_project_tree catches up.
_shutting_down: bool = False


def _get_background_loop() -> "asyncio.AbstractEventLoop":
    """Return a long-lived daemon event loop, starting it on first use."""
    global _background_loop
    with _background_loop_lock:
        if _background_loop is None or _background_loop.is_closed():
            loop = asyncio.new_event_loop()

            def _runner() -> None:
                asyncio.set_event_loop(loop)
                try:
                    loop.run_forever()
                finally:
                    loop.close()

            thread = _bg_threading.Thread(
                target=_runner,
                daemon=True,
                name="supabase-persistence-bg",
            )
            thread.start()
            _background_loop = loop
        return _background_loop


def shutdown_persistence() -> None:
    """Mark persistence shutting down and stop the background loop.

    Worker finally-blocks call this right before asyncio.run() returns.
    Subsequent _fire_and_forget calls become no-ops, and the daemon
    background loop is asked to stop so its run_forever() unwinds and
    the thread exits cleanly. Idempotent.
    """
    global _shutting_down
    _shutting_down = True
    with _background_loop_lock:
        loop = _background_loop
        if loop is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(loop.stop)
            except Exception:  # noqa: bare-except-ok
                pass


def _fire_and_forget(coro_factory) -> None:
    """Schedule ``coro_factory()`` to run without blocking the caller.

    Uses the current running loop if there is one (web handlers / async
    code), otherwise the dedicated background loop. Exceptions are logged
    by the coroutine itself — this helper never raises. Becomes a no-op
    once shutdown_persistence() has been called so we don't race the
    host loop's executor teardown.
    """
    if _shutting_down:
        return
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro_factory())
        return
    except RuntimeError:
        pass
    try:
        bg_loop = _get_background_loop()
        asyncio.run_coroutine_threadsafe(coro_factory(), bg_loop)
    except Exception:
        logging.getLogger("SupabasePersistence").exception(
            "persistence_background_schedule_failed"
        )


def schedule_graph_snapshot_sync(
    project_dir: Path,
    *,
    reason: str = "pipeline_save",
) -> None:
    """Fire-and-forget upsert of the graph snapshot + `_fs/graph/narrative_graph.json`
    sync, triggered on every `GraphStore.save()` so the cloud copy is at
    most one in-flight write behind disk — instead of up to 30 s behind
    (the old worker mid-phase sync interval).

    Safe from both sync pipeline code and async web handlers. Swallows its
    own errors; logs under `graph_snapshot_sync_failed`.
    """
    persistence = get_supabase_persistence()
    if persistence is None:
        return

    async def _runner() -> None:
        try:
            await persistence.upsert_graph_snapshot(project_dir, reason=reason)
            target = project_dir / "graph" / "narrative_graph.json"
            if target.exists() and target.is_file():
                await persistence.ensure_asset_synced(
                    project_dir, "graph/narrative_graph.json", local_path=target
                )
        except Exception:
            logging.getLogger("SupabasePersistence").exception(
                "graph_snapshot_sync_failed",
                extra={
                    "event": "graph_snapshot_sync_failed",
                    "project_id": project_dir.name,
                    "fields": {"reason": reason},
                },
            )

    _fire_and_forget(_runner)


def schedule_manifest_sync(
    project_dir: Path,
    *,
    reason: str = "phase_transition",
) -> None:
    """Fire-and-forget upload of `project_manifest.json` to Supabase
    Storage. Called from `advance_phase` / `mark_project_complete` so
    phase completion lands on Storage immediately instead of waiting
    for the worker's 30-second `sync_project_tree` pass.

    This is the second half of the integrity pair with
    `schedule_graph_snapshot_sync`: the graph has phase artifacts, the
    manifest has phase status flags — a mid-phase crash that lost the
    manifest but kept the graph used to leave production pods in a
    rebuild loop because catchup read the stub manifest and saw every
    phase as incomplete (see fix 74e696a). Syncing both together on
    every transition keeps the two in step.

    Safe from sync pipeline code and async web handlers.
    """
    persistence = get_supabase_persistence()
    if persistence is None:
        return

    async def _runner() -> None:
        try:
            target = project_dir / "project_manifest.json"
            if target.exists() and target.is_file():
                await persistence.ensure_asset_synced(
                    project_dir, "project_manifest.json", local_path=target
                )
        except Exception:
            logging.getLogger("SupabasePersistence").exception(
                "manifest_sync_failed",
                extra={
                    "event": "manifest_sync_failed",
                    "project_id": project_dir.name,
                    "fields": {"reason": reason},
                },
            )

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        try:
            asyncio.run(_runner())
        except Exception:
            logging.getLogger("SupabasePersistence").exception(
                "manifest_sync_failed",
                extra={
                    "event": "manifest_sync_failed",
                    "project_id": project_dir.name,
                    "fields": {"reason": reason, "mode": "blocking_sync"},
                },
            )
        return

    _fire_and_forget(_runner)


def schedule_checkpoint_sync(
    project_dir: Path,
    *,
    phase_number: int,
) -> None:
    """Fire-and-forget sync of `logs/pipeline/phase_N_checkpoint.json` to
    Supabase Storage immediately after the pipeline writes it. Without
    this, checkpoint writes only reach the cloud at the next
    `sync_project_tree` pass (~30 s). A worker crash between a checkpoint
    write and the next periodic sync would force the next worker to redo
    the work covered by that checkpoint.

    Safe from both sync pipeline code and async web handlers.
    """
    persistence = get_supabase_persistence()
    if persistence is None:
        return

    async def _runner() -> None:
        try:
            rel = f"logs/pipeline/phase_{int(phase_number)}_checkpoint.json"
            target = project_dir / rel
            if target.exists() and target.is_file():
                await persistence.ensure_asset_synced(
                    project_dir, rel, local_path=target
                )
        except Exception:
            logging.getLogger("SupabasePersistence").exception(
                "checkpoint_sync_failed",
                extra={
                    "event": "checkpoint_sync_failed",
                    "project_id": project_dir.name,
                    "fields": {"phase": int(phase_number)},
                },
            )

    _fire_and_forget(_runner)


def schedule_graph_persistence(
    project_dir: Path,
    *,
    operation: str,
    node_type: str,
    node_id: str,
    actor: str,
    payload: dict[str, Any] | None = None,
) -> None:
    persistence = get_supabase_persistence()
    if persistence is None:
        return

    async def _runner() -> None:
        try:
            await persistence.ensure_project(project_dir, include_graph_snapshot=True)
            await persistence.record_graph_op(
                project_id=project_dir.name,
                operation=operation,
                node_type=node_type,
                node_id=node_id,
                actor=actor,
                payload=payload,
            )
            await persistence.upsert_graph_snapshot(project_dir, reason=operation)
            # Sync the two coordination files that every downstream consumer
            # (worker hydration, web scaffold refresh) needs.  This makes local
            # dev behave identically to Railway: the graph + manifest are in
            # Supabase Storage immediately after every mutation.
            for rel in ("project_manifest.json", "graph/narrative_graph.json"):
                target = project_dir / rel
                if target.exists() and target.is_file():
                    await persistence.ensure_asset_synced(
                        project_dir, rel, local_path=target
                    )
        except Exception as exc:
            logging.getLogger("SupabasePersistence").exception(
                "graph persistence failed",
                extra={
                    "event": "graph_persistence_failed",
                    "project_id": project_dir.name,
                    "fields": {
                        "node_type": node_type,
                        "node_id": node_id,
                        "operation": operation,
                        "actor": actor,
                    },
                },
            )

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(_runner())
        return
    loop.create_task(_runner())
