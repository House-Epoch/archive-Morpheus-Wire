"""Current accepted output and separately identified generated cloud previews.

Local files exist only inside a caller-owned temporary export directory. The
derived output and provenance manifest are persisted before a download returns.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path
from uuid import UUID

from persistence.assets import MORPHEUSWIRE_PROJECT_ASSETS_TABLE
from pipeline.directing.video_routes import video_payload_input
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest


class ProductionOutputError(ValueError):
    pass


def _pins(value):
    return {key: item for key, item in value.items() if key != 'board_revision'}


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

    async def _candidate_previews(self, identity, output):
        """Expose purchased work without granting continuity/export authority.

        Only the exact current board revision can supply an unaccepted preview.
        Read immutable index entries, never provider URLs or large media payloads
        on the workspace request path. Reuse candidates have no renderer attempt
        and are resolved from their exact cloud review manifest instead.
        """
        rows = {(stage, row['id']): row for stage in ('frames', 'clips')
            for row in output[stage] if not row['accepted']}
        if not rows:
            return
        attempts, reviews = await asyncio.gather(
            self.client.select_rows('morpheuswire_production_attempts', filters={
                'run_id': 'eq.' + output['run_id'], 'category': 'in.(image,video)',
                'status': 'eq.complete', 'artifact_id': 'not.is.null',
                'order': 'created_at.desc,id.desc', 'limit': '1000'},
                columns='id,run_id,target_id,category,status,outcome,revision_stamp,artifact_id,created_at'),
            self.client.select_rows('morpheuswire_production_reviews', filters={
                'run_id': 'eq.' + output['run_id'], 'stage': 'in.(frames,clips)',
                'order': 'created_at.desc,id.desc', 'limit': '1000'}))
        latest_attempts, latest_reviews = {}, {}
        for attempt in attempts:
            stage = {'image': 'frames', 'video': 'clips'}.get(attempt.get('category'))
            key = (stage, attempt.get('target_id'))
            if (key in rows and key not in latest_attempts
                    and attempt.get('run_id') == output['run_id']
                    and attempt.get('status') == 'complete' and attempt.get('outcome') == 'delivered'
                    and attempt.get('revision_stamp') == output['revision_stamp'] and attempt.get('artifact_id')):
                latest_attempts[key] = attempt
        for review in reviews:
            key = (review.get('stage'), review.get('target_id'))
            if (key in rows and key not in latest_reviews and review.get('run_id') == output['run_id']
                    and review.get('revision_stamp') == output['revision_stamp']
                    and review.get('decision') in {'pending', 'approved', 'rejected'}):
                latest_reviews[key] = review
        for key, row in rows.items():
            stage, target = key
            attempt, review = latest_attempts.get(key), latest_reviews.get(key)
            reference = None
            if review:
                candidate = await self._json(identity, review['candidate_reference'], 'manifest')
                if (candidate.get('format') != 'ms.director_review/v1' or candidate.get('stage') != stage
                        or candidate.get('target_id') != target
                        or candidate.get('revision_stamp') != output['revision_stamp']):
                    raise ProductionOutputError('Generated preview candidate identity changed')
                reference = candidate['artifact_reference']
                # A later generated repair supersedes the old review's preview.
                if attempt and reference['artifact_id'] != attempt['artifact_id']:
                    if datetime.fromisoformat(attempt['created_at']) > datetime.fromisoformat(review['created_at']):
                        reference, review = None, None
                    else:
                        attempt = None
            artifact_id = attempt['artifact_id'] if attempt else reference['artifact_id'] if reference else None
            if not artifact_id:
                continue
            artifact = await self.cloud.describe(**identity, artifact_id=artifact_id,
                maximum_bytes=20_000_000 if stage == 'frames' else 200_000_000)
            if (artifact.role != ('frame' if stage == 'frames' else 'clip')
                    or reference is not None and artifact.reference() != reference):
                raise ProductionOutputError('Generated preview differs from its immutable cloud artifact')
            row.update(preview_artifact=artifact.reference(), preview_attempt_id=attempt['id'] if attempt else None,
                review_id=review['id'] if review else None,
                media_status=('examining' if output.get('machine_managed') else
                    {'pending': 'awaiting_review', 'rejected': 'repair_requested',
                     'approved': 'approval_recorded'}[review['decision']]) if review else 'generated',
                preview_url=await self.client.create_signed_url(artifact.bucket, artifact.object_key, expires_in=300))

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
        coverage = await self._json(identity, refs['coverage'], 'intent') if refs.get('coverage') else {}
        lane = await self._json(identity, refs['clip_lane'], 'intent') if refs.get('clip_lane') else {}
        frame_intents = coverage.get('frame_intents', [])
        clip_intents = lane.get('clip_intents', [])
        if coverage and (coverage.get('unmet_required_chr_ids') or coverage.get('coverage_revision') != context['revision_stamp']['coverage_revision']):
            stale = True
        from pipeline.directing.contract_version import lane_format
        if lane and lane.get('format') != lane_format(lane):
            raise ProductionOutputError('Output clip authority is not an authored lane')
        output = {'format': 'ms.production_output/v1', 'project_id': project_id, 'run_id': run['run_id'],
            'machine_managed': context.get('review_policy') == 'automatic_clear',
            'revision_stamp': snapshot['revision_stamp'], 'authoring_revision': context['authoring_revision'],
            'fingerprint': digest(snapshot), 'stale': stale, 'frames': [], 'clips': [],
            'prerequisites': context.get('prerequisites', [])}
        current_frames = {}
        for stage, intents, key, lane_key, source_ref in (
                ('frames', frame_intents, 'frame_id', 'frame_lane', refs.get('coverage')),
                ('clips', clip_intents, 'clip_id', 'clip_lane', refs.get('clip_lane'))):
            slots = snapshot[stage]
            registered = snapshot[lane_key]
            if registered and registered['coverage_reference' if stage == 'frames' else 'intent_reference'] != source_ref:
                raise ProductionOutputError('Registered output lane differs from authored cloud intent')
            if registered and [slot[key] for slot in slots] != [item[key] for item in intents]:
                raise ProductionOutputError('Output slots differ from the complete authored order')
            if len({item[key] for item in intents}) != len(intents):
                raise ProductionOutputError('Duplicate authored output identity')
            by_id = {slot[key]: slot for slot in slots}
            predecessor = None
            prefix_complete = not stale
            for index, intent in enumerate(intents, 1):
                target = intent[key]
                slot = by_id.get(target) or {}
                accepted = slot.get('acceptance')
                ready = bool(prefix_complete and accepted and slot.get('accepted_take_id') == accepted['id'])
                if ready:
                    if (accepted[key] != target or accepted['run_id'] != run['run_id']
                            or accepted.get('predecessor_take_id') != predecessor
                            or slot['intent_sha256'] != digest(intent)
                            or _pins(accepted['previous_revision_stamp']) != _pins(snapshot['revision_stamp'])):
                        raise ProductionOutputError('Accepted output provenance differs from its lane')
                    if stage == 'clips':
                        takes = accepted['record'].get('frame_takes', [])
                        ready = bool(takes) and all(current_frames.get(take['frame_id']) == take['acceptance_id'] for take in takes)
                        ready = ready and all(frame in current_frames for frame in intent['required_frame_ids'])
                row = {'id': target, 'scene_id': intent['scene_id'], 'sequence': index, 'intent': intent,
                    'accepted': ready, 'acceptance_id': accepted['id'] if ready else None,
                    'artifact': None, 'prompt': '', 'preview_url': None,
                    'media_status': 'accepted' if ready else 'planned'}
                if ready:
                    record = accepted['record']
                    artifact = await self.cloud.describe(**identity, artifact_id=record['artifact']['artifact_id'],
                        maximum_bytes=20_000_000 if stage == 'frames' else 200_000_000)
                    if artifact.reference() != record['artifact'] or artifact.role != ('frame' if stage == 'frames' else 'clip'):
                        raise ProductionOutputError('Accepted output artifact differs from its durable take')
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
                            raise ProductionOutputError('Accepted frame has no settled renderer proof')
                        request_ref = attempts[0]['input_manifest']
                    if request_ref:
                        try:
                            request = await self._json(identity, request_ref, 'manifest')
                        except Exception as exc:  # noqa: BLE001 - ArtifactError/read-limit must not hide accepted media
                            from pipeline.production.artifacts import ArtifactError
                            if not isinstance(exc, (ArtifactError, ProductionOutputError)):
                                raise
                            request = None
                        if request is not None:
                            if stage == 'frames':
                                prompt = request['payload']['input']['prompt']
                            else:
                                prompt = video_payload_input(request)['prompt']
                    row.update(artifact=artifact.reference(), prompt=prompt,
                        direction=record['direction'], observation=record['observation'])
                    if previews:
                        row['preview_url'] = await self.client.create_signed_url(artifact.bucket, artifact.object_key, expires_in=300)
                    if stage == 'frames':
                        current_frames[target] = accepted['id']
                    else:
                        row.update(delivery=record['delivery'], measured_media=record['measured_media'],
                            frame_takes=record['frame_takes'])
                        start, end = row['delivery']['start_ms'], row['delivery']['end_ms']
                        if type(start) is not int or type(end) is not int or not 0 <= start < end <= row['measured_media']['duration_ms']:
                            raise ProductionOutputError('Accepted delivered interval is invalid')
                    predecessor = accepted['id']
                else:
                    prefix_complete = False
                output[stage].append(row)
            output[stage + '_complete'] = bool(intents) and all(row['accepted'] for row in output[stage])
            output[stage + '_missing'] = [row['id'] for row in output[stage] if not row['accepted']]
        if previews and not stale:
            await self._candidate_previews(identity, output)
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
        if snapshot is None or digest(snapshot) != projection['fingerprint']:
            raise ProductionOutputError('Accepted outputs changed during export; refresh and download the current revision')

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
            raise ProductionOutputError('Complete current accepted ' + (stage or 'media') + ' are required for this export')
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
        # a time below: holding all 23 accepted clips (200 MB each) in RAM was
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
            """Verified bytes for exactly one accepted take, held only by the caller."""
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
                    raise ProductionOutputError('Accepted media format has no installed archive extension')
                name = f"{stage}/{row['sequence']:04d}_{zip_safe_name(row['id'], stage)}{extension}"
                entries.append(ArchiveEntry(entry_name=name, source_rel=row['id'], path_key='path',
                    row={key: row[key] for key in ('id', 'scene_id', 'sequence', 'acceptance_id', 'artifact')},
                    sidecar_name=name + '.txt' if stage == 'frames' else None,
                    sidecar_text=frame_prompt_sidecar_text({'Frame ID': row['id']}, row['prompt']) if stage == 'frames' else None,
                    sidecar_key='promptPath'))
            await assemble_export_archive(path, entries, index_name='frame_index.json' if stage == 'frames' else 'clip_index.json',
                index_meta={'projectId': project_id, 'productionRunId': projection['run_id'], 'revision': projection['revision_stamp']},
                count_key='imageCount' if stage == 'frames' else 'clipCount', rows_key=stage, read_asset=source_bytes, strict=True)
        elif kind == 'storyboard':
            path, mime = destination / 'storyboard.pdf', 'application/pdf'
            panels = [StoryboardPanel(image=await source_bytes(row['id']), heading=f"#{row['sequence']} {row['scene_id']}",
                caption=row['intent'].get('narrative_purpose') or row['prompt']) for row in rows]
            await asyncio.to_thread(write_frame_storyboard_pdf, panels, path, title=project_id + ' - Storyboard')
        else:
            if scope not in {None, 'film', 'short_story'}:
                raise ProductionOutputError('A trailer requires its own authored accepted clip lane')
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
                    ('id', 'acceptance_id', 'artifact', 'delivery', 'measured_media')} for row in rows])
            export_metadata = {'export_policy': result.export_policy, 'resolution': result.resolution,
                'duration_seconds': result.duration_seconds}
            path, mime = destination / Path(result.artifact_id).name, 'video/mp4'
            expected = sum(row['delivery']['end_ms']-row['delivery']['start_ms'] for row in rows)
            if abs(round(result.duration_seconds*1000)-expected) > max(100, len(rows)*42):
                raise ProductionOutputError('Assembled film duration differs from accepted delivery accounting')
        await self.require_current(**identity, projection=projection)
        artifact = await self.cloud.put(**identity, content=await asyncio.to_thread(path.read_bytes),
            media_type=mime, role='export', source_request_id=projection['run_id'])
        manifest = await self.cloud.put(**identity, content=canonical({'format': 'ms.production_export/v1',
            'run_id': projection['run_id'], 'revision_stamp': projection['revision_stamp'], 'kind': kind,
            'scope': scope, 'input_fingerprint': projection['fingerprint'], 'artifact': artifact.reference(),
            **export_metadata,
            'inputs': [{key: row[key] for key in ('id','acceptance_id','artifact')} for row in rows]}),
            media_type='application/json', role='manifest', source_request_id=projection['run_id'])
        await self.require_current(**identity, projection=projection)
        return {'path': path, 'media_type': mime, 'artifact': artifact.reference(), 'manifest': manifest.reference(),
            'filename': zip_safe_name(project_id, 'project') + '_' + path.name}


def apply_production_projection(snapshot: dict, projection: dict | None) -> dict:
    if projection is None:
        return snapshot
    frames = [{'id': row['id'], 'sceneId': row['scene_id'], 'sequence': row['sequence'],
        'description': row['intent'].get('narrative_purpose', ''), 'shotType': '', 'prompt': row['prompt'],
        'imageUrl': row['preview_url'], 'thumbnailUrl': row['preview_url'],
        'status': 'approved' if row['accepted'] else 'complete' if row['preview_url'] else 'pending',
        'productionMediaStatus': row['media_status'], 'storyAtom': row['intent']} for row in projection['frames']]
    by_id = {row['id']: row for row in frames}
    clips = []
    for row in projection['clips']:
        opening = row['intent'].get('opening_frame_id') or next(iter(row['intent']['required_frame_ids']), '')
        image = (by_id.get(opening) or {}).get('imageUrl')
        duration = ((row['delivery']['end_ms']-row['delivery']['start_ms']) if row['accepted'] else
            row['intent'].get('base_design', {}).get('target_duration_ms', 0)) / 1000
        clips.append({'id': row['id'], 'storyboardId': opening, 'sceneId': row['scene_id'], 'sequence': row['sequence'],
            'imageUrl': image, 'thumbnailUrl': image, 'videoUrl': row['preview_url'], 'prompt': row['prompt'],
            'status': 'approved' if row['accepted'] else 'complete' if row['preview_url'] else 'pending', 'duration': duration,
            'productionMediaStatus': row['media_status'], 'storyAtom': row['intent'],
            'videoGenerationStatus': 'complete' if row['preview_url'] else 'pending'})
    return {**snapshot, 'storyboardFrames': frames, 'timelineFrames': clips, 'productionOutput': projection,
        'beatFrameSets': [], 'timelineBeatSlots': [], 'dialogueBlocks': [],
        'reports': {**snapshot.get('reports', {}), 'finalExport':
            f"/api/projects/{projection['project_id']}/video/export.mp4" if projection['clips_complete'] else None}}
