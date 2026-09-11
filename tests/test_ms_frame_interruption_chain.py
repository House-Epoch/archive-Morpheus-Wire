"""Composed real services/SDK/bytes with synthetic Storage, RPCs and providers.

The rows below model durable transaction results, not PostgreSQL locking or a
real wallet. The companion actual-migration test owns those guarantees. Every
interruption destroys the scratch directory and reinstantiates the services.
"""
import base64
import json
import shutil
from copy import deepcopy
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image

from pipeline.directing.image_compile import compile_image_direction
from pipeline.directing.media import (
    ImageSelection,
    prepare_image_director,
    restore_image_director,
)
from pipeline.directing.observer import PaidObserver, prepare_observer, restore_observer
from pipeline.directing.paid import PaidImageDirector
from pipeline.directing.video_samples import VideoEvidenceLimits
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import ProductionBoard, canonical, digest
from tests.test_ms_director_media import LIMITS, fixture, setup_inputs
from tests.test_ms_paid_director import route
from tests.test_ms_paid_media_execution import setup


class PodDied(BaseException):
    """A process exit bypasses exception/retry handlers, unlike HTTP failure."""


class Chain:
    async def initialize(self, monkeypatch, tmp_path, fault):
        self.db, self.media, self.options, self.transport, _, self.price = await setup(monkeypatch, tmp_path)
        self.root, self.fault, self.fired, self.pods = tmp_path, fault, False, 0
        if fault == 'observation_source_citations':
            self.fault = 'observation_response'
        self.db.agents, self.db.acceptances, self.db.contracts = {}, {}, {}
        self.agent_posts, self.agent_settlements = [], set()
        self.cloud = self.media.cloud
        self.namespace = self.cloud.namespace
        self.revision = deepcopy(self.db.attempt['revision_stamp'])
        _, _, raw, original, _, self.task = await setup_inputs(size=(512, 512))
        self.task['CALL']['execution_mode'] = 'production'
        self.task['CALL']['reference_binding_ids'] = ['ref_previous']
        self.task['CATALOG']['snapshot'] = fixture('catalog')
        self.task['LOOK']['snapshot'] = fixture('look-snapshot')
        self.prior = await self.cloud.put(project_id='test-project', user_id=self.db.user,
            content=raw, media_type='image/png', role='frame')
        manifest = self.task['CALL']['context_manifest']
        for field in ('required_ids', 'loaded_ids', 'prior_accepted_artifact_ids'):
            manifest[field] = [self.prior.artifact_id if v == original.artifact_id else v for v in manifest[field]]
        prior_observation = fixture('observation')
        prior_observation['artifact_id'] = self.prior.artifact_id
        prior_observation['evidence'][0]['artifact_id'] = self.prior.artifact_id
        self.prior_observation = await self.put(prior_observation)
        prepared = await prepare_image_director(**self.preparation(self.task, self.prior.reference(), self.prior_observation))
        self.input = await self.put(prepared.record(), 'manifest')
        self.direction = fixture('agent-envelope')
        result = self.direction['result']
        result.update(decision_id=self.task['CALL']['decision_id'], intent_sha256=digest(self.task['TARGET_FRAME']['intent']),
            observed_artifact_ids=[self.prior.artifact_id])
        result['references'] = [{'binding_id':'ref_previous', 'artifact_id':self.prior.artifact_id,
            'variant_id':None, 'role':'previous_frame', 'reason':'Synthetic continuity reference'}]
        self.direction['decision_summary'] = result['decision_summary']
        first = {**deepcopy(self.task['TARGET_FRAME']['intent']), 'frame_id':'frame_0001', 'ordinal':1}
        third = {**deepcopy(first), 'frame_id':'frame_0003', 'ordinal':3}
        coverage = fixture('coverage-plan')
        coverage.update(frame_intents=[first, self.task['TARGET_FRAME']['intent'], third],
                        budget_revision=self.revision['budget_revision'])
        self.prior_take, self.take, self.director_id, self.observer_id = (str(uuid4()) for _ in range(4))
        self.db.acceptances[self.prior_take] = {'id':self.prior_take, 'frame_id':'frame_0001',
            'record':{'artifact':self.prior.reference(), 'observation':self.prior_observation}}
        self.state = {'run_id':self.options['run_id'], 'project_id':'test-project', 'revision_stamp':deepcopy(self.revision),
            'lane':{'coverage_reference':await self.put(coverage, 'intent'), 'review_policy':'human_every_frame'},
            'slots':[{'frame_id':v['frame_id'], 'accepted_take_id':self.prior_take if i == 0 else None}
                     for i, v in enumerate(coverage['frame_intents'])]}
        original_select, original_rpc = self.db.select_rows, self.db.rpc

        async def select(table, *, filters, columns=None):
            if table == 'morpheuswire_production_budgets':
                return [{'id':self.options['run_id'], 'project_id':'test-project', 'owner_user_id':self.db.user,
                    'revision_stamp':deepcopy(self.revision), 'plan':{'tariff_revision':'test-tariff'}}]
            if table == 'morpheuswire_production_frame_acceptances':
                row = self.db.acceptances.get(filters['id'][3:])
                return [deepcopy(row)] if row else []
            if table == 'morpheuswire_media_contract_checks':
                row = self.db.contracts.get(filters['output_reference->>artifact_id'][3:])
                return [deepcopy(row)] if row else []
            return await original_select(table, filters=filters, columns=columns)
        self.db.select_rows = select

        async def rpc(name, values):
            if name == 'morpheuswire_production_board_snapshot':
                return deepcopy(self.state)
            if name == 'morpheuswire_commit_frame_acceptance':
                old = self.db.acceptances.get(values['p_acceptance_id'])
                if old:
                    assert old['record'] == values['p_record']
                    return {'acceptance':deepcopy(old), 'replayed':True}
                # Transaction-double equality; actual CAS/fence proof is separate.
                assert values['p_expected_revision_stamp'] == self.state['revision_stamp']
                assert values['p_predecessor_take_id'] == self.prior_take
                row = {'id':values['p_acceptance_id'], 'frame_id':values['p_frame_id'], 'record':deepcopy(values['p_record'])}
                self.db.acceptances[row['id']] = row
                self.state['slots'][1]['accepted_take_id'] = row['id']
                self.state['revision_stamp']['board_revision'] = values['p_board_revision']
                self.checkpoint('acceptance')
                return {'acceptance':deepcopy(row), 'replayed':False}
            if name == 'morpheuswire_record_media_contract':
                self.db.contracts[values['p_output_reference']['artifact_id']] = {
                    key.removeprefix('p_'):deepcopy(value) for key, value in values.items()}
                return await original_rpc(name, values)
            if name == 'morpheuswire_settle_media_request':
                value = await original_rpc(name, values)
                self.checkpoint('budget_settlement')
                return value
            if name == 'morpheuswire_reserve_director_request':
                identity = values['p_attempt_id']
                row = {key.removeprefix('p_'):deepcopy(value) for key, value in values.items()}
                row.update(id=identity, status='reserved')
                if identity in self.db.agents:
                    assert self.db.agents[identity]['request_digest'] == row['request_digest']
                else:
                    self.db.agents[identity] = row
                return deepcopy(self.db.agents[identity])
            identity = values.get('p_attempt_id')
            if identity in self.db.agents:
                row = self.db.agents[identity]
                if name == 'morpheuswire_recover_production_attempt':
                    return {'attempt':deepcopy(row), 'action':'continue'}
                if name == 'morpheuswire_begin_director_request':
                    may_submit = row['status'] == 'reserved'
                    row['status'] = 'submitting' if may_submit else row['status']
                    return {'may_submit':may_submit, 'attempt':deepcopy(row)}
                if name == 'morpheuswire_record_production_receipt':
                    row.update(status='submitted', provider_request_id=values['p_provider_request_id'])
                elif name == 'morpheuswire_record_production_response':
                    row['response_manifest'] = values['p_response_manifest']
                    if identity == self.observer_id:
                        self.checkpoint('observation_response')
                elif name == 'morpheuswire_settle_director_request':
                    self.agent_settlements.add(identity)
                    row.update(status='complete', artifact_id=values['p_artifact_id'], actual_micro_usd=values['p_actual_micro_usd'])
                    if identity == self.observer_id:
                        self.checkpoint('observation_settlement')
                else:
                    raise AssertionError(name)
                return deepcopy(row)
            return await original_rpc(name, values)
        self.db.rpc = rpc
        from tests.provider_recovery_double import install_recovery_rpc
        install_recovery_rpc(self.db)
        original_settle = self.db.settle_media_item
        async def settle(**kwargs):
            value = await original_settle(**kwargs)
            self.checkpoint('wallet_settlement')
            return value
        self.db.settle_media_item = settle
        original_submit = self.transport.submit
        async def submit(request, *, on_identity):
            value = await original_submit(request, on_identity=on_identity)
            self.checkpoint('submission_receipt')
            return value
        self.transport.submit = submit
        async def fetch(url):
            assert self.db.attempt.get('response_manifest')
            self.db.events.append('fetch')
            output = BytesIO()
            Image.new('RGB', (512,512), 'blue').save(output, format='JPEG')
            return output.getvalue()
        self.transport.fetch = fetch
        original_request = self.db._request
        async def storage(method, path, **kwargs):
            await original_request(method, path, **kwargs)
            metadata = (kwargs.get('json') or {}).get('metadata') or {}
            if metadata.get('role') == 'frame' and (kwargs.get('json') or {}).get('content_type') == 'image/jpeg':
                self.checkpoint('output_index')
        self.db._request = storage
        self.restart()

    def checkpoint(self, label):
        if self.fault == label and not self.fired:
            self.fired = True
            raise PodDied(label)

    async def put(self, value, role='observation'):
        return (await self.cloud.put(project_id='test-project', user_id=self.db.user,
            content=canonical(value), media_type='application/json', role=role)).reference()

    def preparation(self, task, prior, observation):
        return {'cloud':self.cloud, 'project_id':'test-project', 'user_id':self.db.user, 'task':task,
            'selections':[ImageSelection(prior, ('frame_0001' if task['TARGET_FRAME']['intent']['frame_id'] == 'frame_0002'
                else 'frame_0002',), ('previous_frame',))], 'observation_references':[observation],
            'required_visual_artifact_ids':[], 'limits':LIMITS}

    def restart(self):
        from pipeline.production.media_execution import PaidMediaExecution
        scratch = self.root/'scratch'
        assert scratch.resolve().is_relative_to(self.root.resolve())
        if scratch.exists():
            shutil.rmtree(scratch)
        scratch.mkdir()
        assert list(scratch.iterdir()) == []
        self.pods += 1
        # A new service has no input/output/prepared cache. Only synthetic
        # durable rows and Storage bytes survive, re-read by the real clients.
        budget = self.media.budget
        self.media = PaidMediaExecution(self.db, transport=self.transport, category='image', namespace=self.namespace)
        self.media.budget = budget
        self.cloud = CloudArtifacts(self.db, namespace=self.namespace)
        self.board = ProductionBoard(self.db, namespace=self.namespace, limits=LIMITS)
        self.director = PaidImageDirector(self.db, transport=self.reasoning(False), limits=LIMITS, namespace=self.namespace)
        self.observer = PaidObserver(self.db, transport=self.reasoning(True), limits=VideoEvidenceLimits(LIMITS), namespace=self.namespace)
        self.options['project_dir'] = scratch/'test-project'

    def reasoning(self, observation):
        chain = self
        class Transport:
            async def submit(self, payload, *, on_identity):
                identity = chain.observer_id if observation else chain.director_id
                chain.agent_posts.append(identity)
                await on_identity(identity)
                # All images are the full bytes read from Storage, not filenames.
                parts = payload['input'][1]['content']
                assert all(base64.b64decode(p['image_url'].split(',',1)[1]) for p in parts if p['type'] == 'input_image')
                return {'id':identity, 'status':'in_progress'}
            async def retrieve(self, identity):
                value = chain.observation if observation else chain.direction
                return {'id':identity, 'model':'synthetic-model', 'status':'completed',
                    'usage':{'cost_in_usd_ticks':10000, 'input_tokens':10, 'output_tokens':10},
                    'output':[{'type':'message', 'role':'assistant', 'content':[{'type':'output_text', 'text':json.dumps(value)}]}]}
        return Transport()

    async def retry(self, operation, terminal):
        for _ in range(5):
            try:
                result = await operation()
            except PodDied:
                self.restart()
                continue
            if result.get('status') == terminal:
                return result
            assert result['status'] in {'awaiting_provider', 'awaiting_same_response'}
            self.restart()
        pytest.fail('Recovery failed to converge')


