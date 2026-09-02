"""Immutable media plans and explicit spend authorization records."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pipeline.ensemble.media_plan import (
    FRAME_RENDER_SCOPES,
    comic_render_scope_active,
    comic_page_render_set,
    frame_render_scope_active,
    narrative_beat_order,
    scoped_render_plan,
    video_render_scope_active,
)
from media.paths import age_plate_is_base_alias
from pipeline.graph.v5.models import NarrativeGraphV5, content_hash_payload, stamp_content_hash
from pipeline.project_runtime_config import active_project_scopes, read_onboarding_config


MediaStage = Literal["references", "frames", "clips", "pages", "restyle"]


LOGGER = logging.getLogger(__name__)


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
    authoring_revision: str = ""


def _truthy(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def spend_authorization_required() -> bool:
    return _truthy("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", default=True)


def _path_for_io(path: Path) -> Path:
    """Return a Windows long-path form for deeply nested local projects.

    Auth files include the full 64-character plan hash. With the per-user
    project owner/id hierarchy used by local-dev, that can exceed the legacy
    Windows MAX_PATH limit even though the parent directory exists. Python
    reports that case as ``FileNotFoundError``. The extended path prefix keeps
    the durable filename unchanged while allowing the approval record to be
    written and read.
    """
    if os.name != "nt":
        return path
    raw = str(path)
    if raw.startswith("\\\\?\\"):
        return path
    resolved = str(path.resolve())
    if len(resolved) < 248:
        return path
    return Path("\\\\?\\" + resolved)


# Which handler route each paid stage renders through. The worst-case unit
# price is derived from that route's dearest model, so a model migration can
# never leave a stale ceiling behind again.
_STAGE_ROUTE_KEYS: dict[str, str] = {
    "references": "cast_image",
    "frames": "frame",
    # A page renders through the frame HANDLER but the `comic_page` ROUTE: the
    # full model, not the lite tier the conditioning-image lanes use, because a
    # page is the deliverable rather than an input to one. Pointing this at
    # "frame" priced every page at the lite rate the call does not pay.
    "pages": "comic_page",
    "clips": "video_clip",
    "restyle": "restyle_image",
}

# One retry of the primary model, for IMAGE lanes only. Derived from the
# primary rather than the fallback: a unit is cents, a re-render is ordinary,
# and pre-funding one keeps a normal run from tripping drift re-authorization
# mid-stage. Pricing off the fallback quoted 64 frames at $19.20 / 560 credits
# for a $2.50 job.
#
# Video deliberately does NOT carry this. A clip is ~13x an image, so charging
# every project for a retry most never make is what quoted a 40-beat trailer at
# 1167 credits against a 641 balance and blocked its own video gate. Clips
# price the duration actually requested (see _clip_seconds); the ceiling is
# soft and post-approval drift re-authorizes against real spend, so a clip
# retry is funded when it happens instead of held up front.
_IMAGE_RETRY_HEADROOM = 2.0

# Seconds billed for one clip whose duration is unknown. One Grok request
# window, not a cap on authored length: known 14s clips bill 14s.
_WORST_CASE_CLIP_SECONDS = 10.0


def _rate_card_unit_max(stage: MediaStage) -> float | None:
    """Dearest per-unit price the stage's model route can actually incur.

    The defaults here used to be flat constants -- references 1.00, frames
    0.75, clips 4.00, pages 0.75 -- authored alongside the spend controls and
    never revisited. They were never derived from the rate card: when 0.75 was
    written the frame route was already nano-banana-2 ($0.039) falling back to
    nano-banana-pro ($0.15), so the ceiling was 5x the dearest model it could
    reach and 19x the one it normally used.

    Live effect once every lane moved to nano-banana-2-lite: a 64-frame comic
    quoted 64 x $0.75 = $48 = 1400 credits for work that actually cost $2.496
    and settled at 64 credits -- a 22x quote. The inflated ceiling also sets
    the preflight hold, so when settlement had no recorded cost to settle
    against, the inflated hold is what stuck.
    """
    row = _rate_card_row(stage)
    if row is None:
        return None
    if row.unit == "second":
        # Flat per-clip fallback for callers without a graph to measure. The
        # real plan prices each clip's own duration and adds no retry headroom.
        return round(row.per_call_usd * _WORST_CASE_CLIP_SECONDS, 6)
    return round(row.per_call_usd * _IMAGE_RETRY_HEADROOM, 6)


def _stage_route_primary(stage: MediaStage) -> str | None:
    """The model id a stage's handler route actually calls first, or None.

    One source for both the plan's ``model`` field and its ceiling, so the two
    cannot name different models -- which is what let a comic page be priced
    and reconciled as nano-banana-2-lite while the call ran nano-banana-2.
    """
    try:
        from pipeline.handlers.models import MODEL_ROUTES
    except Exception:  # noqa: bare-except-ok - fall back to the caller's default
        return None
    route = MODEL_ROUTES.get(_STAGE_ROUTE_KEYS.get(stage, ""))
    return str(route.primary) if route is not None and route.primary else None


def _model_provider(model: str) -> str:
    """Which API a model id is billed through: ``"replicate"`` or ``"xai"``.

    The rate card is keyed by (provider, model) and the SAME capability can
    appear under both: Grok Imagine reference-to-video is a $0.05/sec
    ``replicate`` row and a $0.08/sec native ``xai`` row. Looking the clip
    route up under a hardcoded "replicate" once the route moved to xAI's own
    model would find no row at all -- and no row means `_price("clips")`
    raises SpendAuthorizationError, which 409s every video gate in the
    product. Derived from the model id's shape, the same single fact the
    handler uses to pick an API.
    """
    try:
        from pipeline.handlers.base import video_model_provider
    except Exception:  # noqa: BLE001 - mirror the helper's rule inline
        return "replicate" if "/" in str(model or "") else "xai"
    return video_model_provider(model)


def _stage_route_provider(stage: MediaStage) -> str:
    """Which API the stage's primary model is billed through."""
    return _model_provider(_stage_route_primary(stage) or "")


def _rate_card_row_for(model: str) -> Any | None:
    """Rate-card row for one model id, or None when it carries no price."""
    try:
        from core.usage_tracking import FALLBACK_PRICING, normalize_pricing_model
    except Exception:  # noqa: BLE001 - fall back to the env/default path
        return None

    name = str(model or "").strip()
    if not name:
        return None
    provider = _model_provider(name)
    row = FALLBACK_PRICING.get((provider, normalize_pricing_model(provider, name)))
    if row is None or row.per_call_usd <= 0:
        return None
    return row


def _rate_card_row(stage: MediaStage) -> Any | None:
    """Rate-card row for the primary model the stage's route renders through."""
    return _rate_card_row_for(_stage_route_primary(stage) or "")


def _route_models(stage: MediaStage) -> list[str]:
    """Every model one item may actually be rendered by, primary first."""
    try:
        from pipeline.handlers.models import MODEL_ROUTES
    except Exception:  # noqa: BLE001 - fall back to the env/default path
        return []

    route = MODEL_ROUTES.get(_STAGE_ROUTE_KEYS.get(stage, ""))
    if route is None or not route.primary:
        return []
    chain = [str(route.primary)]
    chain.extend(
        str(model) for model in (route.fallback or []) if str(model or "").strip()
    )
    return chain


