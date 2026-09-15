"""Exact SDK/cloud prerequisites and worker binding; no paid requests."""
from copy import deepcopy
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.production.runs import (
    ProductionRunError,
    ProductionRuns,
    canonical,
    load_claimed_run,
    stage_grant_matches,
)
from pipeline.production.spend_envelope import build_spend_authorization, scene_ids_from_authorization
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_media import fixture


@pytest.mark.parametrize('field,bad', [('production_run_id', 'old-run'), ('budget_revision', 'old-budget'), ('mode', 'legacy')])
def test_stage_permission_does_not_cross_run_or_budget(field, bad):
    expected = {'project_id': 'project', 'user_id': 'owner', 'stage': 'frames', 'authoring_revision': 'story',
        'run_id': 'run', 'budget_revision': 'budget'}
    grant = {'project_id': 'project', 'actor_id': 'owner', 'stage': 'frames', 'status': 'authorized',
        'authoring_revision': 'story', 'metadata': {'mode': 'ms.director', 'production_run_id': 'run', 'budget_revision': 'budget'}}
    assert stage_grant_matches(grant, **expected)
    grant['metadata'][field] = bad
    assert not stage_grant_matches(grant, **expected)


class RunsDouble(StorageDouble):
    def __init__(self):
        super().__init__()
        self.run = None
        self.cleanup = []
        budget = fixture('budget')
        self.plan = build_spend_authorization(
            budget_revision=budget['budget_revision'], tariff_revision=budget['tariff_revision'],
            scene_ids=scene_ids_from_authorization(budget),
            authorized_micro_usd=budget['authorized_micro_usd'])
        self.rpc = AsyncMock(side_effect=self.call)

    async def select_rows(self, table, *, filters, columns=None):
        if table == 'morpheuswire_production_runs':
            return [deepcopy(self.run)] if self.run else []
        if table == 'morpheuswire_production_budgets':
            return [{'plan': self.plan, 'revision_stamp': self.run['context']['revision_stamp']}]
        if table == 'morpheuswire_usage_jobs':
            return [{'id': filters['id'][3:]}]
        if table == 'morpheuswire_pipeline_jobs':
            return deepcopy(self.cleanup)
        return await super().select_rows(table, filters=filters, columns=columns)

    async def call(self, name, args):
        if name == 'morpheuswire_create_automatic_run':
            import json
            context = json.loads(args['p_context_canonical'])
            self.run = {'run_id': args['p_run_id'], 'context': context, 'project_id': 'test-project',
                'context_reference': args['p_context_reference'], 'version': 1,
                'status': 'pending_preparation' if context['prerequisites'] else 'ready'}
            return deepcopy(self.run)
        if name == 'morpheuswire_create_production_run':
            self.run = {'run_id': args['p_run_id'], 'context': args['p_context'], 'project_id': 'test-project',
                'context_reference': args['p_context_reference'], 'version': 1,
                'status': 'pending_preparation' if args['p_context']['prerequisites'] else 'ready'}
            return deepcopy(self.run)
        if name == 'morpheuswire_attach_production_context':
            self.run.update(context=args['p_context'], context_reference=args['p_context_reference'],
                version=self.run['version'] + 1, status='pending_preparation' if args['p_context']['prerequisites'] else 'ready')
            return deepcopy(self.run)
        return {'valid': True}


async def setup(monkeypatch=None):
    from pipeline.production import automatic_policy
    automatic_policy.cloud_dispatch_revision = lambda: 'testworkerrev'
    db = RunsDouble()
    runs = ProductionRuns(db)
    stamp = fixture('context')['revision']
    stamp['budget_revision'] = db.plan['budget_revision']
    row = await runs.create(project_id='test-project', user_id=db.user, run_id=str(uuid4()),
        authoring_revision='authoring-v1', plan=db.plan, revision_stamp=stamp,
        review_policy='automatic_clear')
    return db, runs, row


