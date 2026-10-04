"""Current generated output and durable cloud exports.

Local files exist only inside a caller-owned temporary export directory. The
derived output and provenance manifest are persisted before a download returns.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from uuid import UUID

from persistence.assets import MORPHEUSWIRE_PROJECT_ASSETS_TABLE
from pipeline.directing.video_routes import video_payload_input
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from pipeline.production.generated_media import artifact as media_artifact, fact as media_fact, fact_id as media_id, record as media_record


class ProductionOutputError(ValueError):
    pass


def _pins(value):
    return {key: item for key, item in value.items() if key != 'board_revision'}


def _row_story_context(row):
    return row.get('intent') or row.get('chronology_context') or {}


class ProductionOutput:
    def __init__(self, persistence, *, namespace='production'):
        self.client = persistence
        self.cloud = CloudArtifacts(persistence, namespace=namespace)

    async def _json(self, identity, reference, role):
        artifact, raw = await self.cloud.read(**identity, artifact_id=reference['artifact_id'], maximum_bytes=16_000_000)
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise ProductionOutputError('Output authority differs from its immutable cloud reference')
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ProductionOutputError('Output authority must be a JSON object')
        return value

    async def _snapshot(self, identity):
        await self.cloud.authorize(**identity)
        return await self.client.rpc('morpheuswire_production_output_snapshot', {
            'p_project_id': identity['project_id'], 'p_owner_user_id': str(UUID(identity['user_id']))})

    async def _require_observed_output(self, identity, snapshot, moment_snapshot):
        """Admit current pointers only when their exact accepted proofs survive.

        Renderer settlement proves delivery, not observation. The service-only
        RPC joins each current pointer to its run, target, moment, immutable
        record and accepted observation proof. Empty planned lanes are valid.
        """
        for stage, rows in (('frames', moment_snapshot.get('moments') or []),
                            ('clips', snapshot.get('clips') or [])):
            expected = sum(row.get('generated_media_id') is not None for row in rows)
            observed = await self.client.rpc('morpheuswire_observed_generated_progress', {
                'p_run_id': snapshot['run']['run_id'],
                'p_owner_user_id': str(UUID(identity['user_id'])), 'p_stage': stage})
            if (not isinstance(observed, dict)
                    or type(observed.get('total')) is not int
                    or type(observed.get('accepted')) is not int
                    or observed['total'] != expected or observed['accepted'] != expected):
                raise ProductionOutputError(
                    'Current generated ' + stage + ' require exact accepted observation proofs')

    async def _clip_accounting(self, identity, record, artifact_reference, clip_id):
        """Read mechanical timing from the generated fact or its exact sample manifest.

        Early generated-media clips recorded the measured timing and immutable
        sample reference before the output projection gained delivery fields.
        The cloud sample manifest is the source of their measured media; never
        infer it from a requested duration or a local file.
        """
        delivery, measured = record.get('delivery'), record.get('measured_media')
        if not isinstance(delivery, dict) or not isinstance(measured, dict):
            timing, sample_reference = record.get('timing'), record.get('video_samples_reference')
            if not isinstance(timing, dict) or not isinstance(sample_reference, dict):
                raise ProductionOutputError('Generated clip has no durable delivery measurement')
            sample = await self._json(identity, sample_reference, 'manifest')
            if (sample.get('format') != 'morpheus.video_samples/v1'
                    or sample.get('source') != artifact_reference
                    or sample.get('clip_id') != clip_id
                    or not isinstance(sample.get('measured_media'), dict)):
                raise ProductionOutputError('Generated clip sample evidence differs from its cloud fact')
            measured = sample['measured_media']
            delivery = {'start_ms': timing.get('delivered_start_ms'),
                'end_ms': timing.get('delivered_end_ms')}
            if timing.get('returned_duration_ms') != measured.get('duration_ms'):
                raise ProductionOutputError('Generated clip timing differs from measured cloud evidence')
        start, end, duration = delivery.get('start_ms'), delivery.get('end_ms'), measured.get('duration_ms')
        if (type(start) is not int or type(end) is not int or type(duration) is not int
                or not 0 <= start < end <= duration):
            raise ProductionOutputError('Generated delivered interval is invalid')
        return delivery, measured

    async def current(self, *, project_id: str, user_id: str, authoring_revision: str | None = None,
                      previews: bool = True) -> dict | None:
        identity = {'project_id': project_id, 'user_id': user_id}
        snapshot = await self._snapshot(identity)
        if snapshot is None:
            return None
        run = snapshot['run']
        context = await self._json(identity, run['context_reference'], 'manifest')
        if (run['project_id'] != project_id or run['owner_user_id'] != str(UUID(user_id))
                or context != run['context'] or context.get('mode') != 'ms.director'):
            raise ProductionOutputError('Active output context identity changed')
        stale = (_pins(context['revision_stamp']) != _pins(snapshot['revision_stamp'])
            or authoring_revision is not None and context['authoring_revision'] != authoring_revision)
        refs = context['refs']
        moment_snapshot = await self.client.rpc('morpheuswire_director_moment_snapshot', {
            'p_run_id': run['run_id'], 'p_owner_user_id': str(UUID(user_id))})
        video_decision_snapshot = await self.client.rpc('morpheuswire_director_video_decision_snapshot', {
            'p_run_id': run['run_id'], 'p_owner_user_id': str(UUID(user_id))})
        await self._require_observed_output(identity, snapshot, moment_snapshot)
        lane = await self._json(identity, refs['clip_lane'], 'intent') if refs.get('clip_lane') else {}
        clip_intents = lane.get('clip_intents', [])
        from pipeline.directing.contract_version import lane_format
        if lane and lane.get('format') != lane_format(lane):
            raise ProductionOutputError('Output clip authority is not an authored lane')
        output = {'format': 'ms.production_output/v1', 'project_id': project_id, 'run_id': run['run_id'],
            'autonomous': True,
            'revision_stamp': snapshot['revision_stamp'], 'authoring_revision': context['authoring_revision'],
            'fingerprint': digest({'production': snapshot, 'director_moments': moment_snapshot,
                'video_decisions': video_decision_snapshot}),
            'stale': stale, 'frames': [], 'clips': [],
            'prerequisites': context.get('prerequisites', [])}
        current_moments = {}
        predecessor = None
        for index, moment in enumerate(moment_snapshot.get('moments') or [], 1):
            generated = media_fact(moment)
            target = moment.get('decision_reference', {}).get('decision_id')
            ready = bool(not stale and generated and media_id(moment) == generated.get('id'))
            if ready:
                record = media_record(moment)
                if (record.get('target_id') != target or record.get('predecessor_id') != predecessor
                        or record.get('intent_sha256') != digest(moment.get('chronology_context'))
                        or _pins(generated.get('previous_revision_stamp', snapshot['revision_stamp'])) != _pins(snapshot['revision_stamp'])):
                    raise ProductionOutputError('Generated frame provenance differs from its selected Director decision')
            row = {'id': target, 'scene_id': moment.get('chronology_context', {}).get('scene_id'),
                'sequence': index, 'chronology_context': moment.get('chronology_context'),
                'generated': ready, 'generated_media_id': media_id(moment) if ready else None,
                'artifact': None, 'prompt': '', 'preview_url': None,
                'media_status': 'generated' if ready else 'planned'}
            if ready:
                record = media_record(moment)
                reference = media_artifact(moment)
                artifact = await self.cloud.describe(**identity, artifact_id=reference['artifact_id'], maximum_bytes=20_000_000)
                if artifact.reference() != reference or artifact.role != 'frame':
                    raise ProductionOutputError('Selected frame artifact differs from its durable cloud fact')
                direction = await self._json(identity, record['direction'], 'observation')
                envelope = direction.get('envelope', direction)
                prompt = envelope.get('result', {}).get('prompt', '')
                attempt_id = record.get('provider_receipt', {}).get('media_attempt_id')
                if not attempt_id:
                    raise ProductionOutputError('Selected generated frame has no renderer attempt receipt')
                attempts = await self.client.select_rows('morpheuswire_production_attempts', filters={
                    'id': 'eq.'+attempt_id, 'run_id': 'eq.'+run['run_id'], 'limit': '1'})
                if not attempts or attempts[0].get('status') != 'complete':
                    raise ProductionOutputError('Selected generated frame has no settled renderer proof')
                request_ref = attempts[0].get('input_manifest') or record.get('request_reference')
                if request_ref:
                    request = await self._json(identity, request_ref, 'manifest')
                    compiled = request
                    if request.get('format') == 'morpheus.paid_image_request/v1':
                        compiled = await self._json(identity, request['input_reference'], 'manifest')
                    if isinstance(compiled.get('payload'), dict):
                        prompt = compiled['payload']['input']['prompt']
                row.update(artifact=artifact.reference(), prompt=prompt, direction=record['direction'])
                if previews:
                    row['preview_url'] = await self.client.create_signed_url(artifact.bucket, artifact.object_key, expires_in=300)
                current_moments[target] = {'moment_id': moment['id'],
                    'generated_media_id': media_id(moment), 'artifact_reference': reference}
                predecessor = media_id(moment)
            output['frames'].append(row)
        output['frames_complete'] = (bool(moment_snapshot.get('finished'))
            and all(row['generated'] for row in output['frames']))
        output['frames_missing'] = [row['id'] for row in output['frames'] if not row['generated']]
        for stage, intents, key, lane_key, source_ref in (
                ('clips', clip_intents, 'clip_id', 'clip_lane', refs.get('clip_lane')),):
            slots = snapshot[stage]
            registered = snapshot[lane_key]
            if registered and registered['coverage_reference' if stage == 'frames' else 'intent_reference'] != source_ref:
                raise ProductionOutputError('Registered output lane differs from authored cloud intent')
            if registered and [slot[key] for slot in slots] != [item[key] for item in intents]:
                raise ProductionOutputError('Output slots differ from the complete authored order')
            if len({item[key] for item in intents}) != len(intents):
                raise ProductionOutputError('Duplicate authored output identity')
            by_id = {slot[key]: slot for slot in slots}
            decisions = {row['clip_id']: row for row in video_decision_snapshot.get('decisions') or []}
            predecessor = None
            prefix_complete = not stale
            for index, intent in enumerate(intents, 1):
                target = intent[key]
                slot = by_id.get(target) or {}
                generated = media_fact(slot)
                record = media_record(slot) if generated else {}
                ready = bool(prefix_complete and generated and media_id(slot) == generated.get('id'))
                if ready:
                    if (record.get('target_id') != target
                            or record.get('predecessor_id') != predecessor
                            or record.get('intent_sha256') != digest(intent)
                            or generated.get('run_id') not in {None, run['run_id']}
                            or _pins(generated.get('previous_revision_stamp', snapshot['revision_stamp'])) != _pins(snapshot['revision_stamp'])):
                        raise ProductionOutputError('Generated output provenance differs from its lane')
                    if stage == 'clips':
                        generated_record = media_record(slot)
                        decision = decisions.get(target)
                        chosen = generated_record.get('selected_moments', [])
                        ready = bool(decision and chosen
                            and generated_record.get('video_decision_id') == decision.get('id')
                            and decision.get('intent_sha256') == digest(intent)
                            and decision.get('decision_reference', {}).get('reference') == generated_record.get('direction')
                            and decision.get('input_reference') == generated_record.get('input')
                            and decision.get('selected_moments') == chosen
                            and all(current_moments.get(item.get('decision_id'), {}).get('generated_media_id')
                                    == item.get('generated_media_id')
                                    and current_moments.get(item.get('decision_id'), {}).get('artifact_reference')
                                    == item.get('artifact_reference') for item in chosen))
                row = {'id': target, 'scene_id': intent['scene_id'], 'sequence': index, 'intent': intent,
                    'generated': ready, 'generated_media_id': media_id(slot) if ready else None,
                    'artifact': None, 'prompt': '', 'preview_url': None,
                    'media_status': 'generated' if ready else 'planned'}
                if ready:
                    record = media_record(slot)
                    artifact = await self.cloud.describe(**identity, artifact_id=media_artifact(slot)['artifact_id'],
                        maximum_bytes=20_000_000 if stage == 'frames' else 200_000_000)
                    if artifact.reference() != media_artifact(slot) or artifact.role != ('frame' if stage == 'frames' else 'clip'):
                        raise ProductionOutputError('Generated output artifact differs from its durable cloud fact')
                    direction = await self._json(identity, record['direction'], 'observation')
                    result = direction.get('envelope', direction)['result']
                    # Prefer the thin direction prompt. Compiled image/video request
                    # manifests can embed reference bytes and exceed the JSON read
                    # cap (orchid live: ~18MB input_manifest) — never block Studio
                    # open on that secondary prompt source.
                    prompt = (
                        result.get('renderer_prompt')
                        if isinstance(result.get('renderer_prompt'), str) and result.get('renderer_prompt').strip()
                        else json.dumps(result, ensure_ascii=False, indent=2)
                    )
                    request_ref = record.get('request')
                    if stage == 'frames' and record.get('image_attempt_id'):
                        attempts = await self.client.select_rows('morpheuswire_production_attempts', filters={
                            'id': 'eq.'+record['image_attempt_id'], 'run_id': 'eq.'+run['run_id'], 'limit': '1'})
                        if not attempts or attempts[0]['status'] != 'complete':
                            raise ProductionOutputError('Generated frame has no settled renderer proof')
                        request_ref = attempts[0]['input_manifest']
                    if request_ref:
                        try:
                            request = await self._json(identity, request_ref, 'manifest')
                        except Exception as exc:  # noqa: BLE001 - ArtifactError/read-limit must not hide generated media
                            from pipeline.production.artifacts import ArtifactError
                            if not isinstance(exc, (ArtifactError, ProductionOutputError)):
                                raise
                            request = None
                        if request is not None:
                            if stage == 'frames':
                                prompt = request['payload']['input']['prompt']
                            else:
                                prompt = video_payload_input(request)['prompt']
                    row.update(artifact=artifact.reference(), prompt=prompt, direction=record['direction'])
                    if record.get('observation'):
                        row['observation'] = record['observation']
                    if previews:
                        row['preview_url'] = await self.client.create_signed_url(artifact.bucket, artifact.object_key, expires_in=300)
                    if stage == 'clips':
                        delivery, measured = await self._clip_accounting(identity, record,
                            artifact.reference(), target)
                        row.update(delivery=delivery, measured_media=measured,
                            video_decision_id=record['video_decision_id'],
                            selected_moments=record['selected_moments'])
                    predecessor = media_id(slot)
                else:
                    prefix_complete = False
                output[stage].append(row)
            output[stage + '_complete'] = bool(intents) and all(row['generated'] for row in output[stage])
            output[stage + '_missing'] = [row['id'] for row in output[stage] if not row['generated']]
        return output

    async def existing_export(self, *, project_id: str, user_id: str, projection: dict,
                              kind: str, scope: str | None = None) -> dict | None:
        """The durable export already minted for this exact kind and fingerprint.

        Export manifests are immutable and carry the run, revision, kind and
        input fingerprint, so a resumed assembly can recognise its own earlier
        work instead of re-deriving and re-uploading it. This is a reuse
        optimisation only: an unreadable or unmatched index never blocks the
        export, it simply reports nothing to reuse.
        """
        identity = {'project_id': project_id, 'user_id': user_id}
        try:
            await self.cloud.authorize(**identity)
            rows = await self.client.select_rows(MORPHEUSWIRE_PROJECT_ASSETS_TABLE, filters={
                'project_id': 'eq.' + project_id,
                'metadata->>source_request_id': 'eq.' + projection['run_id'],
                'metadata->>role': 'eq.manifest', 'limit': '500'}, columns='id')
        except Exception:  # noqa: BLE001 - reuse is best-effort; the export still runs
            return None
        for row in rows:
            try:
                record = await self.cloud.describe(**identity, artifact_id=row['id'],
                    maximum_bytes=4_000_000)
                manifest = await self._json(identity, record.reference(), 'manifest')
            except Exception:  # noqa: BLE001 - a non-export manifest is simply not a match
                continue
            if (manifest.get('format') != 'ms.production_export/v1'
                    or manifest.get('kind') != kind or manifest.get('scope') != scope
                    or manifest.get('run_id') != projection['run_id']
                    or manifest.get('revision_stamp') != projection['revision_stamp']
                    or manifest.get('input_fingerprint') != projection['fingerprint']):
                continue
            reference = manifest.get('artifact') or {}
            try:
                exported = await self.cloud.describe(**identity,
                    artifact_id=reference.get('artifact_id'))
            except Exception:  # noqa: BLE001 - a vanished export is rebuilt, not reused
                continue
            if exported.reference() != reference or exported.role != 'export':
                continue
            return {'path': None, 'media_type': exported.media_type, 'artifact': reference,
                    'manifest': record.reference(), 'filename': None, 'reused': True}
        return None

    async def require_current(self, *, project_id, user_id, projection):
        snapshot = await self._snapshot({'project_id': project_id, 'user_id': user_id})
        if snapshot is None:
            raise ProductionOutputError('Generated outputs changed during export; refresh and download the current revision')
        moment_snapshot = await self.client.rpc('morpheuswire_director_moment_snapshot', {
            'p_run_id': snapshot['run']['run_id'], 'p_owner_user_id': str(UUID(user_id))})
        video_decision_snapshot = await self.client.rpc('morpheuswire_director_video_decision_snapshot', {
            'p_run_id': snapshot['run']['run_id'], 'p_owner_user_id': str(UUID(user_id))})
        if digest({'production': snapshot, 'director_moments': moment_snapshot,
                   'video_decisions': video_decision_snapshot}) != projection['fingerprint']:
            raise ProductionOutputError('Generated outputs changed during export; refresh and download the current revision')
        await self._require_observed_output(
            {'project_id': project_id, 'user_id': user_id}, snapshot, moment_snapshot)

    async def export(self, *, project_id: str, user_id: str, projection: dict, kind: str,
                     destination: Path, scope: str | None = None) -> dict:
        from pipeline.export_archives import (
            ArchiveEntry,
            StoryboardPanel,
            assemble_export_archive,
            frame_prompt_sidecar_text,
            write_frame_storyboard_pdf,
            zip_safe_name,
        )
        stage = 'clips' if kind in {'film', 'clips'} else 'frames' if kind in {'images', 'storyboard'} else ''
        if not stage or not projection.get(stage + '_complete') or projection['stale']:
            raise ProductionOutputError('Complete current generated ' + (stage or 'media') + ' are required for this export')
        identity = {'project_id': project_id, 'user_id': user_id}
        await self.require_current(**identity, projection=projection)
        destination = Path(destination)
        await asyncio.to_thread(destination.mkdir, parents=True, exist_ok=True)
        rows = projection[stage]
        export_metadata = {}
        role = 'frame' if stage == 'frames' else 'clip'
        ceiling = 20_000_000 if stage == 'frames' else 200_000_000
        # Preflight every input's immutable identity and byte ceiling from the
        # index, without pulling any media. Clip bytes are then fetched one at
        # a time below: holding all 23 generated clips (200 MB each) in RAM was
        # the export's real memory profile, and nothing here needs two at once.
        for row in rows:
            artifact = await self.cloud.describe(**identity,
                artifact_id=row['artifact']['artifact_id'], maximum_bytes=ceiling)
            if artifact.reference() != row['artifact'] or artifact.role != role:
                raise ProductionOutputError('Export input identity changed')
            # Current profiles deliver the complete generated clip. A future
            # extension profile requires a verified trim transform before it
            # can enter these exports; source material must never repeat.
            if stage == 'clips' and (row['delivery']['start_ms'] != 0
                    or row['delivery']['end_ms'] != row['measured_media']['duration_ms']):
                raise ProductionOutputError('This delivered interval requires an installed export trim transform')
        by_id = {row['id']: row for row in rows}

        async def source_bytes(target):
            """Verified bytes for exactly one generated clip, held only by the caller."""
            row = by_id[target]
            artifact, raw = await self.cloud.read(**identity,
                artifact_id=row['artifact']['artifact_id'], maximum_bytes=ceiling)
            if artifact.reference() != row['artifact'] or artifact.role != role:
                raise ProductionOutputError('Export input identity changed')
            return raw
        if kind in {'images', 'clips'}:
            path, mime = destination / (kind + '.zip'), 'application/zip'
            entries = []
            for row in rows:
                extensions = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp'} if stage == 'frames' else {'video/mp4': '.mp4'}
                extension = extensions.get(row['artifact']['media_type'])
                if extension is None:
                    raise ProductionOutputError('Generated media format has no installed archive extension')
                name = f"{stage}/{row['sequence']:04d}_{zip_safe_name(row['id'], stage)}{extension}"
                entries.append(ArchiveEntry(entry_name=name, source_rel=row['id'], path_key='path',
                    row={key: row[key] for key in ('id', 'scene_id', 'sequence', 'generated_media_id', 'artifact')},
                    sidecar_name=name + '.txt' if stage == 'frames' else None,
                    sidecar_text=frame_prompt_sidecar_text({'Frame ID': row['id']}, row['prompt']) if stage == 'frames' else None,
                    sidecar_key='promptPath'))
            await assemble_export_archive(path, entries, index_name='frame_index.json' if stage == 'frames' else 'clip_index.json',
                index_meta={'projectId': project_id, 'productionRunId': projection['run_id'], 'revision': projection['revision_stamp']},
                count_key='imageCount' if stage == 'frames' else 'clipCount', rows_key=stage, read_asset=source_bytes, strict=True)
        elif kind == 'storyboard':
            path, mime = destination / 'storyboard.pdf', 'application/pdf'
            panels = [StoryboardPanel(image=await source_bytes(row['id']), heading=f"#{row['sequence']} {row['scene_id']}",
                caption=_row_story_context(row).get('narrative_purpose')
                    or _row_story_context(row).get('summary') or _row_story_context(row).get('line') or row['prompt'])
                for row in rows]
            await asyncio.to_thread(write_frame_storyboard_pdf, panels, path, title=project_id + ' - Storyboard')
        else:
            if scope not in {None, 'film', 'short_story'}:
                raise ProductionOutputError('A trailer requires its own authored generated clip lane')
            from pipeline.ensemble.export_policy import MS_NATIVE_SOURCE_POLICY
            from pipeline.ensemble.export_runtime import export_ordered_clips
            paths = []
            for row in rows:
                source = destination / f"input_{row['sequence']:04d}.mp4"
                await asyncio.to_thread(source.write_bytes, await source_bytes(row['id']))
                paths.append(source)
            result = await asyncio.to_thread(export_ordered_clips, destination, project_id=project_id,
                ordered_clip_paths=paths, variant='ms_final', output_dir=destination,
                export_policy=MS_NATIVE_SOURCE_POLICY,
                source_contracts=[{key: row[key] for key in
                    ('id', 'generated_media_id', 'artifact', 'delivery', 'measured_media')} for row in rows])
            export_metadata = {'export_policy': result.export_policy, 'resolution': result.resolution,
                'duration_seconds': result.duration_seconds}
            path, mime = destination / Path(result.artifact_id).name, 'video/mp4'
            expected = sum(row['delivery']['end_ms']-row['delivery']['start_ms'] for row in rows)
            if abs(round(result.duration_seconds*1000)-expected) > max(100, len(rows)*42):
                raise ProductionOutputError('Assembled film duration differs from generated delivery accounting')
        await self.require_current(**identity, projection=projection)
        artifact = await self.cloud.put(**identity, content=await asyncio.to_thread(path.read_bytes),
            media_type=mime, role='export', source_request_id=projection['run_id'])
        manifest = await self.cloud.put(**identity, content=canonical({'format': 'ms.production_export/v1',
            'run_id': projection['run_id'], 'revision_stamp': projection['revision_stamp'], 'kind': kind,
            'scope': scope, 'input_fingerprint': projection['fingerprint'], 'artifact': artifact.reference(),
            **export_metadata,
            'inputs': [{key: row[key] for key in ('id','generated_media_id','artifact')} for row in rows]}),
            media_type='application/json', role='manifest', source_request_id=projection['run_id'])
        await self.require_current(**identity, projection=projection)
        return {'path': path, 'media_type': mime, 'artifact': artifact.reference(), 'manifest': manifest.reference(),
            'filename': zip_safe_name(project_id, 'project') + '_' + path.name}


def apply_production_projection(snapshot: dict, projection: dict | None) -> dict:
    if projection is None:
        return snapshot
    frames = [{'id': row['id'], 'sceneId': row['scene_id'], 'sequence': row['sequence'],
        'description': ((row.get('intent') or {}).get('narrative_purpose')
            or (row.get('chronology_context') or {}).get('summary')
            or (row.get('chronology_context') or {}).get('line', '')), 'shotType': '', 'prompt': row['prompt'],
            'imageUrl': row['preview_url'], 'thumbnailUrl': row['preview_url'],
            'status': 'complete' if row['generated'] else 'pending',
        'productionMediaStatus': row['media_status'],
        'storyAtom': row.get('intent') or row.get('chronology_context')} for row in projection['frames']]
    by_id = {row['id']: row for row in frames}
    clips = []
    for row in projection['clips']:
        # Current selected-moment intents have no required_frame_ids. The
        # committed video decision records the exact generated opening anchor;
        # use that durable binding for the workspace thumbnail and storyboard.
        selected = row.get('selected_moments') or []
        opening = (row['intent'].get('opening_frame_id')
            or next((item['decision_id'] for item in selected
                     if item.get('role') == 'opening_anchor'), None)
            or next((item['decision_id'] for item in selected), None)
            or next(iter(row['intent'].get('required_frame_ids') or []), ''))
        image = (by_id.get(opening) or {}).get('imageUrl')
        duration = ((row['delivery']['end_ms']-row['delivery']['start_ms']) if row['generated'] else
            row['intent'].get('base_design', {}).get('target_duration_ms', 0)) / 1000
        clips.append({'id': row['id'], 'storyboardId': opening, 'sceneId': row['scene_id'], 'sequence': row['sequence'],
            'imageUrl': image, 'thumbnailUrl': image, 'videoUrl': row['preview_url'], 'prompt': row['prompt'],
            'status': 'complete' if row['generated'] else 'pending', 'duration': duration,
            'productionMediaStatus': row['media_status'], 'storyAtom': row['intent'],
            'videoGenerationStatus': 'complete' if row['generated'] else 'pending'})
    return {**snapshot, 'storyboardFrames': frames, 'timelineFrames': clips, 'productionOutput': projection,
        'beatFrameSets': [], 'timelineBeatSlots': [], 'dialogueBlocks': [],
        'reports': {**snapshot.get('reports', {}), 'finalExport':
            f"/api/projects/{projection['project_id']}/video/export.mp4" if projection['clips_complete'] else None}}
