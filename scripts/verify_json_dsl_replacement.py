"""E2E verifier: confirm the JSON-output surfaces replaced the legacy DSLs.

Exercises five migrated surfaces against the live xAI API (and, where
applicable, the running sidecar) and prints a single pass/fail report.

Surfaces covered:

  1. Model swap (Phase A) — `resolve_model_alias` flattens every legacy
     name to `grok-latest`; the client requests honor that.
  2. JSON-schema generation (Phases B/C support) — `generate_json` with
     a strict schema returns a parsed dict that conforms.
  3. Structured text generation — `generate_text` still returns a string to
     callers, but the xAI response rides a strict JSON `{text}` schema.
  4. Ripple Protocol JSON envelope (Phase C) — the same shape the workers
     now emit (decisions/sensitivities/findings/physical_tensions) comes
     back as JSON, not marker grammar (no `///`, `//:`, `/:` tokens).
  5. ActionPlan flow (Phase D) — `generate_with_action_plan` emits a
     structured ActionPlan, executes the chosen tools, and synthesises a
     final response. The legacy `generate_text_with_tools` is gone.

Run from repo root with `XAI_API_KEY` exported (already loaded from
`~/.claude/.env`). The script makes several real API calls to xAI; cost is
small but non-zero.
"""

from __future__ import annotations

import json
import os
import re
import sys
import textwrap
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.llm.xai_client import (
    ACTION_PLAN_SCHEMA,
    DEFAULT_MODEL,
    STRUCTURED_TEXT_SCHEMA,
    SyncXAIClient,
    _format_tool_catalog,
    resolve_model_alias,
)
from pipeline.llm.morpheus_agent import MorpheusAgent
from pipeline.llm.project_tools import STORYBOARD_REP_SCHEMA, STORYBOARD_REP_MODEL
from pipeline.graph.qa_agent import _DIALOGUE_TIDY_SCHEMA, _QA_MODEL
from pipeline.graph.entity_enricher import (
    _RESPONSE_SCHEMA as ENTITY_RESPONSE_SCHEMA,
    _WORLD_INFERENCE_SCHEMA,
    ENTITY_ENRICHER_MODEL,
)
from pipeline.graph.phase2_node_rep import PHASE2_NODE_MODEL
from pipeline.graph.scene_map.mapper import SCENE_MAPPER_MODEL, SCENE_MAPPER_RESPONSE_SCHEMA
from pipeline.ripple_protocol.workers import _WORKER_OUTPUT_SCHEMA
from pipeline.ripple_protocol.aggregator import _AGGREGATOR_SCHEMA
from pipeline.manifest_language import (
    MANIFEST_FRAME_BATCH_SCHEMA,
    MANIFEST_SKELETON_SCHEMA,
    PHASE_1_MANIFEST_MODEL,
    PHASE_1_MANIFEST_CLEANUP_MODEL,
)
from pipeline.phase1_blueprints import PHASE_1_HEALER_MODEL

GREEN = "\033[32m"
RED = "\033[31m"
DIM = "\033[2m"
RESET = "\033[0m"


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""
    error: str = ""


def _check(name: str, fn: Callable[[], str]) -> CheckResult:
    try:
        detail = fn()
        return CheckResult(name=name, passed=True, detail=detail)
    except AssertionError as exc:
        return CheckResult(name=name, passed=False, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 — verifier surfaces all failures
        return CheckResult(name=name, passed=False, error=f"{type(exc).__name__}: {exc}", detail=traceback.format_exc(limit=2))


# ── 1. Model swap ────────────────────────────────────────────────────────


def check_model_swap() -> str:
    assert DEFAULT_MODEL == "grok-latest", f"DEFAULT_MODEL is {DEFAULT_MODEL!r}, expected 'grok-latest'"
    for legacy in (
        "grok-4-1-fast-reasoning",
        "grok-4.3",
        "claude-3-opus",
        "haiku",
        "",
    ):
        resolved = resolve_model_alias(legacy)
        assert resolved == "grok-latest", f"resolve_model_alias({legacy!r}) returned {resolved!r}"
    return "DEFAULT_MODEL=grok-latest; resolve_model_alias flattens every legacy name."


# ── 2. JSON-schema generation (live) ─────────────────────────────────────


_SIMPLE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "title": {"type": "string"},
        "items": {"type": "array", "items": {"type": "string"}},
        "count": {"type": "integer"},
    },
    "required": ["title", "items", "count"],
}


