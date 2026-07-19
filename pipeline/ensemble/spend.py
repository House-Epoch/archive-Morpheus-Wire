"""Immutable media plans and explicit spend authorization records."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pipeline.ensemble.media_plan import (
    comic_page_render_set,
    narrative_beat_order,
    scoped_render_plan,
)
from pipeline.graph.v5.models import NarrativeGraphV5, content_hash_payload, stamp_content_hash
from pipeline.project_runtime_config import active_project_scopes, read_onboarding_config


MediaStage = Literal["references", "frames", "clips", "pages"]


class SpendAuthorizationError(RuntimeError):
    """A paid media plan is absent, stale, or exceeds its authorization."""


@dataclass(frozen=True, slots=True)
class MediaSpendPlan:
    schema_version: int
    project_id: str
    stage: MediaStage
    authoring_hash: str
    expected_items: tuple[str, ...]
    provider: str
    model: str
    unit_max_usd: float
    estimated_max_usd: float
    plan_hash: str


def _truthy(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def spend_authorization_required() -> bool:
    return _truthy("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", default=True)


def _price(stage: MediaStage) -> float:
    defaults = {"references": 1.0, "frames": 0.75, "clips": 4.0, "pages": 0.75}
    key = f"MORPHEUSWIRE_{stage.upper()}_WORST_CASE_USD"
    try:
        value = float(os.getenv(key) or defaults[stage])
    except ValueError as exc:
        raise SpendAuthorizationError(f"{key} must be a numeric worst-case price") from exc
    if value <= 0:
        raise SpendAuthorizationError(f"{key} must be greater than zero")
    return round(value, 6)


def _clip_scopes(
    graph: NarrativeGraphV5,
    scopes: Sequence[str] | None,
    project_dir: Path | str | None,
) -> tuple[str, ...] | None:
    if scopes:
        return tuple(scopes)
    if project_dir is not None:
        return active_project_scopes(read_onboarding_config(Path(project_dir)), graph.project.scope)
    return None


def _expected(
    graph: NarrativeGraphV5,
    stage: MediaStage,
    *,
    multi_frame_r2v_verified: bool,
    scopes: Sequence[str] | None = None,
    project_dir: Path | str | None = None,
    only: Sequence[str] | None = None,
) -> tuple[str, ...]:
    # ``only`` scopes the priced set to the ids a dirty-scoped run will
    # actually execute, keyed per stage on its natural render unit:
    # references -> entity ids, frames -> beat ids, pages -> page ids,
    # clips -> beat ids. ``None`` prices the full stage.
    wanted = None if only is None else {str(item) for item in only}

    def _in_scope(item_id: str) -> bool:
        return wanted is None or item_id in wanted

    if stage == "references":
        return tuple(
            [
                *(
                    f"cast:{cast.cast_id}:{state.state_id}"
                    for cast in graph.cast
                    if _in_scope(cast.cast_id)
                    for state in cast.states
                ),
                *(f"prop:{prop.prop_id}" for prop in graph.props if _in_scope(prop.prop_id)),
                *(
                    f"location:{location.location_id}"
                    for location in graph.locations
                    if _in_scope(location.location_id)
                ),
            ]
        )
    if stage == "frames":
        return tuple(
            f"grid:{beat.beat_id}"
            for beat in narrative_beat_order(graph)
            if _in_scope(beat.beat_id)
        )
    if stage == "pages":
        # Pages are priced from the same render set media_runtime consumes;
        # empty when comic is not an active scope.
        pages = comic_page_render_set(graph, scopes=_clip_scopes(graph, scopes, project_dir))
        return tuple(f"page:{page.page_id}" for page in pages if _in_scope(page.page_id))
    # Clips are priced from the scope-filtered render selection so spend
    # matches what media_runtime will actually render: empty for mixes with
    # no video deliverable, the trailer_cut subset for film-less trailers.
    plan = scoped_render_plan(
        graph,
        multi_frame_r2v_verified=multi_frame_r2v_verified,
        scopes=_clip_scopes(graph, scopes, project_dir),
        project_dir=project_dir,
    )
    return tuple(f"clip:{item.beat_id}" for item in plan.clips if _in_scope(item.beat_id))


def dirty_only_scope(
    graph: NarrativeGraphV5,
    stage: MediaStage,
    *,
    multi_frame_r2v_verified: bool = False,
    scopes: Sequence[str] | None = None,
    project_dir: Path | str | None = None,
) -> tuple[str, ...] | None:
    """The ``only`` id set a ``dirty_only`` render will execute for a stage.

    ``None`` means the run is not dirty-scoped for this stage (no matching
    records: the runtime either no-ops or degrades to the full operation).
    Mirrors the per-stage scoping in ``EnsembleMediaRuntime`` so the
    operator-side plan endpoints price exactly what the runtime demands.
    """
    from pipeline.graph.v5.invalidation import dirty_targets

    if stage == "references":
        records = dirty_targets(graph, "entity")
        return tuple(sorted(records)) if records else None
    if stage == "frames":
        records = dirty_targets(graph, "frame")
        if not records:
            return None
        # The beat is the provider-request unit: one dirty frame prices the
        # whole beat grid.
        return tuple(
            beat.beat_id
            for beat in narrative_beat_order(graph)
            if any(
                frame.beat_id == beat.beat_id and frame.frame_id in records
                for frame in graph.frames
            )
        )
    if stage == "pages":
        records = dirty_targets(graph, "page")
        if not records:
            return None
        pages = comic_page_render_set(graph, scopes=_clip_scopes(graph, scopes, project_dir))
        return tuple(page.page_id for page in pages if page.page_id in records)
    dirty_frames = dirty_targets(graph, "frame")
    dirty_clips = dirty_targets(graph, "clip")
    if not dirty_frames and not dirty_clips:
        return None
    plan = scoped_render_plan(
        graph,
        multi_frame_r2v_verified=multi_frame_r2v_verified,
        scopes=_clip_scopes(graph, scopes, project_dir),
        project_dir=project_dir,
    )
    return tuple(
        item.beat_id
        for item in plan.clips
        if f"clip_{item.beat_id}" in dirty_clips
        or (item.frame_ids and item.frame_ids[0] in dirty_frames)
    )


def stage_spend_required(
    graph: NarrativeGraphV5,
    stage: MediaStage,
    *,
    multi_frame_r2v_verified: bool = False,
    scopes: Sequence[str] | None = None,
    project_dir: Path | str | None = None,
) -> bool:
    """Whether the stage has payable items; comic-only clips legitimately do not."""
    return bool(
        _expected(
            graph,
            stage,
            multi_frame_r2v_verified=multi_frame_r2v_verified,
            scopes=scopes,
            project_dir=project_dir,
        )
    )


def _without_generated_media(value: Any) -> Any:
    """Return authored plan input without provider-produced paths or hashes."""
    if isinstance(value, list):
        return [_without_generated_media(item) for item in value]
    if not isinstance(value, dict):
        return value
    generated = {
        "content_hash",
        "authoring_hash",
        "reference_artifact_ids",
        "previs_artifact_id",
        "image_artifact_id",
        "video_artifact_id",
        "asset_path",
        "revision_history",
        "frame_grids",
        "exports",
        "video_clips",
    }
    return {
        key: _without_generated_media(item)
        for key, item in value.items()
        if key not in generated
    }


def _stage_authoring_hash(graph: NarrativeGraphV5, stage: MediaStage) -> str:
    """Hash only inputs known before the selected paid stage starts."""
    payload = _without_generated_media(graph.model_dump(mode="json"))
    common = {
        "project": payload.get("project"),
        "cast": payload.get("cast"),
        "props": payload.get("props"),
        "locations": payload.get("locations"),
    }
    if stage == "references":
        selected = common
    elif stage == "frames":
        selected = {
            **common,
            "story": payload.get("story"),
            "scenes": payload.get("scenes"),
            "beats": [
                {
                    key: value
                    for key, value in beat.items()
                    if key not in {"timeline_slot", "clip"}
                }
                for beat in payload.get("beats") or []
            ],
            "spatial_world": payload.get("spatial_world"),
        }
    elif stage == "pages":
        # Page composition inputs. Beats drop timeline_slot/clip (mirroring
        # frames) because render_clips mutates both after a pages plan may
        # already be authorized; graph pages themselves are excluded because
        # render_pages writes media_artifact_id/render_status back onto them
        # and an idempotent re-run must not read as a stale authorization.
        selected = {
            **common,
            "scenes": payload.get("scenes"),
            "beats": [
                {
                    key: value
                    for key, value in beat.items()
                    if key not in {"timeline_slot", "clip"}
                }
                for beat in payload.get("beats") or []
            ],
            "frames": payload.get("frames"),
            "dialogue": payload.get("dialogue"),
        }
    else:
        selected = {
            **common,
            "beats": payload.get("beats"),
            "frames": payload.get("frames"),
            "dialogue": payload.get("dialogue"),
        }
    return content_hash_payload(selected)


def build_spend_plan(
    graph: NarrativeGraphV5,
    stage: MediaStage,
    *,
    multi_frame_r2v_verified: bool = False,
    scopes: Sequence[str] | None = None,
    project_dir: Path | str | None = None,
    only: Sequence[str] | None = None,
) -> MediaSpendPlan:
    """Immutable stage plan; ``scopes``/``project_dir`` scope the clip set.

    When ``scopes`` is omitted but ``project_dir`` is given, the active list
    is derived from the on-disk onboarding_config exactly as the media
    runtime derives it, so gate-side and render-side plan hashes agree.
    ``only`` scopes the priced items to a dirty-scoped run's execution set
    (see :func:`_expected`); the plan hash covers the scoped expectedItems.
    Check :func:`stage_spend_required` first — a scope mix with no video
    deliverable has no payable clips and raises here.
    """
    graph = stamp_content_hash(graph)
    items = _expected(
        graph,
        stage,
        multi_frame_r2v_verified=multi_frame_r2v_verified,
        scopes=scopes,
        project_dir=project_dir,
        only=only,
    )
    if not items:
        raise SpendAuthorizationError(f"{stage} plan has no payable items")
    unit = _price(stage)
    # Pages ride the frame handler chain, so they share the image bucket.
    image_stage = stage in {"references", "frames", "pages"}
    provider = "xai" if image_stage else "replicate"
    model = str(
        os.getenv("MORPHEUSWIRE_XAI_IMAGE_MODEL" if image_stage else "MORPHEUSWIRE_VIDEO_MODEL")
        or ("grok-imagine-image" if image_stage else "configured-video-model")
    )
    unsigned = {
        "schemaVersion": 2,
        "projectId": graph.project.project_id,
        "stage": stage,
        "authoringHash": _stage_authoring_hash(graph, stage),
        "expectedItems": items,
        "provider": provider,
        "model": model,
        "unitMaxUsd": unit,
        "estimatedMaxUsd": round(unit * len(items), 6),
    }
    plan_hash = hashlib.sha256(
        json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return MediaSpendPlan(
        schema_version=2,
        project_id=graph.project.project_id,
        stage=stage,
        authoring_hash=unsigned["authoringHash"],
        expected_items=items,
        provider=provider,
        model=model,
        unit_max_usd=unit,
        estimated_max_usd=unsigned["estimatedMaxUsd"],
        plan_hash=plan_hash,
    )


def _plan_payload(plan: MediaSpendPlan) -> dict[str, Any]:
    return {
        "schemaVersion": plan.schema_version,
        "projectId": plan.project_id,
        "stage": plan.stage,
        "authoringHash": plan.authoring_hash,
        "expectedItems": list(plan.expected_items),
        "provider": plan.provider,
        "model": plan.model,
        "unitMaxUsd": plan.unit_max_usd,
        "estimatedMaxUsd": plan.estimated_max_usd,
        "planHash": plan.plan_hash,
    }


def persist_spend_plan(project_dir: Path | str, plan: MediaSpendPlan) -> Path:
    target = Path(project_dir) / "reports" / "media_plans" / f"{plan.stage}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(_plan_payload(plan), indent=2) + "\n", encoding="utf-8")
    return target


def authorize_spend_plan(
    project_dir: Path | str,
    plan: MediaSpendPlan,
    *,
    actor_id: str,
    max_usd: float,
    idempotency_key: str,
) -> dict[str, Any]:
    if not str(actor_id or "").strip():
        raise SpendAuthorizationError("spend authorization requires an authenticated actor")
    if not str(idempotency_key or "").strip() or len(idempotency_key.strip()) > 200:
        raise SpendAuthorizationError("spend authorization requires an Idempotency-Key of at most 200 characters")
    authorized = round(float(max_usd), 6)
    if authorized < plan.estimated_max_usd:
        raise SpendAuthorizationError(
            f"authorized maximum ${authorized:.2f} is below the plan maximum ${plan.estimated_max_usd:.2f}"
        )
    canary_cap = float(os.getenv("MORPHEUSWIRE_CANARY_MAX_USD") or "10")
    if _truthy("MORPHEUSWIRE_CANARY_RUN"):
        existing_reserved = 0.0
        auth_dir = Path(project_dir) / "reports" / "media_spend_authorizations"
        if auth_dir.is_dir():
            for path in auth_dir.glob("*.json"):
                try:
                    existing = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if existing.get("planHash") != plan.plan_hash:
                    existing_reserved += float(existing.get("reservedUsd") or 0.0)
        if existing_reserved + plan.estimated_max_usd > canary_cap:
            raise SpendAuthorizationError(
                f"canary plans would reserve ${existing_reserved + plan.estimated_max_usd:.2f}, "
                f"exceeding the ${canary_cap:.2f} hard ceiling"
            )
    authorization_id = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"morpheuswire:{plan.project_id}:{plan.stage}:{plan.plan_hash}:{idempotency_key.strip()}",
        )
    )
    record = {
        "schemaVersion": 1,
        "authorizationId": authorization_id,
        "projectId": plan.project_id,
        "stage": plan.stage,
        "planHash": plan.plan_hash,
        "authoringHash": plan.authoring_hash,
        "approvedBy": actor_id.strip(),
        "approvedAt": datetime.now(timezone.utc).isoformat(),
        "currency": "USD",
        "authorizedMaxUsd": authorized,
        "estimatedMaxUsd": plan.estimated_max_usd,
        "reservedUsd": plan.estimated_max_usd,
        "idempotencyKey": idempotency_key.strip(),
        "status": "authorized",
    }
    auth_dir = Path(project_dir) / "reports" / "media_spend_authorizations"
    auth_dir.mkdir(parents=True, exist_ok=True)
    for path in auth_dir.glob("*.json"):
        try:
            prior = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if prior.get("idempotencyKey") != record["idempotencyKey"]:
            continue
        if (
            prior.get("planHash") != plan.plan_hash
            or float(prior.get("authorizedMaxUsd") or 0) != authorized
        ):
            raise SpendAuthorizationError(
                "Idempotency-Key was already used for different spend authorization data"
            )
        return prior
    target = auth_dir / f"{plan.stage}_{plan.plan_hash}.json"
    if target.is_file():
        existing = json.loads(target.read_text(encoding="utf-8"))
        if (
            existing.get("status") != "authorized"
            or float(existing.get("authorizedMaxUsd") or 0) < plan.estimated_max_usd
        ):
            raise SpendAuthorizationError("plan already has an inactive or insufficient authorization")
        return existing
    target.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def require_spend_authorization(project_dir: Path | str, plan: MediaSpendPlan) -> dict[str, Any]:
    persist_spend_plan(project_dir, plan)
    target = Path(project_dir) / "reports" / "media_spend_authorizations" / f"{plan.stage}_{plan.plan_hash}.json"
    if not target.is_file():
        raise SpendAuthorizationError(
            f"{plan.stage} media plan {plan.plan_hash[:12]} awaits explicit spend authorization"
        )
    try:
        record = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SpendAuthorizationError("spend authorization record is unreadable") from exc
    if record.get("planHash") != plan.plan_hash or record.get("authoringHash") != plan.authoring_hash:
        raise SpendAuthorizationError("spend authorization is stale for the current authored graph")
    if record.get("status") != "authorized":
        raise SpendAuthorizationError("spend authorization is not active")
    if float(record.get("authorizedMaxUsd") or 0) < plan.estimated_max_usd:
        raise SpendAuthorizationError("spend authorization no longer covers the plan maximum")
    return record


def authorization_database_row(record: dict[str, Any]) -> dict[str, Any]:
    """Map a local immutable record to the service-owned Supabase row."""
    return {
        "id": record["authorizationId"],
        "project_id": record["projectId"],
        "stage": record["stage"],
        "plan_hash": record["planHash"],
        "authoring_hash": record["authoringHash"],
        "actor_id": record["approvedBy"],
        "currency": record["currency"],
        "authorized_max_usd": record["authorizedMaxUsd"],
        "estimated_max_usd": record["estimatedMaxUsd"],
        "reserved_usd": record["reservedUsd"],
        "idempotency_key": record["idempotencyKey"],
        "status": record["status"],
        "authorized_at": record["approvedAt"],
    }


__all__ = [
    "MediaSpendPlan",
    "MediaStage",
    "SpendAuthorizationError",
    "authorize_spend_plan",
    "authorization_database_row",
    "build_spend_plan",
    "dirty_only_scope",
    "persist_spend_plan",
    "require_spend_authorization",
    "spend_authorization_required",
    "stage_spend_required",
]