@pytest.mark.asyncio
@pytest.mark.parametrize('job_key', ['frame_generation', 'video_generation'])
async def test_media_dispatch_requires_current_director_run(job_key):
    runs = ProductionRuns(AsyncMock())
    runs.current = AsyncMock(return_value=None)
    with pytest.raises(ProductionRunError, match='director_binding_required'):
        await runs.dispatch(
            project_id='test-project', user_id=str(uuid4()), job_key=job_key,
            authoring_revision='authoring-v1')


@pytest.mark.asyncio
@pytest.mark.parametrize('policy', ['automatic_clear'])
@pytest.mark.parametrize('original_build', [None, 'a' * 12])
@pytest.mark.parametrize('semantics', [None, 'storyatom.director_semantics/v2'])
async def test_creation_replay_keeps_original_web_build_and_authorization(monkeypatch, policy, original_build, semantics):
    import json

    class ReplayRuns(RunsDouble):
        async def call(self, name, args):
            if name in {'morpheuswire_create_automatic_run', 'morpheuswire_create_production_run'}:
                context = (json.loads(args['p_context_canonical']) if name.endswith('automatic_run')
                           else args['p_context'])
                if self.run:
                    if (context != self.run['context'] or args['p_context_reference'] != self.run['context_reference']
                            or args['p_plan'] != self.plan):
                        raise ValueError('production_run_identity_conflict')
                    return deepcopy(self.run)
                self.run = {'run_id': args['p_run_id'], 'project_id': args['p_project_id'],
                    'context': context, 'context_reference': args['p_context_reference'], 'version': 1}
                return deepcopy(self.run)
            return await super().call(name, args)

    monkeypatch.setattr('pipeline.production.automatic_policy.cloud_dispatch_revision', lambda: 'b' * 12)
    db = ReplayRuns()
    stamp = fixture('context')['revision']
    stamp['budget_revision'] = db.plan['budget_revision']
    inputs = dict(project_id='test-project', user_id=db.user, run_id=str(uuid4()),
        authoring_revision='authoring-v1', plan=db.plan, revision_stamp=stamp, review_policy=policy,
        director_contract_version=semantics)
    first = await ProductionRuns(db).create(**inputs, web_build_revision=original_build)
    # A new process hydrates cloud authority; deployment B cannot relabel A or
    # fill an unknown historical build. Original RPC identity checks still run.
    replay = await ProductionRuns(db).create(**inputs, web_build_revision='b' * 12)
    assert replay == first
    assert replay['context'].get('web_build_revision') == original_build
    with pytest.raises(ValueError, match='production_run_identity_conflict'):
        await ProductionRuns(db).create(**(inputs | {'authoring_revision': 'changed'}), web_build_revision='b' * 12)


@pytest.mark.asyncio
async def test_budget_is_authorized_without_claiming_missing_owner_outputs_exist():
    db, runs, row = await setup()
    assert row['status'] == 'pending_preparation'
    assert row['context']['refs'] == {}
    assert row['context']['prerequisites'] == ['coverage', 'catalog', 'looks', 'executor_config', 'authoring_authorization']
    queued = await runs.dispatch(project_id='test-project', user_id=db.user, run_id=row['run_id'],
        job_key='production_prepare', authoring_revision='authoring-v1')
    assert queued['operation'] == 'prepare'
    with pytest.raises(ProductionRunError, match='prerequisites'):
        await runs.dispatch(project_id='test-project', user_id=db.user, job_key='frame_generation', authoring_revision='authoring-v1')
    with pytest.raises(ProductionRunError, match='Authored revision changed'):
        await runs.dispatch(project_id='test-project', user_id=db.user, job_key='production_prepare', authoring_revision='authoring-v2')
    db.cleanup = [{'id': 'unpaid-stop-cleanup'}]
    with pytest.raises(ProductionRunError, match='still being reconciled'):
        await runs.dispatch(project_id='test-project', user_id=db.user,
            job_key='production_prepare', authoring_revision='authoring-v1')


