"""Director authority checks over supplied, pinned contract objects.

Natural-language compliance still needs semantic review. This module enforces
measurable identities, locked values and selection boundaries without rewriting.
"""
from __future__ import annotations
from typing import Any
from . import digest, require, validate


def pointer(value: Any, path: str) -> Any:
    require(path == "" or path.startswith("/"), "INVALID_POINTER", path, "JSON pointer required")
    if not path:
        return value
    for token in path[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        try:
            value = value[int(token)] if isinstance(value, list) else value[token]
        except (KeyError, IndexError, TypeError, ValueError):
            require(False, "UNRESOLVED_LOCK", path, "lock must resolve exactly")
    return value


def validate_direction(envelope: dict, *, intent: dict, context: dict,
                       decision_id: str, binding_ids: list[str],
                       pinned_references: list[dict] | None = None,
                       director_contract_version: str | None = None) -> None:
    from .director_semantics import contract_type, selected_version, validate_new_direction
    require(selected_version(intent) == director_contract_version,
            'DIRECTOR_CONTRACT_MISMATCH', '/director_contract_version', 'runtime must retain the authored version')
    validate(contract_type("AgentEnvelope", director_contract_version), envelope)
    validate("ContextManifest", context)
    image = envelope["agent_role"] == "image_director"
    require(image or envelope["agent_role"] == "video_director", "WRONG_ROLE", "/agent_role", "director required")
    validate(contract_type("FrameIntent" if image else "ClipIntent", director_contract_version), intent)
    require(envelope["context_id"] == context["context_manifest_id"], "STALE_CONTEXT", "/context_id", "context identity mismatch")
    if envelope["status"] != "ready":
        return
    result = envelope["result"]
    if director_contract_version:
        validate_new_direction(result, intent, pinned_references)
    require(context["complete"], "INCOMPLETE_CONTEXT", "/complete", "required context is incomplete")
    for key, expected in (("context_manifest_id", context["context_manifest_id"]),
                          ("decision_id", decision_id), ("revision", context["revision"]),
                          ("look_snapshot_id", intent["look_snapshot_id"]),
                          ("decision_summary", envelope["decision_summary"])):
        require(result[key] == expected, "STALE_CONTEXT", "/" + key, "assigned identity/revision must match")
    target = intent["frame_id" if image else "clip_id"]
    require(result["frame_id" if image else "clip_id"] == target == context["target_id"], "WRONG_TARGET", "/target_id", "target differs from pinned intent")
    bindings = [ref["binding_id"] for ref in result["references"]]
    require(len(set(bindings)) == len(bindings) and set(bindings) <= set(binding_ids), "BINDING_ID", "/references", "use unique scheduler-supplied binding IDs")
    allowed = set(intent["allowed_changes"])
    baseline_key = "base_shot" if image else "base_design"
    proposed = result["shot"] if image else result
    for key, value in intent[baseline_key].items():
        if key not in allowed or key == "dialogue_timing":
            require(proposed[key] == value, "LOCKED_FIELD", "/" + key, "field has no authored editing permission")
    for lock in intent["locks"]:
        path = lock["pointer"]
        # Locks on canon are preserved by construction; design locks must also
        # hold on the proposed output, even when the field is generally editable.
        expected = pointer(intent, path)
        if path.startswith("/" + baseline_key + "/"):
            actual = pointer(proposed, path.removeprefix("/" + baseline_key))
            require(actual == expected, "LOCKED_FIELD", path, "explicit lock overrides editing permission")
    if image:
        require(result["intent_sha256"] == digest(intent), "STALE_INTENT", "/intent_sha256", "intent bytes changed")
        visible = set(result["visible_variant_ids"])
        require(set(intent["required_variant_ids"]) <= visible <= set(intent["eligible_variant_ids"]), "INELIGIBLE_VARIANT", "/visible_variant_ids", "visible variants must retain required and eligible identities")
        if "reference_selection" not in allowed:
            require(pinned_references is not None, "REFERENCES_REQUIRED", "/pinned_references", "locked selection must be supplied")
            require(result["references"] == pinned_references, "LOCKED_FIELD", "/references", "locked reference selection changed")
        require((result["operation"] == "generate") == (result["base_artifact_id"] is None), "BASE_REQUIRED", "/base_artifact_id", "edit/reuse require exact base; generate has none")
        require(result["operation"] != "reuse" or not result["change"], "REUSE_CHANGED", "/change", "reuse is unchanged")
        require(set(context["prior_accepted_artifact_ids"]) <= set(result["observed_artifact_ids"]), "OBSERVATION_REQUIRED", "/observed_artifact_ids", "required predecessor must be inspected")
    else:
        require(result["chr_ids"] == intent["chr_ids"], "CHRONOLOGY_CHANGED", "/chr_ids", "chronology must be preserved")
        selected, candidates = result["selected_frame_ids"], intent["base_design"]["selected_frame_ids"]
        if intent["selection_mode"] == "exact":
            require(selected == candidates, "FRAME_SELECTION", "/selected_frame_ids", "exact selection changed")
        require(set(selected) <= set(candidates), "FRAME_SELECTION", "/selected_frame_ids", "unselected frame added")
        require(selected == [x for x in candidates if x in selected], "FRAME_SELECTION", "/selected_frame_ids", "candidate order changed")
        require(set(intent["required_frame_ids"]) <= set(selected), "FRAME_SELECTION", "/selected_frame_ids", "required frame omitted")
        require(intent["opening_frame_id"] is None or intent["opening_frame_id"] in selected, "FRAME_SELECTION", "/selected_frame_ids", "opening frame omitted")
