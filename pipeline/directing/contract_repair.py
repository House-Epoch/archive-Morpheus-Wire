"""Immutable, fenced successors for a paid Director summary disagreement."""
import json
from uuid import UUID, uuid5

from pipeline.directing.media import ImageSelection, prepare_image_director
from pipeline.directing.video_media import prepare_video_director
from pipeline.production.board import canonical
from pipeline.production.retry_policy import repair_retry_limit


async def repair_contract(runtime, prepared, directed, *, stage, target, route, allow_new=True):
    """Walk cloud records from the original; never edit or repurchase a receipt."""
    if runtime.context.get('review_policy') != 'automatic_clear':
        return prepared, directed
    director = runtime.directors[stage]
    for _ in range(repair_retry_limit(runtime.context['plan'])):
        if (directed.get('status') != 'needs_input'
                or directed.get('repair_classification') != 'contract_repair'
                or directed.get('source_error') != {
                    'system': 'story_atom', 'code': 'STALE_CONTEXT', 'pointer': '/decision_summary'}):
            break
        previous = await runtime.read(directed['output_reference'], 'observation')
        envelope = previous if stage == 'frames' else previous.get('envelope', {})
        if (not isinstance(envelope.get('decision_summary'), str)
                or not isinstance(envelope.get('result'), dict)
                or not isinstance(envelope['result'].get('decision_summary'), str)
                or envelope['decision_summary'] == envelope['result']['decision_summary']):
            break
        predecessor = directed['attempt']['id']
        successor = str(uuid5(UUID(predecessor), 'director-contract-repair/v1'))
        exists = await runtime._attempt_exists(successor)
        if not exists and not allow_new:
            from pipeline.directing.prompts import DirectorInputError
            raise DirectorInputError('Purchased media requires its original durable Director contract repair')
        bindings = await runtime.client.select_rows('morpheuswire_director_contract_repairs',
            filters={'attempt_id': 'eq.' + successor, 'limit': '1'})
        if bindings:
            prepared = await director.restore_input(**{
                key: runtime.identity[key] for key in ('project_id', 'user_id')},
                input_reference=bindings[0]['input_reference'])
            reference = bindings[0]['input_reference']
        else:
            task = json.loads(prepared.assembled.task_json)
            task['CALL']['decision_id'] = 'direction_' + successor
            task['EXECUTION']['contract_feedback'] = {
                'format': 'ms.director_contract_repair/v1', 'actor': 'machine',
                'previous_attempt_id': predecessor,
                'previous_decision_reference': directed['output_reference'],
                'previous_decision_canonical': canonical(previous).decode('utf-8'),
                'source_error': directed['source_error'],
                'instruction': 'Return a complete new response for this exact CALL. Write decision_summary '
                    'once and copy it identically into the envelope and result. Preserve the authored intent, '
                    'context, references, timing, and all constraints. The previous response is rejected data.'}
            kwargs = dict(cloud=runtime.cloud, **{
                key: runtime.identity[key] for key in ('project_id', 'user_id')}, task=task,
                selections=([ImageSelection(row['reference'], tuple(row['source_ids']),
                    tuple(row['allowed_reference_roles'])) for row in prepared.selection_records]
                    if stage == 'clips' else [ImageSelection(image.artifact.reference(), image.source_ids,
                        image.allowed_reference_roles) for image in prepared.attachments]),
                required_visual_artifact_ids=prepared.required_visual_artifact_ids,
                limits=runtime.limits if stage == 'clips' else runtime.limits.images,
                observation_references=task['CONTINUITY']['observation_artifacts'])
            if stage == 'clips':
                kwargs.update(video_sample_references=prepared.video_sample_references,
                    board_provenance_references=prepared.board_provenance_references)
            prepared = await (prepare_image_director(**kwargs) if stage == 'frames'
                              else prepare_video_director(**kwargs))
            reference = await runtime.put(prepared.record())
        # Revalidate the live claim even when binding survived a crash before reserve.
        if not exists:
            await runtime.client.rpc('morpheuswire_bind_director_contract_repair', {
            'p_run_id': runtime.identity['run_id'], 'p_owner_user_id': runtime.identity['user_id'],
            'p_predecessor_id': predecessor, 'p_attempt_id': successor,
            'p_input_reference': reference,
            'p_input_canonical': canonical(prepared.record()).decode('utf-8'),
            **{'p_' + key: value for key, value in runtime.fence.items()}})
            await director.reserve(**runtime.identity, attempt_id=successor, input_reference=reference,
                route=route, usage_job_id=runtime.context['usage_job_id'], repair=True, purpose='contract_repair')
        directed = await director.execute(**runtime.identity, **runtime.fence, attempt_id=successor)
    return prepared, directed
