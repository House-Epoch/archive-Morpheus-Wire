# Ripple Protocol

Phase-2 graph enrichment layer. Replaces the legacy
`pipeline.phase2_rep_layer` ("Representation Enrichment Pass").

Based on Chopra et al., *Ripple Effect Protocol: Coordinating Agent
Populations* (MIT / Cisco, Oct 2025). Eleven specialist agents
coordinate via **textual sensitivities** — counterfactual signals
describing how each decision would shift under different conditions —
aggregated round-over-round into shared coordination variables θ.

## What it owns

| layer | fields |
|---|---|
| `CastNode.identity` (scaffold) | age_descriptor, gender, ethnicity, build, skin, hair_length, hair_style, hair_color, physical_description |
| `CastIdentity` anatomy | head, eyes, hair, face, stature, upperbody, lowerbody |
| `CastNode.state_variants[tag]` | description, state_phase, clothing, top, bottom, headwear, footwear, accessory, condition, derived_from, trigger_frame |
| `LocationNode` | description, size, structures, appearance, northfacing/southfacing/eastfacing/westfacing, exterior_view |
| `PropNode` | description, appearance, use, states, story_summary, material_context |
| `FrameNode` | shot_description, background_visual_description, sfx_description, atmospheric_sound_description |
| `FrameCastVisible` (per cast appearance) | position, depth, head_facing, body_facing, eye_direction, posture, action, movement, acting_cue, state, active_state_tag, clothing_state, clothing_current, props_held, props_interacted, prop_relations, interaction_document |

`world_lock` fields (`era`, `culture`, `technology_level`,
`world_description`, `architecture_style`, `principles`) are lifted
deterministically into cast/location/prop nodes and are NOT specialist
targets.

## Round schedule (5-round DAG)

1. **R1** — `entity_rep`, `physical_detail_rep`, `location_description_rep`,
   `prop_description_rep` (parallel, all per-entity chunks)
2. **R2** — `frame_position_rep`, `state_variant_rep`, `shot_composition`,
   `frame_atmosphere_rep` (parallel, per-scene/per-frame chunks)
3. **R3** — `cast_continuity` (per-scene)
4. **R4** — `entity_rep` + `frame_position_rep` revision with REP §7
   blocking-consensus visible in θ
5. **R5** — `rational_logic` + `socratic_probe` (advisory; no writes)

Between rounds, the `aggregator` synthesizes sensitivities into the next
θ via a small LLM call (the only JSON-output worker; everything else
emits marker grammar).

## Marker grammar

Worker output uses the project's `///` `//:` `/:` grammar — the same
one Stage 1's manifest agent uses. Regex-parsed by
`pipeline.ripple_protocol.marker_parser`. Tolerant of truncation; no
JSON parse failures.

Example for `frame_position_rep`:

```
///FRAMECAST cast_drew @ f_002
/:position=frame_left_third
/:depth=midground
/:head_facing=toward_camera
/:body_facing=forward
/:eye_direction=at_hands
/:posture=standing
/:action=working the flat top grill

//:Blocking
/:preferred_position=frame_left_third
/:relational_position=anchored_to:loc_kitchen_pass_window,left_of:cast_shift_supervisor

//:Position_Sensitivity
/:field_path=cast_drew@f_002.position
/:counterfactual=if grill surface were absent
/:predicted_delta=posture shifts to upright stance
/:physical_basis=physics §2 gravity & support
/:confidence=0.8
```

## Code layout

```
pipeline/ripple_protocol/
├── runtime.py              ← production entry (called by legacy_runner)
├── coordinator.py          ← 5-round DAG orchestrator
├── workers.py              ← per-worker chunked dispatch
├── marker_parser.py        ← regex grammar parser
├── aggregator.py           ← textual θ refinement (JSON output)
├── blocking.py             ← REP §7 median consensus
├── coordination_state.py   ← typed θ dataclass
├── sensitivities.py        ← sensitivity record types
├── token_budget.py         ← circuit breaker + cached_tokens tracking
├── trace.py                ← per-call observability (llm_calls.jsonl + raw_calls/)
└── graph_writer.py         ← applies decisions to narrative_graph.json
                              with field_provenance stamps

agent_prompts/ripple_protocol/
├── _shared_sensitivity_emission.md
├── aggregator.md
└── stage2_*.md             ← 11 specialist prompts (marker grammar)

agent_prompts/shared/
├── physics_grounding.md    ← 8 causal-physics axes cited by sensitivities
├── field_definitions.md    ← single source of truth for field semantics
└── (existing shared craft: world_grounding, physical_craft, etc.)
```

## Field provenance

Every write stamps `field_provenance` with the writer tag:

```
ripple_protocol:<worker_name>:r<round_index>
```

e.g. `ripple_protocol:frame_position_rep:r2`. Use
`pipeline.graph.field_provenance.explain_field(node, "identity.build")`
to inspect what wrote a field and when.

## Runtime artifacts

Each run writes a forensic trace to
`<project_dir>/logs/ripple_protocol/<run_id>/`:

| artifact | contents |
|---|---|
| `decisions/round_NN.json` | per-round structured decisions per worker |
| `sensitivities/round_NN.json` | per-round sensitivities per worker |
| `θ_history.json` | coordination state at each round |
| `llm_calls.jsonl` | one JSONL line per LLM call (model, tokens, latency, cached_tokens) |
| `raw_calls/r<N>_<worker>_<seq>/` | full prompt + response text per call |
| `narrative_graph.json` | snapshot of the run-end graph |
| `run_summary.json` | per-worker + per-round cache hit + token totals |
| `budget.json` | token budget state at end of run |
| `frame_report.md` / `.pdf` | per-frame human-readable report (when weasyprint available) |

## Env vars

| var | default | purpose |
|---|---|---|
| `MORPHEUSWIRE_XAI_API_KEY` | (required) | xAI/Grok API key |
| `MORPHEUSWIRE_RIPPLE_PROTOCOL_MAX_ROUNDS` | `5` | cap rounds |
| `MORPHEUSWIRE_REP_OVERLAY_TOKEN_BUDGET` | `10_000_000` | per-run token cap (circuit breaker) |
| `MORPHEUSWIRE_REP_OVERLAY_MODEL` | `grok-4-1-fast-reasoning` | model for worker calls |
| `MORPHEUSWIRE_REP_OVERLAY_MAX_TOKENS` | `4000` | per-call max output tokens |
| `MORPHEUSWIRE_REP_OVERLAY_MAX_PARALLEL` | `8` | semaphore cap for chunked dispatch |
| `MORPHEUSWIRE_REP_OVERLAY_LIVE` | (unset) | safety gate — required `=1` for live runs from the CLI |

## Cost notes

On a 39-frame, 7-cast, 17-scene fixture:
- ~170 LLM calls per run
- ~2.7M prompt tokens, ~50K completion tokens
- ~3-min wall-clock end-to-end (chunked dispatch + semaphore 8)
- xAI automatic prefix caching trims cost ~13-44% depending on prompt
  warm-state (cached tokens billed at ~25% of cache-miss rate)
- Typical cost: ~$0.30-0.50 per run on `grok-4-1-fast-reasoning`

## Tests

```
pytest tests/test_ripple_protocol.py
```

Smoke + parser unit tests; the live-call path is exercised by the
experimenting harness against the M&D screenplay fixture
(`experimenting/fixtures/seed_molly_and_drew/`).
