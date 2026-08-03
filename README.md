# Story Atom v1.2

Local **agent sandbox** that atomizes multi-format story sources into a versioned
**canon 1.2** project graph and a deterministic wiki PDF.

Product authority: `Story Atom (3).mmap` (product northstar).  
Execution / ops authority: `story_atom_v1.2.md` (**as-built**, kept aligned with the codebase).  
Ops quickref: `docs/v1.2/as-built-operations.md`.  
Traceability: `docs/v1.2/requirements-traceability.md`.  
**Version:** wire, schemas, and final graph generation are all **1.2**. **Cost:** LLM usage only.

Plan model aliases: **grok-latest** (world/story/scenes/beats via `XAI_MODEL`, default `grok-4.3`) and **deepseek v4 flash** (entity enrich + frames via `DEEPSEEK_MODEL`).

## v1.2 contracts (summary)

Simple user choices compile into an immutable **project contract**:

- `project_mode`: `extraction` | `adaptation` | `original_authoring`
- `creative_freedom`: `strict` | `balanced` | `creative` (+ optional Advanced overrides)
- orthogonal **scope** dimensions (deliverable, medium, target length, density, dialogue coverage, budgets)

All modes share one downstream pipeline:

```text
Evidence → Canon freeze → Scenes → Beats/Events → State checkpoints
  → Scene shot plan → Coverage slots → Frames → REP → Validation
  → Hermetic prompts → Fail-closed package
```

Hard findings block package publication (no graph/wiki serving until acceptance).

## Outputs (service contract)

Every successful project sandbox contains:

| Artifact | Path |
|----------|------|
| Project contract | `sandboxes/<id>/graph/project_contract.json` |
| Frozen canon | `sandboxes/<id>/graph/canon.json` |
| Coverage / state | `sandboxes/<id>/graph/coverage.json`, `state_checkpoints.json` |
| Full graph (v1.2) | `sandboxes/<id>/graph/project_graph.json` |
| Story atom (alias) | `sandboxes/<id>/graph/story_atom.json` |
| Run manifest | `sandboxes/<id>/graph/run_manifest.json` |
| Wiki PDF | `sandboxes/<id>/wiki/project_wiki.pdf` |
| Wiki model | `sandboxes/<id>/wiki/wiki_model.json` |
| Schemas | `schemas/v1.2/*.schema.json` (+ legacy `schemas/*.schema.json`) |

Packaging (graph coalesce + PDF) is **script-only** — no LLM. Raw model JSON is schema-validated **before** normalization.

## Local project view

The optional local service (`python -m storyatom serve`) exposes project intake, a
scene/beat/frame timeline, story cells, pipeline status, and the wiki PDF. Wiki/graph
downloads are gated on fail-closed package acceptance.

## Pipeline

1. **Project contract** — compile freedom + scope + budget ledger
2. **World** (xAI Grok)
3. **Story** (xAI Grok) — canonical `dialogue_turn` nodes
4. **Entity enrich** cast/location/prop (DeepSeek, parallel)
5. **Canon freeze** — evidence + creative deltas sealed
6. **Scenes** (xAI Grok)
7. **Beats** per scene (xAI Grok, parallel) — ordered mutations
8. **State + coverage** — deterministic checkpoints; multi-frame slots per event
9. **Frames** per **coverage slot** (DeepSeek) with dependency-closed context packets
10. **REP** — bounded cinematic coordination (no canon mutation)
11. **Package** — fail-closed v1.2 graph + wiki PDF

## Setup

```powershell
cd "C:\Users\Nikoles\Documents\Story Atom\story atom"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # if needed; fill keys
```

Required env keys (see `.env.example`):

- `XAI_API_KEY` — world / story / scenes / beats (`XAI_MODEL=grok-4.3`)
- `DEEPSEEK_API` — entity enrich / frames (`DEEPSEEK_MODEL=deepseek-v4-flash`)

Never commit `.env`.

## Usage & cost calculator

Every LLM call stores **provider-reported** `prompt_tokens` / `completion_tokens` (plus DeepSeek cache hit/miss when present). Costs are computed in USD from published rates:

| Model | Input | Output |
|-------|-------|--------|
| **grok-4.3** (short, &lt;200k prompt) | $1.25 / 1M · cached $0.20 | $2.50 / 1M |
| **grok-4.3** (long, ≥200k prompt) | $2.50 / 1M · cached $0.40 | $5.00 / 1M |
| **deepseek-v4-flash** | cache hit $0.0028 / 1M · miss $0.14 / 1M | $0.28 / 1M |

Artifacts:

- `sandboxes/<id>/usage.json` — per-call tokens + cost, totals, by_provider / by_model / by_role
- `REPORT.md` — includes usage summary after package
- `status.json` → `usage_summary` for live UI

```powershell
python -m storyatom usage --project <project_id>
python -m storyatom usage --project <project_id> --recompute
python -m storyatom usage --project <project_id> --json   # full usage.json after table
# API: GET /v1/projects/{id}/usage
```

The CLI prints an **invoice** (SKU totals for cache-hit input, uncached input, output, tools), a **by-model** table (input/output tokens + $), and a project grand total. `usage.json` → `invoice` holds every line item + `by_sku` rollups; `status.json` → `usage_summary.invoice_sku_totals` mirrors SKUs for the UI.

```text
# example SKUs
xai.grok-4.3.input.cache_hit
xai.grok-4.3.input.uncached
xai.grok-4.3.output
deepseek.deepseek-v4-flash.input.cache_hit
deepseek.deepseek-v4-flash.input.cache_miss
deepseek.deepseek-v4-flash.output
tool.web_search
```

## CLI

```powershell
# Full run (intake + pipeline) with v1.2 contract inputs
python -m storyatom run samples\short_story.txt --name blue-door --freedom balanced --scope short_film --project-mode extraction

# Trailer / comic / short film deliverables (compiled scope, not prompt flavor)
python -m storyatom run samples\short_story.txt --name trailer-run --freedom balanced --scope trailer
python -m storyatom run samples\short_story.txt --name comic-run --freedom creative --scope comic_issue

# Advanced overrides + anchors (JSON)
python -m storyatom run samples\short_story.txt --name advanced-run --freedom balanced --advanced-json "{\"creative_overrides\":{\"dialogue_invention\":\"allowed\"},\"mandatory_anchor_ids\":[\"nar_duty\"]}"

# Intake only, then run later
python -m storyatom intake samples\short_story.txt --name blue-door --freedom balanced --scope short_film
python -m storyatom run --project blue-door

# Ordered partial plan (omitted dependencies must already exist for an existing project)
python -m storyatom run --project blue-door --phases scenes beats frames package

# Rebuild graph + wiki without LLM (fail-closed)
python -m storyatom package --project <project_id>

python -m storyatom status --project <project_id>
python -m storyatom usage --project <project_id>
```

### Deterministic fixture (no live provider)

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_v12_fixtures_af -v
```

This runs mandatory fixtures A–F (lantern handoff, rain condition, freedoms, deliverables, fail-closed package, REP) through the real package path without paid inference.

### Test / compile commands

```powershell
.\.venv\Scripts\python.exe -m compileall -q storyatom
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

No repository formatter, linter, or type-checker is configured at baseline.

## Web intake

```powershell
python -m storyatom serve
# open http://localhost:8787
```

API:

- `POST /v1/projects` multipart (`name`, `creative_freedom`, `scope`, `phases`, `files`); `phases` is `full` or a comma-separated canonical phase plan
- `GET /v1/projects` — project selection list
- `GET /v1/projects/{id}`
- `GET /v1/projects/{id}/graph`
- `GET /v1/projects/{id}/story_atom` — plan alias of the coalesced graph
- `GET /v1/projects/{id}/wiki.pdf`
- `GET /health`

## Tests

```powershell
python -m unittest discover -s tests -v
```

## Sandbox layout

Agents and scripts may write only under `sandboxes/<project_id>/`. Intake `raw/` is immutable after accept. See plan / `storyatom/sandbox/paths.py` for fixed relative paths.
