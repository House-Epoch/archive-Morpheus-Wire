"""MS-HANDOFF 1.0: one schema, canonical hashing and structural validation.

Validation is not approval, media readability, budget authorization or a lease.
Those facts must be checked by the owning cloud service at dispatch.
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker

VERSION = "1.0.0"
VIDEO_TOOLS_VERSION = "ms.video-tools/2.0.0"


class ContractError(ValueError):
    def __init__(self, code: str, pointer: str, message: str):
        self.code, self.pointer = code, pointer
        super().__init__(f"{code} at {pointer or '/'}: {message}")


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


@lru_cache(maxsize=1)
def schema() -> dict[str, Any]:
    value = json.loads(Path(__file__).with_name("handoff-v1.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(value)
    return value


@lru_cache(maxsize=1)
def video_tool_schema() -> dict[str, Any]:
    """The exact versioned wrapper; all shared inner definitions stay canonical."""
    value = json.loads(Path(__file__).with_name("video-tool-decision.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(value)
    for name, definition in value["$defs"].items():
        if name in schema()["$defs"]:
            require(definition == schema()["$defs"][name], "SCHEMA_DRIFT", "/$defs/" + name,
                    "video wrapper must preserve the canonical inner contract")
    return value


@lru_cache(maxsize=1)
def director_v2_schema() -> dict[str, Any]:
    """Opt-in semantic definitions; never replace or widen the v1 schema."""
    value = json.loads(Path(__file__).with_name("director-v2.schema.json").read_text(encoding="utf-8"))
    from .director_semantics import build_schema
    value = build_schema(value, schema(), video_tool_schema())
    Draft202012Validator.check_schema(value)
    return value


@lru_cache(maxsize=64)
def validator(name: str) -> Draft202012Validator:
    if name == "VideoToolDecision":
        return Draft202012Validator(video_tool_schema(), format_checker=FormatChecker())
    from .director_semantics import TYPES
    source = director_v2_schema() if name in TYPES else schema()
    if name not in source["$defs"]:
        raise ContractError("UNKNOWN_CONTRACT", "/", name)
    return Draft202012Validator({"$schema": source["$schema"],
        "$defs": source["$defs"], "$ref": f"#/$defs/{name}"}, format_checker=FormatChecker())


def cloud_location(uri: str) -> tuple[str, str]:
    """Internal location only; HTTPS/signed access URLs are never identities.

    The bucket and project-prefixed object key are resolved by the authorized
    Supabase service. This function does not grant access or assert existence.
    """
    parsed = urlsplit(uri)
    key = parsed.path.removeprefix("/")
    if (parsed.scheme != "supabase" or not parsed.netloc or not key
            or parsed.query or parsed.fragment or parsed.username or parsed.port
            or any(c in uri for c in ("\\", "%", "\x00"))
            or ":" in parsed.netloc
            or any(part in ("", ".", "..") for part in key.split("/"))):
        raise ContractError("CLOUD_IDENTITY_REQUIRED", "/durable_uri",
                            "expected supabase://bucket/project/object-key without credentials")
    return parsed.netloc, key


def validate(name: str, value: Any, *, cloud: bool = True) -> None:
    errors = sorted(validator(name).iter_errors(value), key=lambda e: str(list(e.path)))
    if errors:
        error = errors[0]
        pointer = "/" + "/".join(str(x).replace("~", "~0").replace("/", "~1") for x in error.path)
        raise ContractError("INVALID_SHAPE", pointer, error.message)
    if cloud:
        _validate_locations(value)
    _semantics(name, value)


def _validate_locations(value: Any) -> None:
    if isinstance(value, dict):
        if "durable_uri" in value:
            cloud_location(value["durable_uri"])
        for item in value.values():
            _validate_locations(item)
    elif isinstance(value, list):
        for item in value:
            _validate_locations(item)


def require(condition: bool, code: str, pointer: str, message: str) -> None:
    if not condition:
        raise ContractError(code, pointer, message)


def _semantics(name: str, value: dict) -> None:
    from .director_semantics import TYPES, validate_new_intent
    if name == 'DurationAuthorityV2':
        from .director_semantics import duration_authority_semantics
        duration_authority_semantics(value)
    if name in TYPES and name not in {'ReferenceBindingV2', 'NegativeConstraintsV2', 'DurationAuthorityV2'}:
        validate_new_intent(name, value)
        name = name.removesuffix('V2')
    if name == "ReferenceBindingV2":
        preserve = set(value.get("preserve", []))
        require(not preserve.intersection(value.get("allow_change", [])),
                "REFERENCE_CONSTRAINT_CONFLICT", "/allow_change", "a preserved property cannot also change")
        require(not preserve.intersection(value.get("exclude_inheritance", [])),
                "REFERENCE_CONSTRAINT_CONFLICT", "/exclude_inheritance", "a preserved property cannot also be excluded")
    if name == "VideoToolDecision":
        _semantics("AgentEnvelope", value["envelope"])
    if name == "ContextManifest":
        unresolved = set(value["required_ids"]) - set(value["loaded_ids"])
        require(unresolved == set(value["unresolved_required_ids"]), "CONTEXT_ACCOUNTING", "/unresolved_required_ids", "required minus loaded must equal unresolved")
        require(not value["complete"] or not unresolved, "INCOMPLETE_CONTEXT", "/complete", "missing required objects")
        require(not set(value["required_ids"]) & {x["object_id"] for x in value["optional_omissions"]}, "REQUIRED_OMISSION", "/optional_omissions", "required objects cannot be optional omissions")
        for span in value["source_spans"]:
            require(span["start_offset"] < span["end_offset"], "INVALID_SPAN", "/source_spans", "span must have positive extent")
    if name in ("FrameIntent", "ClipIntent"):
        require(set(value["required_variant_ids"]) <= set(value["eligible_variant_ids"]), "INELIGIBLE_VARIANT", "/required_variant_ids", "required variants must be eligible")
    if name == "ClipIntent":
        selected = value["base_design"]["selected_frame_ids"]
        require(set(value["required_frame_ids"]) <= set(selected), "FRAME_SELECTION", "/required_frame_ids", "required frames must be candidates")
        require(value["opening_frame_id"] is None or value["opening_frame_id"] in selected, "FRAME_SELECTION", "/opening_frame_id", "opening must be selected")
        _semantics("ClipDesign", value["base_design"])
    if name in ("ClipDesign", "VideoDirection"):
        for timing in value["dialogue_timing"]:
            require(0 <= timing["start_ms"] < timing["end_ms"] <= value["target_duration_ms"], "TIMING_CONFLICT", "/dialogue_timing", "authored timing exceeds clip; return to performance owner")
    if name == "VideoDirection":
        require((value["previous_clip_artifact_id"] is None) == (value["previous_observation_id"] is None), "OBSERVATION_REQUIRED", "/previous_observation_id", "predecessor and observation must be paired")
    if name == "ArtifactObservation":
        evidence = {row["evidence_id"] for row in value["evidence"]}
        require(len(evidence) == len(value["evidence"]), "DUPLICATE_EVIDENCE", "/evidence", "evidence IDs must be unique")
        for difference in value["differences"]:
            require(set(difference["evidence_ids"]) <= evidence, "MISSING_EVIDENCE", "/differences", "difference cites absent evidence")
        require(value["recommendation"] != "accept" or not any(d["severity"] == "blocking" for d in value["differences"]), "BLOCKING_DIFFERENCE", "/recommendation", "blocking differences cannot recommend acceptance")
    if name == "HandoffManifest":
        require(not value["complete"] or not value["unresolved_required_ids"], "INCOMPLETE_HANDOFF", "/complete", "required objects are missing")
        for intent in value["frame_intents"]:
            _semantics("FrameIntent", intent)
    if name == "BudgetPlan":
        from .allocation import frame_band
        lower, upper = frame_band(value["requested_frames"], value["frame_mode"])
        require((value["lower_frames"], value["upper_frames"]) == (lower, upper), "FRAME_BAND", "/lower_frames", "incorrect frozen frame band")
        require(sum(s["target"] for s in value["scene_allocations"]) + value["reserve_slots"] == upper, "OVERALLOCATION", "/scene_allocations", "targets plus held slots must equal cap")
        require(value["frame_mode"] != "exact" or value["reserve_slots"] == 0, "FRAME_BAND", "/reserve_slots", "exact mode cannot hold slots")
        require(value["repair_hold_micro_usd"] <= value["authorized_micro_usd"], "BUDGET_EXHAUSTED", "/repair_hold_micro_usd", "repair allowance is inside total cap")
        for scene in value["scene_allocations"]:
            require(scene["minimum"] <= scene["target"] <= scene["maximum"], "OVERALLOCATION", "/scene_allocations", "invalid scene bounds")
    if name == "AgentEnvelope":
        if value["status"] != "ready":
            require(bool(value["errors"]) and any(e["severity"] == "blocking" for e in value["errors"]), "MISSING_ERROR", "/errors", "non-ready needs a blocking error")
            require(value["status"] != "needs_context" or bool(value["missing_ids"]), "MISSING_IDS", "/missing_ids", "name missing known objects")
        else:
            result_types = {"image_director": "FrameDirection", "video_director": "VideoDirection", "observer": "ArtifactObservation", "coverage_planner": "CoveragePlan", "visual_development": "VisualBible"}
            _semantics(result_types[value["agent_role"]], value["result"])
