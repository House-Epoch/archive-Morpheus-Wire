"""Versioned JSON subprocess boundary for consumers; no editable installs.

stdin: {operation: validate|direction|allocate|schema, ...}; stdout is JSON only.
No provider calls or cloud credentials are used by this mechanical protocol.
"""
from __future__ import annotations

import json
import sys

from . import VERSION, ContractError, director_v2_schema, schema, validate, video_tool_schema
from .allocation import Candidate, allocate
from .direction import validate_direction


def main() -> int:
    try:
        request = json.load(sys.stdin)
        operation = request["operation"]
        result = None
        if operation == "graph_capability":
            from .graph_authority import capability
            result = capability()
        elif operation == "resolve_appearances":
            from .appearance import resolve_appearances
            result = resolve_appearances(**request['context'])
        elif operation == "semantic_profile":
            from .semantic_profile import semantic_profile
            result = semantic_profile(**request['context'])
        elif operation == "validate":
            validate(request["type"], request["value"])
        elif operation == "direction":
            validate_direction(request["envelope"], **request["context"])
        elif operation == "video_direction":
            from .video import validate_video_tool_decision
            validate_video_tool_decision(request["decision"], **request["context"])
        elif operation == "prepare_direction_content":
            from .direction_content import prepare_direction_content
            result = prepare_direction_content(**request["context"])
        elif operation == "compose_direction_content":
            from .direction_content import compose_direction_content
            if set(request) != {"operation", "prepared", "raw_response"}:
                raise ContractError("INVALID_REQUEST", "/", "only new single-summary content is accepted")
            result = compose_direction_content(prepared=request["prepared"], raw_response=request["raw_response"])
        elif operation == "director_context":
            from storyatom.package.director_context import compile_director_context
            from storyatom.package.projected_store import ProjectedStore
            result = compile_director_context(ProjectedStore(request["projected_graph"]),
                target_id=request["target_id"], scope=request.get("scope"),
                max_objects=request.get("max_objects", 100_000))
        elif operation == "prepare_intent_authoring":
            from .intent_authoring import prepare_intent_authoring
            result = prepare_intent_authoring(**request["context"])
        elif operation == "accept_intent_authoring":
            from .intent_authoring import accept_intent_authoring
            result = accept_intent_authoring(prepared=request["prepared"], raw_response=request["raw_response"])
        elif operation == "prepare_production_authoring":
            from .production_authoring import prepare_production_authoring
            result = prepare_production_authoring(**request["context"])
        elif operation == "production_target_context":
            from .production_authoring import production_target_context
            result = production_target_context(**request["context"])
        elif operation == "production_source":
            from .production_authoring import production_source
            result = production_source(**request["context"])
        elif operation == "propose_dialogue_extent_repairs":
            from .source_repair import propose_dialogue_extent_repairs
            result = propose_dialogue_extent_repairs(**request["context"])
        elif operation == "production_catalog_sources":
            from .visual_authoring import production_catalog_sources
            result = production_catalog_sources(**request["context"])
        elif operation == "prepare_visual_development":
            from .visual_authoring import prepare_visual_development
            result = prepare_visual_development(**request["context"])
        elif operation == "accept_visual_development":
            from .visual_authoring import accept_visual_development
            result = accept_visual_development(prepared=request["prepared"], raw_response=request["raw_response"])
        elif operation == "resolve_look":
            from .look import resolve_look
            result = resolve_look(**request["context"])
        elif operation == "preflight_look":
            from .look import preflight_look
            result = preflight_look(**request["context"])
        elif operation == "prepare_clip_authoring":
            from .clip_authoring import prepare_clip_authoring
            result = prepare_clip_authoring(**request["context"])
        elif operation == "accept_clip_authoring":
            from .clip_authoring import accept_clip_authoring
            result = accept_clip_authoring(prepared=request["prepared"], raw_response=request["raw_response"])
        elif operation == "clip_plan_schema":
            from .clip_authoring import plan_schema
            from .director_semantics import selected_version
            result = plan_schema(selected_version(request))
        elif operation == "accept_production_authoring":
            from .production_authoring import accept_production_authoring
            result = accept_production_authoring(prepared=request["prepared"], raw_response=request["raw_response"])
        elif operation == "compose_coverage_content":
            from .production_authoring import compose_coverage_content
            result = compose_coverage_content(prepared=request["prepared"], raw_response=request["raw_response"])
        elif operation == "allocate":
            slots, reserve = allocate(request["count"], [Candidate(**c) for c in request["candidates"]], request.get("mode", "banded"))
            result = {"frame_ids": slots, "reserve_slots": reserve}
        elif operation == "schema":
            from .director_semantics import TYPES
            if request.get("type") in TYPES:
                result = director_v2_schema()
            else:
                result = video_tool_schema() if request.get("type") == "VideoToolDecision" else schema()
        else:
            raise ContractError("UNKNOWN_OPERATION", "/operation", "unsupported contract operation")
        print(json.dumps({"schema_version": VERSION, "ok": True, "result": result}, ensure_ascii=False))
        return 0
    except (ContractError, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({"schema_version": VERSION, "ok": False,
                          "code": getattr(exc, "code", "INVALID_REQUEST"),
                          "pointer": getattr(exc, "pointer", "/"),
                          "message": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
