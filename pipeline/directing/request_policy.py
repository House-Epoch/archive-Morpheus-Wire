"""Saved request construction rules for newly created v2 production runs."""
from copy import deepcopy

from pipeline.directing.contract_version import DIRECTOR_V2
from pipeline.directing.frame_prompt_contract import FRAME_PROMPT_POLICY, FRAME_PROMPT_RELEASE
from pipeline.directing.reference_inputs import CATALOG_REFERENCE_POLICY
from pipeline.directing.sequential_contract import CACHE_LAYOUT
from pipeline.directing.prompts import DirectorInputError


POLICY = {'format': 'ms.direction_request_policy/v1',
          'frame_prompt_release': FRAME_PROMPT_RELEASE,
          'renderer_prompt_policy': FRAME_PROMPT_POLICY,
          'reference_policy': CATALOG_REFERENCE_POLICY,
          'context_layout': CACHE_LAYOUT}


def saved_request_policy(value):
    if value != POLICY:
        raise DirectorInputError('Unsupported saved Director request policy; do not reinterpret retained work')
    return deepcopy(value)


def apply_request_policy(task: dict, context: dict) -> None:
    """Historical absence means historical bytes, including on worker restart."""
    if 'direction_request_policy' not in context:
        return
    policy = saved_request_policy(context['direction_request_policy'])
    call = task['CALL']
    if context.get('director_contract_version') != DIRECTOR_V2 or call.get('director_contract_version') != DIRECTOR_V2:
        raise DirectorInputError('Saved request policy requires the v2 Director contract')
    target = 'TARGET_FRAME' if call['agent_role'] == 'image_director' else 'TARGET_CLIP'
    required = task[target]['intent']['required_variant_ids']
    catalog = task['CATALOG']['snapshot']
    variants = {variant['variant_id']: (entry, variant) for entry in catalog['entries'] for variant in entry['variants']}
    if not isinstance(required, list) or any(identity not in variants for identity in required):
        raise DirectorInputError('Required reference variant is absent from the frozen catalog')
    # These are the required authored catalog bindings, not claims about which
    # characters are visible in an ancestor frame. Temporal appearance resolution
    # remains the semantic intent owner's responsibility.
    states = []
    for identity in required:
        entry, variant = variants[identity]
        if entry['kind'] == 'cast':
            states.extend(value for value in [identity, *variant['component_ids']] if value.startswith('state_'))
    call.update(reference_policy=policy['reference_policy'], context_layout=policy['context_layout'],
                required_reference_variant_ids=list(required), required_state_ids=list(dict.fromkeys(states)))
    if call['agent_role'] == 'image_director':
        call.update(prompt_release=policy['frame_prompt_release'], renderer_prompt_policy=policy['renderer_prompt_policy'])
