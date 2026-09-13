"""Opt-in renderer-prompt authority without widening archived v2 contracts.

This is a representation extension owned by Morpheus. StoryAtom still validates
all semantic fields after the renderer prompt is projected out of a copy.
Selecting this contract does not authorize a run, a model, or a paid request.
"""
from copy import deepcopy

FRAME_PROMPT_RELEASE = 'ms.frame-prompts/2.0.0'
FRAME_PROMPT_POLICY = 'ms.frame-prompt-authority/v1'
FRAME_PROMPT_SCHEMA_ID = 'urn:morpheus:frame-prompts:2.0.0'
MAX_RENDERER_PROMPT_CHARACTERS = 30_000


class FramePromptContractError(ValueError):
    """An explicit saved frame-prompt contract is missing or inconsistent."""


def authored_frame_prompt_enabled(call: dict) -> bool:
    if not isinstance(call, dict):
        raise FramePromptContractError('Explicit Director call required')
    selected = call.get('prompt_release') == FRAME_PROMPT_RELEASE
    policy = call.get('renderer_prompt_policy')
    if selected:
        if policy != FRAME_PROMPT_POLICY or call.get('agent_role') != 'image_director':
            raise FramePromptContractError('Authored frame prompt requires its exact saved image-only policy')
        return True
    if policy is not None:
        raise FramePromptContractError('Renderer-prompt policy cannot reinterpret another prompt release')
    return False


def frame_prompt_response_schema(base_schema: dict) -> dict:
    """Copy the pinned vendor schema and extend only its frame output.

    All historical definitions and required semantic fields remain unchanged.
    The caller must obtain base_schema from the exact installed vendor, then
    compare the complete result to the saved request before paid execution.
    """
    try:
        # The vendor exports a definitions bundle, not a selected response root.
        # Accept that exact form or an explicitly selected envelope; never
        # reinterpret a root which selected a different contract.
        if (not isinstance(base_schema, dict)
                or ('$ref' in base_schema and base_schema['$ref'] != '#/$defs/AgentEnvelopeV2')):
            raise KeyError('envelope')
        result = deepcopy(base_schema)
        result['$ref'] = '#/$defs/AgentEnvelopeV2'
        direction = result['$defs']['FrameDirectionV2']
        envelope = result['$defs']['AgentEnvelopeV2']
        if (direction.get('type') != 'object' or direction.get('additionalProperties') is not False
                or not isinstance(direction.get('properties'), dict)
                or not isinstance(direction.get('required'), list)
                or not {'operation', 'decision_summary'} <= set(direction['required'])
                or 'renderer_prompt' in direction['properties']
                or 'renderer_prompt' in direction['required']
                or not isinstance(envelope.get('properties'), dict)):
            raise KeyError('frame shape')
        direction['properties']['renderer_prompt'] = {
            'anyOf': [{'type': 'string', 'minLength': 1, 'pattern': r'\S',
                       'maxLength': MAX_RENDERER_PROMPT_CHARACTERS}, {'type': 'null'}]}
        direction['required'].append('renderer_prompt')
        direction.setdefault('allOf', []).append({
            'if': {'properties': {'operation': {'const': 'reuse'}}, 'required': ['operation']},
            'then': {'properties': {'renderer_prompt': {'type': 'null'}}},
            'else': {'properties': {'renderer_prompt': {'type': 'string', 'minLength': 1, 'pattern': r'\S'}}},
        })
        envelope['properties']['agent_role'] = {'const': 'image_director'}
        result['$id'] = FRAME_PROMPT_SCHEMA_ID
        return result
    except (KeyError, TypeError, AttributeError) as exc:
        raise FramePromptContractError('Installed vendor frame schema is not supported by this prompt release') from exc


def validate_authored_renderer_prompt(direction: dict) -> None:
    """Reject invalid input; never strip, truncate, prepend, or rewrite text."""
    if not isinstance(direction, dict) or 'renderer_prompt' not in direction:
        raise FramePromptContractError('Ready frame requires the explicit renderer_prompt field')
    operation, prompt = direction.get('operation'), direction['renderer_prompt']
    if operation == 'reuse':
        if prompt is not None:
            raise FramePromptContractError('Reuse must set renderer_prompt to null and submit no renderer request')
        return
    if operation not in ('generate', 'edit'):
        raise FramePromptContractError('Unsupported image operation')
    if not isinstance(prompt, str) or not prompt.strip():
        raise FramePromptContractError('Generate/edit requires a complete nonblank renderer prompt')
    if len(prompt) > MAX_RENDERER_PROMPT_CHARACTERS:
        raise FramePromptContractError('Authored renderer prompt exceeds the installed image profile; no text was trimmed')
