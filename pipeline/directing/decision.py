"""Mechanical frame decision checks against the images actually delivered."""
from __future__ import annotations

import json

from pipeline.directing.media import PreparedImageDirector
from pipeline.directing.prompts import (DirectorInputError, LEGACY_RELEASE, SEMANTICS_RELEASE,
    PREVIOUS_SEMANTICS_RELEASE)
from pipeline.directing.contract_version import version, require_same_version


def _validate_renderer_prompt(result: dict) -> None:
    """Require exact prompt authority only when a provider request will exist."""
    if "renderer_prompt" not in result:
        raise DirectorInputError(
            "Ready image direction requires the Morpheus renderer_prompt field"
        )
    prompt = result.get("renderer_prompt")
    if result.get("operation") == "reuse":
        if prompt is not None:
            raise DirectorInputError("Reuse must set renderer_prompt to null")
        return
    if result.get("operation") not in {"generate", "edit"}:
        raise DirectorInputError("Unknown image direction operation")
    if not isinstance(prompt, str) or not prompt.strip():
        raise DirectorInputError(
            "Generate/edit image direction requires an exact renderer prompt"
        )

async def validate_image_direction(prepared: PreparedImageDirector, envelope: dict) -> dict:
    task = json.loads(prepared.assembled.task_json)
    from pipeline.directing.director_moments import (
        FRAME_TURN_CONTRACT, LEGACY_FRAME_TURN_CONTRACT, validate_director_frame_result)
    frame_turn_contract = task['CALL'].get('frame_turn_contract')
    if frame_turn_contract in {FRAME_TURN_CONTRACT, LEGACY_FRAME_TURN_CONTRACT}:
        if (not isinstance(envelope, dict) or set(envelope) != {'agent_role', 'status', 'result'}
                or envelope.get('agent_role') != 'image_director' or envelope.get('status') != 'ready'):
            raise DirectorInputError('Frame Director turn must return one ready structured result')
        result = envelope.get('result')
        if not isinstance(result, dict):
            raise DirectorInputError('Frame Director turn result must be an object')
        story_slice = task.get('STORY_SLICE') or {}
        attached = {image.artifact.artifact_id for image in prepared.attachments
            if image.artifact.role != 'pdf'}
        allowed_models = {capability.get('model_id') for option in task['EXECUTION'].get('operation_options', [])
            if isinstance(option, dict) and isinstance((capability := option.get('capability')), dict)
            and isinstance(capability.get('model_id'), str)}
        try:
            selected = validate_director_frame_result(result,
                frame_budget=story_slice['frame_budget'], selected_count=story_slice['selected_count'],
                chronology=story_slice['chronology_context'], available_reference_ids=attached,
                allowed_models=allowed_models, contract=frame_turn_contract)
        except (KeyError, ValueError, TypeError) as exc:
            raise DirectorInputError(str(exc)) from None
        if selected['status'] == 'render_frame':
            prior_ids = {image.artifact.artifact_id for image in prepared.attachments
                if image.artifact.role == 'frame'}
            selected_prior = [identity for identity in selected['reference_ids'] if identity in prior_ids]
            if selected_prior and selected['reference_ids'][0] != selected_prior[0]:
                raise DirectorInputError('A prior generated frame must be the first selected render reference')
            if selected_prior and not selected['prompt'].startswith('Edit image, get new.'):
                raise DirectorInputError('A prior-frame prompt must begin exactly with “Edit image, get new.”')
        return selected
    if envelope.get("agent_role") != "image_director" or envelope.get("status") != "ready":
        raise DirectorInputError("Only a ready image director decision can produce an accepted take")
    result = envelope.get("result")
    if not isinstance(result, dict):
        raise DirectorInputError("Ready image direction requires one complete result")
    # Validate scheduler identities and owner-pinned semantic constraints on
    # the raw response before optional source composition can normalize it.
    # A composer may add assigned fields; it must not conceal an invalid choice.
    if task['CALL'].get('director_contract_version'):
        from pipeline.directing.reference_bindings import validate_selected_bindings
        refs = result.get('references')
        if not isinstance(refs, list):
            raise DirectorInputError('Image direction references must be a list')
        validate_selected_bindings(task['CALL'], refs)
        from pipeline.production.board import digest
        intent = task['TARGET_FRAME']['intent']
        if result.get('intent_sha256') != digest(intent):
            raise DirectorInputError('Image direction intent hash differs from its frozen authored intent')
        if result.get('decision_id') != task['CALL'].get('decision_id'):
            raise DirectorInputError('Image direction decision ID differs from its frozen call')
        authored_negative = intent.get('negative_constraints') or []
        current_negative = result.get('negative_constraints')
        if (not isinstance(current_negative, list)
                or not set(authored_negative).issubset(current_negative)):
            raise DirectorInputError('Image direction dropped authored negative constraints')
        _validate_authored_reference_constraints(result, task['TARGET_FRAME']['intent'],
            task['TARGET_FRAME'].get('pinned_references'))
    from pipeline.directing.direction_content import content_policy, compose_content
    if content_policy(task):
        envelope = await compose_content(task, envelope)
        result = envelope['result']
        if task['CALL'].get('director_contract_version'):
            _validate_authored_reference_constraints(result, task['TARGET_FRAME']['intent'],
                task['TARGET_FRAME'].get('pinned_references'))
    require_same_version(task["CALL"], task["TARGET_FRAME"]["intent"], envelope, result)
    if version(task['CALL']):
        from pipeline.directing.contract_version import type_for
        from pipeline.directing.direction_content import _lift_renderer_prompt
        from pipeline.storyatom.contracts import contract_call
        contract_envelope, _renderer_prompt = _lift_renderer_prompt(envelope)
        await contract_call({'operation': 'validate',
            'type': type_for('AgentEnvelope', contract_envelope), 'value': contract_envelope})
    # renderer_prompt is Morpheus-owned. Present on any release, it must be a
    # real painter prompt (or null for reuse). Historical semantics decisions
    # that never carried the field still compile from structured fields.
    if "renderer_prompt" in result or prepared.assembled.prompt_release not in {LEGACY_RELEASE, SEMANTICS_RELEASE,
            PREVIOUS_SEMANTICS_RELEASE}:
        _validate_renderer_prompt(result)

    # Morpheus owns creative direction. Story Atom is intentionally absent from
    # this boundary: only payload shape, supplied identities and reference roles
    # may block dispatch.
    references = result.get("references")
    if not isinstance(references, list):
        raise DirectorInputError("Image direction references must be a list")
    previous = [item for item in references if item.get("role") == "previous_frame"]
    if previous and references[0] is not previous[0]:
        raise DirectorInputError("A previous frame must be the first renderer reference")
    if (previous and result.get("operation") != "reuse"
            and not task['CALL'].get('director_contract_version')):
        prompt = result.get("renderer_prompt")
        if not isinstance(prompt, str) or not prompt.startswith("Edit image, get new. "):
            raise DirectorInputError("Previous-frame directions must begin with the exact new-shot prefix")

    if task['CALL'].get('director_contract_version'):
        from pipeline.directing.reference_bindings import validate_selected_bindings
        validate_selected_bindings(task['CALL'], result['references'])
    attached = {item.artifact.artifact_id: item for item in prepared.attachments}
    chronicle = (task.get('BOARDS') or {}).get('rolling_scene') or {}
    represented = {row['artifact_id'] for catalog in (
        chronicle.get('frames_catalog'), chronicle.get('reference_catalog'))
        for row in (catalog or {}).get('panels', [])}
    inspected_inputs = {image.artifact.artifact_id for image in prepared.transport_attachments()} | represented
    if not set(result["observed_artifact_ids"]).issubset(inspected_inputs):
        raise DirectorInputError("Direction claims to observe an image absent from its actual input")
    for binding in result["references"]:
        item = attached.get(binding["artifact_id"])
        if (
            item is None
            or binding["role"] not in item.allowed_reference_roles
            or binding["variant_id"] is not None
            and binding["variant_id"] not in item.source_ids
        ):
            raise DirectorInputError("Direction selected an image or role absent from its actual input")
    if result["base_artifact_id"] is not None and result["base_artifact_id"] not in attached:
        raise DirectorInputError("Edit or reuse requires its exact attached base image")
    return result



