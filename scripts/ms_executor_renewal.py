"""Renew unchanged executor evidence after an explicit operator price review.

GETs and immutable audit publication only; no provider generations or wallet changes.
"""
import argparse
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os

from persistence import get_persistence_client
from pipeline.directing.executor_config import TABLE, ENV, validate_config
from pipeline.directing.image_compile import SCHEMA_SHA256
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from pipeline.production.media_contract import require_clean_media_contract
from scripts.ms_provider_evidence import collect


async def renew(client, *, revision, reviewed_prices, publish=False):
    if not reviewed_prices:
        raise ValueError('Explicit current official price/protocol review required')
    rows = await client.select_rows(TABLE, filters={'revision': 'eq.' + os.environ[ENV], 'active': 'eq.true'})
    if len(rows) != 1 or rows[0]['sha256'] != digest(rows[0]['config']):
        raise ValueError('Exact active registry required')
    previous = rows[0]['config']
    cloud = CloudArtifacts(client, namespace='production')
    async def read(ref):
        assets = await client.select_rows('morpheuswire_project_assets', filters={'id': 'eq.' + ref['artifact_id']})
        if len(assets) != 1:
            raise ValueError('Exact evidence asset required')
        project = assets[0]['project_id']
        owners = await client.select_rows('user_projects', filters={'id': 'eq.' + project}, columns='id,owner_user_id')
        owner = owners[0]['owner_user_id']
        artifact, raw = await cloud.read(project_id=project, user_id=owner,
            artifact_id=ref['artifact_id'], maximum_bytes=100_000_000)
        if artifact.reference() != ref:
            raise ValueError('Evidence hash/reference changed')
        return project, owner, json.loads(raw)
    records = [await read(ref) for ref in previous['evidence_references']]
    fresh = await collect()
    if any(fresh['observations'][name]['status'] != 'read_only_authenticated'
           for name in ('image_model', 'reasoning_model', 'replicate_account', 'xai_models')):
        raise ValueError('Current provider access unavailable')
    baselines = [body for _, _, body in records if body.get('format') == 'ms.provider_read_evidence/v1']
    if not baselines:
        raise ValueError('Original account/model evidence required')
    for baseline in baselines:
        for name in ('image_model', 'reasoning_model', 'replicate_account', 'xai_models'):
            old, new = baseline['observations'][name], fresh['observations'][name]
            for field in ('principal_sha256', 'model', 'model_ids'):
                if old.get(field) != new.get(field):
                    raise ValueError('Provider evidence changed: ' + name + '/' + field)
    if digest(fresh['observations']['image_model']['model']['latest_version']['openapi_schema']) != SCHEMA_SHA256:
        raise ValueError('Installed image schema changed')
    proofs = []
    for project, owner, report in records:
        if report.get('format') not in ('ms.provider_canary_result/v1', 'ms.quality_canary_revalidation/v1'):
            continue
        if report.get('contract_warnings') or report.get('human_accepted'):
            raise ValueError('Clean transport-only evidence required')
        paid = await client.select_rows('morpheuswire_production_attempts', filters={
            'id': 'eq.' + report['attempt_id'], 'run_id': 'eq.' + report['run_id']})
        if len(paid) != 1:
            raise ValueError('Exact paid canary required')
        paid = paid[0]
        if (paid['status'] != 'complete' or paid['outcome'] != 'delivered'
                or paid['provider_request_id'] != report['provider_request_id']
                or paid['actual_micro_usd'] != report['actual_micro_usd']):
            raise ValueError('Canary settlement changed')
        await read(paid['input_manifest'])
        await read(paid['response_manifest'])
        usage = await client.select_rows('morpheuswire_token_usage', filters={
            'id': 'eq.' + paid['id'], 'usage_job_id': 'eq.' + report['usage_job_id']})
        if len(usage) != 1:
            raise ValueError('One attributed usage row required')
        if paid['category'] in ('image', 'video'):
            await require_clean_media_contract(client, cloud, project_id=project, user_id=owner,
                run_id=report['run_id'], attempt_id=paid['id'], output_reference=report['output_reference'])
            wallets = await client.select_rows('morpheuswire_media_item_charges', filters={
                'id': 'eq.' + usage[0]['billing_item_id'], 'user_id': 'eq.' + owner})
            if len(wallets) != 1 or wallets[0]['status'] != 'settled' or wallets[0]['provider_request_id'] != paid['provider_request_id']:
                raise ValueError('Exact settled media wallet required')
            ledger = await client.select_rows('morpheuswire_credit_transactions', filters={
                'user_id': 'eq.' + owner, 'reference_id': 'eq.' + wallets[0]['id'], 'reference_kind': 'eq.media_item'})
            if not ledger or sum(row['credits'] for row in ledger) != -wallets[0]['settled_credits']:
                raise ValueError('Real media ledger differs')
        else:
            settlement = report['reasoning_wallet_settlement']
            ledger = await client.select_rows('morpheuswire_credit_transactions', filters={
                'id': 'eq.' + settlement['transaction_id'], 'user_id': 'eq.' + owner})
            if len(ledger) != 1 or ledger[0]['credits'] != -settlement['charged_credits']:
                raise ValueError('Real reasoning ledger differs')
        proofs.append({'attempt_id': paid['id'], 'actual_micro_usd': paid['actual_micro_usd'],
            'input_manifest': paid['input_manifest'], 'response_manifest': paid['response_manifest']})
    if len(proofs) != 7:
        raise ValueError('This renewal requires all seven installed transport proofs')
    now = datetime.now(timezone.utc)
    candidate = deepcopy(previous)
    candidate.update(revision=revision, recorded_at=now.isoformat(), expires_at=(now + timedelta(days=7)).isoformat(),
        capability_revision=revision + '-capabilities', tariff_revision=revision + '-tariff')
    for entry in [candidate['director'], candidate['image'], *candidate['videos']]:
        entry['tariff'].update(revision=candidate['tariff_revision'], recorded_at=candidate['recorded_at'])
    project, owner, _ = records[0]
    async def save(value):
        artifact = await cloud.put(project_id=project, user_id=owner, content=canonical(value),
            role='manifest', media_type='application/json')
        _, _, checked = await read(artifact.reference())
        if checked != value:
            raise ValueError('Cloud round-trip changed audit bytes')
        return artifact.reference()
    metadata = await save(fresh)
    review = await save({'format': 'ms.executor_renewal_review/v1', 'recorded_at': now.isoformat(),
        'previous_revision': previous['revision'], 'previous_sha256': rows[0]['sha256'],
        'new_revision': revision, 'expires_at': candidate['expires_at'], 'proofs': proofs,
        'current_provider_metadata': metadata, 'provider_metadata_unchanged': True,
        'operator_price_protocol_review': reviewed_prices, 'provider_posts': 0, 'wallet_mutations': 0,
        'disabled_profiles': 'unchanged; no Seedance or unverified editing/extension',
        'reason': 'Renew unchanged provider evidence for the authorized full Studio production proof.'})
    candidate['evidence_references'] += [metadata, review]
    validate_config(candidate)
    config_reference = await save(candidate)
    if publish:
        existing = await client.select_rows(TABLE, filters={'revision': 'eq.' + revision})
        if existing:
            raise ValueError('Use a new immutable revision; publication never overwrites history')
        await client._request('POST', '/rest/v1/' + TABLE, headers=client._headers({'Prefer': 'return=minimal'}),
            json={'revision': revision, 'config': candidate, 'sha256': digest(candidate), 'active': True})
    return {'revision': revision, 'sha256': digest(candidate), 'config_reference': config_reference,
        'review_reference': review, 'published': publish, 'proofs_verified': len(proofs), 'expires_at': candidate['expires_at']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--reviewed-prices', required=True, help='Dated operator comparison with exact official sources/rates')
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    result = asyncio.run(renew(get_persistence_client(), revision=args.revision,
        reviewed_prices=args.reviewed_prices, publish=args.publish))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
