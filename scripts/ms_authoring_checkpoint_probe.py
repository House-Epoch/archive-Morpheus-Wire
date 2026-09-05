"""Opt-in Supabase checkpoint probe with synthetic authoring, zero provider calls.

Creates only ms-test-* records, never starts the gateway or global maintenance.
Exercises the pinned vendor and real package planner after discarding scratch.
This is not full-application restart, source coverage or generation evidence.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.vendor_pins import (
    STORY_ATOM_PINNED_REF,
    story_atom_installed_ref,
    vendors_root,
)
from persistence import get_persistence_client
from persistence.runtime import SupabasePersistence
from pipeline.production.artifacts import CloudArtifacts
from pipeline.storyatom.packages.planner import plan_packages
from pipeline.storyatom.packages.reader import PackageIncompleteError, PackageManifest
from pipeline.storyatom.packages.registry import PackageRegistry
from pipeline.storyatom.v15_graph import refresh_project_graph_if_store_ahead

_CHECKPOINT = '''
import asyncio, json, sys
from pathlib import Path
from types import SimpleNamespace
from storyatom.agents.runner import call_agent
from storyatom.llm.client import LlmResult
from storyatom.waves.spec import AGENTS
from storyatom.store.db import Store
from storyatom.package.handoff import compile_generation_handoff
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.package.projected_store import ProjectedStore
r = json.load(sys.stdin)
root = Path(r['scratch'])
evidence = None
if r['mode'] == 'graph':
    store = ProjectedStore.read(root / 'graph.json')
    print(json.dumps({'handoff': compile_generation_handoff(store)}))
else:
    with Store(root / 'store.db', r['project']) as store:
        if r['mode'] == 'create_preflight':
            from storyatom.intake.grid import Grid
            from storyatom.intake.normalize import reflow
            from storyatom.policy import resolve_policy
            from storyatom.waves.runner import WaveRunner, AuthoringWaveFailed
            class NoProvider:
                attempts = 0
                async def chat_json(self, *args, **kwargs):
                    self.attempts += 1
                    raise AssertionError('A missing required event must stop before provider dispatch')
            client = NoProvider()
            policy = resolve_policy('balanced', 'full-feature', project=r['project'], run='synthetic')
            store.write_node(cid='prop_key', type='prop', wave='2', authored_by='prop_agent',
                run='synthetic', fields={'description': 'A fictional brass key.'})
            store.write_node(cid='scene_0001', type='scene', wave='4', authored_by='scene_agent',
                run='synthetic', scope=policy.scope.name, fields={'events': ['chr_0001'], 'required': ['evt_missing']})
            store.write_node(cid='chr_0001', type='chr', wave='3', authored_by='chrono_agent',
                run='synthetic', scope=policy.scope.name, fields={})
            runner = WaveRunner(store=store, grid=Grid(rows=reflow('A fictional key.', 'probe.txt'), files=['probe.txt']),
                policy=policy, client_pool=SimpleNamespace(for_model=lambda model: client),
                prompts=SimpleNamespace(role_prompt=lambda *args: 'Synthetic role',
                    output_mandate=lambda *args: 'Synthetic output'), sandbox=root, gate_waves=(), max_concurrency=1)
            try:
                asyncio.run(runner.run(['6', '7']))
                raise AssertionError('Missing context was not blocked')
            except AuthoringWaveFailed:
                pass
            assert client.attempts == 0 and [wave.wave for wave in runner.report.waves] == ['6']
            finding = store.unfinished_authoring_calls()[0]
            assert 'evt_missing' in finding['blocking_problems'][0]
            evidence = {'phase': 'context_preflight', 'provider_attempts': client.attempts,
                'blocking_problems': finding['blocking_problems'], 'target': finding['target'],
                'later_wave_started': False}
        if r['mode'] == 'create':
            class SyntheticClient:
                async def chat_json(self, system, user, **kwargs):
                    return LlmResult(content=json.dumps({'nodes': [
                        {'cid': 'prop_key', 'description': 'A fictional brass key.'},
                        {'description': 'A fictional prop with no identity; this write must be refused.'}],
                        'has_more': False}), model='synthetic', finish_reason='stop',
                        input_tokens=0, output_tokens=0, provider='synthetic')
            call = store.begin_authoring_call(run='synthetic', agent='prop_agent',
                    wave='2', scope=None, target=None)
            result = asyncio.run(call_agent(spec=AGENTS['prop_agent'],
                payload=SimpleNamespace(system='Synthetic probe', user='Synthetic probe',
                    images=None, prefix_hash='synthetic'), client=SyntheticClient(),
                store=store, run='synthetic'))
            store.finish_authoring_call(call, parsed=result.parsed, has_more=result.has_more,
                                        blocking_problems=result.blocking_problems)
            evidence = {'output': result.text, 'parsed': result.parsed, 'has_more': result.has_more,
                        'writes': result.cid_writes, 'blocking_problems': result.blocking_problems}
        print(json.dumps({'handoff': compile_generation_handoff(store),
                          'graph': rehydrate_graph(store), 'authoring_evidence': evidence}))
'''


async def vendor(mode: str, scratch: Path, project: str) -> dict:
    if story_atom_installed_ref() != STORY_ATOM_PINNED_REF:
        raise RuntimeError('Vendor pin mismatch')
    env = {key: value for key, value in os.environ.items()
           if key in {'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP'}}
    env['PYTHONUTF8'] = '1'
    proc = await asyncio.create_subprocess_exec(sys.executable, '-c', _CHECKPOINT,
        cwd=str(vendors_root() / 'story_atom'), env=env,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        output, _ = await asyncio.wait_for(proc.communicate(json.dumps({
            'mode': mode, 'scratch': str(scratch), 'project': project}).encode()), 30)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    if proc.returncode:
        raise RuntimeError('Pinned checkpoint subprocess failed')
    return json.loads(output)


def blocked(handoff: dict, scratch: Path) -> bool:
    manifest = PackageManifest(path=scratch / 'handoff.json', format=handoff['format'],
        families=tuple(handoff['families']), package_count=handoff['package_count'],
        packages=tuple(handoff['packages']), gaps=tuple(handoff['gaps']),
        authoring_revision=handoff['authoring_revision'])
    if not manifest.packages or any(p['provider_ready'] for p in manifest.packages):
        return False
    try:
        plan_packages(scratch, PackageRegistry.from_manifest(manifest), state={}, force=True)
    except PackageIncompleteError as exc:
        return 'authoring_incomplete' in str(exc)
    return False


async def probe(*, context_preflight: bool = False) -> dict:
    client = get_persistence_client()
    if client is None:
        raise RuntimeError('SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY required')
    email = os.environ.get('TEST_ACCOUNT_USER') or os.environ.get('TEST_USER_EMAIL')
    password = os.environ.get('TEST_USER_PASSWORD')
    anon = os.environ.get('SUPABASE_ANON_KEY') or os.environ.get('VITE_SUPABASE_ANON_KEY')
    if not all((email, password, anon)):
        raise RuntimeError('Authenticated test account configuration required')
    recovered_client = None
    try:
        async with httpx.AsyncClient(timeout=30) as http:
            response = await http.post(client.settings.url + '/auth/v1/token?grant_type=password',
                headers={'apikey': anon}, json={'email': email, 'password': password})
            if response.status_code != 200:
                raise RuntimeError('Test account sign-in failed')
            user = response.json()['user']['id']
        project = 'ms-test-' + uuid4().hex[:16]
        namespace = 'ms-context-preflight-20260905' if context_preflight else 'ms-authoring-checkpoint-20260905'
        await client.upsert_rows('user_projects', {'id': project, 'owner_user_id': user,
            'owner_email': email, 'name': 'MS synthetic authoring checkpoint probe',
            'concept': {'test_namespace': namespace}}, on_conflict='id')
        await client.upsert_rows('morpheuswire_projects', {'id': project, 'slug': project,
            'name': 'MS synthetic authoring checkpoint probe', 'owner_user_id': user,
            'storage_prefix': project, 'metadata': {'test_namespace': namespace}}, on_conflict='id')
        cloud = CloudArtifacts(client, namespace=namespace)
        with tempfile.TemporaryDirectory(prefix='ms-authoring-origin-') as directory:
            scratch = Path(directory)
            original = await vendor('create_preflight' if context_preflight else 'create', scratch, project)
            checkpoint = await cloud.put(project_id=project, user_id=user,
                content=(scratch / 'store.db').read_bytes(), media_type='application/vnd.sqlite3', role='checkpoint')
            graph = await cloud.put(project_id=project, user_id=user,
                content=json.dumps(original['graph'], sort_keys=True).encode(), media_type='application/json', role='graph')
            package = await cloud.put(project_id=project, user_id=user,
                content=json.dumps(original['handoff'], sort_keys=True).encode(), media_type='application/json', role='package')
            receipt = await cloud.put(project_id=project, user_id=user,
                content=json.dumps(original['authoring_evidence'], sort_keys=True).encode(),
                media_type='application/json', role='observation')
            initially_blocked = blocked(original['handoff'], scratch)
        scratch_discarded = not Path(directory).exists()
        await client.aclose()
        recovered_client = SupabasePersistence(client.settings)
        recovered = CloudArtifacts(recovered_client, namespace=namespace)
        _, database_bytes = await recovered.read(project_id=project, user_id=user, artifact_id=checkpoint.artifact_id)
        _, graph_bytes = await recovered.read(project_id=project, user_id=user, artifact_id=graph.artifact_id)
        _, package_bytes = await recovered.read(project_id=project, user_id=user, artifact_id=package.artifact_id)
        _, receipt_bytes = await recovered.read(project_id=project, user_id=user, artifact_id=receipt.artifact_id)
        with tempfile.TemporaryDirectory(prefix='ms-authoring-restored-') as directory:
            scratch = Path(directory)
            (scratch / 'store.db').write_bytes(database_bytes)
            from_database = (await vendor('inspect', scratch, project))['handoff']
            recovered_graph = refresh_project_graph_if_store_ahead(scratch)
            (scratch / 'graph.json').write_text(json.dumps(recovered_graph), encoding='utf-8')
            from_recovery = (await vendor('graph', scratch, project))['handoff']
            (scratch / 'graph.json').write_bytes(graph_bytes)
            from_graph = (await vendor('graph', scratch, project))['handoff']
            from_package = json.loads(package_bytes)
            checks = {
                'scratch_discarded': scratch_discarded,
                'checkpoint_sha256': hashlib.sha256(database_bytes).hexdigest() == checkpoint.sha256,
                'initially_blocked': initially_blocked,
                'restored_checkpoint_blocks_production': blocked(from_database, scratch),
                'restored_graph_blocks_production': blocked(from_graph, scratch),
                'restored_package_blocks_production': blocked(from_package, scratch),
                'runtime_graph_recovery_blocks_production': blocked(from_recovery, scratch),
                'identical_revision_and_payload': original['handoff'] == from_database == from_graph == from_package == from_recovery,
                'execution_evidence_retained_verbatim': json.loads(receipt_bytes) == original['authoring_evidence'],
                'recovery_keeps_refusal_reasons': recovered_graph['unfinished_authoring_calls'][0]['blocking_problems']
                    == original['authoring_evidence']['blocking_problems'],
            }
            if context_preflight:
                checks['missing_required_context_stops_before_provider_and_later_wave'] = (
                    original['authoring_evidence']['provider_attempts'] == 0
                    and original['authoring_evidence']['later_wave_started'] is False
                    and 'evt_missing' in original['authoring_evidence']['blocking_problems'][0])
            else:
                checks['valid_json_false_completion_still_blocked'] = original['authoring_evidence']['parsed'] \
                    and not original['authoring_evidence']['has_more'] and bool(original['authoring_evidence']['blocking_problems'])
        return {'ok': all(checks.values()), 'story_atom_revision': STORY_ATOM_PINNED_REF,
                'project_id': project, 'namespace': namespace, 'checks': checks,
                'artifacts': [artifact.reference() for artifact in (checkpoint, graph, package, receipt)],
                'scope': 'Real Supabase DB/Storage, synthetic authoring, pinned vendor and actual package planner',
                'limitations': ['No generation', 'No application restart or browser workflow',
                                'No full source-span coverage proof'],
                'cleanup': 'Exact isolated project and four artifacts retained; no unrelated records changed'}
    finally:
        await client.aclose()
        if recovered_client is not None:
            await recovered_client.aclose()


if __name__ == '__main__':
    try:
        result = asyncio.run(probe(context_preflight='--context-preflight' in sys.argv))
        print(json.dumps(result, indent=2))
        raise SystemExit(0 if result['ok'] else 1)
    except Exception as exc:  # noqa: BLE001 -- bare-except-ok: structured failure without private exception bodies
        print(json.dumps({'ok': False, 'error_type': type(exc).__name__}))
        raise SystemExit(1)
