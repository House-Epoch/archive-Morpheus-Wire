import pytest


@pytest.mark.asyncio
async def test_composition_preserves_story_atom_receipt(monkeypatch):
    from pipeline.directing import direction_content

    task = {
        'CALL': {'direction_content_contract': direction_content.POLICY,
                 'director_contract_version': '2.0.0'},
        'EXECUTION': {'direction_content': {'format': direction_content.POLICY}},
    }
    decision = {'status': 'ready', 'result': {'decision_summary': 'kept'}}
    composed = {
        'format': 'storyatom.composed_direction/v1',
        'policy': direction_content.POLICY,
        'prepared_sha256': 'prepared',
        'raw_response_sha256': 'raw',
        'decision_sha256': 'decision',
        'composed_pointers': ['/result/decision_summary'],
        'decision': {'status': 'ready', 'result': {'decision_summary': 'kept'}},
    }
    async def fake_contract_call(request):
        assert request['operation'] == 'compose_direction_content'
        return {'result': composed}

    monkeypatch.setattr(direction_content, 'contract_call', fake_contract_call)
    result = await direction_content.compose_content(task, decision)

    assert result == composed['decision']
    assert task['EXECUTION']['direction_content_receipt'] == {
        key: composed[key] for key in (
            'format', 'policy', 'prepared_sha256', 'raw_response_sha256',
            'decision_sha256', 'composed_pointers'
        )
    }