def _rate_card_item_max(stage: MediaStage) -> float | None:
    """Dearest ONE item can cost once the route's fallbacks are counted.

    ``_rate_card_unit_max`` prices the gate quote off the primary on purpose:
    a quote is what the user reads before consenting, and pricing it off the
    fallback is what quoted a $2.50 job at $19.20.

    A per-item reservation is a different number with the opposite failure
    mode. ``settle_media_item_charge`` refuses ``cost_exceeds_reservation``
    outright, so a reservation that cannot cover the dearest model the route is
    allowed to reach turns an ordinary fallback into a dead job -- after the
    provider has already been paid and the artifact already exists.

    Live Strangers in the Night: four cast references rendered on
    nano-banana-2-lite ($0.034) and settled fine against the $0.068 primary
    ceiling. The fifth tripped the safety filter, fell back to nano-banana-pro
    exactly as ``cast_image`` is designed to, cost $0.150, and could not be
    settled at any price -- taking the whole reference stage down with it.

    Reserving the dearest reachable model costs the user nothing: settlement
    refunds the reservation down to the actual cost in the same transaction.
    """
    rows = [
        row
        for row in (_rate_card_row_for(model) for model in _route_models(stage))
        if row is not None
    ]
    if not rows:
        return None
    dearest = max(row.per_call_usd for row in rows)
    if rows[0].unit == "second":
        return round(dearest * _WORST_CASE_CLIP_SECONDS, 6)
    return round(dearest * _IMAGE_RETRY_HEADROOM, 6)


def _clip_second_price(model: str | None = None) -> float | None:
    """Rate-card USD per second of rendered clip.

    ``None`` when the clip route is not billed per second, which sends the
    caller back to the flat per-clip ceiling.
    """
    row = _rate_card_row_for(model) if model else _rate_card_row("clips")
    if row is None or row.unit != "second":
        return None
    return row.per_call_usd


def _clip_second_price_ceiling() -> float | None:
    """Dearest per-second price the clip route can fall back to.

    Same reservation-vs-quote split as ``_rate_card_item_max``: the plan quotes
    the primary's per-second rate, the reservation has to survive the chain.
    """
    seconds = [
        row.per_call_usd
        for row in (_rate_card_row_for(model) for model in _route_models("clips"))
        if row is not None and row.unit == "second"
    ]
    if not seconds:
        return None
    return max(seconds)


def _clip_seconds(beat: Any) -> float:
    """Seconds this beat's clip will actually request.

    Morpheus prices the authored duration. The 10s Grok ceiling is a transport
    window, not a billing cap: a 14s clip is one 10s generate plus a 4s
    continuation, still 14 billed seconds. Unknown duration still falls back
    to one full provider window so a missing target cannot render unpaid.
    """
    try:
        target = float(getattr(beat, "duration_target", 0.0) or 0.0)
    except (TypeError, ValueError):
        return _WORST_CASE_CLIP_SECONDS
    if target <= 0:
        return _WORST_CASE_CLIP_SECONDS
    return max(1.0, target)


def _clip_model_for_project(project_dir: Path | str) -> str | None:
    """Read the selected style only to price the matching transport SKU."""
    try:
        from pipeline.handlers.models import video_model_for_media_style
        from pipeline.project_runtime_config import read_onboarding_config

        config = read_onboarding_config(Path(project_dir))
        return video_model_for_media_style(str(config.get("mediaStyle") or ""))
    except Exception:  # noqa: BLE001 - preserve the legacy default route
        return None


def _price(stage: MediaStage) -> float:
    key = f"MORPHEUSWIRE_{stage.upper()}_WORST_CASE_USD"
    override = os.getenv(key)
    if override:
        try:
            value = float(override)
        except ValueError as exc:
            raise SpendAuthorizationError(f"{key} must be a numeric worst-case price") from exc
    else:
        derived = _rate_card_unit_max(stage)
        if derived is None:
            raise SpendAuthorizationError(
                f"no rate-card price for the {stage} model route; set {key} to authorize spend"
            )
        value = derived
    if value <= 0:
        raise SpendAuthorizationError(f"{key} must be greater than zero")
    return round(value, 6)


