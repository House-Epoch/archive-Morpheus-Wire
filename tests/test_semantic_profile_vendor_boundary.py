"""Installed vendor calls; no provider, cloud credential or import stubs."""
import json

import pytest

from pipeline.directing.sequential_contract import STORY_PROFILE, authoring_waves
from pipeline.storyatom.adapter import (
    stage1_waves_for_config, _checkpoint_stage1_config, SubprocessStoryAtomEngine, StoryAtomStageError,
)
from pipeline.storyatom.semantic_profile import saved_semantic_plan
from pipeline.storyatom.contracts import contract_call, HandoffContractError


def config(freedom='strict', expand=False):
    return {'storyProfile': STORY_PROFILE, 'semanticOutputContract': 'single_complete_output',
            'creativeFreedom': freedom, 'expandPrompt': expand}


@pytest.mark.parametrize('freedom,expand', [('strict', False), ('balanced', False), ('creative', False), ('creative', True)])
def test_installed_vendor_roster_conforms_to_consumer(freedom, expand):
    plan = saved_semantic_plan(config(freedom, expand), 'short-film')
    assert plan['graph_contract']['format'] == 'storyatom.graph/v2'
    assert 'viewer_agent' not in {row['agent'] for row in plan['calls']}
    assert tuple(plan['waves']) == authoring_waves(freedom=freedom, expand_prompt=expand)
    assert len(plan['calls']) == len({row['agent'] for row in plan['calls']})
    assert stage1_waves_for_config('short-film', config(freedom, expand)) == tuple(plan['waves'])


def test_legacy_wave_selection_stays_unchanged():
    assert saved_semantic_plan({}, 'short-film') is None
    assert '3.2' in stage1_waves_for_config('short-film', {'creativeFreedom': 'strict'})
    with pytest.raises(HandoffContractError):
        saved_semantic_plan({**config(), 'semanticOutputContract': None}, 'short-film')


@pytest.mark.parametrize('content', [None, '', '  \n'])
def test_missing_emit_never_falls_back_to_generic_mandate(tmp_path, monkeypatch, content):
    import shutil
    from pipeline.storyatom import semantic_profile
    # Use the real pinned roster and all its real prompts, then damage one
    # enabled emit in disposable code-asset fixtures. No paid dispatch occurs.
    plan = saved_semantic_plan(config(), 'short-film')
    original = semantic_profile.vendors_root() / 'story_atom' / 'agent_prompts'
    copied = tmp_path / 'story_atom' / 'agent_prompts'
    shutil.copytree(original, copied)
    emit = copied / 'agents' / plan['calls'][-1]['agent'] / '2_emit.md'
    if content is None:
        emit.unlink()
    else:
        emit.write_text(content, encoding='utf-8')
    monkeypatch.setattr(semantic_profile, 'vendors_root', lambda: tmp_path)
    with pytest.raises(HandoffContractError, match='2_emit.md is missing or empty'):
        saved_semantic_plan(config(), 'short-film')


def test_profile_is_forwarded_to_mechanical_intake_only(tmp_path, monkeypatch):
    engine = SubprocessStoryAtomEngine()
    calls = []
    monkeypatch.setattr(engine, '_invoke', lambda args, **kwargs: calls.append((args, kwargs)))
    engine.intake(sandbox_root=tmp_path, project_id='project', name='Project', files=[tmp_path/'source.txt'],
                  freedom='strict', scope='short-film', frame_budget=8, story_profile=STORY_PROFILE)
    assert calls[0][0][-2:] == ['--story-profile', STORY_PROFILE]


def test_hydrated_checkpoint_cannot_downgrade_or_change_output_contract(tmp_path):
    sandbox = tmp_path / 'project'
    sandbox.mkdir()
    status = {'project_id': 'project', 'creative_freedom': 'strict', 'scope': 'short-film',
              'expand_prompt': False, 'story_profile': STORY_PROFILE, 'output_contract': 'single_complete_output'}
    (sandbox/'status.json').write_text(json.dumps(status))
    assert _checkpoint_stage1_config(sandbox, config(), 'short-film')['storyProfile'] == STORY_PROFILE
    for changed in ({}, {**config(), 'semanticOutputContract': 'other'}):
        with pytest.raises(StoryAtomStageError, match='CHECKPOINT_POLICY_REPAIR'):
            _checkpoint_stage1_config(sandbox, changed, 'short-film')


@pytest.mark.asyncio
async def test_async_mechanical_boundary_exports_same_roster():
    response = await contract_call({'operation': 'semantic_profile', 'context': {
        'profile': STORY_PROFILE, 'freedom': 'creative', 'scope': 'short-film', 'expand_prompt': False}})
    assert '0.5' not in response['result']['waves']
    assert response['result']['waves'][-1] == '3.5'
