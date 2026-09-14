"""Recoverable director rewrites for measured renderer prompt overflow."""
from __future__ import annotations

import json
from uuid import UUID, uuid5

from pipeline.directing.media import ImageSelection
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_compile import compile_video_direction
from pipeline.directing.video_media import prepare_video_director
from pipeline.directing.video_routes import VideoProfileError
from pipeline.production.spend_envelope import plan_contract_repair_call_cap


def _duration_execution_matches(compiled: dict, required: dict | None) -> bool:
    """Paid request timing must bind the exact director decision that authored it."""
    if required is None:
        return True
    return compiled.get('duration_execution') == required


async def compile_with_repairs(runtime, prepared, directed, *, target, revision, route, allow_new=True,
                               required_duration_execution=None):
    """Compile through durable prompt repairs.

    When a paid video request already exists, pass its duration_execution as
    required_duration_execution. A thinner prompt compiler must not stop on an
    earlier repair whose timing differs from that paid request — accept would
    otherwise compare the wrong director reason/target against the stored
    duration_execution (orchid clip4 after #835 / thin2).
    """
    director = runtime.directors['clips']
    repair_cap = plan_contract_repair_call_cap(runtime.context['plan'])
    for index in range(repair_cap + 1):
        decision = await runtime.read(directed['output_reference'], 'observation')
        walk_reason = None
        try:
            compiled = await compile_video_direction(prepared, decision)
        except VideoProfileError as exc:
            if (runtime.context.get('review_policy') != 'automatic_clear'
                    or not str(exc).startswith('Prompt has ')):
                raise
            walk_reason = exc
        else:
            if _duration_execution_matches(compiled, required_duration_execution):
                return {'status': 'compiled', 'prepared': prepared, 'directed': directed,
                        'decision': decision, 'compiled': compiled}
            if required_duration_execution is None or runtime.context.get('review_policy') != 'automatic_clear':
                raise DirectorInputError(
                    'Compiled director timing differs from the exact paid video request')
            walk_reason = DirectorInputError(
                'Compiled director timing differs from the exact paid video request')

        if index == repair_cap:
            if isinstance(walk_reason, VideoProfileError):
                raise DirectorInputError(
                    'Clip director exhausted its authorized prompt repair allowance') from walk_reason
            raise walk_reason

        # Exact predecessor identity makes every restart walk the same paid
        # chain. No existing request/input/output is modified or repurchased.
        predecessor = directed['attempt']['id']
        attempt_id = str(uuid5(UUID(predecessor), 'renderer-prompt-repair/v1'))
        if await runtime._attempt_exists(attempt_id):
            prepared = await runtime._restore_clip_director_input(attempt_id, target)
        else:
            if not allow_new:
                raise DirectorInputError('Purchased clip requires its original durable director repair') from walk_reason
            if not isinstance(walk_reason, VideoProfileError):
                # Timing mismatch with no further durable repair cannot mint a new director.
                raise walk_reason
            task = json.loads(prepared.assembled.task_json)
            task['CALL']['decision_id'] = 'direction_' + attempt_id
            from pipeline.directing.video_compile import video_renderer_capacity
            semantics = task['CALL'].get('prompt_release') == 'ms.director-semantics/2.0.0'
            if not semantics:
                from pipeline.directing.director_renderer_prompt import POLICY
                task['EXECUTION']['director_renderer_prompt'] = dict(POLICY)
            task['EXECUTION']['renderer_capacity'] = video_renderer_capacity(task)
            rewrite_instruction = (
                'Shorten selection.visual_guidance and other authored direction prose. '
                if semantics else
                'Write the entire provider-ready prompt in selection.visual_guidance. '
                'The compiler appends no prose or metadata. ')
            task['EXECUTION']['compiler_feedback'] = {
                'format': 'ms.renderer_prompt_repair/v1', 'actor': 'machine',
                'previous_attempt_id': predecessor,
                'previous_decision_reference': directed['output_reference'],
                'previous_decision': decision, 'measurement': str(walk_reason),
                'instruction': rewrite_instruction +
                    'Preserve all required facts, identity, dialogue, look, timing and bindings. '
                    'The complete compiled prompt must fit the selected limit. '
                    'Do not remove a story requirement or claim an unmeasured character count.'}
            prepared = await prepare_video_director(cloud=runtime.cloud, **{
                key: runtime.identity[key] for key in ('project_id', 'user_id')}, task=task,
                selections=[ImageSelection(row['reference'], tuple(row['source_ids']),
                    tuple(row['allowed_reference_roles'])) for row in prepared.selection_records],
                required_visual_artifact_ids=prepared.required_visual_artifact_ids, limits=runtime.limits,
                observation_references=task['CONTINUITY']['observation_artifacts'],
                video_sample_references=prepared.video_sample_references,
                board_provenance_references=prepared.board_provenance_references)
            reference = await runtime.put(prepared.record())
            from pipeline.production.board import canonical
            await runtime.client.rpc('morpheuswire_bind_clip_director_rewrite', {
                'p_run_id': runtime.identity['run_id'],
                'p_owner_user_id': runtime.identity['user_id'],
                'p_predecessor_id': predecessor, 'p_attempt_id': attempt_id,
                'p_input_reference': reference,
                'p_input_canonical': canonical(prepared.record()).decode('utf-8'),
                **{'p_' + key: value for key, value in runtime.fence.items()},
            })
            await director.reserve(**runtime.identity, attempt_id=attempt_id,
                input_reference=reference, route=route, usage_job_id=runtime.context['usage_job_id'],
                repair=True, purpose='contract_repair')
        directed = await director.execute(**runtime.identity, **runtime.fence, attempt_id=attempt_id)
        if directed['status'] != 'direction_ready':
            return {'status': 'pending', 'directed': directed}