def _item_price(stage: MediaStage) -> float:
    """Worst-case USD to reserve for ONE item, fallback models included.

    An explicit ``MORPHEUSWIRE_*_WORST_CASE_USD`` override still wins, because
    an operator naming a ceiling is stating one deliberately.
    """
    if os.getenv(f"MORPHEUSWIRE_{stage.upper()}_WORST_CASE_USD"):
        return _price(stage)
    derived = _rate_card_item_max(stage)
    if derived is None:
        return _price(stage)
    return round(derived, 6)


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
    # references -> entity ids, frames -> frame ids, pages -> page ids,
    # clips -> beat ids. ``None`` prices the full stage.
    wanted = None if only is None else {str(item) for item in only}

    def _in_scope(item_id: str) -> bool:
        return wanted is None or item_id in wanted

    if stage == "references":
        # The renderer draws three things per cast member: the base plate, a
        # plate per age, and every state under each age. Pricing walked only
        # `cast.states` — the flat legacy list — while `render_references`
        # walks `graph.ages[].states`, so on any graph whose states hang off
        # the ages (which is where the model says they belong) the entire cast
        # rendered as paid work that was never in the authorized plan.
        priced_cast: list[str] = []
        for cast in graph.cast:
            if not _in_scope(cast.cast_id):
                continue
            priced_cast.append(f"cast:{cast.cast_id}:base")
            for state in cast.states:
                age_id = str(getattr(state, "age_id", "") or "").strip()
                priced_cast.append(
                    f"cast:{cast.cast_id}:{age_id}:{state.state_id}"
                    if age_id
                    else f"cast:{cast.cast_id}:{state.state_id}"
                )
            ages = [
                age
                for age in list(getattr(graph, "ages", None) or [])
                if str(getattr(age, "cast_id", "") or "") == cast.cast_id
            ]
            for age in ages:
                age_id = str(getattr(age, "age_id", "") or "")
                if not age_plate_is_base_alias(
                    cast.cast_id, age_id, ages=ages
                ):
                    priced_cast.append(f"cast:{cast.cast_id}:{age_id}:age")
                for state in list(getattr(age, "states", None) or []):
                    priced_cast.append(
                        f"cast:{cast.cast_id}:{age.age_id}:{state.state_id}"
                    )
        # Order-stable and duplicate-free: a state reachable both flat and via
        # its age must be priced once, not twice.
        return tuple(
            [
                *dict.fromkeys(priced_cast),
                *(f"prop:{prop.prop_id}" for prop in graph.props if _in_scope(prop.prop_id)),
                *(
                    f"location:{location.location_id}"
                    for location in graph.locations
                    if _in_scope(location.location_id)
                ),
            ]
        )
    if stage == "frames":
        # A comic-only mix draws each page whole and never renders panels, so
        # there is nothing here to price — the spend lands on `pages` instead.
        # Priced before the frame/beat fallback below, which would otherwise
        # invent a provisional slot per beat for a stage that will not run.
        # `_clip_scopes` returns None for "caller named none and there is no
        # project dir to read"; the graph's scalar scope is the answer then,
        # exactly as comic_page_render_set resolves it.
        frame_scopes = _clip_scopes(graph, scopes, project_dir) or (graph.project.scope,)
        if not (FRAME_RENDER_SCOPES & set(frame_scopes)):
            return ()
        # After stage-4 frame authoring, price by frame ids. At the script
        # approval gate frames do not exist yet (stage 4 runs inside
        # frame_generation after approval) — fall back to one provisional
        # payable slot per beat so the gate can authorize the upcoming
        # author+render job. Live bug 2026-07-23: empty frames blocked
        # script approve with "frames plan has no payable items".
        frame_items = tuple(
            f"frame:{frame.frame_id}"
            for frame in graph.frames
            if _in_scope(frame.frame_id)
        )
        if frame_items:
            return frame_items
        # Provisional: one slot per beat, plus a small buffer so stage-4
        # multi-frame authoring cannot exceed the gate-time ceiling
        # (live 2026-07-23: 50 beats → 52 frames failed at $39 > $37.50).
        beat_items = [
            f"beat_frame:{beat.beat_id}"
            for beat in graph.beats
            if _in_scope(beat.beat_id)
        ]
        buffer_n = max(2, (len(beat_items) + 9) // 10)  # ~10% floor 2
        extras = [f"beat_frame_buffer:{i}" for i in range(buffer_n)]
        return tuple(beat_items + extras)
    if stage == "pages":
        # Pages are priced from the same render set media_runtime consumes;
        # empty when comic is not an active scope.
        pages = comic_page_render_set(graph, scopes=_clip_scopes(graph, scopes, project_dir))
        return tuple(f"page:{page.page_id}" for page in pages if _in_scope(page.page_id))
    if stage == "restyle":
        # Restyle pays by hydrated production-image path, which graph-v5 does
        # not own.  The canonical builder in pipeline.media.restyle supplies
        # that inventory.  Never fall through to the historical default below:
        # doing so would authorize clip ids at the image-edit rate.
        return ()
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
    graph: NarrativeGraphV5 | None,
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
    if project_dir is not None:
        sa = _open_story_atom_for_spend(project_dir)
        if sa is not None:
            if not _story_atom_stage_active(project_dir, stage):
                return ()
            if stage == "references":
                return tuple(
                    dict.fromkeys(
                        str(row.get("cid") or row.get("id") or "").strip()
                        for row in [*sa.cast(), *sa.props(), *sa.locations()]
                        if str(row.get("cid") or row.get("id") or "").strip()
                    )
                )
            if stage == "frames":
                return tuple(
                    unit.cid for unit in sa.frames() if not sa.unit_is_current(unit)
                )
            if stage == "clips":
                return tuple(
                    unit.cid
                    for unit in sa.pictures()
                    if unit.video_prompt and not sa.unit_is_current(unit, video=True)
                )
            page_ids = [
                str(row.get("cid") or row.get("id") or "").strip()
                for row in sa.pages()
            ]
            if any(page_ids):
                return tuple(item for item in page_ids if item)
            return tuple(unit.cid for unit in sa.panels())

    if graph is None:
        raise SpendAuthorizationError(
            f"{stage} cannot be priced: Story Atom and graph-v5 are unreadable"
        )

    from pipeline.graph.v5.invalidation import dirty_targets

    if stage == "references":
        records = dirty_targets(graph, "entity")
        return tuple(sorted(records)) if records else None
    if stage == "frames":
        records = dirty_targets(graph, "frame")
        if not records:
            return None
        return tuple(sorted(records))
    if stage == "pages":
        records = dirty_targets(graph, "page")
        if not records:
            return None
        pages = comic_page_render_set(graph, scopes=_clip_scopes(graph, scopes, project_dir))
        return tuple(page.page_id for page in pages if page.page_id in records)
    if stage == "restyle":
        # Restyle dirtiness is the hydrated production-image inventory, not a
        # graph-v5 dirty-target family.  Its canonical builder accepts ``only``
        # directly, so this compatibility planner must not reinterpret clip
        # dirtiness as restyle work.
        return ()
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
    graph: NarrativeGraphV5 | None,
    stage: MediaStage,
    *,
    multi_frame_r2v_verified: bool = False,
    scopes: Sequence[str] | None = None,
    project_dir: Path | str | None = None,
    only: Sequence[str] | None = None,
) -> bool:
    """Whether the stage has payable items.

    A comic-only mix legitimately has none for `clips` (no video deliverable)
    or `frames` (pages are drawn whole), so an empty plan for those is a skip
    rather than a misconfiguration.

    Thin wrapper over :func:`classify_stage_spend` — see
    :class:`StageSpendVerdict` for why this must not re-derive the answer.
    A ``True`` here guarantees :func:`build_spend_plan` yields a non-empty plan
    for the same inputs; a ``False`` guarantees it would skip. Only an
    ``UNPRICEABLE`` verdict raises.
    """
    verdict = classify_stage_spend(
        graph,
        stage,
        multi_frame_r2v_verified=multi_frame_r2v_verified,
        scopes=scopes,
        project_dir=project_dir,
        only=only,
    )
    verdict.raise_if_unpriceable(stage)
    return verdict.required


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
        # The tier-neutral crowd plate. A crowd has no states to hold its
        # reference, so the render stamps it on the cast node itself -- which
        # puts a *generated* path inside `cast`, and `cast` sits in the common
        # block of every paid stage below. Left in, rendering references moves
        # the frames and clips authoring hashes and forces the user to
        # re-approve spend they already gave, for authored content that did
        # not change.
        "base_reference_artifact_id",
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
    graph: NarrativeGraphV5 | None,
    stage: MediaStage,
    *,
    multi_frame_r2v_verified: bool = False,
    scopes: Sequence[str] | None = None,
    project_dir: Path | str | None = None,
    only: Sequence[str] | None = None,
    _v5_full_stage_fallback: bool = False,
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
    verdict = classify_stage_spend(
        graph,
        stage,
        multi_frame_r2v_verified=multi_frame_r2v_verified,
        scopes=scopes,
        project_dir=project_dir,
        only=only,
        _v5_full_stage_fallback=_v5_full_stage_fallback,
    )
    verdict.raise_if_unpriceable(stage)
    if verdict.verdict == SKIP:
        # Callers are contracted to check ``stage_spend_required`` first, which
        # is now the same derivation. Reaching here means they did not, so
        # refuse rather than invent a plan to price. The message is the one the
        # HTTP plan route turns into a 409 detail and is matched by callers, so
        # it stays byte-stable; the precise reason goes to the log instead.
        LOGGER.info(
            "stage_spend_skip stage=%s source=%s reason=%s",
            stage,
            verdict.source,
            verdict.reason,
        )
        raise SpendAuthorizationError(f"{stage} plan has no payable items")
    if verdict.source.startswith("storyatom"):
        clip_seconds = None
        if stage == "clips" and project_dir is not None:
            from pipeline.storyatom.packages.clip_transport import clip_seconds_for_spend_items

            mapped = clip_seconds_for_spend_items(project_dir, verdict.items)
            clip_seconds = mapped or None
        return finalize_spend_plan(
            project_id=Path(project_dir).name,  # type: ignore[arg-type]
            stage=stage,
            authoring_hash=verdict.authoring_hash,
            authoring_revision=verdict.authoring_revision,
            items=verdict.items,
            clip_seconds=clip_seconds,
            clip_model=_clip_model_for_project(project_dir) if stage == "clips" and project_dir else None,
        )
    graph = stamp_content_hash(graph)  # type: ignore[arg-type]
    return finalize_spend_plan(
        project_id=graph.project.project_id,
        stage=stage,
        authoring_hash=_stage_authoring_hash(graph, stage),
        items=verdict.items,
        clip_seconds={beat.beat_id: _clip_seconds(beat) for beat in graph.beats},
    )