def _validate_authored_reference_constraints(result: dict, intent: dict, pinned_references=None) -> None:
    """Reject dropped or expanded owner-pinned authority without rewriting it."""
    references = result.get('references')
    baselines = (intent.get('base_design') or {}).get('references') if isinstance(intent, dict) else None
    baselines = [*(baselines if isinstance(baselines, list) else []),
        *(pinned_references if isinstance(pinned_references, list) else [])]
    if not isinstance(references, list):
        return
    for reference in references:
        if not isinstance(reference, dict):
            continue
        key = (reference.get('artifact_id'), reference.get('role'))
        for baseline in baselines:
            if not isinstance(baseline, dict):
                continue
            if (baseline.get('artifact_id'), baseline.get('role')) != key:
                continue
            for field in ('preserve', 'exclude_inheritance'):
                required = baseline.get(field) or []
                if not isinstance(required, list):
                    raise DirectorInputError('Owner-pinned reference constraints must be lists')
                current = reference.get(field) or []
                if not isinstance(current, list) or not set(required).issubset(current):
                    raise DirectorInputError('Image direction dropped owner-pinned ' + field)
                if not required:
                    continue
            if 'allow_change' in baseline:
                allowed = baseline.get('allow_change') or []
                if not isinstance(allowed, list):
                    raise DirectorInputError('Owner-pinned allow_change constraints must be a list')
                current = reference.get('allow_change') or []
                if not isinstance(current, list) or not set(current).issubset(allowed):
                    raise DirectorInputError('REFERENCE_AUTHORITY_EXPANDED: image direction expanded owner-pinned allow_change')