@pytest.mark.asyncio
async def test_typed_cloud_outputs_add_prerequisites_without_guessing_missing_looks():
    db, runs, row = await setup()
    coverage = fixture('coverage-plan')
    coverage['budget_revision'] = row['context']['revision_stamp']['budget_revision']
    async def put(value, role):
        return (await runs.cloud.put(project_id='test-project', user_id=db.user,
            content=canonical(value), role=role, media_type='application/json')).reference()
    coverage_ref = await put(coverage, 'intent')
    updated = await runs.attach(project_id='test-project', user_id=db.user, run_id=row['run_id'],
        expected_version=1, refs={'coverage': coverage_ref})
    assert 'look:scene_01' in updated['context']['prerequisites']
    assert 'coverage' not in updated['context']['prerequisites']
    with pytest.raises(ProductionRunError, match='context changed'):
        await runs.attach(project_id='test-project', user_id=db.user, run_id=row['run_id'], expected_version=1, refs={})
    look = fixture('look-snapshot')
    look['scene_id'] = 'other-scene'
    ref = await put(look, 'look')
    with pytest.raises(ProductionRunError, match='scene/revision'):
        await runs.attach(project_id='test-project', user_id=db.user, run_id=row['run_id'],
            expected_version=2, refs={'looks': {'scene_01': ref}})


@pytest.mark.asyncio
async def test_claim_rehydrates_storage_then_checks_database_fence_and_usage_identity():
    db, runs, _row = await setup()
    binding = await runs.dispatch(project_id='test-project', user_id=db.user,
        job_key='production_prepare', authoring_revision='authoring-v1')
    binding.update(authoring_revision='authoring-v1', job_id=str(uuid4()), fence_token=str(uuid4()),
        fence_version=1, usage_job_id=str(uuid4()))
    restored = await load_claimed_run(db, project_id='test-project', user_id=db.user, binding=binding)
    assert restored['refs'] == {} and restored['usage_job_id'] == binding['usage_job_id']
    assert any(call.args[0] == 'morpheuswire_validate_production_claim' for call in db.rpc.await_args_list)
    db.corrupt = True
    with pytest.raises(RuntimeError, match='checksum'):
        await load_claimed_run(db, project_id='test-project', user_id=db.user, binding=binding)


@pytest.mark.asyncio
async def test_claim_cannot_reuse_changed_context_or_malformed_usage_id():
    db, runs, _row = await setup()
    binding = await runs.dispatch(project_id='test-project', user_id=db.user,
        job_key='production_prepare', authoring_revision='authoring-v1')
    binding.update(authoring_revision='authoring-v1', job_id=str(uuid4()), fence_token=str(uuid4()),
        fence_version=1, usage_job_id='')
    with pytest.raises(ValueError):
        await load_claimed_run(db, project_id='test-project', user_id=db.user, binding=binding)
    binding['context_version'] = 2
    with pytest.raises(ProductionRunError, match='after enqueue'):
        await load_claimed_run(db, project_id='test-project', user_id=db.user, binding=binding)


@pytest.mark.asyncio
async def test_claim_preserves_consent_stamp_while_only_board_revision_advances(monkeypatch):
    db, runs, row = await setup()
    binding = await runs.dispatch(project_id='test-project', user_id=db.user,
        job_key='production_prepare', authoring_revision='authoring-v1')
    binding.update(authoring_revision='authoring-v1', job_id=str(uuid4()), fence_token=str(uuid4()),
        fence_version=1, usage_job_id=str(uuid4()))
    authorized = deepcopy(row['context']['revision_stamp'])
    current = {**authorized, 'board_revision': 'accepted-board-v2'}
    original_select = db.select_rows
    async def select(table, *, filters, columns=None):
        if table == 'morpheuswire_production_budgets':
            return [{'plan': db.plan, 'revision_stamp': deepcopy(current)}]
        return await original_select(table, filters=filters, columns=columns)
    monkeypatch.setattr(db, 'select_rows', select)
    restored = await load_claimed_run(db, project_id='test-project', user_id=db.user, binding=binding)
    assert restored['authorized_revision_stamp'] == authorized
    assert restored['revision_stamp'] == current
    current['story_revision'] = 'unauthorized-story'
    with pytest.raises(ProductionRunError, match='reapproval required'):
        await load_claimed_run(db, project_id='test-project', user_id=db.user, binding=binding)


