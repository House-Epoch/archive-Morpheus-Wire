"""Versioned complete director-authored prompts; canonical evidence stays durable."""
from copy import deepcopy

from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import digest

POLICY = {'format': 'ms.director_renderer_prompt_policy/v1',
    'prompt_field': 'selection.visual_guidance', 'compiler_appended_characters': 0,
    'preserve_story_and_identity': True}
FORMAT = 'ms.director_renderer_bindings/v1'
INSTRUCTION = '''
## Complete renderer prompt contract — ms.director_renderer_prompt_policy/v1

For this request, selection.visual_guidance is the COMPLETE final provider prompt,
not a fragment for a compiler to expand. Write it yourself after examining the
actual storyboard and selected visual references. It is sent byte-for-byte as the video
provider's prompt. The compiler appends ZERO characters. This contract supersedes
earlier statements that the compiler joins audio, look or dialogue prose.

Read EXECUTION.renderer_capacity and the chosen profile's maximum_characters.
The entire visual_guidance string must fit that Unicode-character cap. Aim below
the limit, using concise natural prose instead of JSON, database IDs or repeated
instructions. Include the intended source-image use, subject identity, action,
camera, timing, end state, approved visual direction, prohibitions and required
sound. Include exact required spoken words and speaker attribution. Preserve all
required story facts and locks. A short prompt must not discard a requirement.
Do not invent dialogue, music, people, events or provider controls. If essential
content cannot fit, report the specific conflict rather than emitting overflow.

Keep the existing output schema: exactly format, selection and envelope. Do not
add a prompt field. Continue to populate the typed VideoDirection for audit and
validation, using exact IDs and bindings there. Those fields are NOT appended to
the provider prompt. The final prompt must agree with that typed direction.
'''


def validate_policy(value):
    if value != POLICY:
        raise DirectorInputError('Unknown complete director renderer prompt policy')


def instruction_for(task):
    value = task['EXECUTION'].get('director_renderer_prompt')
    if value is None:
        return ''
    validate_policy(value)
    return INSTRUCTION


def record_prompt(record):
    from pipeline.directing.renderer_projection import POLICY as LEGACY, projection_prompt
    if record.get('format') != FORMAT or 'director_decision' not in record:
        raise DirectorInputError('Complete renderer prompt lacks its original director decision')
    validate_policy(record.get('policy'))
    decision = record['director_decision']
    if digest(decision) != record['provenance']['decision_digest']:
        raise DirectorInputError('Complete renderer prompt differs from its paid direction')
    # Repeat every canonical input/alias/content binding check from the existing
    # projection without using that projection to write provider prose.
    legacy = deepcopy(record)
    legacy.pop('director_decision')
    legacy.update(format=LEGACY['projection'], policy=deepcopy(LEGACY))
    projection_prompt(legacy)
    prompt = decision['selection']['visual_guidance']
    if not isinstance(prompt, str) or not prompt.strip():
        raise DirectorInputError('The director must supply the complete renderer prompt')
    for line in record['semantic_body']['dialogue_verbatim']:
        if line['text'] not in prompt:
            raise DirectorInputError('Complete renderer prompt omitted exact required dialogue')
    return prompt


def project_director_prompt(task, body, *, input_digest, decision, references):
    from pipeline.directing.renderer_projection import project_renderer_body
    validate_policy(task['EXECUTION']['director_renderer_prompt'])
    record, _ = project_renderer_body(task, body, input_digest=input_digest,
        decision_digest=digest(decision), references=references)
    record.update(format=FORMAT, policy=deepcopy(POLICY), director_decision=deepcopy(decision))
    return record, record_prompt(record)
