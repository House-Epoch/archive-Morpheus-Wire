# Story Atom (greenfield)

Local **agent sandbox** that atomizes multi-format story sources into a coalescent story graph and a deterministic wiki PDF.

Built from the northstar mind map (`Story Atom.mmap` / `Story Atom.md`) in this workspace — no external StoryAtom codebases.

Plan model aliases: **grok-latest** (world/story/scenes/beats via `XAI_MODEL`, default `grok-4.3`) and **deepseek v4 flash** (entity enrich + frames via `DEEPSEEK_MODEL`).

## Outputs (service contract)

Every successful project sandbox contains:

| Artifact | Path |
|----------|------|
| Full graph | `sandboxes/<id>/graph/project_graph.json` |
| Story atom (plan alias) | `sandboxes/<id>/graph/story_atom.json` |
| Wiki PDF | `sandboxes/<id>/wiki/project_wiki.pdf` |
| Wiki model | `sandboxes/<id>/wiki/wiki_model.json` |
| Schemas | `schemas/*.schema.json` |

Packaging (graph coalesce + PDF) is **script-only** — no LLM.

## Local project view

The optional local service (`python -m storyatom serve`) exposes project intake, a
scene/beat/frame timeline, story cells, pipeline status, and the wiki PDF.

## Pipeline

1. **World** (xAI Grok)
2. **Story** (xAI Grok)
3. **Entity enrich** cast/location/prop (DeepSeek, parallel)
4. **Scenes** (xAI Grok)
5. **Beats** per scene (xAI Grok, parallel)
6. **Frames** per event (DeepSeek, parallel)
7. **Package** → `project_graph.json` + `project_wiki.pdf`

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
# Full run (intake + pipeline)
python -m storyatom run samples\short_story.txt --name blue-door --freedom balanced

# Intake only, then run later
python -m storyatom intake samples\short_story.txt --name blue-door
python -m storyatom run --project blue-door

# Ordered partial plan (omitted dependencies must already exist for an existing project)
python -m storyatom run --project blue-door --phases scenes beats frames package

# Rebuild graph + wiki without LLM
python -m storyatom package --project <project_id>

python -m storyatom status --project <project_id>
python -m storyatom usage --project <project_id>
```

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