@pytest.mark.asyncio
async def test_wrong_owner_and_budget_revision_fail_before_run_creation():
    db, runs, row = await setup()
    db.rpc.reset_mock()
    with pytest.raises(PermissionError):
        await runs.create(project_id='test-project', user_id=str(uuid4()), run_id=str(uuid4()),
            authoring_revision='v1', plan=db.plan, revision_stamp=row['context']['revision_stamp'], review_policy='automatic_clear')
    stamp = {**row['context']['revision_stamp'], 'budget_revision': 'different'}
    with pytest.raises(ProductionRunError, match='Budget revision'):
        await runs.create(project_id='test-project', user_id=db.user, run_id=str(uuid4()),
            authoring_revision='v1', plan=db.plan, revision_stamp=stamp, review_policy='automatic_clear')
    db.rpc.assert_not_awaited()


@pytest.mark.asyncio
async def test_replacement_claim_recovers_only_immutable_cloud_preparation_additions():
    db, runs, row = await setup()
    binding = await runs.dispatch(project_id='test-project', user_id=db.user,
        job_key='production_prepare', authoring_revision='authoring-v1')
    binding.update(authoring_revision='authoring-v1', job_id=str(uuid4()), fence_token=str(uuid4()),
        fence_version=2, usage_job_id=str(uuid4()))
    artifact = await runs.cloud.put(project_id='test-project', user_id=db.user,
        content=canonical({'canonical_source': 'Unchanged input'}), role='source', media_type='application/json')
    added = await runs.attach(project_id='test-project', user_id=db.user, run_id=row['run_id'],
        expected_version=1, refs={'source': artifact.reference()})
    recovered = await load_claimed_run(db, project_id='test-project', user_id=db.user, binding=binding)
    assert recovered['context_reference'] == added['context_reference'] and recovered['context_version'] == 2
    assert recovered['usage_job_id'] == binding['usage_job_id']
    changed = {**added['context'], 'review_policy': 'human_every_frame'}
    replacement = await runs.cloud.put(project_id='test-project', user_id=db.user,
        content=canonical(changed), role='manifest', media_type='application/json')
    db.run.update(context=changed, context_reference=replacement.reference(), version=3)
    with pytest.raises(ProductionRunError, match='after enqueue'):
        await load_claimed_run(db, project_id='test-project', user_id=db.user, binding=binding)


async def visual_review_setup():
    from io import BytesIO

    from PIL import Image
    db, runs, row = await setup()
    async def put(value, role):
        return (await runs.cloud.put(project_id='test-project', user_id=db.user,
            content=canonical(value), role=role, media_type='application/json')).reference()
    from tests.test_ms_executor_config import config_fixture
    row['context']['refs']['executor_config'] = await put(config_fixture(), 'manifest')
    db.run['context']['refs']['executor_config'] = row['context']['refs']['executor_config']
    bible = fixture('visual-bible'); bible['approval'] = 'draft'
    catalog = fixture('catalog'); catalog['project_id'] = 'test-project'
    catalog['entries'] = catalog['entries'][:1]
    stamp = row['context']['revision_stamp']
    for key in ('story_revision', 'look_revision', 'catalog_revision'):
        catalog[key] = stamp[key]
    bible['look_revision'] = stamp['look_revision']
    content = BytesIO(); Image.new('RGB', (3, 2), 'red').save(content, format='PNG')
    image = await runs.cloud.put(project_id='test-project', user_id=db.user, content=content.getvalue(),
        role='identity', media_type='image/png')
    asset = catalog['entries'][0]['variants'][0]['assets'][0]
    asset.update(artifact=image.reference(), width=3, height=2, approval='pending', look_revision=stamp['look_revision'])
    candidate = {'format': 'ms.director_review/v1', 'stage': 'look', 'target_id': bible['bible_id'],
        'revision_stamp': stamp, 'visual_bible_reference': await put(bible, 'look'), 'catalog_reference': await put(catalog, 'catalog')}
    review = {'id': str(uuid4()), 'stage': 'look', 'target_id': bible['bible_id'],
        'revision_stamp': stamp, 'candidate_reference': await put(candidate, 'manifest')}
    runs.reviews = AsyncMock(return_value=[review])
    return db, runs, row, review, candidate, bible, catalog, put