def check_generate_json_live(client: SyncXAIClient) -> str:
    payload = client.generate_json(
        prompt=(
            "List three primary colors and return them with a short title. "
            "items must be the three colors as strings, count must be 3."
        ),
        system_prompt="You are a strict JSON emitter.",
        schema=_SIMPLE_SCHEMA,
        schema_name="primary_colors_check",
        temperature=0.0,
    )
    assert isinstance(payload, dict), f"expected dict, got {type(payload).__name__}"
    for key in ("title", "items", "count"):
        assert key in payload, f"missing required key {key!r} in payload"
    assert isinstance(payload["items"], list) and len(payload["items"]) == 3, f"items not a 3-list: {payload['items']!r}"
    assert isinstance(payload["count"], int) and payload["count"] == 3, f"count not 3: {payload['count']!r}"
    return f"generate_json returned strict JSON conforming to schema: {json.dumps(payload, ensure_ascii=False)[:160]}"


# ── 3. Ripple Protocol JSON envelope (live, no marker grammar) ───────────


_RIPPLE_ENVELOPE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": True,
    "properties": {
        "decisions": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        "sensitivities": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        "findings": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        "physical_tensions": {"type": "array", "items": {"type": "string"}},
    },
}


_RIPPLE_SYSTEM = textwrap.dedent(
    """
    You are a stand-in for the entity_rep Ripple Protocol worker. Emit a
    single JSON object with shape:
      {decisions: [...], sensitivities: [...], findings: [], physical_tensions: []}
    where each decisions entry has {cast_id, identity: {age_descriptor, gender, build}}.
    Do NOT emit marker grammar (no ///, no //:, no /:). JSON only.
    """
).strip()


def check_ripple_json_envelope_live(client: SyncXAIClient) -> str:
    raw = client.client.chat.completions.create(  # noqa: SLF001 — direct chat to mirror workers.py
        model=DEFAULT_MODEL,
        messages=[
            {"role": "system", "content": _RIPPLE_SYSTEM},
            {"role": "user", "content": "Fill cast_drew (early 20s, male, athletic). Sensitivities optional."},
        ],
        temperature=0.0,
        max_tokens=600,
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "ripple_envelope_check",
                "schema": _RIPPLE_ENVELOPE_SCHEMA,
                "strict": False,
            },
        },
    )
    text = raw.choices[0].message.content or ""
    # No marker grammar anywhere in the raw response.
    assert "///" not in text, f"raw response still emits marker grammar (///):\n{text[:400]}"
    assert "//:" not in text, f"raw response still emits marker grammar (//:):\n{text[:400]}"
    assert not re.search(r"^/:", text, re.MULTILINE), f"raw response still emits /:field= lines:\n{text[:400]}"
    payload = json.loads(text)
    assert isinstance(payload.get("decisions"), list) and payload["decisions"], "decisions array empty"
    first = payload["decisions"][0]
    assert "cast_id" in first, f"decision missing cast_id: {first}"
    return (
        f"Ripple envelope as JSON, no marker grammar. cast_id={first['cast_id']!r}, "
        f"identity keys={list((first.get('identity') or {}).keys())}"
    )


# ── 4. ActionPlan flow (live) ────────────────────────────────────────────


_FAKE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_color",
            "description": "Return a description of the requested color.",
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {"color": {"type": "string"}},
                "required": ["color"],
            },
        },
    }
]


_FAKE_RESULTS = {
    "red": "Red — warm, long-wavelength, often associated with energy.",
    "blue": "Blue — cool, short-wavelength, often associated with calm.",
    "green": "Green — mid-wavelength, associated with growth and rest.",
}


