import pytest

from pipeline.llm.operation_dispatch import OperationDispatchError, plan_video_clips, preflight_operation_request, prepare_operation_request


def test_video_duration_is_split_into_provider_valid_clips() -> None:
    assert plan_video_clips(60) == (30, 30)
    assert plan_video_clips(50) == (30, 20)
    assert all(4 <= value <= 30 for value in plan_video_clips(61))


def test_dispatch_rejects_unready_plan_without_submission() -> None:
    with pytest.raises(OperationDispatchError, match="operation_not_ready"):
        prepare_operation_request({"status": "references_needed"}, operation_id="op-1")


def test_dispatch_rejects_unsupported_or_high_resolution_without_authorization() -> None:
    plan = {
        "status": "ready",
        "operations": ["create_cinematic_stills"],
        "media_submission": False,
        "video_defaults": {"resolution": "1080p", "bitrate_mode": "standard"},
    }
    with pytest.raises(OperationDispatchError, match="higher_resolution"):
        prepare_operation_request(plan, operation_id="op-1")


def test_dispatch_prepares_valid_combined_request_at_no_submit_boundary() -> None:
    request = prepare_operation_request(
        {
            "status": "ready",
            "operations": ["create_cinematic_stills", "tell_story_with_video", "create_comic_pages"],
            "media_submission": False,
            "project_agreement": {"duration_seconds": 45, "scope": ["references", "frames", "video"]},
            "video_defaults": {"resolution": "480p", "bitrate_mode": "standard", "target_duration_seconds": 45},
        },
        operation_id="op-1",
    )
    assert request.output == "combined"
    assert request.reference_route["model"] == "text2image_soul_v2"
    assert request.video_resolution == "480p"
    assert request.target_duration == 45
    assert request.submit is False


def test_combined_request_carries_multi_clip_agreement() -> None:
    request = prepare_operation_request(
        {"status": "ready", "operations": ["tell_story_with_video"], "media_submission": False,
         "project_agreement": {"duration_seconds": 60, "scope": ["references", "frames", "video"]},
         "video_defaults": {"resolution": "480p", "bitrate_mode": "standard", "target_duration_seconds": 60}},
        operation_id="op-60",
    )
    assert request.video_clip_durations == (30, 30)


def test_preflight_calls_read_only_estimate_and_never_submit() -> None:
    request = prepare_operation_request(
        {"status": "ready", "operations": ["tell_story_with_video"], "media_submission": False,
         "project_agreement": {"duration_seconds": 15, "scope": ["references", "frames", "video"]},
         "video_defaults": {"resolution": "480p", "bitrate_mode": "standard", "target_duration_seconds": 15}},
        operation_id="op-quote",
    )
    calls: list[str] = []

    def estimate(**kwargs):
        calls.append(f"estimate:{kwargs['model']}:{kwargs['extra_args'][-1]}")
        return {"credits": 45.0, "approximate": False}

    def submit(_request):
        calls.append("submit")

    result = preflight_operation_request(request, estimate=estimate, submit=submit)
    assert result["status"] == "ready_for_submission"
    assert result["estimate"]["credits"] == 45.0
    assert calls == ["estimate:seedance_2_5:15"]
    result["submit"]()
    assert calls == ["estimate:seedance_2_5:15", "submit"]
