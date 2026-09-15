"""Shadow replay must read live state and never claim, patch, or upload."""
import httpx
import pytest

from pipeline.directing.prompts import DirectorInputError
from scripts.ms_shadow_replay import (
    ShadowAsyncTransport,
    ShadowWriteBlocked,
    classify_findings,
    classify_shadow_request,
    pick_project,
    replay_projection,
    replay_recovery_targets,
)


@pytest.mark.parametrize("method,url,decision", [
    ("GET", "https://example.supabase.co/rest/v1/user_projects", "allow"),
    ("HEAD", "https://example.supabase.co/rest/v1/morpheuswire_pipeline_jobs", "allow"),
    ("POST", "https://example.supabase.co/storage/v1/object/sign/project-assets/a", "allow"),
    ("POST", "https://example.supabase.co/rest/v1/rpc/morpheuswire_production_board_snapshot", "allow"),
    ("POST", "https://example.supabase.co/rest/v1/rpc/claim_morpheuswire_pipeline_job", "block"),
    ("POST", "https://example.supabase.co/rest/v1/rpc/morpheuswire_commit_frame_acceptance", "block"),
    ("PATCH", "https://example.supabase.co/rest/v1/morpheuswire_pipeline_jobs", "block"),
    ("PUT", "https://example.supabase.co/storage/v1/object/project-assets/a", "block"),
    ("DELETE", "https://example.supabase.co/rest/v1/morpheuswire_pipeline_jobs", "block"),
])
def test_shadow_classifier_allows_reads_and_blocks_mutations(method, url, decision):
    assert classify_shadow_request(method, url) == decision


@pytest.mark.asyncio
async def test_shadow_transport_raises_before_a_claim_reaches_the_network():
    async def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"network reached: {request.method} {request.url}")

    transport = ShadowAsyncTransport(httpx.MockTransport(handler))
    client = httpx.AsyncClient(transport=transport)
    try:
        with pytest.raises(ShadowWriteBlocked, match="claim_morpheuswire_pipeline_job"):
            await client.post("https://example.supabase.co/rest/v1/rpc/claim_morpheuswire_pipeline_job")
        assert transport.calls[-1]["decision"] == "block"
    finally:
        await client.aclose()


def test_harbor_event_retry_targets_remap_to_authored_frame_slots():
    payload = {
        "retryTargets": ["evt_beat_one", "evt_beat_two", "evt_beat_two"],
        "context": {"only": ["evt_beat_three"]},
    }
    intents = [
        {"frame_id": "scene_0001_001", "evt_ids": ["evt_beat_one"]},
        {"frame_id": "scene_0001_003", "evt_ids": ["evt_beat_two", "evt_beat_three"]},
    ]
    result = replay_recovery_targets(payload, intents)
    assert result["would_poison_without_remap"] is True
    assert result["mapped_only"] == ["scene_0001_001", "scene_0001_003"]


def test_unmapped_event_cids_do_not_poison_the_frames_lane():
    result = replay_recovery_targets({"retryTargets": ["evt_unknown"]}, [])
    assert result["mapped_only"] is None
    assert result["unresolved_event_cids"] == ["evt_unknown"]
    assert result["would_poison_without_remap"] is True


def test_conflicting_event_map_fails_closed():
    intents = [
        {"frame_id": "scene_0001_001", "evt_ids": ["evt_shared"]},
        {"frame_id": "scene_0001_002", "evt_ids": ["evt_shared"]},
    ]
    with pytest.raises(DirectorInputError, match="multiple authored frame slots"):
        replay_recovery_targets({"retryTargets": ["evt_shared"]}, intents)


def test_empty_projection_clears_legacy_frames_instead_of_keeping_them():
    result = replay_projection(
        {"storyboardFrames": [{"id": "legacy_frame"}]},
        {
            "project_id": "shadow",
            "run_id": "shadow-run",
            "frames": [],
            "clips": [],
            "clips_complete": False,
        },
    )
    assert result["legacy_cleared"] is True
    assert result["projected_frame_count"] == 0


def test_pick_project_prefers_harbor_title():
    chosen = pick_project(
        [
            {"id": "other", "title": "Brass Key"},
            {"id": "harbor", "title": "Harbor Glass"},
        ],
        [{"project_id": "other"}],
    )
    assert chosen["id"] == "harbor"


def test_railway_prod_origin_is_an_environment_finding():
    findings = classify_findings({"worker_origin": "railway-prod", "gateway": {"ok": True}})
    assert findings[0]["class"] == "environment"