def _fake_tool_executor(name: str, arguments_json: str) -> str:
    try:
        args = json.loads(arguments_json or "{}")
    except json.JSONDecodeError:
        return f"ERROR: tool {name} received non-JSON arguments {arguments_json!r}"
    if name != "lookup_color":
        return f"ERROR: unknown tool {name!r}"
    color = (args.get("color") or "").strip().lower()
    return _FAKE_RESULTS.get(color, f"Unknown color: {color!r}")


# ── 5. Per-phase static checks ───────────────────────────────────────────


def _assert_valid_schema(name: str, schema: dict[str, Any]) -> None:
    assert isinstance(schema, dict), f"{name} is not a dict"
    assert schema.get("type") == "object", f"{name}.type != object"
    assert isinstance(schema.get("properties"), dict) and schema["properties"], (
        f"{name}.properties missing or empty"
    )


def check_phase_models() -> str:
    """Every phase-level model selector must resolve to grok-latest."""
    selectors = {
        "Phase 1 manifest": PHASE_1_MANIFEST_MODEL,
        "Phase 1 manifest cleanup": PHASE_1_MANIFEST_CLEANUP_MODEL,
        "Phase 1 outline healer": PHASE_1_HEALER_MODEL,
        "Phase 2b entity enricher": ENTITY_ENRICHER_MODEL,
        "Phase 2b QA dialogue tidy": _QA_MODEL,
        "Phase 2b node REP": PHASE2_NODE_MODEL,
        "Phase 3 scene mapper": SCENE_MAPPER_MODEL,
        "Phase 4/5 storyboard REP": STORYBOARD_REP_MODEL,
        "Morpheus conversate tier": MorpheusAgent.CONVERSATE_MODEL,
        "Morpheus execute tier": MorpheusAgent.EXECUTE_MODEL,
    }
    mismatches = {label: m for label, m in selectors.items() if m != "grok-latest"}
    assert not mismatches, f"phases not on grok-latest: {mismatches}"
    return f"{len(selectors)} phase-level model selectors all resolve to grok-latest."


def check_all_schemas_well_formed() -> str:
    """Every JSON schema imported by the pipeline is a valid object schema."""
    schemas = {
        "MANIFEST_SKELETON_SCHEMA": MANIFEST_SKELETON_SCHEMA,
        "MANIFEST_FRAME_BATCH_SCHEMA": MANIFEST_FRAME_BATCH_SCHEMA,
        "STRUCTURED_TEXT_SCHEMA (xai_client)": STRUCTURED_TEXT_SCHEMA,
        "ACTION_PLAN_SCHEMA (xai_client)": ACTION_PLAN_SCHEMA,
        "MorpheusAgent.INTENT_SCHEMA": MorpheusAgent.INTENT_SCHEMA,
        "STORYBOARD_REP_SCHEMA (project_tools)": STORYBOARD_REP_SCHEMA,
        "_DIALOGUE_TIDY_SCHEMA (qa_agent)": _DIALOGUE_TIDY_SCHEMA,
        "entity_enricher _RESPONSE_SCHEMA": ENTITY_RESPONSE_SCHEMA,
        "entity_enricher _WORLD_INFERENCE_SCHEMA": _WORLD_INFERENCE_SCHEMA,
        "SCENE_MAPPER_RESPONSE_SCHEMA": SCENE_MAPPER_RESPONSE_SCHEMA,
        "ripple_protocol._WORKER_OUTPUT_SCHEMA": _WORKER_OUTPUT_SCHEMA,
        "ripple_protocol._AGGREGATOR_SCHEMA": _AGGREGATOR_SCHEMA,
    }
    for name, schema in schemas.items():
        _assert_valid_schema(name, schema)
    return f"{len(schemas)} JSON schemas valid (all object-typed with non-empty properties)."


