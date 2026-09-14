"""Reserved story-owner inputs survive Story Atom prompt-markdown releases."""
from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing.intent_authoring import PreparedStoryOwner, restore_story_owner
from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.prompts import AssembledDirector, DirectorInputError


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _limits():
    return DirectorMediaLimits(
        max_images=5, max_image_bytes=1_000_000, max_total_bytes=4_000_000, max_pixels=1_000_000)


def _owner_record(*, instruction: str, runtime_phase: str = 'clip_performance'):
    owner_request = {
        'format': 'storyatom.clip_authoring/v1',
        'phase': runtime_phase,
        'request_id': 'owner_1',
        'owner': 'video_performance_agent',
        'instruction': instruction,
        'response_schema': {'type': 'object'},
        'request_sha256': _sha(instruction),
        'task': {
            'runtime_context': {
                'project_id': 'p',
                'phase': runtime_phase,
                'source_reference': {'artifact_id': 'src'},
                'graph_reference': {'artifact_id': 'graph'},
            },
            'context_manifest': {'loaded_ids': ['chr_1']},
        },
    }
    task = {
        'CALL': {
            'agent_role': 'story_owner',
            'prompt_release': 'storyatom.production_authoring/v1',
            'context_manifest': owner_request['task']['context_manifest'],
            'execution_mode': 'production',
        },
        'PROJECT': {'project_id': 'p'},
        'OWNER_REQUEST': owner_request,
        'MEDIA': {'artifacts': []},
    }
    task_json = json.dumps(task, sort_keys=True, separators=(',', ':'))
    assembled_instruction = instruction + '\n\n' + json.dumps({'type': 'object'}, separators=(',', ':'))
    return {
        'format': 'morpheus.owner_input/v1',
        'input_digest': 'digest-recorded',
        'prompt_release': 'storyatom.production_authoring/v1',
        'instruction': assembled_instruction,
        'task_json': task_json,
        'instruction_sha256': _sha(assembled_instruction),
        'task_sha256': _sha(task_json),
        'required_visual_artifact_ids': [],
        'attachments': [],
    }


@pytest.mark.asyncio
async def test_owner_restore_keeps_recorded_instruction_when_sa_prompt_drifts(monkeypatch):
    recorded = _owner_record(instruction='RECORDED CLIP AUTHORING PROMPT')
    live_instruction = 'LIVE CLIP AUTHORING PROMPT AFTER SA PIN'
    input_reference = {
        'artifact_id': 'in1', 'sha256': 's', 'media_type': 'application/json', 'durable_uri': 'supabase://x',
    }

    async def fake_prepare(**kwargs):
        live = _owner_record(instruction=live_instruction)
        assembled = AssembledDirector(
            instruction=live['instruction'], task_json=live['task_json'],
            prompt_release=live['prompt_release'], instruction_sha256=live['instruction_sha256'],
            task_sha256=live['task_sha256'])
        return PreparedStoryOwner(assembled, tuple(), 'digest-live', tuple())

    monkeypatch.setattr('pipeline.directing.intent_authoring.prepare_story_owner', fake_prepare)
    cloud = SimpleNamespace(read=AsyncMock(return_value=(
        SimpleNamespace(reference=lambda: input_reference, role='manifest', media_type='application/json'),
        json.dumps(recorded).encode(),
    )))
    restored = await restore_story_owner(
        cloud=cloud, project_id='p', user_id='u', input_reference=input_reference, limits=_limits())
    assert restored.assembled.instruction == recorded['instruction']
    assert restored.assembled.task_json == recorded['task_json']
    assert restored.input_digest == 'digest-recorded'
    assert restored.record() == recorded


@pytest.mark.asyncio
async def test_owner_restore_still_fails_when_runtime_phase_changes(monkeypatch):
    recorded = _owner_record(instruction='SAME', runtime_phase='clip_performance')
    input_reference = {
        'artifact_id': 'in1', 'sha256': 's', 'media_type': 'application/json', 'durable_uri': 'supabase://x',
    }

    async def fake_prepare(**kwargs):
        live = _owner_record(instruction='SAME', runtime_phase='clip_planning')
        assembled = AssembledDirector(
            instruction=live['instruction'], task_json=live['task_json'],
            prompt_release=live['prompt_release'], instruction_sha256=live['instruction_sha256'],
            task_sha256=live['task_sha256'])
        return PreparedStoryOwner(assembled, tuple(), live['input_digest'], tuple())

    monkeypatch.setattr('pipeline.directing.intent_authoring.prepare_story_owner', fake_prepare)
    cloud = SimpleNamespace(read=AsyncMock(return_value=(
        SimpleNamespace(reference=lambda: input_reference, role='manifest', media_type='application/json'),
        json.dumps(recorded).encode(),
    )))
    with pytest.raises(DirectorInputError, match='Restored owner context changed'):
        await restore_story_owner(
            cloud=cloud, project_id='p', user_id='u', input_reference=input_reference, limits=_limits())
