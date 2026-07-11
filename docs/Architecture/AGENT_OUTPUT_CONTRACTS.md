# Agent Prompt and Output Contracts

## Authority

`agent_prompts/contracts.json` is the machine-readable registry for every
output-producing prompt file and the inline structured agents used by the
pipeline. It binds each active agent to:

- a stable schema name;
- a Python schema constant/factory or deterministic non-JSON validator;
- an output mode (`json_schema`, `structured_text`, or the conditional
  `marker_dsl` fallback);
- lifecycle state, so historical prompt files cannot be mistaken for live
  workers.

Markdown remains the authoring format for system prompts and craft modules.
JSON is the transport/output format wherever the caller applies structured
data. Moving long-form craft instructions into JSON would add escaping and
maintenance cost without strengthening the response boundary.

## Runtime flow

Every `generate_json` and JSON vision call follows one contract:

1. Validate the schema itself with the Draft 2020-12 meta-schema.
2. Add a named JSON-only instruction to the system message.
3. Send the same schema through strict `response_format=json_schema` on a
   capable provider. A `json_object`-only provider instead receives the full
   serialized schema in its system message.
4. Parse one JSON object.
5. Validate that object against the same schema before returning it to the
   pipeline.
6. Record schema name, serialized size, Draft, and SHA-256 in request telemetry.

Schema failure before contact raises `StructuredOutputSchemaError`. A parsed
response that violates its contract raises `StructuredOutputValidationError`.
Neither payload is applied, checkpointed, or silently coerced.

Plain-text work uses the same boundary through
`STRUCTURED_TEXT_SCHEMA = {text: string}`. The transport receives JSON, validates
it, and returns only `text` to the caller. This covers cleanup, summary,
refinement, conversational synthesis, and video-prompt prose agents.

## Phase contracts

Phase 1 uses named JSON construction blocks for the manifest skeleton and frame
batches. The graph healer now emits `phase1_graph_healer` JSON directly; it no
longer asks for raw text and attempts to recover embedded JSON afterward.

Phase 2 uses these explicit names:

- `phase2_spatial_distance`
- `phase2_set_designer`
- `phase2_scene_stager`
- `phase2_prose_writer`
- `phase2_frame_contract` / `phase2_frame_contract_shell`
- `phase2_per_cast_bundle`
- `phase2_per_prop_bundle`

The specialist calls route through the same Phase-2 structured helper as all
other seats, including truncation escalation and schema identity.

The only raw-output exception is
`manifest_hermetic_skeleton_dsl.md`, selected for a provider that cannot accept
JSON Schema or by an explicit authoring-format override. It remains gated by
the deterministic manifest-marker validator and is declared as `marker_dsl` in
the registry rather than being mistaken for structured JSON.

## Change procedure

When adding or changing an agent:

1. Define or update its schema in code.
2. Give the call a stable `schema_name`.
3. Register the prompt or inline agent in `agent_prompts/contracts.json`.
4. Keep prompt examples and required fields aligned with the live schema.
5. Add a schema-valid fixture and a schema-invalid rejection case.
6. Run `tests/test_agent_prompt_structured_contracts.py`,
   `tests/test_agent_prompt_schema_truthfulness.py`, and the agent's boundary
   tests.

The registry tests fail if an output prompt file is unregistered, a source
cannot resolve, a schema is invalid, an active Phase-2 call is unnamed, or a
retired prompt is presented as live.