def check_manifest_generation_no_text_fallback() -> str:
    """Phase 1 authoring must fail closed instead of accepting model-authored DSL."""
    import inspect
    from pipeline import manifest_language

    source = inspect.getsource(manifest_language._manifest_agent_generate)
    assert "client.generate_json" in source, "_manifest_agent_generate no longer calls generate_json"
    assert "client.generate_text" not in source, "_manifest_agent_generate still has a structured-text fallback"
    assert "JSON construction block" in source, "_manifest_agent_generate docstring does not name construction blocks"
    return "Phase 1 manifest authoring uses schema JSON only; no model-authored DSL fallback remains."


def check_no_marker_grammar_remains() -> str:
    """No source file still imports the deleted marker_parser module."""
    import pathlib
    import pipeline

    pipeline_root = pathlib.Path(pipeline.__file__).parent
    offenders: list[str] = []
    for path in pipeline_root.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "marker_parser" in text or "parse_marker_output" in text:
            offenders.append(str(path.relative_to(pipeline_root.parent)))
    assert not offenders, f"marker_parser still referenced in: {offenders}"
    # Also assert the file was actually deleted.
    parser_path = pipeline_root / "ripple_protocol" / "marker_parser.py"
    assert not parser_path.exists(), f"marker_parser.py still on disk: {parser_path}"
    return "No Python file references marker_parser; marker_parser.py is deleted."


# ── 6. Live per-phase schema spot checks ─────────────────────────────────


def check_phase3_scene_mapper_schema_live(client: SyncXAIClient) -> str:
    """Smoke-test the Phase 3 scene mapper schema with a tiny synthetic input."""
    # The mapper schema is large; we just need to confirm grok-latest
    # honors it and emits the required envelope keys.
    response = client.generate_json(
        prompt=(
            "Given a tiny outline with 2 beats and 1 scene of 1 frame, return "
            "the minimum scene-map envelope. Use placeholder values when not "
            "specified."
        ),
        system_prompt=(
            "You are a stand-in for the Morpheus Phase 3 scene mapper. Emit "
            "the JSON envelope required by the schema you are given, even "
            "with placeholder data."
        ),
        schema=SCENE_MAPPER_RESPONSE_SCHEMA,
        schema_name="phase3_scene_mapper_check",
        temperature=0.0,
    )
    assert isinstance(response, dict), f"scene mapper returned {type(response)}"
    required = SCENE_MAPPER_RESPONSE_SCHEMA.get("required", [])
    missing = [k for k in required if k not in response]
    assert not missing, f"scene mapper response missing required keys: {missing}"
    return f"Phase 3 scene mapper schema honored by grok-latest; keys={list(response.keys())}"


def check_aggregator_schema_live(client: SyncXAIClient) -> str:
    """Smoke-test the Ripple Protocol aggregator schema."""
    response = client.generate_json(
        prompt=(
            "Round 1 just finished with empty sensitivities_by_worker. Return "
            "the next θ unchanged with round_index=2. Provide brief placeholder "
            "values for all required keys."
        ),
        system_prompt=(
            "You are the Morpheus Ripple Protocol aggregator. Return the JSON "
            "θ object required by the schema, exactly conforming."
        ),
        schema=_AGGREGATOR_SCHEMA,
        schema_name="aggregator_check",
        temperature=0.0,
    )
    assert isinstance(response, dict), "aggregator did not return a dict"
    required = _AGGREGATOR_SCHEMA.get("required", [])
    missing = [k for k in required if k not in response]
    assert not missing, f"aggregator response missing required keys: {missing}"
    return f"Ripple aggregator schema honored by grok-latest; keys={list(response.keys())}"


def check_structured_text_wrapper_live(client: SyncXAIClient) -> str:
    """Plain-string callers ride a strict `{text}` JSON schema under the hood."""
    text = client.generate_text(
        prompt=(
            "Put this exact two-line manifest fragment in the response text field:\n"
            "///World\n"
            "/:era=present"
        ),
        system_prompt=(
            "You are a stand-in for a plain-text Morpheus agent. The runtime "
            "will supply a strict JSON schema; the user-visible payload belongs "
            "in the text field."
        ),
        model=PHASE_1_MANIFEST_MODEL,
        task_hint="manifest_agent",
        temperature=0.0,
        max_tokens=200,
    )
    assert "///World" in text, f"manifest agent didn't emit ///World header: {text!r}"
    assert "/:era=" in text, f"manifest agent didn't emit /:era= field: {text!r}"
    assert "{\"text\"" not in text, f"generate_text leaked the transport JSON wrapper: {text!r}"
    return f"Structured text wrapper returned extracted caller text: {text.strip()[:120]!r}"


