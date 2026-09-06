"""Revalidate already-paid quality canaries from cloud; no provider transport.

The original request and verdict remain immutable. A separately archived
prospective contract proves stricter local geometry/full-decode checks against
the same provider payload and bought bytes, not a second generation request.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone

from persistence import get_persistence_client
from pipeline.directing.video_routes import (
    compile_video_request,
    measured_video_timing,
    validate_compiled_video_request,
    video_quality_warnings,
)
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical
from pipeline.production.media_contract import require_clean_media_contract
from pipeline.production.media_execution import PaidMediaExecution


async def audit(client, *, project_id: str, user_id: str, report_artifact_id: str) -> dict:
    cloud = CloudArtifacts(client, namespace='production')

    async def read(reference):
        artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference['artifact_id'], maximum_bytes=100_000_000)
        if artifact.reference() != reference:
            raise ValueError('Exact immutable cloud artifact required')
        return raw

    report_artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=report_artifact_id, maximum_bytes=1_000_000)
    report = json.loads(raw)
    if (report['project_id'] != project_id or report['user_id'] != user_id
            or not report['transport_canary_passed'] or report['human_accepted']):
        raise ValueError('Owned paid transport report required without invented story acceptance')
    rows = await client.select_rows('morpheuswire_production_attempts', filters={
        'id': 'eq.'+report['attempt_id'], 'run_id': 'eq.'+report['run_id'], 'limit': '2'})
    if len(rows) != 1:
        raise ValueError('Exact paid attempt required')
    attempt = rows[0]
    if (attempt['status'] != 'complete' or attempt['outcome'] != 'delivered'
            or attempt['provider_request_id'] != report['provider_request_id']
            or attempt['actual_micro_usd'] != report['actual_micro_usd']):
        raise ValueError('Paid attempt differs from its immutable report')
    await require_clean_media_contract(client, cloud, project_id=project_id, user_id=user_id,
        run_id=report['run_id'], attempt_id=attempt['id'], output_reference=report['output_reference'])
    original = validate_compiled_video_request(json.loads(await read(attempt['input_manifest'])))
    response = json.loads(await read(attempt['response_manifest']))
    if (response['id'] != attempt['provider_request_id']
            or (response['usage']['cost_in_usd_ticks']+9999)//10000 != attempt['actual_micro_usd']):
        raise ValueError('Actual invoice differs from the settled amount')
    usage = await client.select_rows('morpheuswire_token_usage', filters={
        'id': 'eq.'+attempt['id'], 'usage_job_id': 'eq.'+report['usage_job_id'], 'limit': '2'})
    if len(usage) != 1:
        raise ValueError('Exactly one attributed paid usage required')
    wallets = await client.select_rows('morpheuswire_media_item_charges', filters={
        'id': 'eq.'+usage[0]['billing_item_id'], 'user_id': 'eq.'+user_id, 'limit': '2'})
    if len(wallets) != 1 or wallets[0]['status'] != 'settled' or wallets[0]['provider_request_id'] != response['id']:
        raise ValueError('Exact settled wallet required')
    ledger = await client.select_rows('morpheuswire_credit_transactions', filters={
        'user_id': 'eq.'+user_id, 'reference_id': 'eq.'+wallets[0]['id'], 'reference_kind': 'eq.media_item', 'limit': '100'})
    if not ledger or sum(row['credits'] for row in ledger) != -wallets[0]['settled_credits']:
        raise ValueError('Settled real ledger differs from the bought attempt')
    current = compile_video_request(request_profile_id=original['request_profile_id'],
        prompt=original['payload']['prompt'], references=original['references'],
        selected_frame_ids=original['selected_frame_ids'], target_duration_ms=original['timing']['target_duration_ms'],
        expected_artifact_ids=[ref['artifact_id'] for ref in original['references']],
        branch_revision=original['branch_revision'], visual_input_mode=original['visual_input_mode'])
    validate_compiled_video_request(current, for_submission=True)
    if current['payload'] != original['payload']:
        raise ValueError('Prospective acceptance policy cannot change the paid provider payload')
    service = PaidMediaExecution(client, transport=None, category='video')
    observed = await service.inspect_output(await read(report['output_reference']), include_frame_rate=True)
    timing = measured_video_timing(current, observed['generated_ms'])
    warnings = video_quality_warnings(current, observed['measured_media'])
    if warnings:
        raise ValueError('Bought output fails the prospective quality contract')
    # A second read/decode starts fresh scratch; no retained file is authority.
    repeated = await service.inspect_output(await read(report['output_reference']), include_frame_rate=True)
    if observed != repeated:
        raise ValueError('Discard-and-rehydrate decoding differs')
    prospective = await cloud.put(project_id=project_id, user_id=user_id, role='manifest',
        media_type='application/json', content=canonical(current))
    record = {'format': 'ms.quality_canary_revalidation/v1', 'recorded_at': datetime.now(timezone.utc).isoformat(),
        'project_id': project_id, 'user_id': user_id, 'run_id': report['run_id'], 'attempt_id': attempt['id'],
        'provider_request_id': response['id'], 'original_report': report_artifact.reference(),
        'original_request': attempt['input_manifest'], 'original_diagnostics': attempt['diagnostic_manifests'],
        'prospective_request': prospective.reference(), 'output_reference': report['output_reference'],
        'response_reference': attempt['response_manifest'], 'actual_micro_usd': attempt['actual_micro_usd'],
        'wallet_item_id': wallets[0]['id'], 'usage_job_id': report['usage_job_id'],
        'measured_media': observed['measured_media'], 'measured_timing': timing,
        'output_geometry_policy': current['output_geometry_policy'], 'contract_warnings': warnings,
        'provider_payload_unchanged': True, 'original_paid_request_unchanged': True,
        'fresh_scratch_rehydration_full_decode_passed': True, 'provider_posts': 0, 'additional_wallet_debits': 0,
        'human_accepted': False, 'media_quality': 'unverified',
        'scope': 'Stricter local geometry and full-stream decode of existing paid transport bytes; no new generation or story-quality acceptance.'}
    artifact = await cloud.put(project_id=project_id, user_id=user_id, role='manifest',
        media_type='application/json', content=canonical(record))
    if json.loads(await read(artifact.reference())) != record:
        raise ValueError('Cloud audit roundtrip differs')
    return {**record, 'audit_reference': artifact.reference()}


async def main(args):
    client = get_persistence_client()
    try:
        return await audit(client, project_id=args.project_id, user_id=args.user_id,
            report_artifact_id=args.report_artifact_id)
    finally:
        await client.aclose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-id', required=True)
    parser.add_argument('--user-id', required=True)
    parser.add_argument('--report-artifact-id', required=True)
    print(json.dumps(asyncio.run(main(parser.parse_args())), indent=2))