@pytest.mark.asyncio
async def test_visual_review_rechecks_exact_plate_bytes_before_recording_owner_approval():
    db, runs, row, review, *_ = await visual_review_setup()
    visual = await runs.look_review(project_id='test-project', user_id=db.user, row=review,
        context={**row['context'], 'plan': db.plan})
    assert visual['catalog']['entries'][0]['variants'][0]['assets'][0]['approval'] == 'pending'
    assert len(visual['artifacts']) == 1
    db.rpc.reset_mock()
    image = next(iter(visual['artifacts'].values()))
    db.objects[image.bucket + '/' + image.object_key] = b'changed after preview'
    with pytest.raises(RuntimeError, match='checksum'):
        await runs.review(project_id='test-project', user_id=db.user, run_id=row['run_id'], review_id=review['id'],
            revision_stamp=review['revision_stamp'], decision='approved', reason='Reviewed exact shown images')
    db.rpc.assert_not_awaited()


@pytest.mark.asyncio
async def test_visual_review_blocks_unresolved_bible_and_wrong_catalog_revision():
    db, runs, row, review, candidate, bible, catalog, put = await visual_review_setup()
    bible['unresolved_decisions'] = ['Choose the delivery color space']
    candidate['visual_bible_reference'] = await put(bible, 'look')
    review['candidate_reference'] = await put(candidate, 'manifest')
    db.rpc.reset_mock()
    with pytest.raises(ProductionRunError, match='Resolve every visual'):
        await runs.review(project_id='test-project', user_id=db.user, run_id=row['run_id'], review_id=review['id'],
            revision_stamp=review['revision_stamp'], decision='approved', reason='Viewed')
    db.rpc.assert_not_awaited()
    catalog['story_revision'] = 'different'
    candidate['catalog_reference'] = await put(catalog, 'catalog')
    review['candidate_reference'] = await put(candidate, 'manifest')
    with pytest.raises(ProductionRunError, match='authorized revision'):
        await runs.look_review(project_id='test-project', user_id=db.user, row=review,
            context={**row['context'], 'plan': db.plan})


@pytest.mark.asyncio
async def test_frame_retry_rehydrates_exact_cloud_coverage_without_scratch(tmp_path):
    from shutil import rmtree
    db, runs, row = await setup()
    coverage = fixture('coverage-plan')
    coverage['budget_revision'] = row['context']['revision_stamp']['budget_revision']
    coverage['coverage_revision'] = row['context']['revision_stamp']['coverage_revision']
    source_event = coverage['frame_intents'][0]['evt_ids'][0]
    target = coverage['frame_intents'][0]['frame_id']
    ref = (await runs.cloud.put(project_id='test-project', user_id=db.user,
        content=canonical(coverage), role='intent', media_type='application/json')).reference()
    context = deepcopy(row['context'])
    context['refs']['coverage'] = ref
    context['prerequisites'] = []
    context_ref = (await runs.cloud.put(project_id='test-project', user_id=db.user,
        content=canonical(context), role='manifest', media_type='application/json')).reference()
    db.run.update(context=context, context_reference=context_ref, status='ready')
    binding = {'mode': 'ms.director', 'run_id': row['run_id'], 'context_reference': context_ref,
        'context_version': 1, 'operation': 'frames', 'authoring_revision': 'authoring-v1',
        'job_id': str(uuid4()), 'fence_token': str(uuid4()), 'fence_version': 1,
        'usage_job_id': str(uuid4()), 'only': [source_event]}
    scratch = tmp_path / 'discarded-worker'
    scratch.mkdir()
    (scratch / 'wrong-coverage.json').write_text('{}')
    rmtree(scratch)
    restored = await load_claimed_run(db, project_id='test-project', user_id=db.user, binding=binding)
    assert restored['only'] == [target]
    assert binding['only'] == [source_event]
    binding['only'] = [source_event, 'evt_unmapped']
    with pytest.raises(ProductionRunError, match='no authored frame slot'):
        await load_claimed_run(db, project_id='test-project', user_id=db.user, binding=binding)