def finalize_spend_plan(
    *,
    project_id: str,
    stage: MediaStage,
    authoring_hash: str,
    authoring_revision: str = "",
    items: Sequence[str],
    clip_seconds: Mapping[str, float] | None = None,
    clip_model: str | None = None,
) -> MediaSpendPlan:
    """Price an item list and seal it into an immutable, hashable plan.

    This half of the planner knows nothing about where the items came from —
    it takes *what will be rendered* and *a hash of the authored inputs that
    produced it*, and it owns the rate card, the model/provider resolution and
    the plan hash. Story Atom is text-only, so the enumeration above it is
    Morpheus's business either way; keeping this seam means the media
    workflows and the retiring graph-v5 planner price identically instead of
    growing two rate cards that drift.

    ``clip_seconds`` maps an item's trailing id to its real duration so clips
    are priced at what they will request. Omit it to price every clip at the
    worst case.
    """
    if not items:
        raise SpendAuthorizationError(f"{stage} plan has no payable items")
    items = tuple(items)
    digest = str(authoring_hash or "").strip()
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        # The audit row CHECKs a 64-hex authoring_hash. A stale-handoff
        # fallback can arrive with "" or a sha256: fingerprint; persist that
        # literally and gate approval dies with a 503 after pricing succeeded.
        from pipeline.storyatom.packages.hashes import digest_text

        digest = digest_text(digest or "|".join(items))
    authoring_hash = digest
    unit = _price(stage)
    estimated = round(unit * len(items), 6)
    if stage == "clips" and not os.getenv("MORPHEUSWIRE_CLIPS_WORST_CASE_USD"):
        # Price each clip at the duration it will actually request instead of
        # assuming every one runs the full 1-10s clamp. Live 2026-07-25: a
        # 40-beat trailer whose clips are all 5s quoted 40 x 10s = 1167 credits
        # against a 641 balance and blocked its own video gate.
        per_second = _clip_second_price(clip_model)
        if per_second is not None:
            seconds_by_beat = dict(clip_seconds or {})
            durations = [
                seconds_by_beat.get(item.split(":", 1)[-1], _WORST_CASE_CLIP_SECONDS)
                for item in items
            ]
            unit = round(per_second * max(durations), 6)
            estimated = round(per_second * sum(durations), 6)
    # Pages ride the frame handler chain, so they share the image bucket.
    image_stage = stage in {"references", "frames", "pages", "restyle"}
    env_model = str(
        os.getenv("MORPHEUSWIRE_XAI_IMAGE_MODEL" if image_stage else "MORPHEUSWIRE_VIDEO_MODEL") or ""
    ).strip()
    if env_model:
        # An override names a model, not an API. Image overrides go to xAI by
        # construction (the env var is MORPHEUSWIRE_XAI_IMAGE_MODEL); a video
        # override may name either, so read it off the id's shape rather than
        # assuming Replicate — which is what would mis-key the rate card the
        # moment someone overrode to a native model.
        provider = "xai" if image_stage else _model_provider(env_model)
        model = env_model
    elif image_stage:
        # The stage's OWN route primary (pipeline/handlers/models.py
        # MODEL_ROUTES), read through the same _STAGE_ROUTE_KEYS the ceiling is
        # derived from, so plan-vs-actual reconciliation names the model the
        # call actually used and cannot drift from the price. Hardcoding the
        # lite tier here mislabelled every comic page, which renders on the
        # full model.
        provider = "replicate"
        model = _stage_route_primary(stage) or "google/nano-banana-2-lite"
    else:
        # Derived from the clip route rather than restated, for the same
        # reason the image stages are: a hardcoded pair here named
        # xai/grok-imagine-r2v on Replicate long after the route could move,
        # and the plan's `model` field is exactly what plan-vs-actual
        # reconciliation compares the recorded call against.
        model = clip_model or _stage_route_primary("clips") or "xai/grok-imagine-r2v"
        provider = _model_provider(model)
    unsigned = {
        "schemaVersion": 2,
        "projectId": project_id,
        "stage": stage,
        "authoringHash": authoring_hash,
        "expectedItems": items,
        "provider": provider,
        "model": model,
        "unitMaxUsd": unit,
        "estimatedMaxUsd": estimated,
    }
    if authoring_revision:
        unsigned["authoringRevision"] = authoring_revision
    plan_hash = hashlib.sha256(
        json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return MediaSpendPlan(
        schema_version=2,
        project_id=project_id,
        stage=stage,
        authoring_hash=authoring_hash,
        expected_items=items,
        provider=provider,
        model=model,
        unit_max_usd=unit,
        estimated_max_usd=unsigned["estimatedMaxUsd"],
        plan_hash=plan_hash,
        authoring_revision=authoring_revision,
    )


PRICE = "price"
SKIP = "skip"
UNPRICEABLE = "unpriceable"

_PACKAGE_KINDS: dict[str, set[str]] = {
    "references": {"cast_base", "cast_variant"},
    "frames": {"frame"},
    "pages": {"comic_page"},
    "clips": {"clip"},
}


@dataclass(frozen=True)
class StageSpendVerdict:
    """The one answer to "what will this stage render, and what does it cost?".

    ``stage_spend_required`` and ``build_spend_plan`` used to derive this
    independently, and the two derivations drifted apart three times in five
    weeks — each time surfacing as a gate that could not be approved:

    * references, 2026-08-11: Story Atom had 13 authored units, the translated
      v5 copy had none, and the entity gate 409'd.
    * clips, 2026-08-16: wave 9 writes clip packages *inside* video_generation,
      so timeline approval priced an empty package set (`orchids gambit short`).
    * frames, 2026-08-17: same shape one lane over — wave 8 writes frame
      packages inside frame_generation, so script approval 409'd with
      "frames plan has no payable items" (`Brandon`).

    Both callers now read this verdict instead of re-deriving it, so they can
    no longer disagree about whether there is work to pay for.

    ``PRICE``       there is payable work; ``items`` is what to charge for.
    ``SKIP``        legitimately nothing to charge — an inactive lane, or every
                    authored unit already complete/in flight. Never an error.
    ``UNPRICEABLE`` the lane is active and owes work we cannot enumerate. This
                    is the *only* verdict that may become a 409.
    """

    verdict: str
    items: tuple[str, ...] = ()
    authoring_hash: str = ""
    authoring_revision: str = ""
    source: str = ""
    reason: str = ""

    @property
    def required(self) -> bool:
        """Whether a caller must go on to build and authorize a plan."""
        return self.verdict != SKIP

    def raise_if_unpriceable(self, stage: MediaStage) -> None:
        if self.verdict == UNPRICEABLE:
            raise SpendAuthorizationError(self.reason or f"{stage} plan has no payable items")


def _story_atom_verdict(
    project_dir: Path | str,
    stage: MediaStage,
    *,
    only: Sequence[str] | None = None,
) -> StageSpendVerdict | None:
    """Classify from Story Atom, or ``None`` when it is unreadable.

    The package census, not the payable list, decides between the graph
    enumeration and a zero. See :class:`PackageSpendCensus` — an empty payable
    list means "nothing authored yet" or "everything already done", and those
    two need opposite answers.
    """
    sa = _open_story_atom_for_spend(project_dir)
    if sa is None:
        return None
    if not _story_atom_stage_active(project_dir, stage):
        return StageSpendVerdict(
            SKIP, source="storyatom", reason=f"{stage} is not rendered by this scope"
        )

    from pipeline.media.items import expected_items
    from pipeline.storyatom.packages import PackageReadError, packages_available, resolve_package_authority
    from pipeline.storyatom.packages.hashes import digest_text
    from pipeline.storyatom.packages.spend import package_spend_census

    try:
        graph_items = tuple(expected_items(sa, stage, only=only))
        authoring_hash = sa.authoring_hash(stage)
    except PackageReadError:
        # A stale web-pod handoff must not block pricing a live Store.
        # Frames, clips and pages have the same contract as references:
        # enumerate the authored graph units and charge those.
        graph_items = tuple(expected_items(sa, stage, only=only, use_packages=False))
        authoring_hash = ""
        try:
            authoring_hash = sa.authoring_hash(stage)
        except Exception:
            authoring_hash = ""
        if graph_items:
            return StageSpendVerdict(
                PRICE,
                items=graph_items,
                authoring_hash=authoring_hash,
                source="storyatom.graph",
            )
        if stage in {"references", "frames", "clips", "pages"}:
            return StageSpendVerdict(
                SKIP,
                source="storyatom.graph",
                reason=f"no {stage} units authored",
            )
        raise
    package_kinds = _PACKAGE_KINDS.get(stage, set())

    if stage == "references":
        # References are not one provider call per authored entity: a root
        # location can produce a primary still plus independent interior and
        # exterior tour grids.  `expected_items` delegates to the native
        # executor's task/call enumerator, so use that exact list instead of
        # replacing cast rows with package identities and collapsing every
        # location back to one CID.
        authoring_revision = ""
        if packages_available(project_dir):
            try:
                authority = resolve_package_authority(project_dir)
            except PackageReadError:
                authority = None
            if authority is not None and authority.registry is not None:
                authoring_revision = authority.registry.authoring_revision
        else:
            # A current Store can legitimately precede its first package
            # handoff. Queue/gate authorization still has to bind that graph
            # call plan to the same revision the worker will receive. Legacy
            # graph fixtures have no Store and retain the explicit empty-rev
            # compatibility contract.
            from pipeline.storyatom.v15_graph import find_sandbox_dir

            sandbox = find_sandbox_dir(project_dir)
            if sandbox is not None and (Path(sandbox) / "store.db").is_file():
                from pipeline.storyatom.adapter import current_authoring_revision

                try:
                    authoring_revision = current_authoring_revision(project_dir)
                except Exception:
                    # The web pod may not have the vendor `revision` CLI or a
                    # current package handoff. Price the graph call list
                    # anyway; spawn binds the worker-observed revision.
                    authoring_revision = ""
        if graph_items:
            return StageSpendVerdict(
                PRICE,
                items=graph_items,
                authoring_hash=authoring_hash,
                authoring_revision=authoring_revision,
                source="storyatom.reference_calls",
            )
        return StageSpendVerdict(
            SKIP,
            authoring_hash=authoring_hash,
            authoring_revision=authoring_revision,
            source="storyatom.reference_calls",
            reason="no reference provider calls are currently executable",
        )

    if package_kinds and packages_available(project_dir):
        try:
            # Story Atom publishes stage-progressive handoffs.  During the
            # frame transition the exact frame packages are complete while
            # later clip-plan gaps are still declared.  Price only the
            # requested package kinds here; plan_packages below still blocks
            # malformed/missing bindings for those kinds.  Requiring the
            # future video family to be complete prevents the revision-fenced
            # A -> B handoff from ever funding its media-only frame claim.
            from pipeline.storyatom.packages import (
                FRAME_CONSUME_ALLOWED_GAP_KINDS,
                VIDEO_CONSUME_ALLOWED_GAP_KINDS,
            )

            if stage == "frames":
                consume_gaps: set[str] = set(FRAME_CONSUME_ALLOWED_GAP_KINDS)
            elif stage == "clips":
                consume_gaps = set(VIDEO_CONSUME_ALLOWED_GAP_KINDS)
            else:
                consume_gaps = set()
            authority = resolve_package_authority(
                project_dir,
                allowed_gap_kinds=consume_gaps,
            )
        except PackageReadError:
            # Same stale-handoff case as references: the Store/graph still
            # knows the units, so price those instead of 409'ing the gate.
            authority = None
        if authority is not None and authority.registry is not None:
            census = package_spend_census(
                project_dir,
                kinds=package_kinds,
                only=only,
                registry=authority.registry,
            )
            # Location, prop and sub-location families have no package kind at all —
            # they live only on the graph. They must survive every packages branch,
            # including the settled one below, or a project whose cast plates are
            # finished would skip locations it has never rendered.
            unpackaged = (
                tuple(
                    item
                    for item in graph_items
                    if item.startswith(("loc:", "location:", "prop:", "subloc:"))
                )
                if stage == "references"
                else ()
            )
            if census.payable:
                rows = census.payable
                items = tuple(f"{row['kind']}:{row['id']}" for row in rows)
                return StageSpendVerdict(
                    PRICE,
                    items=tuple(dict.fromkeys([*items, *unpackaged])),
                    authoring_hash=(
                        census.authoring_revision
                        or digest_text("|".join(row["package_hash"] for row in rows))
                    ),
                    authoring_revision=census.authoring_revision,
                    source="storyatom.packages",
                )
            if unpackaged:
                return StageSpendVerdict(
                    PRICE,
                    items=unpackaged,
                    authoring_hash=census.authoring_revision or authoring_hash,
                    authoring_revision=census.authoring_revision,
                    source="storyatom.graph",
                )
            if census.has_packages:
                # Authored but not newly chargeable: complete/in flight, or blocked
                # on a prerequisite/user gate. Pricing the graph here would either
                # re-charge rendered media or authorize work the executor refuses.
                return StageSpendVerdict(
                    SKIP,
                    authoring_hash=census.authoring_revision or authoring_hash,
                    authoring_revision=census.authoring_revision,
                    source="storyatom.packages",
                    reason=f"no authored {stage} package is currently executable",
                )
            # No packages of this kind written yet. This is the normal state at the
            # gate that authorizes the very job which writes them, so the graph is
            # the correct floor rather than an error.

    if graph_items:
        graph_revision = ""
        if packages_available(project_dir):
            try:
                graph_authority = resolve_package_authority(
                    project_dir,
                    allow_incomplete=True,
                )
            except PackageReadError:
                graph_authority = None
            if graph_authority is not None and graph_authority.registry is not None:
                graph_revision = graph_authority.registry.authoring_revision
        return StageSpendVerdict(
            PRICE,
            items=graph_items,
            authoring_hash=authoring_hash,
            authoring_revision=graph_revision,
            source="storyatom.graph",
        )
    if stage == "pages" and sa.pages():
        # Authored pages with no pending items are a legitimate zero: the
        # durable production overlay says the issue is already drawn.
        return StageSpendVerdict(
            SKIP, source="storyatom.graph", reason="every authored page is already drawn"
        )
    if stage in {"frames", "clips"}:
        # An active frames/clips lane that enumerated nothing is a skip, not a
        # misconfiguration (live 2026-08-12, comic_test on Railway).
        return StageSpendVerdict(
            SKIP, source="storyatom.graph", reason=f"no {stage} units authored"
        )
    return StageSpendVerdict(
        UNPRICEABLE,
        source="storyatom.graph",
        reason=f"{stage} plan has no payable items",
    )


def classify_stage_spend(
    graph: NarrativeGraphV5 | None,
    stage: MediaStage,
    *,
    multi_frame_r2v_verified: bool = False,
    scopes: Sequence[str] | None = None,
    project_dir: Path | str | None = None,
    only: Sequence[str] | None = None,
    _v5_full_stage_fallback: bool = False,
) -> StageSpendVerdict:
    """The single derivation of stage spend. Story Atom first, v5 as fallback."""
    if project_dir is not None:
        verdict = _story_atom_verdict(project_dir, stage, only=only)
        if verdict is not None:
            return verdict
        from pipeline.storyatom.legacy_v5 import story_atom_owns_project

        if story_atom_owns_project(project_dir):
            return StageSpendVerdict(
                UNPRICEABLE,
                source="storyatom.graph",
                reason=(
                    f"{stage} cannot be priced: Story Atom owns this project "
                    "and the authored graph is not readable"
                ),
            )

    if graph is None:
        return StageSpendVerdict(
            UNPRICEABLE,
            source="none",
            reason=f"{stage} cannot be priced: Story Atom and graph-v5 are unreadable",
        )

    if stage == "frames":
        active = frame_render_scope_active(graph, project_dir)
    elif stage == "clips":
        active = video_render_scope_active(graph, project_dir)
    elif stage == "pages":
        active = comic_render_scope_active(graph, project_dir)
    else:
        active = True
    if not active:
        return StageSpendVerdict(
            SKIP, source="graph_v5", reason=f"{stage} is not rendered by this scope"
        )

    items = _expected(
        graph,
        stage,
        multi_frame_r2v_verified=multi_frame_r2v_verified,
        scopes=scopes,
        project_dir=None if _v5_full_stage_fallback else project_dir,
        only=only,
    )
    if items:
        return StageSpendVerdict(PRICE, items=tuple(items), source="graph_v5")
    return StageSpendVerdict(
        UNPRICEABLE, source="graph_v5", reason=f"{stage} plan has no payable items"
    )


def _open_story_atom_for_spend(project_dir: Path | str) -> Any | None:
    """Readable Story Atom graph, or ``None`` to permit the v5 fallback.

    An empty payable set is deliberately *not* represented by ``None``. Once
    Story Atom is readable it is authoritative, and an active paid stage with
    no items must raise instead of being reinterpreted through a translated
    copy (or, worse, as free).
    """
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        sa = open_story_atom_graph(project_dir)
    except Exception:  # noqa: BLE001 - unreadable means use the compatibility reader
        LOGGER.warning(
            "storyatom_spend_graph_unreadable project_dir=%s",
            project_dir,
            exc_info=True,
        )
        return None
    return sa if sa.ready else None


def _story_atom_stage_active(project_dir: Path | str, stage: MediaStage) -> bool:
    """Whether onboarding says any job renders ``stage`` for this project."""
    from pipeline.media.items import paid_stages_for_job as sa_paid_stages_for_job

    return any(
        stage in sa_paid_stages_for_job(project_dir, job_name)
        for job_name in ("reference_build", "frame_generation", "video_generation")
    )


# ``_story_atom_spend_plan`` lived here. It carried a per-lane
# ``elif stage == "clips" and not package_ids`` escape hatch that both shadowed
# the general rule and re-priced finished work, because ``_package_clip_ids``
# returns every clip record with no completion filter. The uniform census rule
# in ``_story_atom_verdict`` replaces it for all four lanes.


def paid_stages_for_job(
    graph: NarrativeGraphV5,
    job_name: str,
    *,
    project_dir: Path | str | None = None,
) -> tuple[MediaStage, ...]:
    """The paid media stages one pipeline job actually renders, for this scope.

    ONE definition, because a job does not map to a fixed stage. A
    ``video_generation`` renders clips for a film, pages for a comic, and both
    for a comic+trailer mix; a comic's ``frame_generation`` renders nothing at
    all. Every caller that assumed one stage per job refused some scope:

    * the spawn handler priced `frames` for a comic and 409'd the job,
    * the retry endpoint authorized `clips` for a comic and answered
      "clips plan has no payable items" -- surfaced in the Studio as
      "Could not retry project" (live 2026-08-05, `Interknotted ep 1`).

    An empty result means the job spends nothing, which is a valid answer and
    must not be read as "nothing to run".
    """
    if project_dir is not None:
        from pipeline.media.items import paid_stages_for_job as sa_paid_stages_for_job

        return tuple(sa_paid_stages_for_job(project_dir, job_name))  # type: ignore[return-value]

    normalized = str(job_name or "").strip().lower()
    stages: list[MediaStage] = []
    if normalized == "reference_build":
        stages.append("references")
    elif normalized == "frame_generation":
        # A comic's frame_generation *authors* its panels and renders nothing,
        # so `_expected` returns () and build_spend_plan raises.
        if frame_render_scope_active(graph, project_dir):
            stages.append("frames")
    elif normalized == "video_generation":
        if video_render_scope_active(graph, project_dir):
            stages.append("clips")
        if comic_render_scope_active(graph, project_dir):
            stages.append("pages")
    return tuple(stages)


def job_spend_plans(
    graph: NarrativeGraphV5,
    job_name: str,
    *,
    project_dir: Path | str | None = None,
) -> tuple[MediaSpendPlan, ...]:
    """Current immutable media plans consumed by a queued pipeline job."""
    return tuple(
        build_spend_plan(graph, stage, project_dir=project_dir)
        for stage in paid_stages_for_job(graph, job_name, project_dir=project_dir)
    )


def paid_stages_for_project_job(
    project_dir: Path | str,
    job_name: str,
) -> tuple[MediaStage, ...]:
    """Paid stages for callers holding only a project directory.

    The retry endpoint is the caller that needs this: it spawns a job directly
    and must record spend consent for the stages that job will actually render,
    which depends on the onboarding scope mix and so cannot be a constant or a
    field copied onto narrative graph v5.
    """
    from pipeline.media.items import paid_stages_for_job as sa_paid_stages_for_job

    return tuple(sa_paid_stages_for_job(project_dir, job_name))  # type: ignore[return-value]


def job_spend_ceiling_usd(
    graph: NarrativeGraphV5,
    job_name: str,
    *,
    project_dir: Path | str | None = None,
) -> float:
    """Full versioned-rate-card ceiling, including each plan's retry allowance."""
    if project_dir is not None:
        sa = _open_story_atom_for_spend(project_dir)
        if sa is not None:
            from pipeline.media.items import job_ceiling_usd

            ceiling = job_ceiling_usd(sa, project_dir, job_name)
            if ceiling is None:
                raise SpendAuthorizationError(
                    f"{job_name} cannot be priced from its Story Atom media items"
                )
            return ceiling
    return round(
        sum(plan.estimated_max_usd for plan in job_spend_plans(
            graph,
            job_name,
            project_dir=project_dir,
        )),
        6,
    )


def _plan_payload(plan: MediaSpendPlan) -> dict[str, Any]:
    return {
        "schemaVersion": plan.schema_version,
        "projectId": plan.project_id,
        "stage": plan.stage,
        "authoringHash": plan.authoring_hash,
        "authoringRevision": plan.authoring_revision or None,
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
        "authoringRevision": plan.authoring_revision or None,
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
    io_target = _path_for_io(target)
    if io_target.is_file():
        existing = json.loads(io_target.read_text(encoding="utf-8"))
        if (
            existing.get("status") != "authorized"
            or float(existing.get("authorizedMaxUsd") or 0) < plan.estimated_max_usd
        ):
            raise SpendAuthorizationError("plan already has an inactive or insufficient authorization")
        return existing
    payload = json.dumps(record, indent=2) + "\n"
    try:
        io_target.write_text(payload, encoding="utf-8")
    except FileNotFoundError:
        # The project scaffold/media mirror can reconcile report directories
        # while a UI approval is being persisted. Recreate the scoped folder
        # and retry once so a transient directory race cannot turn an
        # approved gate into an HTTP 500.
        target.parent.mkdir(parents=True, exist_ok=True)
        _path_for_io(target).write_text(payload, encoding="utf-8")
    return record


def spend_ceiling_is_hard(stage: MediaStage | str) -> bool:
    """Whether an approved stage may be hard-blocked when the plan grows.

    A gate click is the operator's consent to render the stage; by default a
    project is never stranded on a stale ceiling when post-approval authoring
    drift (e.g. the timeline adding frames after the script gate priced them)
    raises the real cost — the charge simply tracks the actual plan. Canary or
    budget-locked runs can opt back into a hard ceiling per stage or globally.
    """
    stage_key = f"MORPHEUSWIRE_{str(stage).upper()}_SPEND_HARD_CEILING"
    raw = os.getenv(stage_key)
    if raw is None:
        raw = os.getenv("MORPHEUSWIRE_SPEND_HARD_CEILING")
    if raw is None:
        return _truthy("MORPHEUSWIRE_CANARY_RUN", default=False)
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _gate_approval_path(project_dir: Path | str, stage: MediaStage | str) -> Path:
    return Path(project_dir) / "reports" / "media_spend_gate_approvals" / f"{stage}.json"


def gate_approval_rel_path(stage: MediaStage | str) -> str:
    """Project-relative path of the gate voucher, for callers that publish it.

    The voucher is written to the pod's local disk and is the only input
    `bind_spend_authorization_from_gate_approval` can rebind a drifted plan
    against. Web callers must upload it themselves: cloud-first scaffold
    hydration excludes `reports/`, so a voucher that never reaches Storage is
    invisible to the worker forever.
    """
    return f"reports/media_spend_gate_approvals/{stage}.json"


def spend_authorization_rel_path(stage: MediaStage | str, plan_hash: str) -> str:
    """Project-relative path of the plan-bound authorization."""
    return f"reports/media_spend_authorizations/{stage}_{plan_hash}.json"


def gate_spend_buffer_multiplier(stage: MediaStage | str) -> float:
    """Allow Stage-2 spatial enrichment to grow the references bill slightly.

    Outline approval prices the graph *before* preproduction may add
    location/entity rows. The buffer is the user's authorized ceiling for
    that step until they re-approve a higher plan.
    """
    key = f"MORPHEUSWIRE_{str(stage).upper()}_SPEND_BUFFER"
    default = 1.5 if str(stage) == "references" else 1.0
    try:
        value = float(os.getenv(key) or default)
    except ValueError as exc:
        raise SpendAuthorizationError(f"{key} must be a numeric multiplier") from exc
    if value < 1.0:
        raise SpendAuthorizationError(f"{key} must be >= 1.0")
    return value


def record_gate_spend_approval(
    project_dir: Path | str,
    *,
    stage: MediaStage,
    actor_id: str,
    max_usd: float,
    gate: str,
    plan: MediaSpendPlan | None = None,
    defer_authoring_binding: bool = False,
) -> dict[str, Any]:
    """Persist that a human gate approval authorized spend for ``stage``.

    Approving the pipeline step *is* the spend approval. The voucher is the
    durable proof used to bind (or re-bind) plan-hash authorizations when the
    graph mutates within the approved ceiling — e.g. Stage 2 preproduction
    enriching locations after outline approval priced references.
    """
    if not str(actor_id or "").strip():
        raise SpendAuthorizationError("gate spend approval requires an authenticated actor")
    authorized = round(float(max_usd), 6)
    if authorized <= 0:
        raise SpendAuthorizationError("gate spend approval maximum must be greater than zero")
    record = {
        "schemaVersion": 1,
        "projectId": (plan.project_id if plan is not None else Path(project_dir).name),
        "stage": stage,
        "gate": str(gate or "").strip().lower(),
        "approvedBy": actor_id.strip(),
        "approvedAt": datetime.now(timezone.utc).isoformat(),
        "currency": "USD",
        "authorizedMaxUsd": authorized,
        "estimatedMaxUsdAtApproval": (
            float(plan.estimated_max_usd) if plan is not None else authorized
        ),
        "planHashAtApproval": plan.plan_hash if plan is not None else None,
        "authoringHashAtApproval": plan.authoring_hash if plan is not None else None,
        # Normal authoring+media jobs approve the ceiling before Story Atom
        # creates the package revision that will consume it.  Keep the input
        # plan/hash as evidence but leave this one field unbound so the worker
        # can bind the voucher exactly once after authoring and before any
        # provider call. Targeted/media-only approvals use the default.
        "authoringRevisionAtApproval": (
            None
            if defer_authoring_binding
            else (plan.authoring_revision if plan is not None else None)
        ),
        "status": "authorized",
    }
    target = _gate_approval_path(project_dir, stage)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def load_gate_spend_approval(
    project_dir: Path | str, stage: MediaStage | str
) -> dict[str, Any] | None:
    target = _gate_approval_path(project_dir, stage)
    if not target.is_file():
        return None
    try:
        record = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(record, dict):
        return None
    if record.get("status") != "authorized":
        return None
    return record


def bind_spend_authorization_from_gate_approval(
    project_dir: Path | str,
    plan: MediaSpendPlan,
) -> dict[str, Any]:
    """Bind the current plan under a prior gate-step spend approval."""
    voucher = load_gate_spend_approval(project_dir, plan.stage)
    if voucher is None:
        raise SpendAuthorizationError(
            f"{plan.stage} media plan {plan.plan_hash[:12]} awaits explicit spend authorization"
        )
    actor_id = str(voucher.get("approvedBy") or "").strip()
    gate = str(voucher.get("gate") or "gate").strip() or "gate"
    ceiling = float(voucher.get("authorizedMaxUsd") or 0)
    voucher_revision = str(
        voucher.get("authoringRevisionAtApproval") or ""
    ).strip()
    if plan.authoring_revision and voucher_revision:
        if voucher_revision != plan.authoring_revision:
            raise SpendAuthorizationError(
                f"{plan.stage} approval belongs to Story Atom revision "
                f"{voucher_revision!r}, not current revision {plan.authoring_revision!r}; "
                "re-approve the current media plan"
            )
    elif plan.authoring_revision:
        # A pre-authoring gate may bind exactly once to the package revision it
        # produced. Persist that binding so the same voucher cannot finance a
        # later authored revision merely because its dollar ceiling still fits.
        voucher = record_gate_spend_approval(
            project_dir,
            stage=plan.stage,
            actor_id=actor_id or "gate-revision-bind",
            max_usd=ceiling,
            gate=gate,
            plan=plan,
        )
        actor_id = str(voucher.get("approvedBy") or actor_id).strip()
    if ceiling < plan.estimated_max_usd:
        if spend_ceiling_is_hard(plan.stage):
            raise SpendAuthorizationError(
                f"{plan.stage} media plan ${plan.estimated_max_usd:.2f} exceeds the "
                f"${ceiling:.2f} maximum authorized when the step was approved; re-approve to raise the ceiling"
            )
        # The gate click already recorded the operator's consent to render
        # this stage. Post-approval authoring drift (e.g. the timeline adding
        # frames after the script gate priced them) must not strand the
        # project on a stale ceiling — the charge tracks the actual plan, not
        # a cap. Re-record the voucher at the current plan so the bound
        # authorization reflects real cost and later rebinds stay stable.
        voucher = record_gate_spend_approval(
            project_dir,
            stage=plan.stage,
            actor_id=actor_id or "automatic-ceiling-raise",
            max_usd=plan.estimated_max_usd,
            gate=gate,
            plan=plan,
        )
        actor_id = str(voucher.get("approvedBy") or actor_id).strip()
        ceiling = float(voucher.get("authorizedMaxUsd") or plan.estimated_max_usd)
    approved_at = str(voucher.get("approvedAt") or "").strip()
    # Stable per plan under the same gate approval so rebinds stay idempotent.
    idem = f"gate:{gate}:{approved_at}:{plan.stage}:{plan.plan_hash}"
    if len(idem) > 200:
        idem = f"gate:{gate}:{plan.stage}:{plan.plan_hash}"[:200]
    return authorize_spend_plan(
        project_dir,
        plan,
        actor_id=actor_id,
        max_usd=ceiling,
        idempotency_key=idem,
    )


def bind_spend_authorization_for_authoring_transition(
    project_dir: Path | str,
    plan: MediaSpendPlan,
    *,
    input_authoring_revision: str,
    output_authoring_revision: str,
) -> dict[str, Any]:
    """Bind a first-run gate voucher to authored output ``B``.

    An unbound graph-floor voucher binds once. An A-bound voucher may roll
    forward to B only when it is the transition input and the output plan
    still fits the approved ceiling — the clips gate used to bind to A when
    incomplete packages already existed, then waves 9-11 published B.
    A voucher bound to any other revision still fail-closes. The ordinary
    soft ceiling growth behavior is not used for this cross-claim transition.
    """
    before = str(input_authoring_revision or "").strip()
    after = str(output_authoring_revision or "").strip()
    if not before or not after or before == after:
        raise SpendAuthorizationError(
            "authoring transition requires distinct nonempty input/output revisions"
        )
    if plan.authoring_revision != after:
        raise SpendAuthorizationError(
            "authoring transition output revision does not match the media plan"
        )
    from pipeline.storyatom.adapter import current_authoring_revision

    current = str(current_authoring_revision(project_dir) or "").strip()
    if current != after:
        raise SpendAuthorizationError(
            "authoring transition output is no longer the current Story Atom revision"
        )
    voucher = load_gate_spend_approval(project_dir, plan.stage)
    if voucher is None:
        raise SpendAuthorizationError(
            f"{plan.stage} awaits an approved gate voucher for revision {after!r}"
        )
    bound = str(voucher.get("authoringRevisionAtApproval") or "").strip()
    rolled_forward = False
    if bound and bound != after:
        if bound != before:
            raise SpendAuthorizationError(
                f"{plan.stage} gate voucher is already bound to Story Atom revision "
                f"{bound!r}; re-approve before financing {after!r}"
            )
        # The clips/video gate can bind to A when incomplete packages already
        # exist, then waves 9-11 publish B. The same unspent ceiling may
        # finance B; a different bound revision still fail-closes.
        ceiling = float(voucher.get("authorizedMaxUsd") or 0.0)
        if ceiling < plan.estimated_max_usd:
            raise SpendAuthorizationError(
                f"{plan.stage} output-revision plan ${plan.estimated_max_usd:.2f} "
                f"exceeds the ${ceiling:.2f} gate ceiling; re-approve before paid media"
            )
        actor_id = str(voucher.get("approvedBy") or "").strip()
        if not actor_id:
            raise SpendAuthorizationError(
                f"{plan.stage} gate voucher has no approver; re-approve before "
                f"financing {after!r}"
            )
        voucher = record_gate_spend_approval(
            project_dir,
            stage=plan.stage,
            actor_id=actor_id,
            max_usd=ceiling,
            gate=str(voucher.get("gate") or plan.stage),
            plan=plan,
            defer_authoring_binding=False,
        )
        bound = str(voucher.get("authoringRevisionAtApproval") or "").strip()
        rolled_forward = True
    ceiling = float(voucher.get("authorizedMaxUsd") or 0.0)
    if ceiling < plan.estimated_max_usd:
        raise SpendAuthorizationError(
            f"{plan.stage} output-revision plan ${plan.estimated_max_usd:.2f} "
            f"exceeds the ${ceiling:.2f} gate ceiling; re-approve before paid media"
        )
    if bound == after and not rolled_forward:
        # A worker may crash after the local voucher write but before the DB
        # hold/job transaction. Retrying the same A->B receipt is safe and must
        # return the same immutable authorization rather than look like B->B.
        return require_spend_authorization(project_dir, plan)
    return bind_spend_authorization_from_gate_approval(project_dir, plan)


def authorize_spend_for_gate_approval(
    project_dir: Path | str,
    plan: MediaSpendPlan,
    *,
    actor_id: str,
    gate: str,
    buffer_multiplier: float | None = None,
    defer_authoring_binding: bool = False,
) -> dict[str, Any]:
    """Approve a paid stage as part of a workflow gate click.

    Writes the gate voucher (with optional Stage-2 buffer) and, by default, a
    plan-bound authorization for the graph as it exists at approval time.

    ``defer_authoring_binding`` is only for a normal authoring+media job. It
    records an unbound voucher and returns ``authorization=None``. The worker
    must stop before provider use, plan the output revision, and bind the
    voucher through the ordinary or A-to-B transition binder.
    """
    mult = (
        float(buffer_multiplier)
        if buffer_multiplier is not None
        else gate_spend_buffer_multiplier(plan.stage)
    )
    if mult < 1.0:
        raise SpendAuthorizationError("spend buffer multiplier must be >= 1.0")
    ceiling = round(plan.estimated_max_usd * mult, 6)
    voucher = record_gate_spend_approval(
        project_dir,
        stage=plan.stage,
        actor_id=actor_id,
        max_usd=ceiling,
        gate=gate,
        plan=plan,
        defer_authoring_binding=defer_authoring_binding,
    )
    if defer_authoring_binding:
        return {
            "authorization": None,
            "gateApproval": voucher,
            "plan": _plan_payload(plan),
        }
    gate_name = str(gate or "gate").strip().lower() or "gate"
    idem = f"gate-approve:{gate_name}:{voucher['approvedAt']}:{plan.plan_hash}"
    if len(idem) > 200:
        idem = f"gate-approve:{gate_name}:{plan.plan_hash}"[:200]
    record = authorize_spend_plan(
        project_dir,
        plan,
        actor_id=actor_id,
        max_usd=ceiling,
        idempotency_key=idem,
    )
    return {"authorization": record, "gateApproval": voucher, "plan": _plan_payload(plan)}


def require_spend_authorization(project_dir: Path | str, plan: MediaSpendPlan) -> dict[str, Any]:
    persist_spend_plan(project_dir, plan)
    target = Path(project_dir) / "reports" / "media_spend_authorizations" / f"{plan.stage}_{plan.plan_hash}.json"
    io_target = _path_for_io(target)
    if io_target.is_file():
        try:
            record = json.loads(io_target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SpendAuthorizationError("spend authorization record is unreadable") from exc
        if (
            record.get("planHash") == plan.plan_hash
            and record.get("authoringHash") == plan.authoring_hash
            and (
                not plan.authoring_revision
                or record.get("authoringRevision") == plan.authoring_revision
            )
            and record.get("status") == "authorized"
            and float(record.get("authorizedMaxUsd") or 0) >= plan.estimated_max_usd
        ):
            return record
        # Stale/insufficient plan file: fall through to gate-voucher rebind.

    # Step approval is the spend approval. If the operator authorized this
    # stage at a human gate and the current plan still fits the ceiling,
    # bind a fresh plan-hash authorization instead of failing the worker.
    return bind_spend_authorization_from_gate_approval(project_dir, plan)


def authorization_database_row(record: dict[str, Any]) -> dict[str, Any]:
    """Map a local immutable record to the service-owned Supabase row.

    Gate approval returns a bundle containing the immutable authorization,
    voucher, and plan.  Accept that bundle directly so both the standalone
    authorization route and the workflow-gate route serialize the same row.
    """
    nested = record.get("authorization")
    if isinstance(nested, dict):
        record = nested
    return {
        "id": record["authorizationId"],
        "project_id": record["projectId"],
        "stage": record["stage"],
        "plan_hash": record["planHash"],
        "authoring_hash": record["authoringHash"],
        "authoring_revision": record.get("authoringRevision"),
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
    "authorize_spend_for_gate_approval",
    "authorize_spend_plan",
    "authorization_database_row",
    "bind_spend_authorization_for_authoring_transition",
    "bind_spend_authorization_from_gate_approval",
    "build_spend_plan",
    "classify_stage_spend",
    "StageSpendVerdict",
    "PRICE",
    "SKIP",
    "UNPRICEABLE",
    "job_spend_ceiling_usd",
    "job_spend_plans",
    "paid_stages_for_job",
    "paid_stages_for_project_job",
    "dirty_only_scope",
    "gate_approval_rel_path",
    "gate_spend_buffer_multiplier",
    "load_gate_spend_approval",
    "persist_spend_plan",
    "record_gate_spend_approval",
    "require_spend_authorization",
    "spend_authorization_rel_path",
    "spend_authorization_required",
    "stage_spend_required",
]