def check_action_plan_live(client: SyncXAIClient) -> str:
    # Confirm the legacy entry point really is gone.
    assert not hasattr(client, "generate_text_with_tools"), "legacy generate_text_with_tools is still present"
    assert hasattr(client, "generate_with_action_plan"), "generate_with_action_plan helper missing"

    # And the ActionPlan schema is well-formed.
    assert ACTION_PLAN_SCHEMA["required"] == ["reasoning", "actions", "final_text"], "ACTION_PLAN_SCHEMA shape changed"

    # Catalog rendering is what gets handed to the model.
    catalog = _format_tool_catalog(_FAKE_TOOLS)
    assert "lookup_color" in catalog and "Parameters schema" in catalog, "tool catalog missing tool name or params"

    result = client.generate_with_action_plan(
        prompt="Tell me what blue and green mean using the lookup_color tool, then summarize in two sentences.",
        system_prompt="You are a helpful assistant. Use tools when they help.",
        tools=_FAKE_TOOLS,
        tool_executor=_fake_tool_executor,
        task_hint="action_plan_verifier",
    )
    assert isinstance(result, str) and len(result) > 20, f"action-plan synthesis returned empty/short text: {result!r}"
    # The synthesis must reference at least one of the tool results.
    lowered = result.lower()
    assert any(token in lowered for token in ("blue", "green", "calm", "growth", "wavelength")), (
        f"final synthesis didn't reflect tool results: {result!r}"
    )
    return f"ActionPlan ran, tools executed, synthesis produced {len(result)}-char response."


# ── runner ───────────────────────────────────────────────────────────────


def main() -> int:
    if not os.getenv("XAI_API_KEY"):
        print(f"{RED}XAI_API_KEY is not set; cannot run live verifier.{RESET}", file=sys.stderr)
        return 2

    client = SyncXAIClient()
    checks = [
        # Static checks first (fast, no API spend) ─────────────────────────
        ("Model swap — DEFAULT_MODEL + resolver", lambda: check_model_swap()),
        ("Per-phase model selectors → grok-latest", lambda: check_phase_models()),
        ("All JSON schemas well-formed", lambda: check_all_schemas_well_formed()),
        ("Manifest generation has no text fallback", lambda: check_manifest_generation_no_text_fallback()),
        ("Marker_parser fully removed", lambda: check_no_marker_grammar_remains()),
        # Live spot-checks against grok-latest ─────────────────────────────
        ("Strict JSON schema (live)", lambda: check_generate_json_live(client)),
        ("Ripple JSON envelope, no markers (live)", lambda: check_ripple_json_envelope_live(client)),
        ("Phase 3 scene mapper schema (live)", lambda: check_phase3_scene_mapper_schema_live(client)),
        ("Ripple Protocol aggregator schema (live)", lambda: check_aggregator_schema_live(client)),
        ("Structured text wrapper (live)", lambda: check_structured_text_wrapper_live(client)),
        ("ActionPlan flow (live)", lambda: check_action_plan_live(client)),
    ]

    results: list[CheckResult] = []
    for name, fn in checks:
        print(f"{DIM}→ {name}…{RESET}")
        res = _check(name, fn)
        results.append(res)
        marker = f"{GREEN}PASS{RESET}" if res.passed else f"{RED}FAIL{RESET}"
        line = f"  {marker}  {res.name}"
        if res.detail:
            line += f"\n         {DIM}{res.detail[:600]}{RESET}"
        if res.error:
            line += f"\n         {RED}{res.error}{RESET}"
        print(line)

    print()
    passed = sum(1 for r in results if r.passed)
    total = len(results)
    summary_color = GREEN if passed == total else RED
    print(f"{summary_color}{passed}/{total} checks passed.{RESET}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
