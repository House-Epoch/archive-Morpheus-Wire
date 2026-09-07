"""Real pinned SDK; an in-memory Storage/queue boundary, not a live-cloud claim."""
import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest

from pipeline.storyatom import source_repair as repair
from tests.test_ms_cloud_artifacts import StorageDouble


@pytest.mark.asyncio
async def test_checkpoint_growth_has_the_same_bounded_write_and_rehydrate_contract(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(repair, 'MAX_BYTES', 16)
    monkeypatch.setattr(repair, 'MAX_CHECKPOINT_BYTES', 64)
    content = b'a' * 32
    downloaded = []
    async def download(bucket, key):
        downloaded.append(key)
        return content
    client = SimpleNamespace(download_storage_object=download)
    row = dict(logical_path='story_atom/story/store.db', byte_size=32,
        checksum_sha256=hashlib.sha256(content).hexdigest(), storage_bucket='assets', storage_object_path='checkpoint')
    assert repair.repair_content(content, 'checkpoint') == await repair.read_asset(client, row)
    with pytest.raises(ValueError, match='byte limit'):
        repair.repair_content(content, 'source')
    with pytest.raises(ValueError, match='byte limit'):
        await repair.read_asset(client, dict(row, logical_path='story_atom/story/source/grid.json'))
    with pytest.raises(ValueError, match='byte limit'):
        repair.repair_content(b'a' * 65, 'checkpoint')
    with pytest.raises(ValueError, match='byte limit'):
        await repair.read_asset(client, dict(row, byte_size=65))
    assert downloaded == ['checkpoint']

TEXT = '''THE BRASS KEY
A short cinematic sequence. Preserve all dialogue verbatim and keep visible identities, wardrobe, geography, and the key continuous.

At dusk, Mara, an adult woman in a blue coat, stands at the left end of a wooden harbor counter. Ivo, an adult man in a red scarf, stands behind its right end. A clerk in a cream apron stacks cups behind Ivo. Six distant dockworkers cross the quay beyond the window; they remain background people, not additional speakers. Warm light from one brass lamp falls across the counter.

Mara places a small brass key with a round blue tag on the counter between them. She says, "Keep this until morning."

Ivo looks down at the key, then meets Mara's eyes. He says, "I will be here." He takes the key in his right hand. The clerk continues stacking cups, and the dockworkers continue along the quay.

Mara turns and exits through the door on the left. Ivo stays behind the counter, holding the same brass key with its blue tag. End on the key in his hand. No new characters, locations, props, dialogue, or story events. No titles or subtitles painted into the images.
'''

SEED = '''
import json,sys
from pathlib import Path
from storyatom.sandbox.project import SandboxProject
from storyatom.intake.multi import intake_files
from storyatom.store.db import Store
from storyatom.package.rehydrate import rehydrate_graph
r=json.load(sys.stdin)
p=SandboxProject.create(Path(r['root']),'Repair fixture',project_id='sandbox',scope='feature-length')
source=Path(r['root'])/'pitch.md'; source.write_bytes(r['text'].encode('utf8'))
intake_files(p,[source],max_bytes=100000)
with Store.open(p.root,p.project_id) as s:
 for cid,line,extent,speaker in [('dlg_0001','Keep this until morning.',[413,413],'cast_mara'),('dlg_0002','I will be here.',[415,416],'cast_ivo')]:
  s.write_node(cid=cid,type='dialogue',wave='W1',authored_by='dialogue_agent',run='fixture',fields={'mode':'quoted','line':line,'extent':extent,'speaker':speaker})
 graph=rehydrate_graph(s)
(p.root/'graph/project_graph.json').write_text(json.dumps(graph),encoding='utf8')
'''


class SourceCloud(StorageDouble):
    def __init__(self):
        super().__init__()
        self.user = repair.OWNER
        self.jobs, self.receipts, self.claims, self.publishes = {}, {}, [], []
        self.fence_version, self.live, self.deny_claim = 0, False, False
        self.fail_publish, self.fail_terminal, self.recoveries = False, False, []

    async def select_rows(self, table, *, filters, columns=None):
        if table == 'user_projects':
            return [{'id': repair.PROJECT}] if filters['owner_user_id'] == 'eq.' + self.user and filters['id'] == 'eq.' + repair.PROJECT else []
        if table == 'morpheuswire_source_repairs':
            record = self.receipts.get(filters['id'][3:])
            return [deepcopy(record)] if record else []
        if table == 'morpheuswire_pipeline_jobs':
            return [deepcopy(row) for row in self.jobs.values() if row['status'] in {'queued', 'running', 'cancel_requested'}]
        return await super().select_rows(table, filters=filters, columns=columns)

    async def list_project_assets(self, project):
        return deepcopy(list(self.rows.values()))

    async def get_asset_by_rel_path(self, project, path):
        return deepcopy(next(row for row in self.rows.values() if row['logical_path'] == path))

    async def get_pipeline_job(self, project, key):
        return deepcopy(self.jobs.get(key))

    async def update_pipeline_job(self, **args):
        row = {'id': str(uuid4()), **deepcopy(args), 'worker_name': None}
        row['payload']['dispatch_revision'] = 'abcdef123456'
        self.jobs[row['job_key']] = row
        return deepcopy(row)

    async def claim_pipeline_job(self, worker, *, worker_origin, worker_revision):
        self.claims.append((worker, worker_origin, worker_revision))
        assert worker_origin == worker and worker_revision == 'abcdef123456'
        if self.deny_claim:
            return None
        row = next(row for row in self.jobs.values() if row['status'] == 'queued')
        assert not self.live
        self.live = True
        self.fence_version += 1
        row.update(status='running', worker_name=worker, project_fence_token=str(uuid4()), project_fence_version=self.fence_version)
        return deepcopy(row)

    async def update_pipeline_job_if_owned(self, **args):
        row = self.jobs[args['job_key']]
        return bool(self.live and row['project_fence_token'] == args['project_fence_token'] and row['project_fence_version'] == args['project_fence_version'])

    async def transition_pipeline_job_if_owned(self, **args):
        if self.fail_terminal or not await self.update_pipeline_job_if_owned(**args):
            return False
        self.jobs[args['job_key']].update(deepcopy(args))
        self.live = False
        return True

    async def update_rows(self, table, *, filters, payload):
        for row in self.jobs.values():
            if row['id'] == filters['id'][3:] and row['status'] == 'queued' and row['worker_name'] is None:
                row.update(payload)
                return [row]
        return []

    async def recover_stale_pipeline_claim(self, **args):
        self.recoveries.append(deepcopy(args))
        row = self.jobs[args['job_key']]
        if self.live or row['project_fence_token'] != args['observed_lease_token'] or row['project_fence_version'] != args['observed_fence_version']:
            return False
        row.update(status='queued', worker_name=None)
        return True

    async def rpc(self, name, args):
        if name == 'morpheuswire_recover_source_repair_claim':
            job = next(row for row in self.jobs.values() if row['id'] == args['p_job_id'])
            if job.get('cancel_requested'):
                return False
            return await self.recover_stale_pipeline_claim(job_key=job['job_key'],
                observed_lease_token=args['p_observed_lease_token'], observed_fence_version=args['p_observed_fence_version'])
        assert name == 'morpheuswire_publish_source_repair'
        self.publishes.append(deepcopy(args))
        if self.fail_publish:
            raise ValueError('pointer conflict')
        assert self.live
        for expected in [*args['p_before'], *args['p_source_inputs']]:
            assert repair.pointer(self.rows[expected['asset_id']]) == expected
        record = {key: deepcopy(args['p_' + key]) for key in ('project_id', 'owner_user_id', 'job_id', 'proposal_reference', 'proof_reference', 'source_inputs')}
        record.update(id=args['p_repair_id'], before_assets=args['p_before'], after_assets=args['p_after'])
        for after in args['p_after']:
            self.rows[after['asset_id']].update({key: value for key, value in after.items() if key not in {'asset_id', 'immutable_artifact_id'}})
        self.receipts[record['id']] = deepcopy(record)
        return deepcopy(record)


@pytest.fixture
def source_cloud(tmp_path, monkeypatch):
    result = subprocess.run([sys.executable, '-c', SEED], cwd=repair.vendors_root()/'story_atom',
        input=json.dumps({'root': str(tmp_path/'seed'), 'text': TEXT}), text=True, capture_output=True, timeout=30, check=False)
    assert result.returncode == 0, result.stderr
    sandbox = tmp_path/'seed/sandbox'
    cloud = SourceCloud()
    for name in ('store.db', 'graph/project_graph.json', 'source/grid.json', 'intake/manifest.json', 'intake/raw/pitch.md', 'status.json'):
        raw = (sandbox/name).read_bytes()
        identity = str(uuid4())
        key = 'source/' + identity
        cloud.rows[identity] = {'id': identity, 'project_id': repair.PROJECT, 'logical_path': 'story_atom/sandbox/' + name,
            'storage_bucket': 'project-assets', 'storage_object_path': key, 'checksum_sha256': hashlib.sha256(raw).hexdigest(),
            'byte_size': len(raw), 'content_type': 'application/json', 'asset_kind': 'project_file', 'metadata': {}}
        cloud.objects['project-assets/' + key] = raw
    graph = json.loads((sandbox/'graph/project_graph.json').read_text(encoding='utf8'))
    monkeypatch.setattr(repair, 'CHECKPOINT_SHA', hashlib.sha256((sandbox/'store.db').read_bytes()).hexdigest())
    monkeypatch.setattr(repair, 'GRAPH_DIGEST', repair.digest(graph))
    monkeypatch.setattr(repair, 'GRAPH_SHA', hashlib.sha256((sandbox/'graph/project_graph.json').read_bytes()).hexdigest())
    return cloud


@pytest.mark.parametrize('path', ['../escape', 'story_atom/../store.db', r'intake/raw/..\escape', r'C:\escape', '/root', 'a//b', 'a/./b'])
def test_source_paths_cannot_escape_windows_scratch(path):
    with pytest.raises(ValueError, match='escaped'):
        repair.safe_relative(path)


def test_disposable_source_workspace_cleans_long_paths():
    with repair.temporary_scratch('ms-source-repair-long-path-') as name:
        path = Path(name)/('p'*110)/('s'*110)/'graph/project_graph.json'
        path.parent.mkdir(parents=True)
        path.write_bytes(b'{}')
        assert path.is_file()
    assert not Path(name).exists()


@pytest.mark.asyncio
async def test_readonly_proposal_uses_pinned_sdk_and_has_no_storage_or_queue_writes(source_cloud):
    result = await repair.run_repair(source_cloud, repair_id=str(uuid4()))
    assert result['status'] == 'proposal_only'
    assert [(p['cid'], p['before'], p['after']) for p in result['proposal']['patchset']['patches']] == repair.CHANGES
    assert not source_cloud.requests and not source_cloud.jobs and not source_cloud.publishes


@pytest.mark.asyncio
async def test_actual_owner_apply_publishes_two_pointers_then_discards_rehydrates_and_replays(source_cloud):
    original = deepcopy(source_cloud.rows)
    repair_id = str(uuid4())
    result = await repair.run_repair(source_cloud, repair_id=repair_id, apply=True)
    assert result['status'] == 'verified' and len(source_cloud.publishes) == 1
    changed = [row['logical_path'] for identity, row in source_cloud.rows.items() if identity in original and row != original[identity]]
    assert sorted(changed) == ['story_atom/sandbox/graph/project_graph.json', 'story_atom/sandbox/store.db']
    again = await repair.run_repair(source_cloud, repair_id=repair_id, apply=True)
    assert again['status'] == 'verified_existing' and not again['terminal_reconciliation_required']
    assert len(source_cloud.publishes) == len(source_cloud.claims) == 1


@pytest.mark.asyncio
async def test_claim_failure_retires_unclaimed_queue_and_never_applies(source_cloud):
    source_cloud.deny_claim = True
    with pytest.raises(ValueError, match='claim unavailable'):
        await repair.run_repair(source_cloud, repair_id=str(uuid4()), apply=True)
    assert not source_cloud.publishes
    assert next(iter(source_cloud.jobs.values()))['status'] == 'error'


@pytest.mark.asyncio
async def test_conflict_keeps_original_pointers_and_reversible_cloud_proof(source_cloud):
    original = deepcopy(source_cloud.rows)
    source_cloud.fail_publish = True
    with pytest.raises(ValueError, match='pointer conflict'):
        await repair.run_repair(source_cloud, repair_id=str(uuid4()), apply=True)
    assert all(source_cloud.rows[identity] == row for identity, row in original.items())
    assert not source_cloud.receipts
    assert next(iter(source_cloud.jobs.values()))['result']['references']['proof']


@pytest.mark.asyncio
async def test_published_crash_recovers_expired_claim_and_only_verifies_existing_repair(source_cloud):
    repair_id = str(uuid4())
    source_cloud.fail_terminal = True
    with pytest.raises(ValueError, match='terminal fence'):
        await repair.run_repair(source_cloud, repair_id=repair_id, apply=True)
    with pytest.raises(ValueError, match='live fence'):
        await repair.run_repair(source_cloud, repair_id=repair_id, apply=True)
    source_cloud.live = source_cloud.fail_terminal = False
    result = await repair.run_repair(source_cloud, repair_id=repair_id, apply=True)
    assert result['status'] == 'verified_existing' and not result['terminal_reconciliation_required']
    assert len(source_cloud.publishes) == 1 and len(source_cloud.claims) == 2
    assert source_cloud.fence_version == 2


@pytest.mark.asyncio
async def test_recovery_refuses_changed_original_source(source_cloud):
    repair_id = str(uuid4())
    await repair.run_repair(source_cloud, repair_id=repair_id, apply=True)
    row = next(row for row in source_cloud.rows.values() if row['logical_path'].endswith('intake/raw/pitch.md'))
    row['checksum_sha256'] = '0'*64
    with pytest.raises(ValueError, match='Exact cloud asset bytes'):
        await repair.run_repair(source_cloud, repair_id=repair_id)


@pytest.mark.parametrize('fault', ['body', 'version', 'stale', 'scope', 'edge', 'audit', 'speaker', 'identity'])
def test_semantic_guard_refuses_every_unapproved_authored_change(fault):
    before = {'revision': 'unchanged', 'patches': [], 'graph': {'edges': [], 'nodes': [
        {'cid': cid, 'scope': None, 'fields': {'extent': old, 'speaker': 'cast_1'}, 'body': 'Original prose',
            'locked': [], 'version': 1, 'stale': False} for cid, old, _ in repair.CHANGES]}}
    after = deepcopy(before)
    for index, (node, (cid, old, new)) in enumerate(zip(after['graph']['nodes'], repair.CHANGES, strict=True)):
        node['fields']['extent'] = new
        node['locked'] = ['extent']
        after['patches'].extend([{'id': 2*index, 'node_cid': cid, 'field': 'extent', 'before': old, 'after': new,
            'author': 'human:' + repair.OWNER, 'kind': 'edit'}, {'id': 2*index+1, 'node_cid': cid, 'field': 'extent',
            'author': 'human:' + repair.OWNER, 'kind': 'lock'}])
    repair.validate_applied(before, after)
    if fault == 'edge':
        after['graph']['edges'].append({'from': 'dlg_0001', 'to': 'cast_other'})
    elif fault == 'audit':
        after['patches'][0]['node_cid'] = 'dlg_other'
    elif fault == 'speaker':
        after['graph']['nodes'][0]['fields']['speaker'] = 'cast_other'
    elif fault == 'identity':
        after['graph']['nodes'].pop()
    else:
        after['graph']['nodes'][0][fault] = 'unexpected'
    with pytest.raises(ValueError):
        repair.validate_applied(before, after)


@pytest.mark.asyncio
async def test_same_id_resume_refuses_user_stop(source_cloud):
    repair_id = str(uuid4())
    source_cloud.deny_claim = True
    with pytest.raises(ValueError):
        await repair.run_repair(source_cloud, repair_id=repair_id, apply=True)
    next(iter(source_cloud.jobs.values()))['cancel_requested'] = True
    source_cloud.deny_claim = False
    with pytest.raises(ValueError, match='explicitly stopped'):
        await repair.run_repair(source_cloud, repair_id=repair_id, apply=True)
    assert not source_cloud.publishes


@pytest.mark.asyncio
async def test_before_publication_crash_rehydrates_original_source_under_new_fence(source_cloud):
    repair_id = str(uuid4())
    source_cloud.fail_publish = source_cloud.fail_terminal = True
    with pytest.raises(ValueError, match='pointer conflict'):
        await repair.run_repair(source_cloud, repair_id=repair_id, apply=True)
    with pytest.raises(ValueError, match='live fence'):
        await repair.run_repair(source_cloud, repair_id=repair_id, apply=True)
    source_cloud.live = source_cloud.fail_publish = source_cloud.fail_terminal = False
    result = await repair.run_repair(source_cloud, repair_id=repair_id, apply=True)
    assert result['status'] == 'verified' and source_cloud.fence_version == 2
    assert len(source_cloud.receipts) == 1
