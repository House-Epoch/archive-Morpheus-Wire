"""Read-only prospective AV source loading; no dispatch, upload, RPC or spend path."""
from __future__ import annotations

import asyncio
from decimal import Decimal

from pipeline.directing.av_context import COMPILED_MAX_BYTES
from pipeline.directing.av_multivideo import (
    SELECTION_KEYS,
    project_archive,
    reference,
    require,
)
from pipeline.production.av_operator import AVOperator
from pipeline.production.media_contract import require_clean_media_contract


async def inspect_multivideo_source(client, *, selected: dict, rejected_review_id: str | None = None) -> dict:
    """Read owned Supabase originals, then derive proof in disposable worker scratch.

    This prototype is intentionally unhooked. A future recognized cloud worker
    must publish every returned original byte and authority row before reserve.
    The return value itself is neither durable truth nor approval to execute.
    """
    require(set(selected) == SELECTION_KEYS, 'Exact prospective source selection required')
    project, user, run_id = (selected[name] for name in ('project_id', 'user_id', 'run_id'))
    reader = AVOperator(client)
    await reader.cloud.authorize(project, user)
    run = await reader.one('morpheuswire_production_runs', {'run_id': 'eq.'+run_id,
        'project_id': 'eq.'+project, 'owner_user_id': 'eq.'+user})
    entries = {}

    async def read(ref, role, *, maximum=4_000_000, mime='application/json'):
        artifact, raw = await reader.read(project, user, ref, role, maximum=maximum, mime=mime)
        prior = entries.get(ref['artifact_id'])
        require(prior is None or prior == {'reference': ref, 'role': artifact.role, 'bytes': raw},
            'Repeated original reference changed while preparing an audit')
        entries[ref['artifact_id']] = {'reference': ref, 'role': artifact.role, 'bytes': raw}
        return raw

    async def document(ref, role='manifest', *, maximum=4_000_000):
        import json

        value = json.loads(await read(ref, role, maximum=maximum))
        require(isinstance(value, dict), 'Original archived JSON object required')
        return value

    candidate = await document(selected['candidate_reference'])
    director = await document(selected['director_input_reference'])
    await document(selected['direction_reference'], 'observation')
    compiled = await document(selected['compiled_request_reference'], maximum=COMPILED_MAX_BYTES)
    acceptance = candidate['acceptance']
    await document(acceptance['observation_reference'], 'observation')
    current_samples = await document(acceptance['observation_evidence_reference'])
    for row in current_samples['samples']:
        await read(row['artifact'], 'video_sample', maximum=7_000_000, mime='image/png')
    for ref in director['board_provenance_references']:
        await document(ref)
    attempt = await reader.one('morpheuswire_production_attempts', {'id': 'eq.'+acceptance['video_attempt_id'],
        'run_id': 'eq.'+run_id})
    require(attempt.get('status') == 'complete' and attempt.get('outcome') == 'delivered'
        and attempt.get('artifact_id') == selected['source_reference']['artifact_id']
        and type(attempt.get('actual_micro_usd')) is int and attempt['actual_micro_usd'] >= 0
        and attempt.get('input_manifest') == selected['compiled_request_reference']
        and attempt.get('request_digest') == compiled.get('request_digest'), 'Exact settled current renderer attempt required')
    await require_clean_media_contract(client, reader.cloud, project_id=project, user_id=user,
        run_id=run_id, attempt_id=attempt['id'], output_reference=selected['source_reference'])
    wallet = await reader.one('morpheuswire_media_item_charges', {'project_id': 'eq.'+project,
        'user_id': 'eq.'+user, 'metadata->>production_attempt_id': 'eq.'+attempt['id']})
    require(wallet.get('status') == 'settled' and wallet.get('provider_request_id') == attempt.get('provider_request_id')
        and wallet.get('metadata', {}).get('cloud_artifact') == selected['source_reference']
        and Decimal(str(wallet['actual_cost_usd']))*1_000_000 == attempt['actual_micro_usd'],
        'Exact current paid wallet settlement required')
    await read(selected['source_reference'], 'clip', maximum=100_000_000, mime='video/mp4')
    for item in director['attachments']:
        artifact = await reader.cloud.describe(project_id=project, user_id=user,
            artifact_id=item['artifact_id'], maximum_bytes=7_000_000)
        require(artifact.media_type in {'image/png', 'image/jpeg'}, 'Original PNG/JPEG still required')
        await read(reference(item), artifact.role, maximum=7_000_000, mime=artifact.media_type)
    predecessor = None
    if acceptance.get('predecessor_take_id') is not None:
        predecessor = await reader.one('morpheuswire_production_clip_acceptances', {
            'id': 'eq.'+acceptance['predecessor_take_id'], 'run_id': 'eq.'+run_id})
        await document(predecessor['record']['observation'], 'observation')
    rejected_review = None
    if rejected_review_id is not None:
        rejected_review = await reader.one('morpheuswire_production_reviews', {
            'id': 'eq.'+rejected_review_id, 'run_id': 'eq.'+run_id, 'stage': 'eq.clips',
            'target_id': 'eq.'+selected['clip_id'], 'decision': 'eq.rejected', 'reviewer_user_id': 'eq.'+user})
        rejected = await document(rejected_review['candidate_reference'])
        await document(rejected['acceptance']['observation_reference'], 'observation')
    for ref in director['video_sample_references']:
        sample = await document(ref)
        await read(sample['source'], 'clip', maximum=100_000_000, mime='video/mp4')
        for row in sample['samples']:
            await read(row['artifact'], 'video_sample', maximum=7_000_000, mime='image/png')
    original_entries = list(entries.values())
    projection = await asyncio.to_thread(project_archive, selected=selected, entries=original_entries,
        run=run, predecessor=predecessor, rejected_review=rejected_review)
    from pipeline.production.board import digest

    result = {'format': 'ms.multivideo_av_readonly_inspection/v1', 'projection': projection,
        'original_entries': original_entries, 'source_authentication': {'run': run, 'attempt': attempt, 'wallet': wallet},
        'cloud_originals_hash_verified': True, 'archive_published': False,
        'provider_posts': 0, 'automatic_acceptance': False}
    result['inspection_digest'] = digest({key: value for key, value in result.items() if key != 'original_entries'})
    return result
