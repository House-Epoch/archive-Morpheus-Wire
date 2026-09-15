"""Pre-#845 visual owner catalogs remint under page-image transport."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.directing import intent_authoring as owner
from pipeline.directing.catalog_pdf import storyboard_catalog_layout
from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.prompts import DirectorInputError
from pipeline.export_archives import STORYBOARD_PANELS_PER_PAGE


def _limits():
    return DirectorMediaLimits(
        max_images=5, max_image_bytes=1_000_000, max_total_bytes=4_000_000, max_pixels=1_000_000)


def _panel(index: int) -> dict:
    return {
        'panel_id': f'panel_{index}',
        'artifact_id': f'plate_{index}',
        'artifact_reference': {'artifact_id': f'plate_{index}'},
        'entity_ids': [f'ent_{index}'],
        'variant_ids': [f'var_{index}'],
        'roles': ['identity'],
        'logical_paths': [f'cast/{index}.png'],
    }


def _catalog(*, panels: int = 3, with_page_images: bool = True) -> dict:
    rows = [_panel(index) for index in range(1, panels + 1)]
    expected_pages = (panels + STORYBOARD_PANELS_PER_PAGE - 1) // STORYBOARD_PANELS_PER_PAGE
    delivery = {
        'format': 'ms.visual_owner_catalog/v1',
        'document': {'artifact_id': 'pdf'},
        'layout': storyboard_catalog_layout(),
        'panel_order': [row['panel_id'] for row in rows],
        'panels': rows,
        'catalog_reference': {'artifact_id': 'draft'},
        'guidance': 'survey',
    }
    if with_page_images:
        delivery['page_images'] = [
            {'page': index, 'reference': {'artifact_id': f'page_{index}'}}
            for index in range(1, expected_pages + 1)
        ]
    return delivery


def _owner_input(catalog) -> dict:
    runtime_context = {
        'project_id': 'test-project',
        'phase': 'visuals',
        'visual_catalog': catalog,
        'catalog_draft_reference': {'artifact_id': 'draft'},
    }
    task = {
        'CALL': {'agent_role': 'story_owner'},
        'PROJECT': {'project_id': 'test-project'},
        'OWNER_REQUEST': {
            'phase': 'visuals',
            'task': {'runtime_context': runtime_context},
        },
        'MEDIA': {'artifacts': []},
    }
    return {
        'format': 'morpheus.owner_input/v1',
        'task_json': json.dumps(task, sort_keys=True, separators=(',', ':')),
        'instruction': 'VISUAL OWNER',
        'instruction_sha256': 'a' * 64,
        'task_sha256': 'b' * 64,
        'prompt_release': 'storyatom.production_authoring/v1',
        'input_digest': 'digest',
        'required_visual_artifact_ids': [],
        'attachments': [],
    }


@pytest.mark.parametrize('catalog,expected', [
    (None, True),
    (_catalog(with_page_images=True), True),
    (_catalog(with_page_images=False), False),
    ({'format': 'ms.visual_owner_catalog/v1', 'panels': [_panel(1)], 'page_images': []}, False),
    ('not-a-dict', False),
])
def test_visual_catalog_page_image_transport_gate(catalog, expected):
    assert owner._visual_catalog_satisfies_page_image_transport(catalog) is expected


@pytest.mark.asyncio
async def test_probe_reads_recorded_owner_visual_catalog_without_restore():
    attempt_id = str(uuid4())
    paid_request = {'input_reference': {'artifact_id': 'owner-input'}, 'format': 'morpheus.paid_story_owner/v1'}
    owner_input = _owner_input(_catalog(with_page_images=False))
    runtime = SimpleNamespace(
        context={'run_id': 'run'},
        client=SimpleNamespace(select_rows=AsyncMock(return_value=[{'id': attempt_id, 'input_manifest': {'artifact_id': 'paid'}}])),
        read=AsyncMock(side_effect=[paid_request, owner_input]),
    )
    assert await owner._recorded_visuals_catalog_satisfies_page_images(runtime, attempt_id) is False
    owner_input_ok = _owner_input(_catalog(with_page_images=True))
    runtime.read = AsyncMock(side_effect=[paid_request, owner_input_ok])
    assert await owner._recorded_visuals_catalog_satisfies_page_images(runtime, attempt_id) is True


@pytest.mark.asyncio
async def test_existing_visuals_attempt_without_page_images_remints_stable_target(monkeypatch):
    """Old authoring_visuals reopen must mint authoring_visuals_catalog_pages_v1."""
    attempt_targets = []
    exists_calls = []
    catalog_builds = []

    async def fake_bootstrap(runtime):
        return None

    class FakePaid:
        def __init__(self, *args, **kwargs):
            self.reserve = AsyncMock()
            self.execute = AsyncMock(return_value={'status': 'awaiting_same_response'})

    paid_holder = {}

    def paid_factory(*args, **kwargs):
        paid_holder['owner'] = FakePaid()
        return paid_holder['owner']

    async def fake_attempt_id(target, purpose, revision):
        attempt_targets.append(target)
        return 'attempt-' + target

    async def fake_exists(attempt_id):
        exists_calls.append(attempt_id)
        # Original authoring_visuals exists; remint target is fresh.
        return attempt_id == 'attempt-authoring_visuals'

    async def fake_build(runtime):
        catalog_builds.append(True)
        return _catalog(with_page_images=True)

    runtime = SimpleNamespace(
        context={
            'refs': {
                'source': {'artifact_id': 'src'}, 'graph': {'artifact_id': 'graph'},
                'catalog_draft': {'artifact_id': 'draft'},
            },
            'revision_stamp': {
                'board_revision': 'b1', 'coverage_revision': 'c1',
                'capability_revision': 'cap', 'budget_revision': 'bud',
                'tariff_revision': 'tar',
            },
            'plan': {'format': 'ms.spend_authorization/v1', 'scene_allocations': []},
            'run_id': 'run', 'usage_job_id': 'usage-job',
        },
        identity={'project_id': 'test-project', 'user_id': 'user', 'run_id': 'run'},
        fence={'job_id': 'job'},
        client=SimpleNamespace(select_rows=AsyncMock(return_value=[{
            'id': 'attempt-authoring_visuals',
            'input_manifest': {'artifact_id': 'paid'},
        }])),
        directors={'frames': SimpleNamespace(transport=object())},
        limits=SimpleNamespace(images=_limits()),
        _attempt_exists=fake_exists,
        id=lambda *args: 'assigned',
        attempt_id=fake_attempt_id,
        read=AsyncMock(side_effect=[
            {'input_reference': {'artifact_id': 'owner-input'}},  # paid request
            _owner_input(_catalog(with_page_images=False)),  # recorded owner input
            {'nodes': [{'scope': 'full-feature'}]},  # graph on fresh mint
        ]),
        put=AsyncMock(return_value={'artifact_id': 'owner-input-new'}),
        cloud=object(),
        config={'videos': [], 'capability_revision': 'cap', 'tariff_revision': 'tar'},
        reasoning_reservation_options=lambda *args, **kwargs: {},
    )

    monkeypatch.setattr(owner, '_bootstrap_source', fake_bootstrap)
    monkeypatch.setattr(owner, 'PaidStoryOwner', paid_factory)
    monkeypatch.setattr(owner, 'prepare_story_owner', AsyncMock(return_value=SimpleNamespace(
        record=lambda: {'format': 'test-owner-input', 'instruction': 'FRESH'})))
    monkeypatch.setattr(owner, '_finish_owner', AsyncMock(return_value={'status': 'awaiting_provider'}))
    monkeypatch.setattr('pipeline.directing.visual_preparation.prepare_visual_catalog', AsyncMock())
    monkeypatch.setattr('pipeline.directing.visual_preparation.consume_visual_review', AsyncMock(return_value=None))
    monkeypatch.setattr('pipeline.directing.visual_preparation.build_visual_owner_catalog', fake_build)
    monkeypatch.setattr('pipeline.directing.visual_capacity.frozen_renderer_constraints',
                        AsyncMock(return_value={'executor_reference': {'artifact_id': 'exec'}}))
    monkeypatch.setattr('pipeline.storyatom.budget_plan_adapter.story_atom_budget_plan',
                        lambda plan: {'scene_allocations': []})
    monkeypatch.setattr('pipeline.directing.executor_config.director_route',
                        lambda config: SimpleNamespace(max_output_tokens=8192, stream=True))

    result = await owner.prepare_claimed_production(runtime)
    assert result == {'status': 'awaiting_provider'}
    assert attempt_targets == ['authoring_visuals', 'authoring_visuals_catalog_pages_v1']
    assert exists_calls == ['attempt-authoring_visuals', 'attempt-authoring_visuals_catalog_pages_v1']
    assert catalog_builds == [True]
    reserved = paid_holder['owner'].reserve.await_args.kwargs
    assert reserved['repair'] is True
    assert reserved['purpose'] == 'contract_repair'
    paid_holder['owner'].execute.assert_awaited_once()
    # Fresh path must not reopen the original attempt id.
    assert paid_holder['owner'].execute.await_args.kwargs['attempt_id'] == (
        'attempt-authoring_visuals_catalog_pages_v1')


@pytest.mark.asyncio
async def test_existing_visuals_attempt_with_page_images_keeps_recorded(monkeypatch):
    """Valid page_images catalog still restores via #822 keep-recorded reopen."""
    attempt_targets = []

    async def fake_bootstrap(runtime):
        return None

    class FakePaid:
        def __init__(self, *args, **kwargs):
            self.reserve = AsyncMock()
            self.execute = AsyncMock(return_value={'status': 'awaiting_same_response'})

    paid_holder = {}

    def paid_factory(*args, **kwargs):
        paid_holder['owner'] = FakePaid()
        return paid_holder['owner']

    async def fake_attempt_id(target, purpose, revision):
        attempt_targets.append(target)
        return 'attempt-' + target

    runtime = SimpleNamespace(
        context={
            'refs': {'source': {'artifact_id': 'src'}, 'graph': {'artifact_id': 'graph'},
                     'catalog_draft': {'artifact_id': 'draft'}},
            'revision_stamp': {'board_revision': 'b1', 'coverage_revision': 'c1',
                               'capability_revision': 'cap', 'budget_revision': 'bud',
                               'tariff_revision': 'tar'},
            'plan': {},
            'run_id': 'run', 'usage_job_id': 'usage-job',
        },
        identity={'project_id': 'test-project', 'user_id': 'user', 'run_id': 'run'},
        fence={'job_id': 'job'},
        client=SimpleNamespace(select_rows=AsyncMock(return_value=[{
            'id': 'attempt-authoring_visuals',
            'input_manifest': {'artifact_id': 'paid'},
        }])),
        directors={'frames': SimpleNamespace(transport=object())},
        limits=SimpleNamespace(images=_limits()),
        _attempt_exists=AsyncMock(return_value=True),
        id=lambda *args: 'assigned',
        attempt_id=fake_attempt_id,
        read=AsyncMock(side_effect=[
            {'input_reference': {'artifact_id': 'owner-input'}},
            _owner_input(_catalog(with_page_images=True)),
        ]),
        put=AsyncMock(),
        cloud=object(),
        config={},
    )

    monkeypatch.setattr(owner, '_bootstrap_source', fake_bootstrap)
    monkeypatch.setattr(owner, 'PaidStoryOwner', paid_factory)
    finish = AsyncMock(return_value={'status': 'awaiting_provider'})
    monkeypatch.setattr(owner, '_finish_owner', finish)
    monkeypatch.setattr('pipeline.directing.visual_preparation.prepare_visual_catalog', AsyncMock())
    monkeypatch.setattr('pipeline.directing.visual_preparation.consume_visual_review', AsyncMock(return_value=None))
    build = AsyncMock()
    monkeypatch.setattr('pipeline.directing.visual_preparation.build_visual_owner_catalog', build)

    result = await owner.prepare_claimed_production(runtime)
    assert result == {'status': 'awaiting_provider'}
    assert attempt_targets == ['authoring_visuals']
    paid_holder['owner'].execute.assert_awaited_once_with(
        **runtime.identity, **runtime.fence, attempt_id='attempt-authoring_visuals')
    paid_holder['owner'].reserve.assert_not_awaited()
    build.assert_not_awaited()
    finish.assert_awaited_once()


