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
| `MORPHEUSWIRE_GROK_SPECIALIST_MODEL` | `grok-4-3` | Writer/specialist seat |
| `MORPHEUSWIRE_GROK_SHELL_MODEL` | same as specialist | Frame shell seat |
| `MORPHEUSWIRE_GROK_JUDGE_MODEL` | same as specialist | Reserved adjudicator seat |
| `MORPHEUSWIRE_GROK_MODEL` | `grok-latest` | Fallback surface |

Set the real xAI model id if `grok-4-3` is not accepted by the API (e.g. pin
whatever your org exposes for Grok 4.3 structured outputs).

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
