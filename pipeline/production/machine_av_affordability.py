"""Two mandatory full audiovisual observations funded by the original run."""

from __future__ import annotations

from uuid import UUID, uuid5

from core.production_outcomes import exception_fields
from persistence.client import SupabaseRequestError
from pipeline.directing.av_profiles import AUDIO, AV, EVIDENCE_SHA, tariff
from pipeline.directing.executor_config import director_route
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.observer_affordability import MESSAGES

MACHINE_AV = "gemini31_machine_av_24fps_three_sources_v1"
MACHINE_AUDIO = "whisper_machine_current_pcm_120s_v1"
PROFILES = (MACHINE_AV, MACHINE_AUDIO)


def observer_tariffs(*, revision: str, recorded_at: str) -> dict:
    """Use the same researched unit prices; never relabel a historical request."""
    return {
        MACHINE_AV: tariff(AV, revision=revision, recorded_at=recorded_at).reservation_snapshot(
            {"input_tokens": 1_048_576, "output_tokens": 65_536}
        ),
        MACHINE_AUDIO: tariff(AUDIO, revision=revision, recorded_at=recorded_at).reservation_snapshot(
            {"compute_ms": 120_000}
        ),
    }


async def ensure_machine_av_affordability(
    runtime, *, target: str, revision: dict, director_id: str, media_id: str,
    av_id: str, audio_id: str, evidence_reference: dict,
) -> dict:
    """Acquire/recover the same run's two slots before *new* clip spending.

    A canceled, never-submitted slot may get an independently derived successor.
    Completed or uncertain slots keep their existing IDs and accounting.
    """
    if runtime.context.get("review_policy") != "automatic_clear":
        raise DirectorInputError("Full audiovisual funding requires the approved automatic production policy")
    if evidence_reference.get("sha256") != EVIDENCE_SHA:
        raise DirectorInputError("Full audiovisual funding requires the frozen primary tariff evidence")
    route = director_route(runtime.config)
    director_price = route.tariff.reservation_snapshot(route.maximum_quantities())
    prices = observer_tariffs(revision=director_price["revision"], recorded_at=director_price["recorded_at"])
    observers = []
    for profile_id, attempt_id in zip(PROFILES, (av_id, audio_id), strict=True):
        options = runtime.reasoning_reservation_options(attempt_id)
        observers.append({"attempt_id": str(UUID(attempt_id)), "request_profile_id": profile_id,
            "tariff_snapshot": prices[profile_id], "repair": options["repair"],
            "purpose": options.get("purpose", "normal")})
    director_options = runtime.reasoning_reservation_options(director_id)
    expected = {"id": str(uuid5(UUID(media_id), "ms.machine_av_commitment/v1:" + str(UUID(director_id)))),
        "run_id": str(UUID(runtime.identity["run_id"])),
        "owner_user_id": str(UUID(runtime.identity["user_id"])),
        "project_id": runtime.identity["project_id"], "target_id": target,
        "director_attempt_id": str(UUID(director_id)), "media_attempt_id": str(UUID(media_id)),
        "revision_stamp": revision, "director_tariff": director_price,
        "director_repair": director_options["repair"],
        "director_purpose": director_options.get("purpose", "normal"),
        "evidence_reference": evidence_reference}
    payload = {"p_" + key: value for key, value in expected.items() if key not in {"id", "project_id"}}
    payload.update(p_group_id=expected["id"], p_observers=observers)
    payload.update({"p_" + key: value for key, value in runtime.fence.items()})
    try:
        result = await runtime.client.rpc("morpheuswire_ensure_machine_av_commitment", payload)
    except SupabaseRequestError as exc:
        code = exception_fields(exc)["error_code"]
        if code in MESSAGES:
            raise DirectorInputError(MESSAGES[code]) from exc
        raise
    if (not isinstance(result, dict) or any(result.get(key) != value for key, value in expected.items())
            or not isinstance(result.get("slots"), list) or len(result["slots"]) != 2):
        raise DirectorInputError("Full audiovisual funding differs from its exact run, take, or frozen tariffs")
    for slot, requested in zip(result["slots"], observers, strict=True):
        if (not isinstance(slot, dict) or any(slot.get(key) != value for key, value in requested.items())
                or not isinstance(slot.get("state"), str) or slot.get("state") not in {"held", "redeemed"}
                or slot.get("group_id") != expected["id"]
                or type(slot.get("maximum_micro_usd")) is not int
                or slot["maximum_micro_usd"] != requested["tariff_snapshot"]["maximum_micro_usd"]):
            raise DirectorInputError("Full audiovisual funding differs from its exact observer pair")
        try:
            UUID(slot["id"])
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise DirectorInputError("Full audiovisual funding lacks an immutable allocation identity") from exc
    return result
