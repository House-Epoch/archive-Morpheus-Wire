"""Append an exact JSON-fence interpretation without changing paid history."""
import json

from pipeline.directing.av_report import report_for
from pipeline.production.board import canonical


async def recover(service, identity, fence, attempt, request, original, reference):
    if not original.get('contract_warnings'):
        return reference, original
    response_ref = attempt['response_manifest']
    response_artifact, raw = await service.cloud.read(project_id=identity['project_id'],
        user_id=identity['user_id'], artifact_id=response_ref['artifact_id'], maximum_bytes=4_000_000)
    if response_artifact.reference() != response_ref:
        raise ValueError('Original audiovisual receipt changed')
    response = json.loads(raw)
    interpreted = report_for(request, response, response_ref)
    if interpreted['contract_warnings']:
        return reference, original
    artifact = await service._put(identity['project_id'], identity['user_id'], interpreted)
    await service.client.rpc('morpheuswire_record_av_report_normalization', {
        'p_run_id': identity['run_id'], 'p_owner_user_id': identity['user_id'],
        'p_attempt_id': attempt['id'], 'p_original_reference': reference,
        'p_original_canonical': canonical(original).decode(),
        'p_response_canonical': raw.decode(), 'p_report_reference': artifact.reference(),
        'p_report_canonical': canonical(interpreted).decode(),
        **{'p_' + key: value for key, value in fence.items()}})
    return artifact.reference(), interpreted
