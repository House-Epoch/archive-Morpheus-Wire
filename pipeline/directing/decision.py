"""Mechanical frame decision checks against the images actually delivered."""
from __future__ import annotations

import json
from copy import deepcopy

from pipeline.directing.media import PreparedImageDirector
from pipeline.directing.prompts import DirectorInputError, LEGACY_RELEASE, SEMANTICS_RELEASE
from pipeline.directing.contract_version import version, version_fields, require_same_version
from pipeline.storyatom.contracts import contract_call
from pipeline.directing.direction_content import ASSIGNED_POLICY, content_policy, compose_content


def _story_atom_frame_envelope(envelope: dict) -> dict:
    """Project the Morpheus-only renderer prompt out of Story Atom validation."""
    projected = deepcopy(envelope)
    result = projected.get("result")
    if isinstance(result, dict):
        result.pop("renderer_prompt", None)
    return projected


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



def _sync_locked_baseline_fields(proposed, baseline, allowed_changes) -> None:
    """Restore baseline fields the director is not allowed to change.

    Mirrors Story Atom direction.py: anything outside allowed_changes (and
    always dialogue_timing) must match the authored baseline exactly.
    """
    if not isinstance(proposed, dict) or not isinstance(baseline, dict):
        return
    allowed = set(allowed_changes or [])
    for key, value in baseline.items():
        if key not in allowed or key == "dialogue_timing":
            proposed[key] = value


def _sync_locked_shot_fields(result: dict, intent: dict) -> None:
    """Restore intent-authored shot fields the model is not allowed to change.

    Mirrors Story Atom direction locks: anything outside allowed_changes (and
    dialogue_timing) must match base_shot exactly. Envelope decision_summary
    sync is separate.
    """
    _sync_locked_baseline_fields(
        result.get("shot") if isinstance(result, dict) else None,
        intent.get("base_shot") if isinstance(intent, dict) else None,
        intent.get("allowed_changes") if isinstance(intent, dict) else None,
    )


def _sync_locked_clip_fields(result: dict, intent: dict) -> None:
    """Restore locked ClipDesign fields onto a video direction result.

    VideoDirection is the proposed design (not nested under shot). Story Atom
    LOCKED_FIELD requires every base_design key outside allowed_changes — at
    least start_condition / end_condition on orchid — to match the intent
    verbatim. Models paraphrase those strings; copy the authored values
    before SA validate, same as frame `_sync_locked_shot_fields`.
    """
    _sync_locked_baseline_fields(
        result,
        intent.get("base_design") if isinstance(intent, dict) else None,
        intent.get("allowed_changes") if isinstance(intent, dict) else None,
    )

async def validate_image_direction(prepared: PreparedImageDirector, envelope: dict) -> dict:
    task = json.loads(prepared.assembled.task_json)
    if envelope.get("agent_role") != "image_director" or envelope.get("status") != "ready":
        raise DirectorInputError("Only a ready image director decision can produce an accepted take")
    result = envelope.get("result")
    if not isinstance(result, dict):
        raise DirectorInputError("Ready image direction requires one complete result")
    require_same_version(task["CALL"], task["TARGET_FRAME"]["intent"], envelope, result)
    # renderer_prompt is Morpheus-owned. Present on any release, it must be a
    # real painter prompt (or null for reuse). Historical semantics decisions
    # that never carried the field still compile from structured fields.
    if "renderer_prompt" in result or prepared.assembled.prompt_release not in {LEGACY_RELEASE, SEMANTICS_RELEASE}:
        _validate_renderer_prompt(result)

    # Envelope decision_summary is authoritative (SA direction_content intent).
    # Sync before strict `direction` validate so model rewrites of the nested
    # compatibility field do not fail as STALE_CONTEXT.
    summary = envelope.get("decision_summary")
    if not content_policy(task) and isinstance(summary, str) and summary:
        result["decision_summary"] = summary
    # Assigned v2 omits locked design fields from the response schema and
    # compose writes them after that check. Copying one onto the reply first
    # is an unexpected property. Older content still syncs before validate.
    if task["CALL"].get("direction_content_contract") != ASSIGNED_POLICY:
        _sync_locked_shot_fields(result, task["TARGET_FRAME"]["intent"])
    if content_policy(task):
        envelope = await compose_content(task, envelope)
        result = envelope["result"]
    # Reported inspection belongs to the director. Catalog availability cannot
    # manufacture an observation claim on its behalf.

    await contract_call(
        {
            "operation": "direction",
            "envelope": _story_atom_frame_envelope(envelope),
            "context": {
                **version_fields(task["CALL"]),
                "intent": task["TARGET_FRAME"]["intent"],
                "context": task["CALL"]["context_manifest"],
                "decision_id": task["CALL"]["decision_id"],
                "binding_ids": task["CALL"]["reference_binding_ids"],
                "pinned_references": task["TARGET_FRAME"].get("pinned_references"),
            },
        }
    )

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



