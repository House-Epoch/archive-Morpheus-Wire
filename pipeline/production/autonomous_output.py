"""Assemble generated outputs inside the video worker's existing fenced claim.

Each export kind is durable on its own. A kind that already landed for this
exact input fingerprint is reused instead of rebuilt, and a kind that fails
reports which one it was together with the lane's real generated counts —
never `completed=0 / total=0` after a complete clip lane (orchid #838).
"""
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline.production.output import ProductionOutput, ProductionOutputError

EXPORT_KINDS = ('images', 'storyboard', 'clips', 'film')


class AssemblyIncomplete(ProductionOutputError):
    """One export kind failed; every kind before it stays durable and reusable."""

    def __init__(self, message, *, kind, completed_kinds, completed=0, total=0):
        super().__init__(message)
        self.kind = kind
        self.completed_kinds = list(completed_kinds)
        self.completed, self.total = completed, total

    def report(self) -> dict:
        """Operator-facing progress: the lane's real counts, not the export's."""
        return {'completed': self.completed, 'total': self.total,
                'reason': 'assembly_export_failed', 'reason_code': 'assembly_export_failed',
                'requires_user_input': False,
                'assembly': {'failing_kind': self.kind,
                             'completed_kinds': self.completed_kinds,
                             'remaining_kinds': [kind for kind in EXPORT_KINDS
                                                 if kind not in self.completed_kinds],
                             'resumable': True}}


async def assemble(runtime, *, progress=None):
    identity = {key: runtime.identity[key] for key in ('project_id', 'user_id')}
    service = ProductionOutput(runtime.client)
    projection = await service.current(**identity,
        authoring_revision=runtime.context['authoring_revision'], previews=False)
    if not projection or projection['run_id'] != runtime.identity['run_id']:
        raise ProductionOutputError('Assembly requires the current generated production run')
    counts = {key: (progress or {}).get(key, 0) for key in ('completed', 'total')}
    exports, landed = [], []
    for kind in EXPORT_KINDS:
        await runtime.client.rpc('morpheuswire_validate_paid_recovery_claim', {
            **{'p_'+key: value for key, value in runtime.fence.items()},
            'p_run_id': runtime.identity['run_id'], 'p_owner_user_id': identity['user_id']})
        try:
            # A resumed assembly must not re-upload an export that already
            # exists for this exact fingerprint; exports are content-addressed
            # and their manifests name the run, kind and input fingerprint.
            result = await service.existing_export(**identity, projection=projection, kind=kind)
            if result is None:
                with TemporaryDirectory(prefix='ms_automatic_export_') as scratch:
                    result = await service.export(**identity, projection=projection,
                        kind=kind, destination=Path(scratch))
        except Exception as exc:  # noqa: BLE001 - every kind already completed stays durable
            raise AssemblyIncomplete(
                'Automatic assembly stopped on the ' + kind + ' export: ' + str(exc),
                kind=kind, completed_kinds=landed, **counts) from exc
        exports.append({key: result[key] for key in ('artifact', 'manifest')} | {'kind': kind})
        landed.append(kind)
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
            or [item['kind'] for item in result.get('exports', [])] != list(EXPORT_KINDS)):
        raise ProductionOutputError('Final assembly differs from current generated outputs')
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
