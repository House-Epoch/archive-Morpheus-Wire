"""Opt-in cloud recovery proof for exact director media input, without a provider.

Uses synthetic pixels/observation and an isolated test project. It does not
certify acceptance, perform visual evaluation, or run the adaptive image loop.
"""
from __future__ import annotations

import asyncio
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

import httpx
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from persistence import get_persistence_client
from pipeline.directing.media import DirectorMediaLimits, ImageSelection, prepare_image_director, restore_image_director
from pipeline.directing.prompts import COMMON_SECTIONS, RELEASE, ROOT
from pipeline.production.artifacts import CloudArtifacts

NAMESPACE = 'ms-director-media-20260905'
LIMITS = DirectorMediaLimits(8, 1_000_000, 4_000_000, 1_000_000)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def checksum(content):
    return hashlib.sha256(content).hexdigest()


def fixture(name):
    return json.loads((ROOT / f'vendors/story_atom/tests/fixtures/ms_handoff/valid-{name}.json').read_text())


async def restore(request):
    client = get_persistence_client()
    if client is None:
        raise RuntimeError('Supabase configuration required')
    try:
        prepared = await restore_image_director(cloud=CloudArtifacts(client, namespace=NAMESPACE),
            project_id=request['project_id'], user_id=request['user_id'],
            input_reference=request['input_reference'], limits=LIMITS)
        task = json.loads(prepared.assembled.task_json)
        return {'input_digest': prepared.input_digest,
                'transport_sha256': checksum(encoded(prepared.messages())),
                'attached_image_sha256': checksum(prepared.attachments[0].content),
                'observation_artifact_id': task['CONTINUITY']['observations'][0]['artifact_id'],
                'media_representation': task['MEDIA']['artifacts'][0]['representation']}
    finally:
        await client.aclose()


async def probe():
    client = get_persistence_client()
    if client is None:
        raise RuntimeError('Supabase configuration required')
    try:
        email = os.environ.get('TEST_ACCOUNT_USER') or os.environ.get('TEST_USER_EMAIL')
        password = os.environ.get('TEST_USER_PASSWORD')
        anon = os.environ.get('SUPABASE_ANON_KEY') or os.environ.get('VITE_SUPABASE_ANON_KEY')
        if not all((email, password, anon)):
            raise RuntimeError('Authenticated test account configuration required')
        async with httpx.AsyncClient(timeout=30) as http:
            response = await http.post(client.settings.url + '/auth/v1/token?grant_type=password',
                headers={'apikey': anon}, json={'email': email, 'password': password})
            if response.status_code != 200:
                raise RuntimeError('Test account sign-in failed')
            user = response.json()['user']['id']
        project = 'ms-test-' + uuid4().hex[:16]
        await client.upsert_rows('user_projects', {'id': project, 'owner_user_id': user,
            'owner_email': email, 'name': 'MS synthetic director input probe',
            'concept': {'test_namespace': NAMESPACE}}, on_conflict='id')
        await client.upsert_rows('morpheuswire_projects', {'id': project, 'slug': project,
            'name': 'MS synthetic director input probe', 'owner_user_id': user,
            'storage_prefix': project, 'metadata': {'test_namespace': NAMESPACE}}, on_conflict='id')
        cloud = CloudArtifacts(client, namespace=NAMESPACE)
        buffer = BytesIO()
        Image.new('RGB', (16, 12), 'red').save(buffer, format='PNG')
        pixels = buffer.getvalue()
        prior = await cloud.put(project_id=project, user_id=user, content=pixels, media_type='image/png', role='frame')
        observation = fixture('observation')
        observation.update(artifact_id=prior.artifact_id, recommendation='review',
            facts=['Synthetic input is a red rectangle.'], uncertainties=['Synthetic observation; no model inspected it.'],
            summary='Synthetic transport evidence only; not story or quality acceptance.')
        observation['evidence'][0].update(artifact_id=prior.artifact_id, description='Synthetic red pixel fixture.')
        receipt = await cloud.put(project_id=project, user_id=user, content=encoded(observation),
            media_type='application/json', role='observation')
        task = {section: {} for section in COMMON_SECTIONS}
        task['PROJECT'] = {'project_id': project}
        manifest = fixture('context')
        for field in ('required_ids', 'loaded_ids', 'prior_accepted_artifact_ids'):
            manifest[field] = [prior.artifact_id if item == 'asset_frame_0001' else item for item in manifest[field]]
        task['CALL'] = {'prompt_release': RELEASE, 'agent_role': 'image_director', 'decision_id': 'synthetic_decision_2',
            'reference_binding_ids': [], 'context_manifest': manifest, 'execution_mode': 'evaluation'}
        task['TARGET_FRAME'] = {'intent': fixture('frame-intent'),
            'intent_sha256': checksum(encoded(fixture('frame-intent'))), 'pinned_references': None}
        task['EXECUTION'] = {'operation_options': []}
        prepared = await prepare_image_director(cloud=cloud, project_id=project, user_id=user, task=task,
            selections=[ImageSelection(prior.reference(), ('frame_0001',), ('previous_frame',))],
            required_visual_artifact_ids=[prior.artifact_id], observation_references=[receipt.reference()], limits=LIMITS)
        record = await cloud.put(project_id=project, user_id=user, content=encoded(prepared.record()),
            media_type='application/json', role='manifest')
        expected_input = prepared.input_digest
        expected_transport = checksum(encoded(prepared.messages()))
        expected_image = checksum(pixels)
        del prepared, pixels, buffer, task, manifest, observation, cloud
        await client.aclose()
        # New Python process, only cloud identities on stdin. No original
        # image/observation/task bytes or local workspace are given to it.
        process = await asyncio.create_subprocess_exec(sys.executable, str(Path(__file__).resolve()), '--restore',
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            output, _ = await asyncio.wait_for(process.communicate(encoded({'project_id': project,
                'user_id': user, 'input_reference': record.reference()})), timeout=45)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if process.returncode:
            raise RuntimeError('Fresh director input restoration process failed')
        restored = json.loads(output)
        checks = {'identical_input_digest': restored['input_digest'] == expected_input,
            'identical_multimodal_transport': restored['transport_sha256'] == expected_transport,
            'actual_cloud_pixels_attached': restored['attached_image_sha256'] == expected_image,
            'observation_paired_to_exact_image': restored['observation_artifact_id'] == prior.artifact_id,
            'full_image_representation': restored['media_representation'] == 'full_media'}
        return {'ok': all(checks.values()), 'project_id': project, 'namespace': NAMESPACE,
            'checks': checks, 'input_digest': expected_input, 'transport_sha256': expected_transport,
            'artifacts': [artifact.reference() for artifact in (prior, receipt, record)],
            'scope': 'Real Supabase DB/Storage and fresh-process multimodal input recovery',
            'limitations': ['Synthetic image and observation; no LLM or image provider invoked',
                'Does not validate live acceptance, adaptive scheduling, browser generation or media quality'],
            'cleanup': 'Exact isolated project and three artifacts retained; no unrelated records changed'}
    finally:
        await client.aclose()


if __name__ == '__main__':
    try:
        result = asyncio.run(restore(json.load(sys.stdin)) if '--restore' in sys.argv else probe())
        print(json.dumps(result, indent=2))
        raise SystemExit(0 if result.get('ok', True) else 1)
    except Exception as exc:  # noqa: bare-except-ok -- explicit nonzero failure; never print secret exception bodies
        print(json.dumps({'ok': False, 'error_type': type(exc).__name__}))
        raise SystemExit(1)
