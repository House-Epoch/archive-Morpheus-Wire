"""Reserved director inputs survive live prompt-release text changes."""
from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing.media import DirectorMediaLimits, PreparedImageDirector, restore_image_director
from pipeline.directing.prompts import AssembledDirector, DirectorInputError


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _limits():
    return DirectorMediaLimits(
        max_images=14, max_image_bytes=16_000_000, max_total_bytes=16_000_000, max_pixels=50_000_000)


@pytest.mark.asyncio
async def test_restore_keeps_recorded_instruction_when_live_prompt_drifts(monkeypatch):
    recorded_instruction = 'RECORDED SYSTEM PROMPT'
    live_instruction = 'LIVE PROMPT AFTER RELEASE EDIT'
    task = {
        'CALL': {
            'agent_role': 'image_director',
            'prompt_release': 'ms.director-semantics/2.0.0',
            'context_manifest': {
                'context_manifest_id': 'cm1',
                'prior_accepted_artifact_ids': [],
                'observation_ids': [],
            },
        },
        'CONTINUITY': {'observation_artifacts': []},
    }
    task_json = json.dumps(task, separators=(',', ':'))
    record = {
        'format': 'morpheus.director_input/v1',
        'input_digest': 'digest-recorded',
        'prompt_release': 'ms.director-semantics/2.0.0',
        'instruction': recorded_instruction,
        'task_json': task_json,
        'instruction_sha256': _sha(recorded_instruction),
        'task_sha256': _sha(task_json),
        'required_visual_artifact_ids': [],
        'attachments': [],
    }
    input_reference = {
        'artifact_id': 'in1', 'sha256': 's', 'media_type': 'application/json', 'durable_uri': 'supabase://x',
    }

    async def fake_prepare(**kwargs):
        assembled = AssembledDirector(
            instruction=live_instruction,
            task_json=record['task_json'],
            prompt_release=record['prompt_release'],
            instruction_sha256=_sha(live_instruction),
            task_sha256=record['task_sha256'],
        )
        return PreparedImageDirector(assembled, tuple(), 'digest-live', tuple())

    monkeypatch.setattr('pipeline.directing.media.prepare_image_director', fake_prepare)
    cloud = SimpleNamespace(read=AsyncMock(return_value=(
        SimpleNamespace(reference=lambda: input_reference, role='manifest', media_type='application/json'),
        json.dumps(record).encode(),
    )))
    restored = await restore_image_director(
        cloud=cloud, project_id='p', user_id='u', input_reference=input_reference, limits=_limits())
    assert restored.assembled.instruction == recorded_instruction
    assert restored.input_digest == 'digest-recorded'
    assert restored.record() == record


@pytest.mark.asyncio
async def test_restore_still_fails_when_required_visual_changes(monkeypatch):
    task = {'CONTINUITY': {'observation_artifacts': []}}
    task_json = json.dumps(task, separators=(',', ':'))
    record = {
        'format': 'morpheus.director_input/v1',
        'input_digest': 'd1',
        'prompt_release': 'ms.director-semantics/2.0.0',
        'instruction': 'A',
        'task_json': task_json,
        'instruction_sha256': _sha('A'),
        'task_sha256': _sha(task_json),
        'required_visual_artifact_ids': ['old'],
        'attachments': [],
    }
    input_reference = {
        'artifact_id': 'in1', 'sha256': 's', 'media_type': 'application/json', 'durable_uri': 'supabase://x',
    }

    async def fake_prepare(**kwargs):
        assembled = AssembledDirector(
            instruction='A', task_json=task_json, prompt_release=record['prompt_release'],
            instruction_sha256=_sha('A'), task_sha256=_sha(task_json))
        return PreparedImageDirector(assembled, tuple(), 'd1', ('new',))

    monkeypatch.setattr('pipeline.directing.media.prepare_image_director', fake_prepare)
    cloud = SimpleNamespace(read=AsyncMock(return_value=(
        SimpleNamespace(reference=lambda: input_reference, role='manifest', media_type='application/json'),
        json.dumps(record).encode(),
    )))
    with pytest.raises(DirectorInputError, match='Restored director input differs'):
        await restore_image_director(
            cloud=cloud, project_id='p', user_id='u', input_reference=input_reference, limits=_limits())
