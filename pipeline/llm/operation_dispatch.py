"""Typed, non-submitting bridge from agent plans to Morpheus media callers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pipeline.media.higgsfield_routes import HIGGSFIELD_MEDIA_ROUTES


class OperationDispatchError(ValueError):
    pass


def plan_video_clips(total_duration_seconds: float, *, maximum_clip_seconds: int = 30, minimum_clip_seconds: int = 4) -> tuple[int, ...]:
    """Split an agreed finished duration into provider-valid whole-second clips."""
    total = int(total_duration_seconds)
    if total <= 0 or total != total_duration_seconds:
        raise OperationDispatchError("video_duration_must_be_positive_whole_seconds")
    if total < minimum_clip_seconds:
        raise OperationDispatchError("video_duration_below_provider_minimum")
    clips: list[int] = []
    remaining = total
    while remaining > maximum_clip_seconds:
        clips.append(maximum_clip_seconds)
        remaining -= maximum_clip_seconds
    if remaining < minimum_clip_seconds:
        clips[-1] -= minimum_clip_seconds - remaining
        remaining = minimum_clip_seconds
    clips.append(remaining)
    return tuple(clips)


@dataclass(frozen=True)
class OperationRequest:
    operation_id: str
    output: str
    operations: tuple[str, ...]
    reference_route: dict[str, Any]
    video_resolution: str = "480p"
    bitrate_mode: str = "standard"
    target_duration: str | int = "15-30"
    agreed_duration_seconds: float | None = None
    agreed_scope: tuple[str, ...] = ()
    video_clip_durations: tuple[int, ...] = ()
    submit: bool = False


def preflight_operation_request(
    request: OperationRequest,
    *,
    estimate: Any,
    submit: Any,
) -> dict[str, Any]:
    """Run read-only CLI estimation and stop at explicit approval."""
    if request.submit:
        raise OperationDispatchError("submission_not_allowed_in_preflight")
    estimate_result = estimate(
        model="seedance_2_5",
        prompt="Morpheus planned video operation",
        extra_args=["--resolution", request.video_resolution, "--bitrate_mode", request.bitrate_mode,
                    "--duration", str(request.target_duration)] if "tell_story_with_video" in request.operations else [],
    ) if "tell_story_with_video" in request.operations else None
    target_max = max(float(part) for part in str(request.target_duration).split("-") if part.strip().replace(".", "", 1).isdigit())
    if "tell_story_with_video" in request.operations and request.agreed_duration_seconds is None:
        status = "duration_agreement_required"
    elif request.agreed_duration_seconds is not None and target_max > request.agreed_duration_seconds:
        status = "scope_expansion_required"
    else:
        status = "ready_for_submission"
    return {
        "status": status,
        "operation_id": request.operation_id,
        "request": request,
        "estimate": estimate_result,
        "submit_called": False,
        "submit": (lambda: submit(request)) if status == "ready_for_submission" else (lambda: (_ for _ in ()).throw(OperationDispatchError("project_scope_does_not_cover_request"))),
    }


def prepare_operation_request(
    plan: dict[str, Any], *, operation_id: str, user_authorized: bool = False
) -> OperationRequest:
    """Validate and prepare a CLI operation; never submits media itself."""
    if not operation_id.strip():
        raise OperationDispatchError("missing_operation_id")
    if plan.get("status") != "ready":
        raise OperationDispatchError(f"operation_not_ready:{plan.get('status') or 'unknown'}")
    if plan.get("media_submission") is not False:
        raise OperationDispatchError("media_submission_not_explicitly_disabled")
    operations = tuple(str(item) for item in plan.get("operations") or ())
    allowed = {"create_cinematic_stills", "tell_story_with_video", "create_comic_pages"}
    if not operations or any(item not in allowed for item in operations):
        raise OperationDispatchError("unsupported_operation")
    defaults = plan.get("video_defaults") if isinstance(plan.get("video_defaults"), dict) else {}
    agreement = plan.get("project_agreement") if isinstance(plan.get("project_agreement"), dict) else {}
    resolution = str(defaults.get("resolution") or "480p")
    bitrate = str(defaults.get("bitrate_mode") or "standard").lower()
    if resolution != "480p" and not user_authorized:
        raise OperationDispatchError("higher_resolution_requires_explicit_authorization")
    if bitrate != "standard":
        raise OperationDispatchError("unsupported_bitrate_mode")
    agreed_duration = agreement.get("duration_seconds")
    if "tell_story_with_video" in operations and not isinstance(agreed_duration, (int, float)):
        raise OperationDispatchError("project_duration_agreement_required")
    clip_durations = ()
    if isinstance(agreed_duration, (int, float)) and "tell_story_with_video" in operations:
        clip_durations = plan_video_clips(float(agreed_duration))
    return OperationRequest(
        operation_id=operation_id,
        output="combined" if len(operations) > 1 else operations[0],
        operations=operations,
        reference_route=dict(HIGGSFIELD_MEDIA_ROUTES["initial_image"]),
        video_resolution=resolution,
        bitrate_mode=bitrate,
        target_duration=defaults.get("target_duration_seconds") or "15-30",
        agreed_duration_seconds=float(agreed_duration) if isinstance(agreed_duration, (int, float)) else None,
        agreed_scope=tuple(str(item) for item in agreement.get("scope", ()) if str(item).strip()),
        video_clip_durations=clip_durations,
        submit=False,
    )
