import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.directing import decision as decision_module
from pipeline.directing.prompts import LEGACY_RELEASE


@pytest.mark.asyncio
async def test_image_envelope_summary_syncs_before_contract(monkeypatch):
    """Envelope decision_summary is authoritative when the model rewrites result."""
    task = {
        'CALL': {
            'agent_role': 'image_director',
            'prompt_release': LEGACY_RELEASE,
            'decision_id': 'decision_1',
            'reference_binding_ids': [],
            'context_manifest': {'context_manifest_id': 'ctx'},
            'execution_mode': 'evaluation',
        },
        'TARGET_FRAME': {
            'intent': {'frame_id': 'frame_1'},
            'pinned_references': None,
        },
    }
    prepared = SimpleNamespace(
        assembled=SimpleNamespace(task_json=json.dumps(task), prompt_release=LEGACY_RELEASE),
        attachments=[],
    )
    prepared.transport_attachments = lambda: prepared.attachments
    envelope = {
        'agent_role': 'image_director',
        'status': 'ready',
        'decision_summary': 'Authoritative envelope summary.',
        'missing_ids': [],
        'errors': [],
        'result': {
            'decision_summary': 'Nested rewrite that would STALE_CONTEXT.',
            'references': [],
            'observed_artifact_ids': [],
            'base_artifact_id': None,
            'operation': 'generate',
        },
    }
    contract = AsyncMock(return_value={'ok': True})
    monkeypatch.setattr(decision_module, 'contract_call', contract)
    result = await decision_module.validate_image_direction(prepared, envelope)
    assert result['decision_summary'] == 'Authoritative envelope summary.'
    sent = contract.call_args.args[0]['envelope']
    assert sent['result']['decision_summary'] == 'Authoritative envelope summary.'


@pytest.mark.asyncio
async def test_image_locked_shot_fields_sync_before_contract(monkeypatch):
    """Locked base_shot fields stay intent-authored when the model paraphrases them."""
    task = {
        'CALL': {
            'agent_role': 'image_director',
            'prompt_release': LEGACY_RELEASE,
            'decision_id': 'decision_1',
            'reference_binding_ids': [],
            'context_manifest': {'context_manifest_id': 'ctx'},
            'execution_mode': 'evaluation',
        },
        'TARGET_FRAME': {
            'intent': {
                'frame_id': 'frame_1',
                'allowed_changes': ['shot_size', 'angle'],
                'base_shot': {
                    'action': 'Exact locked action from intent.',
                    'shot_size': 'medium',
                    'angle': 'eye_level',
                },
                'locks': [{'pointer': '/base_shot/action', 'reason': 'source chronology'}],
            },
            'pinned_references': None,
        },
    }
    prepared = SimpleNamespace(
        assembled=SimpleNamespace(task_json=json.dumps(task), prompt_release=LEGACY_RELEASE),
        attachments=[],
    )
    prepared.transport_attachments = lambda: prepared.attachments
    envelope = {
        'agent_role': 'image_director',
        'status': 'ready',
        'decision_summary': 'Summary.',
        'missing_ids': [],
        'errors': [],
        'result': {
            'decision_summary': 'Summary.',
            'references': [],
            'observed_artifact_ids': [],
            'base_artifact_id': None,
            'operation': 'generate',
            'shot': {
                'action': 'Paraphrased locked action with drift.',
                'shot_size': 'wide',
                'angle': 'low',
            },
        },
    }
    contract = AsyncMock(return_value={'ok': True})
    monkeypatch.setattr(decision_module, 'contract_call', contract)
    result = await decision_module.validate_image_direction(prepared, envelope)
    assert result['shot']['action'] == 'Exact locked action from intent.'
    # allowed fields keep the model choice
    assert result['shot']['shot_size'] == 'wide'
    assert result['shot']['angle'] == 'low'


@pytest.mark.asyncio
async def test_validate_image_direction_does_not_invent_prior_inspection(monkeypatch):
    """Contract validation sees reported inspection unchanged; no fabricated IDs."""
    prior_a = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
    prior_b = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'
    seen = 'cccccccc-cccc-cccc-cccc-cccccccccccc'
    task = {
        'CALL': {
            'agent_role': 'image_director',
            'prompt_release': LEGACY_RELEASE,
            'decision_id': 'decision_1',
            'reference_binding_ids': [],
            'context_manifest': {
                'context_manifest_id': 'ctx',
                'prior_accepted_artifact_ids': [prior_a, prior_b],
            },
            'execution_mode': 'evaluation',
        },
        'TARGET_FRAME': {
            'intent': {'frame_id': 'frame_1'},
            'pinned_references': None,
        },
    }
    prepared = SimpleNamespace(
        assembled=SimpleNamespace(task_json=json.dumps(task), prompt_release=LEGACY_RELEASE),
        attachments=[
            SimpleNamespace(artifact=SimpleNamespace(artifact_id=aid), allowed_reference_roles=(), source_ids=())
            for aid in (prior_a, prior_b, seen)
        ],
    )
    prepared.transport_attachments = lambda: prepared.attachments
    envelope = {
        'agent_role': 'image_director',
        'status': 'ready',
        'decision_summary': 'Summary.',
        'missing_ids': [],
        'errors': [],
        'result': {
            'decision_summary': 'Summary.',
            'references': [],
            'observed_artifact_ids': [seen],
            'base_artifact_id': None,
            'operation': 'generate',
        },
    }
    contract = AsyncMock(return_value={'ok': True})
    monkeypatch.setattr(decision_module, 'contract_call', contract)
    result = await decision_module.validate_image_direction(prepared, envelope)
    assert result['observed_artifact_ids'] == [seen]
    sent = contract.call_args.args[0]['envelope']
    assert sent['result']['observed_artifact_ids'] == [seen]
