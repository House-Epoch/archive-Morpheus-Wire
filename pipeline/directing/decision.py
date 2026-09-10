"""Mechanical frame decision checks against the images actually delivered."""
from __future__ import annotations

import json
from copy import deepcopy

from pipeline.directing.media import PreparedImageDirector
from pipeline.directing.prompts import DirectorInputError, LEGACY_RELEASE, RELEASE
from pipeline.storyatom.contracts import contract_call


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


def _catalog_variant_ids(task: dict) -> set[str]:
    catalog = task.get("CATALOG", {}).get("snapshot")
    if not isinstance(catalog, dict):
        return set()
    return {
        str(variant.get("variant_id"))
        for entry in catalog.get("entries", [])
        if isinstance(entry, dict)
        for variant in entry.get("variants", [])
        if isinstance(variant, dict) and variant.get("variant_id")
    }


async def _validate_v2_frame_semantics(task: dict, envelope: dict) -> None:
    """Validate story identity and execution shape without re-authoring the shot.

    Story Atom's legacy `direction` operation also freezes `base_shot`, optional
    reference selection and other Wave-6-era design choices. Frame Director v2
    intentionally retires those creative locks. Morpheus still validates the
    shared envelope schema and all immutable narrative/runtime identities.
    """
    projected = _story_atom_frame_envelope(envelope)
    await contract_call({"operation": "validate", "type": "AgentEnvelope", "value": projected})

    result = projected["result"]
    intent = task["TARGET_FRAME"]["intent"]
    context = task["CALL"]["context_manifest"]
    expected = {
        "context_manifest_id": context["context_manifest_id"],
        "decision_id": task["CALL"]["decision_id"],
        "revision": context["revision"],
        "look_snapshot_id": intent["look_snapshot_id"],
        "frame_id": intent["frame_id"],
        "intent_sha256": task["TARGET_FRAME"]["intent_sha256"],
    }
    if envelope.get("context_id") != context["context_manifest_id"]:
        raise DirectorInputError("Direction context identity differs from its pinned runtime context")
    for key, value in expected.items():
        if result.get(key) != value:
            raise DirectorInputError(f"Direction {key} differs from its pinned runtime identity")
    if context.get("target_id") != intent["frame_id"]:
        raise DirectorInputError("Pinned context target differs from the assigned frame identity")

    bindings = [reference.get("binding_id") for reference in result["references"]]
    binding_pool = set(task["CALL"]["reference_binding_ids"])
    if len(bindings) != len(set(bindings)) or not set(bindings).issubset(binding_pool):
        raise DirectorInputError("Direction references must use unique scheduler-supplied binding IDs")

    visible = set(result["visible_variant_ids"])
    required = set(intent.get("required_variant_ids", []))
    known = _catalog_variant_ids(task)
    if not required.issubset(visible):
        raise DirectorInputError("Direction omitted a story-required visible variant")
    if known and not visible.issubset(known):
        raise DirectorInputError("Direction introduced a visible variant absent from the current catalog")

    operation = result["operation"]
    base = result["base_artifact_id"]
    if operation == "generate" and base is not None:
        raise DirectorInputError("Fresh generation cannot name an edit base")
    if operation in {"edit", "reuse"} and base is None:
        raise DirectorInputError("Edit/reuse requires an exact supplied base image")
    if operation == "reuse" and result["change"]:
        raise DirectorInputError("Reuse cannot request visual changes")


async def validate_image_direction(prepared: PreparedImageDirector, envelope: dict) -> dict:
    task = json.loads(prepared.assembled.task_json)
    if envelope.get("agent_role") != "image_director" or envelope.get("status") != "ready":
        raise DirectorInputError("Only a ready image director decision can produce a renderer request")
    result = envelope.get("result")
    if not isinstance(result, dict):
        raise DirectorInputError("Ready image direction requires one complete result")
    if prepared.assembled.prompt_release != LEGACY_RELEASE:
        _validate_renderer_prompt(result)

    if prepared.assembled.prompt_release == RELEASE:
        await _validate_v2_frame_semantics(task, envelope)
    else:
        # Historical releases retain the exact contract they were purchased
        # under so recovery never silently changes an already-authored request.
        await contract_call(
            {
                "operation": "direction",
                "envelope": _story_atom_frame_envelope(envelope),
                "context": {
                    "intent": task["TARGET_FRAME"]["intent"],
                    "context": task["CALL"]["context_manifest"],
                    "decision_id": task["CALL"]["decision_id"],
                    "binding_ids": task["CALL"]["reference_binding_ids"],
                    "pinned_references": task["TARGET_FRAME"].get("pinned_references"),
                },
            }
        )

    attached = {item.artifact.artifact_id: item for item in prepared.attachments}
    if not set(result["observed_artifact_ids"]).issubset(attached):
        raise DirectorInputError("Direction claims to inspect an image absent from its actual input")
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


async def validate_video_direction(prepared, decision: dict) -> dict:
    """Keep route selection and direction together through the shared boundary."""
    from pipeline.directing.prompts import VIDEO_RELEASE
    if prepared.assembled.prompt_release != VIDEO_RELEASE:
        raise DirectorInputError('Video tool decisions require their exact v2 prompt release')
    task = json.loads(prepared.assembled.task_json)
    await contract_call({'operation': 'video_direction', 'decision': decision, 'context': {
        'intent': task['TARGET_CLIP']['intent'], 'context': task['CALL']['context_manifest'],
        'decision_id': task['CALL']['decision_id'], 'binding_ids': task['CALL']['reference_binding_ids'],
        'operation_options': task['EXECUTION']['operation_options'],
        'media': task['MEDIA']['artifacts'], 'boards': task['BOARDS'].get('manifests', []),
        'continuity': task['CONTINUITY'],
        'pinned_references': task['TARGET_CLIP'].get('pinned_references')}})
    if decision['envelope']['status'] != 'ready':
        raise DirectorInputError('Only a ready video tool decision can dispatch a clip')
    return decision
