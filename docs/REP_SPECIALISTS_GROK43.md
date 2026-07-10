# Phase 2 REP specialists on Grok 4.3 (schema agents)

**Status:** implemented on `dev` (smallest-effort revival)  
**Default:** `MORPHEUSWIRE_REP_SPECIALISTS=full`

## Shape

```text
Tier 0–1  spatial / set / stager / prose     → specialist model (Grok 4.3)
Tier 2    frame SHELL only                  → shell model (Grok 4.3)
Tier 3    per-cast + per-prop bundles       → specialist model (Grok 4.3)
REP wave  deterministic merge / repairs
```

`full` restores the May-era **specialist population** (many small json_schema
agents). `consolidated` keeps the fat single FCW that re-absorbed cast/prop.

## Env

| Variable | Default | Meaning |
|----------|---------|---------|
| `MORPHEUSWIRE_REP_SPECIALISTS` | `full` | `full` \| `consolidated` |
| `MORPHEUSWIRE_TASK_ROUTING` | `1` | Honor task_hint → model map |
| `MORPHEUSWIRE_GROK_SPECIALIST_MODEL` | `grok-4.3` | Writer/specialist seat (API id uses a **dot**) |
| `MORPHEUSWIRE_GROK_SHELL_MODEL` | same as specialist | Frame shell seat |
| `MORPHEUSWIRE_GROK_JUDGE_MODEL` | same as specialist | Reserved adjudicator seat |
| `MORPHEUSWIRE_GROK_MODEL` | `grok-latest` | Fallback surface |
| `MORPHEUSWIRE_PHASE2_PROVIDER` | `xai` | **Always pin Phase 2 to xAI** |
| `MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE` | `bypass` prod / `full` local-live | Directional 3D + previs grounding |

### Provider + model traps (corrected 2026-07-10)

1. If global `MORPHEUSWIRE_LLM_PROVIDER=deepseek` (common in `.env.local` for
   Phase 1 A/B), Phase 2 used to pass Grok model ids to DeepSeek → HTTP 400
   and mass stubs. Phase 2 now **always** constructs `XAIClient(provider="xai")`
   via `get_async_phase2_client()`, and the client re-routes Grok model ids away
   from a DeepSeek profile as defense in depth.
2. The live xAI model id is **`grok-4.3`**, not `grok-4-3` (hyphen →
   `Model not found`). Aligns with graph-edit pin to `grok-4.5`.

## Caching

Each call uses `build_prompt_cache_key("phase2:<agent>:v1", …)` as
`x-grok-conv-id` so **shared system prompts** (per agent file) can hit provider
prefix cache while user fragments vary by frame/cast.

## Richness

Per-cast schema reuses `_frame_contract_cast_bundle_schema()` (depth, grid x/z,
relational_position, mannequin pose optional fields, action/acting_cue, etc.) —
same field surface as the fat FCW, not the thin historical 7-field cut.

## Rollback

```bash
MORPHEUSWIRE_REP_SPECIALISTS=consolidated
```

Code: `pipeline/llm/task_routes.py`, `pipeline/graph/phase2_node_rep.py`.
