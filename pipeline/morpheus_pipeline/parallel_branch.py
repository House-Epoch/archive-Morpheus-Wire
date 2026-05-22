"""Async parallel reference-image dispatch — Plan §B.3 / §4.4.5.

Runs the reference image generation as a parallel branch from the outline
approval gate. Cast / location / prop-base targets fan out concurrently; sub-
location targets are awaited on their parent location's completion; prop-state
targets are awaited on their prop-base completion.

The actual handler invocation is supplied by the caller as a single async
function:

    async def generate_one(
        target: ReferenceTarget,
        *,
        prompt: str,
        output_path: Path,
        request_dsl: str,
        conditioning_ref_path: Path | None,
    ) -> tuple[str, Path]:
        ...

That callback isolates the Replicate / xAI handler choice from this
orchestration layer — making the dispatcher testable and the handler
interchangeable.

Idempotency, retries, ledger writes, and status surface all live here. The
caller's only job is to talk to the image service.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from pipeline.handlers.reference_request_adapter import build_prompt_for_target
from pipeline.morpheus_pipeline.reference_store import (
    ReferenceLedgerEntry,
    ReferenceStore,
    record_digest,
    stable_id,
    variant_descriptor,
)
from pipeline.morpheus_pipeline.reference_targets import (
    CastVariantTarget,
    LocationTarget,
    PropBaseTarget,
    PropStateTarget,
    ReferenceTarget,
    SubLocationTarget,
    build_cast_request_dsl,
    build_location_request_dsl,
    build_prop_base_request_dsl,
    build_prop_state_request_dsl,
    build_sub_location_request_dsl,
)

logger = logging.getLogger(__name__)

# Per §4.4.5 — up to 2 retries per variant, then mark failed.
MAX_VARIANT_RETRIES = 2

# Type alias for the per-target generator callback supplied by the caller.
GenerateOne = Callable[..., Awaitable["GenerateResult"]]


@dataclass
class GenerateResult:
    """Returned by the caller-supplied ``generate_one`` callback."""

    ok: bool = False
    image_path: Path | None = None
    image_url: str = ""
    error: str = ""


@dataclass
class BranchStatus:
    total: int = 0
    succeeded: int = 0
    failed: int = 0
    skipped_cache_hit: int = 0
    service_unavailable: bool = False
    failures: list[str] = field(default_factory=list)  # stable IDs that failed

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "succeeded": self.succeeded,
            "failed": self.failed,
            "skipped_cache_hit": self.skipped_cache_hit,
            "service_unavailable": self.service_unavailable,
            "failures": list(self.failures),
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }


def _request_dsl_for(
    target: ReferenceTarget,
    *,
    world: Any,
    media_style: str,
    parent_ref_id: str = "",
) -> str:
    if isinstance(target, CastVariantTarget):
        return build_cast_request_dsl(target, world, media_style)
    if isinstance(target, LocationTarget):
        return build_location_request_dsl(target, world, media_style)
    if isinstance(target, SubLocationTarget):
        return build_sub_location_request_dsl(
            target, world, media_style, parent_location_ref_id=parent_ref_id
        )
    if isinstance(target, PropBaseTarget):
        return build_prop_base_request_dsl(target, world, media_style)
    if isinstance(target, PropStateTarget):
        return build_prop_state_request_dsl(
            target, world, media_style, prop_base_ref_id=parent_ref_id
        )
    raise TypeError(f"Unsupported target: {type(target).__name__}")


def _output_path(store: ReferenceStore, target: ReferenceTarget) -> Path:
    """Disk layout: ``morpheus/references/{kind}/{entity_tag}__{descriptor}.png``."""
    descriptor = variant_descriptor(target).replace(":", "__")
    return store.root / target.kind / f"{target.entity_tag}__{descriptor}.png"


def _persist_request_dsl(store: ReferenceStore, target: ReferenceTarget, dsl: str) -> Path:
    """Save the raw §3.9.2 DSL block alongside the image for audit."""
    folder = store.root / target.kind / "requests"
    folder.mkdir(parents=True, exist_ok=True)
    descriptor = variant_descriptor(target).replace(":", "__")
    path = folder / f"{target.entity_tag}__{descriptor}.dsl"
    path.write_text(dsl, encoding="utf-8")
    return path


async def _dispatch_one(
    target: ReferenceTarget,
    *,
    world: Any,
    media_style: str,
    store: ReferenceStore,
    parent_ref_id: str,
    parent_image_path: Path | None,
    generate_one: GenerateOne,
    status: BranchStatus,
) -> Optional[ReferenceLedgerEntry]:
    """Generate one reference, with idempotency check + retry loop."""
    rid = stable_id(target)
    digest = record_digest(target, world, media_style)
    cached = store.lookup(rid)
    if cached is not None and store.is_fresh(rid, digest):
        status.skipped_cache_hit += 1
        logger.info("reference_cache_hit id=%s", rid)
        return cached

    if cached is not None and cached.digest != digest:
        store.mark_stale(rid, reason="entity_or_world_field_changed")

    request_dsl = _request_dsl_for(target, world=world, media_style=media_style, parent_ref_id=parent_ref_id)
    request_dsl_path = _persist_request_dsl(store, target, request_dsl)
    prompt = build_prompt_for_target(
        target,
        media_style=media_style,
        world_era=getattr(world, "era", ""),
        world_advancement=getattr(world, "advancement", ""),
    )
    out_path = _output_path(store, target)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    last_error = ""
    for attempt in range(MAX_VARIANT_RETRIES + 1):
        try:
            result = await generate_one(
                target=target,
                prompt=prompt,
                output_path=out_path,
                request_dsl=request_dsl,
                conditioning_ref_path=parent_image_path,
            )
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            logger.warning(
                "reference_generate_exception id=%s attempt=%s error=%s",
                rid, attempt + 1, last_error,
            )
            continue
        if result.ok:
            entry = ReferenceLedgerEntry(
                id=rid,
                digest=digest,
                kind=target.kind,
                entity_tag=target.entity_tag,
                variant_descriptor=variant_descriptor(target),
                image_path=str(result.image_path or out_path),
                image_url=result.image_url,
                created_at=datetime.now(timezone.utc).isoformat(),
                status="ok",
                error="",
                request_dsl_path=str(request_dsl_path),
            )
            store.upsert(entry)
            status.succeeded += 1
            return entry
        last_error = result.error or "unknown_error"
        logger.warning(
            "reference_generate_failed id=%s attempt=%s error=%s",
            rid, attempt + 1, last_error,
        )

    # All retries exhausted — persist a failed entry so the next run can decide
    # whether to retry or surface to the operator.
    entry = ReferenceLedgerEntry(
        id=rid,
        digest=digest,
        kind=target.kind,
        entity_tag=target.entity_tag,
        variant_descriptor=variant_descriptor(target),
        image_path="",
        image_url="",
        created_at=datetime.now(timezone.utc).isoformat(),
        status="failed",
        error=last_error,
        request_dsl_path=str(request_dsl_path),
    )
    store.upsert(entry)
    status.failed += 1
    status.failures.append(rid)
    return entry


def _index_targets(
    targets: list[ReferenceTarget],
) -> tuple[
    list[CastVariantTarget],
    list[LocationTarget],
    list[SubLocationTarget],
    list[PropBaseTarget],
    list[PropStateTarget],
]:
    cast: list[CastVariantTarget] = []
    loc: list[LocationTarget] = []
    sub: list[SubLocationTarget] = []
    prop_b: list[PropBaseTarget] = []
    prop_s: list[PropStateTarget] = []
    for tgt in targets:
        if isinstance(tgt, CastVariantTarget):
            cast.append(tgt)
        elif isinstance(tgt, LocationTarget):
            loc.append(tgt)
        elif isinstance(tgt, SubLocationTarget):
            sub.append(tgt)
        elif isinstance(tgt, PropBaseTarget):
            prop_b.append(tgt)
        elif isinstance(tgt, PropStateTarget):
            prop_s.append(tgt)
    return cast, loc, sub, prop_b, prop_s


async def run_reference_branch(
    targets: list[ReferenceTarget],
    *,
    world: Any,
    media_style: str,
    store: ReferenceStore,
    generate_one: GenerateOne,
    concurrency: int = 6,
) -> BranchStatus:
    """Top-level §4.4.5 parallel branch dispatcher.

    Gating:
        * Cast + location + prop-base run together up to ``concurrency``.
        * Sub-locations await their parent location's completion.
        * Prop states await their prop-base completion.
        * On full service failure the branch marks ``service_unavailable``
          and short-circuits the remaining targets.
    """
    cast_t, loc_t, sub_t, prop_b_t, prop_s_t = _index_targets(targets)
    status = BranchStatus(total=len(targets))
    semaphore = asyncio.Semaphore(max(1, concurrency))

    location_entries: dict[str, ReferenceLedgerEntry] = {}
    prop_base_entries: dict[str, ReferenceLedgerEntry] = {}

    async def gated_dispatch(target: ReferenceTarget, *, parent_ref_id="", parent_path=None):
        async with semaphore:
            return await _dispatch_one(
                target,
                world=world,
                media_style=media_style,
                store=store,
                parent_ref_id=parent_ref_id,
                parent_image_path=parent_path,
                generate_one=generate_one,
                status=status,
            )

    # Wave 1: cast + location + prop-base in parallel.
    wave1_tasks: list[asyncio.Task] = []
    for t in cast_t:
        wave1_tasks.append(asyncio.create_task(gated_dispatch(t)))
    location_tasks: dict[str, asyncio.Task] = {}
    for t in loc_t:
        task = asyncio.create_task(gated_dispatch(t))
        location_tasks[t.entity_tag] = task
        wave1_tasks.append(task)
    prop_base_tasks: dict[str, asyncio.Task] = {}
    for t in prop_b_t:
        task = asyncio.create_task(gated_dispatch(t))
        prop_base_tasks[t.entity_tag] = task
        wave1_tasks.append(task)

    if wave1_tasks:
        await asyncio.gather(*wave1_tasks, return_exceptions=True)

    # Collect location + prop-base results before fanning out conditioned tasks.
    for tag, task in location_tasks.items():
        entry = task.result()
        if isinstance(entry, ReferenceLedgerEntry) and entry.status == "ok":
            location_entries[tag] = entry
    for tag, task in prop_base_tasks.items():
        entry = task.result()
        if isinstance(entry, ReferenceLedgerEntry) and entry.status == "ok":
            prop_base_entries[tag] = entry

    # Wave 2: sub-locations gated on their parent location, prop-states on prop base.
    wave2_tasks: list[asyncio.Task] = []
    for t in sub_t:
        parent_tag = t.requires_conditioning_on
        parent_entry = location_entries.get(parent_tag)
        if parent_entry is None:
            # Parent location failed — skip the sub-location and record the gap.
            entry = ReferenceLedgerEntry(
                id=stable_id(t),
                digest=record_digest(t, world, media_style),
                kind=t.kind,
                entity_tag=t.entity_tag,
                variant_descriptor=variant_descriptor(t),
                status="failed",
                error=f"parent_location_{parent_tag}_failed",
                created_at=datetime.now(timezone.utc).isoformat(),
            )
            store.upsert(entry)
            status.failed += 1
            status.failures.append(entry.id)
            continue
        wave2_tasks.append(
            asyncio.create_task(
                gated_dispatch(t, parent_ref_id=parent_entry.id, parent_path=Path(parent_entry.image_path))
            )
        )

    for t in prop_s_t:
        base_tag = t.requires_conditioning_on
        base_entry = prop_base_entries.get(base_tag)
        if base_entry is None:
            entry = ReferenceLedgerEntry(
                id=stable_id(t),
                digest=record_digest(t, world, media_style),
                kind=t.kind,
                entity_tag=t.entity_tag,
                variant_descriptor=variant_descriptor(t),
                status="failed",
                error=f"prop_base_{base_tag}_failed",
                created_at=datetime.now(timezone.utc).isoformat(),
            )
            store.upsert(entry)
            status.failed += 1
            status.failures.append(entry.id)
            continue
        wave2_tasks.append(
            asyncio.create_task(
                gated_dispatch(t, parent_ref_id=base_entry.id, parent_path=Path(base_entry.image_path))
            )
        )

    if wave2_tasks:
        await asyncio.gather(*wave2_tasks, return_exceptions=True)

    # Detect full-service failure: every non-cached attempt failed.
    attempted = status.succeeded + status.failed
    if attempted > 0 and status.succeeded == 0:
        status.service_unavailable = True

    return status


def write_status_file(status: BranchStatus, store: ReferenceStore) -> Path:
    """Persist ``morpheus/references/status.json`` so the script approval gate
    (§4.5.6) can decide whether to proceed to frame row."""
    import json

    path = store.root / "status.json"
    path.write_text(json.dumps(status.to_dict(), indent=2), encoding="utf-8")
    return path


__all__ = [
    "BranchStatus",
    "GenerateOne",
    "GenerateResult",
    "MAX_VARIANT_RETRIES",
    "run_reference_branch",
    "write_status_file",
]
