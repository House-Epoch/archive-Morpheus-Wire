"""Assemble accepted outputs inside the video worker's existing fenced claim."""
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline.production.output import ProductionOutput, ProductionOutputError


async def assemble(runtime):
    identity = {key: runtime.identity[key] for key in ('project_id', 'user_id')}
    service = ProductionOutput(runtime.client)
    projection = await service.current(**identity,
        authoring_revision=runtime.context['authoring_revision'], previews=False)
    if not projection or projection['run_id'] != runtime.identity['run_id']:
        raise ProductionOutputError('Assembly requires the current accepted production run')
    exports = []
    for kind in ('images', 'storyboard', 'clips', 'film'):
        await runtime.client.rpc('morpheuswire_validate_paid_recovery_claim', {
            **{'p_'+key: value for key, value in runtime.fence.items()},
            'p_run_id': runtime.identity['run_id'], 'p_owner_user_id': identity['user_id']})
        with TemporaryDirectory(prefix='ms_automatic_export_') as scratch:
            result = await service.export(**identity, projection=projection,
                kind=kind, destination=Path(scratch))
        exports.append({key: result[key] for key in ('artifact', 'manifest')} | {'kind': kind})
    await service.require_current(**identity, projection=projection)
    return await runtime.put({'format': 'ms.automatic_assembly/v1',
        'run_id': runtime.identity['run_id'], 'input_fingerprint': projection['fingerprint'],
        'exports': exports})


async def verify(client, runs, *, project_id, user_id, run_id, reference):
    result = await runs._json(project_id, user_id, reference, 'manifest')
    service = ProductionOutput(client)
    projection = await service.current(project_id=project_id, user_id=user_id, previews=False)
    if (result.get('format') != 'ms.automatic_assembly/v1' or result.get('run_id') != run_id
            or not projection or projection['run_id'] != run_id
            or projection['fingerprint'] != result.get('input_fingerprint')
            or [item['kind'] for item in result.get('exports', [])] != ['images', 'storyboard', 'clips', 'film']):
        raise ProductionOutputError('Final assembly differs from current accepted outputs')
    for item in result['exports']:
        manifest = await runs._json(project_id, user_id, item['manifest'], 'manifest')
        artifact = await runs.cloud.describe(project_id=project_id, user_id=user_id,
            artifact_id=item['artifact']['artifact_id'])
        if (artifact.reference() != item['artifact'] or artifact.role != 'export'
                or manifest.get('artifact') != item['artifact'] or manifest.get('run_id') != run_id
                or manifest.get('kind') != item['kind']
                or manifest.get('input_fingerprint') != result['input_fingerprint']):
            raise ProductionOutputError('Final assembly has no exact durable export evidence')
    return result
