"""Read-only production progress derived from current cloud jobs and accepted slots."""
from __future__ import annotations

from pipeline.production.spend_envelope import SPEND_AUTHORIZATION_FORMAT


async def execution_state(client, *, run, budget, jobs, reviews, diagnostic):
    run_id = run['run_id']
    lanes = {}
    for stage, singular in (('frames', 'frame'), ('clips', 'clip')):
        slots = await client.select_rows('morpheuswire_production_'+singular+'_slots',
            filters={'run_id': 'eq.'+run_id, 'order': 'position.asc'},
            columns=singular+'_id,accepted_take_id')
        lanes[stage] = {'accepted': sum(bool(slot.get('accepted_take_id')) for slot in slots),
            'total': len(slots), 'next_target': next((slot[singular+'_id'] for slot in slots
                if not slot.get('accepted_take_id')), None)}
    automatic = run['context'].get('review_policy') == 'automatic_clear'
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
    elif not automatic and any(r['decision'] == 'pending' and r.get('current') for r in reviews):
        state.update(status='pending_review', message='Historical production awaits review', requires_user_action=True)
    elif job.get('status') in {'queued', 'running'}:
        if result.get('status') == 'awaiting_provider':
            state.update(status='recovering', message='Recovering the original provider request; no duplicate is submitted')
            return state
        if stage in lanes:
            counts = lanes[stage]
            if not counts['total']:
                state.update(status='preparing', message='Preparing video production' if stage == 'clips' else 'Preparing frame production')
            else:
                state.update(status='generating', message=f"Generating {stage[:-1]} {min(counts['accepted']+1, counts['total'])} of {counts['total']}")
            if stage == 'clips' and counts['total'] and counts['accepted'] == counts['total']:
                state.update(status='assembling', message='Assembling the accepted sequence')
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
        finished_frames = lanes['frames']['total'] > 0 and lanes['frames']['accepted'] == lanes['frames']['total']
        plan = budget['plan']
        video_included = (plan.get('video_enabled') is not False
            if plan.get('format') == SPEND_AUTHORIZATION_FORMAT
            else plan.get('video_attempt_cap', 0) > 0)
        finished_clips = lanes['clips']['total'] > 0 and lanes['clips']['accepted'] == lanes['clips']['total']
        if finished_frames and (not video_included or finished_clips) and job.get('status') == 'complete':
            state.update(status='completed', message='Completed')
        elif automatic:
            state.update(status='continuing', message='Preparing video production' if finished_frames else 'Preparing next shot')
    return state
