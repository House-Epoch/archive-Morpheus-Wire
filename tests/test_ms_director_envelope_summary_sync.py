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
