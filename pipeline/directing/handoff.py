"""Mechanical frame/clip assignment projection; canonical intents remain unchanged."""
from copy import deepcopy


def production_assignment(task: dict) -> dict:
    """One transport vocabulary shared by Frame and Video Directors.

    These are links into the full cached Story Atom context, not a second
    authored graph or new generation permission. Empty optional lists express
    no supplied link; source completeness remains the vendor validator's job.
    """
    stage = 'frames' if 'TARGET_FRAME' in task else 'clips'
    target = task.get('TARGET_FRAME' if stage == 'frames' else 'TARGET_CLIP') or {}
    intent = target.get('intent') or {}
    manifest = (task.get('CALL') or {}).get('context_manifest') or {}
    return deepcopy({
        'format': 'ms.production_assignment/v1',
        'project': task.get('PROJECT') or {},
        'stage': stage,
        'target_id': intent.get('frame_id' if stage == 'frames' else 'clip_id'),
        'intent_sha256': target.get('intent_sha256'),
        'revision': manifest.get('revision') or {},
        'scene_id': intent.get('scene_id'),
        'source': {key: intent.get(key) or [] for key in ('chr_ids', 'beat_ids', 'evt_ids', 'dialogue_ids')},
        'frame_inputs': {key: intent.get(key) or [] for key in ('required_frame_ids', 'eligible_frame_ids')},
        'context_policy': 'The cached story is context. Only this exact intent defines production obligations; '
            'retain carried dialogue, source states and reveal constraints. Scene presence does not require shot visibility.',
    })