def _retain_authored_reference_constraints(result: dict, intent: dict) -> None:
    """Union authored preserve/exclude_inheritance onto matching selected refs.

    Story Atom REFERENCE_CONSTRAINT_DROPPED requires baseline preserve and
    exclude_inheritance to survive when the director re-selects the same
    (artifact_id, role). Models often rewrite those strings as richer prose;
    mirror frame `_sync_locked_shot_fields` by restoring the authored subset
    before contract validation. Also clamp allow_change to the authored set
    when the baseline declares one (REFERENCE_AUTHORITY_EXPANDED).
    """
    references = result.get('references')
    baselines = (intent.get('base_design') or {}).get('references') if isinstance(intent, dict) else None
    if not isinstance(references, list) or not isinstance(baselines, list):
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
                if not isinstance(required, list) or not required:
                    continue
                current = reference.get(field) or []
                if not isinstance(current, list):
                    current = []
                merged = list(dict.fromkeys([*required, *current]))
                reference[field] = merged
            if 'allow_change' in baseline:
                allowed = baseline.get('allow_change') or []
                if not isinstance(allowed, list):
                    continue
                allowed_set = set(allowed)
                current = reference.get('allow_change') or []
                if not isinstance(current, list):
                    current = []
                # Keep authored order for the intersection; drop expansions.
                retained = [item for item in current if item in allowed_set]
                # If the model dropped allowed items, do not invent them back —
                # only prevent expansion beyond authored authority.
                reference['allow_change'] = retained


async def validate_video_direction(prepared, decision: dict) -> dict:
    """Keep route selection and direction together through the shared boundary."""
    from pipeline.directing.prompts import VIDEO_RELEASE
    if prepared.assembled.prompt_release not in {VIDEO_RELEASE, SEMANTICS_RELEASE}:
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
        summary = envelope.get('decision_summary')
        if not content_policy(task) and isinstance(result, dict) and isinstance(summary, str) and summary:
            # Envelope decision_summary is authoritative (SA direction_content intent).
            result['decision_summary'] = summary
        if isinstance(result, dict):
            clip_intent = task['TARGET_CLIP']['intent']
            if task['CALL'].get('direction_content_contract') != ASSIGNED_POLICY:
                _sync_locked_clip_fields(result, clip_intent)
            _retain_authored_reference_constraints(result, clip_intent)
    if content_policy(task):
        decision = await compose_content(task, decision)
    await contract_call({'operation': 'video_direction', 'decision': decision, 'context': {
        **version_fields(task['CALL']),
        'intent': task['TARGET_CLIP']['intent'], 'context': task['CALL']['context_manifest'],
        'decision_id': task['CALL']['decision_id'], 'binding_ids': task['CALL']['reference_binding_ids'],
        'operation_options': task['EXECUTION']['operation_options'],
        'media': task['MEDIA']['artifacts'], 'boards': task['BOARDS'].get('manifests', []),
        'continuity': task['CONTINUITY'],
        'pinned_references': task['TARGET_CLIP'].get('pinned_references')}})
    if decision['envelope']['status'] != 'ready':
        raise DirectorInputError('Only a ready video tool decision can dispatch a clip')
    if task['CALL'].get('director_contract_version'):
        from pipeline.directing.reference_bindings import validate_selected_bindings
        validate_selected_bindings(task['CALL'], decision['envelope']['result']['references'])
    return decision
