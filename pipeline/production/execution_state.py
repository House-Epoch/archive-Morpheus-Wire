"""Read-only production progress derived from durable selected and generated media."""
from __future__ import annotations


async def execution_state(client, *, run, budget, jobs, diagnostic):
    run_id = run['run_id']
    lanes = {}
    frame_state = await client.rpc('morpheuswire_director_moment_snapshot', {
        'p_run_id': run_id, 'p_owner_user_id': run['owner_user_id']})
    moments = frame_state.get('moments') or []
    frame_done = sum(bool(item.get('generated_media_id') and
        (item.get('generated_media') or {}).get('id') == item.get('generated_media_id')) for item in moments)
    frame_budget = (frame_state.get('finished') or {}).get('frame_budget')
    if frame_budget is None:
        plan = budget.get('plan', {})
        frame_budget = (plan.get('runaway_request_fuse', 0)//2
            if type(plan.get('runaway_request_fuse')) is int
            else plan.get('upper_frames', plan.get('image_attempt_cap', 0)))
        guidance = (run.get('context') or {}).get('production_guidance') or {}
        requested = guidance.get('desired_frame_count')
        if type(requested) is int:
            frame_budget = min(frame_budget, requested)
    lanes['frames'] = {'generated': frame_done,
        'total': len(moments) if frame_state.get('finished') else frame_budget,
        'selected': len(moments), 'finished': bool(frame_state.get('finished')),
        'next_target': next((item.get('decision_reference', {}).get('decision_id')
            for item in moments if not item.get('generated_media_id')), None)}
    for stage, singular in (('clips', 'clip'),):
        slots = await client.select_rows('morpheuswire_production_'+singular+'_slots',
            filters={'run_id': 'eq.'+run_id, 'order': 'position.asc'},
            columns=singular+'_id,generated_media_id')
        lanes[stage] = {'generated': sum(bool(slot.get('generated_media_id')) for slot in slots),
            'total': len(slots), 'next_target': next((slot[singular+'_id'] for slot in slots
                if not slot.get('generated_media_id')), None)}
    automatic = True
    job = jobs[0] if jobs else {}
    result = (job.get('payload') or {}).get('ms_director_result') or {}
    stage = {'frame_generation': 'frames', 'video_generation': 'clips'}.get(job.get('job_key'), 'prepare')
    state = {'automatic': automatic, 'stage': stage, 'lanes': lanes,
        'status': 'preparing', 'message': 'Preparing production', 'requires_user_action': False}
    if run['status'] == 'closed':
        state.update(status='stopped', message='Production plan ended')
    elif job.get('cancel_requested') or job.get('status') in {'canceled', 'cancelled', 'cancel_requested', 'paused'}:
        state.update(status='stopped', message='Production stopped; paid results are retained')
    elif diagnostic or result.get('status') in {'needs_input', 'blocked'} or job.get('status') == 'error':
        state.update(status='blocked', message='Blocked: '+((diagnostic or {}).get('message')
            or result.get('reason') or job.get('message') or 'Morpheus must resolve the recorded execution error'),
            requires_user_action=True)
    elif job.get('status') in {'queued', 'running'}:
        if result.get('status') == 'awaiting_provider':
            state.update(status='recovering', message='Recovering the original provider request; no duplicate is submitted')
            return state
        if stage in lanes:
            counts = lanes[stage]
            if not counts['total']:
                state.update(status='preparing', message='Preparing video production' if stage == 'clips' else 'Preparing frame production')
            else:
                state.update(status='generating', message=f"Generating {stage[:-1]} {min(counts['generated']+1, counts['total'])} of {counts['total']}")
            if stage == 'clips' and counts['total'] and counts['generated'] == counts['total']:
                state.update(status='assembling', message='Assembling the generated sequence')
            attempts = await client.select_rows('morpheuswire_production_attempts', filters={
                'run_id': 'eq.'+run_id, 'status': 'in.(reserved,submitting,submitted,reconcile_required)',
                'order': 'created_at.desc', 'limit': '1'}, columns='target_id,category,repair')
            if attempts:
                attempt = attempts[0]
                if attempt['target_id'].endswith((':observer', ':av_audit')):
                    state.update(status='examining', message='Examining generated '+stage[:-1])
                elif attempt.get('repair'):
                    state.update(status='repairing', message='Repairing '+stage[:-1]+' within budget')
                elif attempt['category'] == 'agent':
                    state.update(status='directing', message='Preparing next shot')
        elif job.get('status') == 'queued':
            state.update(status='queued', message='Production queued')
    else:
        finished_frames = lanes['frames']['finished'] and lanes['frames']['generated'] == lanes['frames']['selected']
        # The spend authorization is expressed in aggregate limits; it does
        # not contain a video_attempt_cap.  The explicit feature switch is
        # the authority for whether a finished run still owes a video lane.
        video_included = budget['plan'].get('video_enabled') is True
        finished_clips = lanes['clips']['total'] > 0 and lanes['clips']['generated'] == lanes['clips']['total']
        if finished_frames and (not video_included or finished_clips) and job.get('status') == 'complete':
            state.update(status='completed', message='Completed')
        elif automatic:
            state.update(status='continuing', message=(
                'Selecting generated moments for video production'
                if finished_frames and video_included else 'Preparing next shot'))
    return state