async def validate_video_direction(prepared, decision: dict) -> dict:
    """Keep route selection and direction together through the shared boundary."""
    import json
    task = json.loads(prepared.assembled.task_json)
    from pipeline.directing.prompts import SEMANTICS_RELEASE, PREVIOUS_SEMANTICS_RELEASE
    from pipeline.directing.contract_version import DIRECTOR_V2
    if ((prepared.assembled.prompt_release in {SEMANTICS_RELEASE, PREVIOUS_SEMANTICS_RELEASE}
            or task['CALL'].get('director_contract_version') == DIRECTOR_V2)
            and task['CALL'].get('selected_moment_video_contract') != 'morpheus.selected_moment_video/v1'):
        raise DirectorInputError('Current semantics video release requires the selected-moment authority contract')
    if task['CALL'].get('selected_moment_video_contract') == 'morpheus.selected_moment_video/v1':
        if task['CALL'].get('director_contract_version') == DIRECTOR_V2:
            # Validate the paid bytes against the same Story Atom tool wrapper
            # the prompt describes. Preserve its exact pointer for a bounded
            # prompt repair; a generic Python shape error strands the attempt.
            from pipeline.storyatom.contracts import contract_call
            await contract_call({'operation': 'validate', 'type': 'VideoToolDecisionV2',
                'value': decision})
        from pipeline.directing.moment_video import validate_decision
        return validate_decision(prepared, decision)
    from pipeline.directing.prompts import VIDEO_RELEASE
    if prepared.assembled.prompt_release not in {VIDEO_RELEASE, SEMANTICS_RELEASE, PREVIOUS_SEMANTICS_RELEASE}:
        raise DirectorInputError('Video tool decisions require their exact v2 prompt release')
    task = json.loads(prepared.assembled.task_json)
    envelope = decision.get('envelope') if isinstance(decision, dict) else None
    contract_version = version(task['CALL'])
    if contract_version and isinstance(envelope, dict):
        # AgentEnvelopeV2 requires director_contract_version on the nested envelope.
        # Outer VideoToolDecision already carries the frozen CALL version; models often
        # omit the nested copy → SA INVALID_SHAPE at /envelope (orchid f5d44d92).
        # Sync before validate — same class as decision_summary / locked-field retain.
        envelope['director_contract_version'] = contract_version
    require_same_version(task['CALL'], task['TARGET_CLIP']['intent'], decision,
                         *([envelope] if isinstance(envelope, dict) else []))
    if isinstance(envelope, dict):
        result = envelope.get('result')
        if isinstance(result, dict):
            if not isinstance(result.get('references'), list):
                raise DirectorInputError('Video direction references must be a list')
    # No Story Atom creative approval or rewrite is performed here. Provider
    # capability, exact bindings and durable execution receipts are checked by
    # the Morpheus compiler/executor boundary.
    if decision['envelope']['status'] != 'ready':
        raise DirectorInputError('Only a ready video tool decision can dispatch a clip')
    if task['CALL'].get('director_contract_version'):
        from pipeline.directing.reference_bindings import validate_selected_bindings
        validate_selected_bindings(task['CALL'], decision['envelope']['result']['references'])
    return decision
