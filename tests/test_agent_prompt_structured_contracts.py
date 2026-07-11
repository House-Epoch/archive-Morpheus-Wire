from __future__ import annotations

import ast
import importlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from pipeline.llm.xai_client import validate_response_schema


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS_PATH = ROOT / "agent_prompts" / "contracts.json"


def _contracts() -> dict:
    return json.loads(CONTRACTS_PATH.read_text(encoding="utf-8"))


def _resolve_source(source: str):
    module_name, attribute_path = source.split(":", 1)
    value = importlib.import_module(module_name)
    for part in attribute_path.split("."):
        value = getattr(value, part)
    return value


def _contract_schema(contract: dict) -> dict:
    value = _resolve_source(contract["schema_source"])
    if callable(value):
        value = value(
            *(contract.get("schema_args") or []),
            **(contract.get("schema_kwargs") or {}),
        )
    assert isinstance(value, dict), contract["id"]
    return value


def test_prompt_index_documents_provider_derived_authoring_contract() -> None:
    text = (ROOT / "agent_prompts" / "README.md").read_text(encoding="utf-8")

    assert "Under the default provider (xAI `grok-latest`)" in text
    assert "strict JSON schema" in text
    assert "`text` field" in text
    # The DSL path is the documented weak-provider fallback, not "retired".
    assert "The marker-DSL authoring path is NOT retired" in text
    assert "manifest_hermetic_skeleton_dsl.md" in text
    assert "model-authored marker/DSL output is retired" not in text


def test_manifest_cleanup_prompt_uses_structured_text_wrapper() -> None:
    text = (ROOT / "agent_prompts" / "manifest_canonical_cleanup.md").read_text(encoding="utf-8")

    assert "`grok-latest`" in text
    assert "strict structured output" in text
    assert "corrected manifest block in the `text` field" in text
    assert "nested JSON" in text


def test_retired_manifest_prompt_no_longer_requests_raw_non_json_output() -> None:
    text = (ROOT / "agent_prompts" / "manifest_agent_prompt.md").read_text(encoding="utf-8")

    assert "`grok-latest` with strict JSON schema structured output" in text
    assert "canonical manifest text in\n`manifest_md`" in text
    assert "Emit no raw marker text outside the JSON object" in text
    assert "Never invent alternate formatting" in text


def test_contract_registry_covers_every_output_prompt_file() -> None:
    registry = _contracts()
    prompt_files = {
        path.relative_to(ROOT / "agent_prompts").as_posix()
        for path in (ROOT / "agent_prompts").glob("*.md")
        if path.name != "README.md"
    }
    prompt_files.update(
        path.relative_to(ROOT / "agent_prompts").as_posix()
        for path in (ROOT / "agent_prompts" / "stage2" / "phase2").glob("*.md")
    )
    registered = [contract["prompt_file"] for contract in registry["prompt_contracts"]]

    assert len(registered) == len(set(registered))
    assert set(registered) == prompt_files


def test_contract_registry_matches_its_own_json_schema() -> None:
    schema = json.loads(
        (ROOT / "agent_prompts" / "contracts.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(_contracts())


def test_every_registered_structured_contract_resolves_to_valid_json_schema() -> None:
    registry = _contracts()
    contracts = registry["prompt_contracts"] + registry["inline_contracts"]
    ids = [contract["id"] for contract in contracts]
    assert len(ids) == len(set(ids))

    for contract in contracts:
        mode = contract["output_mode"]
        if mode in {"json_schema", "structured_text"}:
            schema = _contract_schema(contract)
            validate_response_schema(schema, schema_name=contract["schema_name"])
        elif mode == "marker_dsl":
            assert callable(_resolve_source(contract["validator_source"]))
        else:
            assert mode == "not_loaded" and contract["lifecycle"] == "retired"


def test_live_phase2_calls_name_their_registered_schema_contracts() -> None:
    registry = _contracts()
    registered_names = {
        contract["schema_name"]
        for contract in registry["prompt_contracts"] + registry["inline_contracts"]
        if contract.get("schema_name")
    }
    for contract in registry["prompt_contracts"]:
        registered_names.update(contract.get("schema_name_variants") or [])

    source = (ROOT / "pipeline" / "graph" / "phase2_node_rep.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    phase2_names: set[str] = set()
    for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
        if not isinstance(call.func, ast.Name) or call.func.id != "_phase2_generate_json":
            continue
        schema_keyword = next(
            (keyword for keyword in call.keywords if keyword.arg == "schema_name"),
            None,
        )
        assert schema_keyword is not None, f"unnamed Phase-2 call at line {call.lineno}"
        phase2_names.update(
            child.value
            for child in ast.walk(schema_keyword.value)
            if isinstance(child, ast.Constant)
            and isinstance(child.value, str)
            and child.value.startswith("phase2_")
        )
    assert phase2_names == {
        "phase2_spatial_distance",
        "phase2_set_designer",
        "phase2_scene_stager",
        "phase2_prose_writer",
        "phase2_frame_contract_shell",
        "phase2_frame_contract",
        "phase2_per_cast_bundle",
        "phase2_per_prop_bundle",
    }
    assert phase2_names <= registered_names


def test_phase1_graph_healer_no_longer_parses_json_out_of_plain_text() -> None:
    source = (ROOT / "pipeline" / "phase1_blueprints.py").read_text(encoding="utf-8")
    live = source[source.index("def _phase1_run_frame_state_healer"):]

    assert "generate_json(" in live
    assert 'schema_name="phase1_graph_healer"' in live
    assert "generate_text(" not in live.split("def _phase1_frame_blueprint_issues", 1)[0]
