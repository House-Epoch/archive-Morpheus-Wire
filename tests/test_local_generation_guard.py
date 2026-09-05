from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from web import sidecar_app


@pytest.mark.asyncio
@pytest.mark.parametrize("job", ["atom_outline", "reference_build", "frame_generation", "video_generation"])
async def test_local_generation_blocks_before_project_or_queue_work(monkeypatch, job):
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV", "1")
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_ALLOW_GENERATION", raising=False)
    project = Mock(side_effect=AssertionError("no project/queue work before local guard"))
    monkeypatch.setattr(sidecar_app, "_current_project_id", project)
    with pytest.raises(HTTPException) as raised:
        await sidecar_app._spawn_pipeline_phase_job(job, 1)
    assert raised.value.status_code == 403
    assert raised.value.detail["error"] == "local_generation_disabled"
    project.assert_not_called()


def test_saved_local_source_is_not_a_running_job(monkeypatch):
    from web.workspace_phase_status import resolve_clean_phase_status
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV", "1")
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_ALLOW_GENERATION", raising=False)
    args = dict(has_skeleton=False, has_reference_assets=False, phase_2_complete=False,
                phase_3_complete=False, pre_assets_approved=False, has_submitted_concept=True)
    assert resolve_clean_phase_status({}, {}, **args) == "onboarding"
    assert resolve_clean_phase_status({}, {}, phase_1_started=True, **args) == "generating_assets"
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_ALLOW_GENERATION", "1")
    assert resolve_clean_phase_status({}, {}, **args) == "generating_assets"