@pytest.mark.asyncio
async def test_visual_catalog_pages_remint_does_not_touch_clip_or_coverage(monkeypatch):
    """Remint flag is visuals-only; clip/coverage keep their own repair paths."""
    runtime = SimpleNamespace(
        context={
            'refs': {
                'source': {'artifact_id': 'src'}, 'graph': {'artifact_id': 'graph'},
                'catalog': {'artifact_id': 'catalog'}, 'looks': {},
                'visual_bible': {'artifact_id': 'bible'},
                'coverage': {'artifact_id': 'coverage'},
            },
            'revision_stamp': {'board_revision': 'b1', 'coverage_revision': 'c1',
                               'capability_revision': 'cap', 'budget_revision': 'bud',
                               'tariff_revision': 'tar'},
            'plan': {},
            'run_id': 'run',
        },
        identity={'project_id': 'p', 'user_id': 'u', 'run_id': 'run'},
        fence={},
        client=object(),
        directors={'frames': SimpleNamespace(transport=object())},
        limits=SimpleNamespace(images=_limits()),
        _attempt_exists=AsyncMock(return_value=False),
        attempt_id=AsyncMock(return_value='x'),
        id=lambda *a: 'id',
        read=AsyncMock(return_value={'nodes': [{'scope': 'full-feature'}]}),
    )
    monkeypatch.setattr(owner, '_bootstrap_source', AsyncMock())
    with pytest.raises(DirectorInputError, match='visuals preparation'):
        await owner.prepare_claimed_production(runtime, visual_catalog_pages_remint={
            'original_attempt_id': 'old',
            'reason': 'test',
        })
