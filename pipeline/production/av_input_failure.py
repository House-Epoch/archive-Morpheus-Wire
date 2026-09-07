"""Reconcile one documented nonbillable official-model input failure."""
from pipeline.production.board import canonical

POLICY = {'format': 'ms.replicate_failed_input_policy/v1',
    'source_url': 'https://replicate.com/docs/topics/billing#failed-and-canceled-runs',
    'verified_at': '2026-09-07', 'scope': 'official_google_gemini_mime_preprocessing_failure',
    'quote': 'For all models, if a run fails, we don’t charge you.'}
ERROR = ('Prediction failed: Async prediction failed: ValueError: Unknown mime type: '
    'Could not determine the mimetype for your file\n    please set the `mime_type` argument')


def matches(request, response):
    return (request['request_profile_id'] == 'gemini31_av_24fps_v1'
        and request['profile']['endpoint'] == '/models/google/gemini-3.1-pro/predictions'
        and response.get('model') == 'google/gemini-3.1-pro'
        and response.get('version') in {'hidden', request['profile']['model_version']}
        and response.get('status') == 'failed' and response.get('error') == ERROR
        and response.get('output') is None
        and isinstance(response.get('metrics'), dict)
        and set(response.get('metrics', {})) <= {'predict_time', 'total_time'})


async def settle(service, *, identity, fence, attempt, request, response, response_reference):
    project_id, user_id = identity['project_id'], identity['user_id']
    artifact, raw = await service.cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=response_reference['artifact_id'], maximum_bytes=4_000_000)
    if artifact.reference() != response_reference:
        raise ValueError('Original failed observation response changed')
    proof = {'format': 'ms.av_failed_input_receipt/v1', 'actor': 'machine', 'policy': POLICY,
        'request_digest': request['request_digest'], 'provider_request_id': response['id'],
        'response_reference': response_reference, 'actual_micro_usd': 0}
    proof_artifact = await service._put(project_id, user_id, proof)
    await service.budget.record_diagnostic(run_id=identity['run_id'], user_id=user_id,
        attempt_id=attempt['id'], request_digest=request['request_digest'],
        diagnostic_manifest=proof_artifact.reference())
    result = await service.client.rpc('morpheuswire_settle_av_input_failure', {
        'p_run_id': identity['run_id'], 'p_owner_user_id': user_id, 'p_attempt_id': attempt['id'],
        'p_response_canonical': raw.decode('utf-8'), 'p_proof_reference': proof_artifact.reference(),
        'p_proof_canonical': canonical(proof).decode('utf-8'),
        **{'p_' + key: value for key, value in fence.items()}})
    return {'status': 'provider_failed', 'attempt': result,
        'diagnostic_reference': proof_artifact.reference(), 'automatic_acceptance': False}