@pytest.mark.asyncio
@pytest.mark.parametrize('fault', ['submission_receipt','output_index','wallet_settlement','budget_settlement',
                                   'observation_response','observation_settlement','acceptance','observation_source_citations'])
async def test_one_frame_crosses_every_interruption_from_empty_scratch_into_exact_next_context(monkeypatch, tmp_path, fault):
    chain = Chain()
    await chain.initialize(monkeypatch, tmp_path, fault)
    identity = {key:chain.options[key] for key in ('project_id','user_id','run_id')}
    fence = {key:chain.options[key] for key in ('job_id','fence_token','fence_version')}
    await chain.director.reserve(**identity, attempt_id=chain.director_id, input_reference=chain.input,
                                 route=route(), usage_job_id=str(uuid4()))
    direction = await chain.retry(lambda:chain.director.execute(**identity, **fence, attempt_id=chain.director_id), 'direction_ready')
    prepared = await restore_image_director(cloud=chain.cloud, **{k:identity[k] for k in ('project_id','user_id')},
                                           input_reference=chain.input, limits=LIMITS)
    _, direction_raw = await chain.cloud.read(project_id='test-project', user_id=chain.db.user,
                                             artifact_id=direction['output_reference']['artifact_id'])
    compiled = await compile_image_direction(prepared, json.loads(direction_raw))
    chain.db.attempt.update(input_manifest=await chain.put(compiled, 'manifest'), request_digest=compiled['request_digest'],
                            target_id='frame_0002')
    rendered = await chain.retry(lambda:chain.media.execute(**chain.options), 'delivered')
    output = rendered['output_reference']
    prepared_observation = await prepare_observer(cloud=chain.cloud, project_id='test-project', user_id=chain.db.user,
        director_input_reference=chain.input, artifact_reference=output, observation_id='observation_frame_0002',
        limits=VideoEvidenceLimits(LIMITS))
    observer_input = await chain.put(prepared_observation.record(), 'manifest')
    chain.observation = fixture('observation')
    chain.observation.update(observation_id='observation_frame_0002', artifact_id=output['artifact_id'], intent_id='frame_0002',
        context_manifest_id=chain.task['CALL']['context_manifest']['context_manifest_id'])
    chain.observation['evidence'][0]['artifact_id'] = output['artifact_id']
    if fault == 'observation_source_citations':
        # Compare the bought frame with an actual complete attached predecessor.
        # The saved response must remain recoverable with both citations intact.
        comparison = deepcopy(chain.observation['evidence'][0])
        comparison.update(artifact_id=chain.prior.artifact_id, evidence_id='evidence_attached_predecessor',
                          description='Exact attached predecessor used to compare retained geography.')
        chain.observation['evidence'].append(comparison)
        from pipeline.storyatom.contracts import contract_call
        await contract_call({'operation':'validate', 'type':'ArtifactObservation', 'value':chain.observation})
    await chain.observer.reserve(**identity, attempt_id=chain.observer_id, input_reference=observer_input,
                                 route=route(), usage_job_id=str(uuid4()))
    observed = await chain.retry(lambda:chain.observer.execute(**identity, **fence, attempt_id=chain.observer_id), 'observation_ready')
    restored = await restore_observer(cloud=chain.cloud, project_id='test-project', user_id=chain.db.user,
                                      input_reference=observer_input, limits=VideoEvidenceLimits(LIMITS))
    assert restored.record() == prepared_observation.record()
    acceptance = {**identity, **fence, 'acceptance_id':chain.take, 'frame_id':'frame_0002',
        'expected_revision_stamp':chain.revision, 'board_revision':'after-frame-2', 'predecessor_take_id':chain.prior_take,
        'input_reference':chain.input, 'direction_reference':direction['output_reference'], 'artifact_reference':output,
        'observation_reference':observed['output_reference'], 'director_attempt_id':chain.director_id,
        'image_attempt_id':chain.options['attempt_id'], 'observer_attempt_id':chain.observer_id,
        'review_mode':'human', 'review_reason':'Explicit synthetic owner review; no real content acceptance claimed.'}
    try:
        await chain.board.commit(**acceptance)
    except PodDied:
        chain.restart()
    assert (await chain.board.commit(**acceptance))['replayed']
    chain.restart()
    state = await chain.board.snapshot(**identity)
    saved = chain.db.acceptances[state['slots'][1]['accepted_take_id']]['record']
    original = await restore_image_director(cloud=chain.cloud, project_id='test-project', user_id=chain.db.user,
                                           input_reference=saved['input'], limits=LIMITS)
    next_task = json.loads(original.assembled.task_json)
    _, observation_raw = await chain.cloud.read(project_id='test-project', user_id=chain.db.user,
                                               artifact_id=saved['observation']['artifact_id'])
    durable_observation = json.loads(observation_raw)
    next_task['TARGET_FRAME']['intent'].update(frame_id='frame_0003', ordinal=3)
    next_task['TARGET_FRAME']['intent_sha256'] = digest(next_task['TARGET_FRAME']['intent'])
    context = next_task['CALL']['context_manifest']
    context['target_id'] = 'frame_0003'
    context['context_manifest_id'] = 'context_frame_0003_v1'
    context['revision'] = state['revision_stamp']
    context['observation_ids'] = [durable_observation['observation_id']]
    for field in ('required_ids','loaded_ids','prior_accepted_artifact_ids'):
        context[field] = [output['artifact_id'] if v == chain.prior.artifact_id else v for v in context[field]]
    following = await prepare_image_director(**chain.preparation(next_task, saved['artifact'], saved['observation']))
    assert following.attachments[0].artifact.reference() == output
    assert json.loads(following.assembled.task_json)['CONTINUITY']['observations'] == [durable_observation]
    assert following.attachments[0].content == (await chain.cloud.read(project_id='test-project', user_id=chain.db.user,
        artifact_id=output['artifact_id']))[1]
    assert chain.fired and chain.pods >= 3
    assert chain.db.events.count('POST') == 1 and len(chain.db.settlements) == 1
    assert chain.db.events.count('budget_settled') == 1
    assert chain.agent_posts.count(chain.director_id) == chain.agent_posts.count(chain.observer_id) == 1
    assert chain.agent_settlements == {chain.director_id, chain.observer_id}
    assert list(chain.db.acceptances) == [chain.prior_take, chain.take]
    assert state['slots'][2]['accepted_take_id'] is None
