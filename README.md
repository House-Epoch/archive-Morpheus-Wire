# Story Atom (greenfield)

Local **agent sandbox** that atomizes multi-format story sources into a coalescent story graph and a deterministic wiki PDF.

Built from the northstar mind map (`Story Atom.mmap` / `Story Atom.md`) in this workspace — no external StoryAtom codebases.

Plan model aliases: **grok-latest** (world / story / entity enrich / scenes / cut / beats via
`XAI_MODEL`, default `grok-4.3`) and **deepseek v4 flash** (frames via `DEEPSEEK_MODEL`).

### Why frames is the only DeepSeek phase

Images are a first-class input, and `deepseek-v4-flash` is text-only — it rejects image parts
outright (`HTTP 400: unknown variant image_url`). Any phase that reasons about what something
*looks like* therefore has to run on the vision model, so everything except frames is on grok-4.3.

**Frames stays on DeepSeek for its output rate.** Frames is one call per event and by far the
largest generation in the pipeline — every call writes a full previz paragraph. It is the one place
where output token throughput and price dominate, and it inherits appearance from the enriched
graph rather than deciding it, so it never needs to see a picture.

**Entity enrich moved because of what it decides.** It authors wardrobe, physiology and every
appearance state, so on a text-only model a supplied reference could shape the world register and
the cut's chosen images while the wardrobe was invented from prose alone. Live proof: against a
Chinese setting with a photo of a red embroidered qipao, it produced a *kimono* with tabi socks,
geta and hakama — internally consistent, faithful to the prose's one loose use of "kimono", and
contradicted by the picture in front of it. On grok-4.3 the same source returns "form-fitting red
satin qipao with gold crane and floral embroidery" and "long straight black hair". A reference is
observed rather than inferred, so the phase that renders appearance has to be able to see it.

Two things that move with it, both learned from live runs:

- **Only the cast calls get the images.** Sending them to location, sub-location and prop calls too
  took image tokens from 7k to 50k for a single reference and nearly doubled run cost, to tell a
  model about a go board using a photograph of a person.
- **A reference is one state, not the whole character.** Taken as the character it collapses every
  other state — live output went from four states to one, the one in the photograph, leaving the
  rest of the story unclothed. It fixes what is constant and the single state it shows; the others
  are still required, dressed consistently with it rather than copied from it.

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

1. **World** (xAI Grok) — entities + `world.atmosphere` baseline
2. **Story** (xAI Grok)
3. **Entity enrich** cast/location/prop (xAI Grok, parallel — needs vision for reference images)
4. **Scenes** (xAI Grok)
5. **Beats** per scene (xAI Grok, parallel)
6. **Frames** per event (DeepSeek, parallel)
7. **Package** → `project_graph.json` + `project_wiki.pdf`

The list above is the **full-feature** pipeline. A scope may run a different one — see
"Per-scope pipelines" below.

## Per-scope pipelines

`scenes → beats → frames` is a *story-decomposition* shape: scenes segment the source in order,
beats decompose scenes in order, frames render events in order. That cascade manufactures
chronology. For a film that is correct. For a trailer it is fatal, because a trailer is a selection
and **reordering** of images, not a decomposition of a story — and no amount of prompt text undoes
a shape the pipeline imposes. So the shape itself is per-scope, declared as `ScopePolicy.phase_plan`:

| Scope | Pipeline |
|-------|----------|
| full-feature / feature-length / short-film | world → story → enrich → **scenes → beats** → frames → package |
| trailer | world → story → enrich → **cut** → frames → package |
| comic | world → story → enrich → scenes → beats → **layout** → frames → package |

The two per-scope pipelines solve opposite problems. A trailer needs the cascade **replaced**,
because the cascade manufactures the chronology a trailer exists to break. A comic *is*
chronological, so it keeps the cascade and needs a step **added** — the whole-issue view the
cascade cannot produce.

The `cut` phase (`agent_prompts/cut_agent.md`) sees the whole graph at once and chooses shots from
anywhere in it, in any order. `storyatom/graph/cut.py` then projects the cut onto the scene/beat
contract the rest of the pipeline reads — a movement becomes a scene, a montage run becomes a beat
— so frames still inherit location, sub-location, dialogue, time of day, atmosphere and cast
staging exactly as before. Nothing downstream knows the difference.

A montage run breaks at a **change of tempo**. A beat carries one `tension.pace`, and a trailer's
escalation is usually authored as one long montage that speeds up inside itself; collapsing it into
a single beat would keep only the first term and delete the acceleration from the graph. An
accelerating montage is a series of runs, each faster than the last.

### Measuring a cut

Cut-mode containers are *synthesised*, so cascade measures misread them: a movement became a scene
because the act shape has that many movements, and a beat holds five events because a montage
grouped five shots. `ScopePolicy.container_mode` switches `scope_adherence` onto what the agent
actually chose — **movements** against the act shape and **shots** against a shot band.

The harder problem is that a plain chronological retelling passes every other check. The act shape
is there, the pace accelerates, a montage exists — and it is still a synopsis with trailer
vocabulary on it. So every shot names the key event it was drawn from in `source_event_id`, and
`graph/cut.py` measures the cut order against story order:

| Field | Meaning |
|-------|---------|
| `forward_ratio` | share of consecutive shots that move forward through the story; 1.0 never looked back |
| `hook_position` | where in the story the opening image came from, 0..1 |
| `backward_jumps` | how many times the cut reached back |

`forward_ratio ≥ 0.9` raises `cut_follows_chronology` and reads as scope drift; a hook drawn from
the story's own opening raises `cut_hook_from_opening`. The judge reports both as
`reorders_not_recounts` and `hook_not_from_opening` — real content checks rather than proxies.

### Comic — the page is a physical object

Beats are generated one scene per call, **in parallel**. For a comic that loses two things no
prompt can give back, because each call is reasoning correctly in isolation:

1. **Page rhythm.** Every call varies its panel count; they just agree by accident. A live run
   produced sequences of `[3,3,3,3]`, `[4,4,4,4,4]`, `[5,5,5,5]` — the scope's own pacing rule
   already calls that "a storyboard, not a comic", and each individual call still obeyed it.
2. **Where the page lands.** The reader sees page 1 alone, then spreads `(2,3)`, `(4,5)`. A turn
   happens only after a **recto**. So a reveal printed on a recto is seen beside its own setup and
   withholds nothing, while the same reveal one page later is invisible until the reader commits.
   Which side a page falls on depends on every page before it, across the whole issue.

`RunPolicy.page_brief(index, total)` gives each beat call its estimated page range, the side its
turn will land on, and the instruction that uniform pages are the *default* failure rather than a
possible one. Then `layout` (`storyatom/graph/layout.py`, deterministic, no LLM) paginates the
finished issue for real and stamps `beat.layout` — page, side, spread, panel count, whether the
turn is protected. The frame phase reads it, so a panel is composed for the page it prints on
rather than in the abstract.

| Flag | Meaning |
|------|---------|
| `layout_flat_grid` | 3+ consecutive pages on the same panel count — measured across scene boundaries, because the reader does not see scene boundaries |
| `layout_turn_spent_on_recto` | a sequence-ending page facing its own setup |
| `layout_empty_page` | a page with no panels |
| `layout_off_signature` | total pages outside the issue's page band |

## Run policy — freedom and scope drive the pipeline

`creative_freedom` and `scope` are resolved into a `RunPolicy` (`storyatom/policy.py`) that
changes pipeline behaviour, not just prompt text:

| Knob | What it drives |
|------|----------------|
| `creative_freedom` | density multiplier, invention permissions, source authority, how wide a source window each excerpt resolves — and the directive text every agent reads |
| `scope` | act shape, coverage mode, scene / beat / event **floors and ceilings**, continuation pass counts, per-scope role-prompt overlays |

The resolved band is injected into every system prompt as a `RESOLVED RUN POLICY` block, so an
agent sees the numbers it is held to. Source size can raise a floor but never a ceiling — a trailer
cut from a long novel is still a trailer.

**Ceilings are held by prompting and pipeline shape, never by deleting output.** The continuation
loops stop asking once the ceiling is reached, and the band is stated as a binding contract the
agent counts against before closing its JSON. Nothing truncates a returned list: overage is
recorded as `beats_over_ceiling` / `events_over_ceiling` remarks and surfaces as scope drift, so a
run that overshoots is visible rather than silently cut.

**Freedom does not change sampling.** Every call runs at the same fixed temperature. Freedom is an
instruction and these agents follow instructions; turning it into randomness would blur the
directive rather than sharpen it.

Scope is structural, not a token budget. The old `<100k tokens`-style guidance is gone; nothing
measured it and no agent could act on it mid-scene.

### Scope-specific prompt sets

A scope may re-brief any agent for its medium via `agent_prompts/scope/<scope>/<role>.md`, appended
to the base role prompt. Shipped overlays:

- `comic/` — beat = page, event = panel, page-turn discipline, lettering and SFX
- `trailer/` — scene = movement of the cut, beat = cut, withholding over coverage
- `short-film/` — name the center, test every scene against it

The per-call directives the pipeline appends are scope-aware too, via
`ScopePolicy.segmentation_directive` and `.dialogue_directive`. This matters: a blanket "prefer
over-segmentation, set `has_more` until the source is covered" is correct for a full feature and
directly contradicts a trailer, which selects rather than covers. Likewise "block every spoken
line" is right for a feature and wrong for a trailer, where a line is a stinger. For trailer scope,
`has_more` means *another movement of the cut is needed*, not that source material remains.

### Adherence

`package` measures the finished graph against the band and writes `meta.scope_adherence` +
`meta.continuity` into the graph, `status.json` (shown in the local UI), and `REPORT.md`.

## Atmosphere

Atmosphere is a first-class channel that cascades down the DAG (`agent_prompts/atmosphere_contract.md`):

```
world.atmosphere    genre, tone, register, palette, light_signature,
                    sound_signature, weather_baseline, season, sensory_motifs
  scene.atmosphere  mood, weather, light, palette, sound, tone
    beat.atmosphere light_state, weather, sound, mood_shift  (+ time_of_day)
      frame.atmosphere  RESOLVED BY THE PIPELINE — narrower layer wins,
                        with `inherited_from` recording which layer supplied each channel
```

Frames never author atmosphere, exactly as they never author cast blocking — that is what makes
consecutive shots agree. Location descriptions and directional views stay a **neutral base state**;
atmosphere overlays the set at frame time rather than being baked into it.

## Pacing

Density says *how much*; pacing says *how it moves*, and the two are independent — a run can sit
inside every band and still be a flat line. `storyatom/graph/pacing.py` maps `beat.tension.pace`
onto an ordered slow→fast scale so rhythm is comparable beat to beat, then measures variance and
trend and judges them against the scope's form.

Each scope declares a `pacing_shape`: accelerating for a trailer, contrast for a short film, page
rhythm for a comic, a wave for the features.

**Rhythm is a whole-piece property, but beats are generated one scene per call, in parallel.** A
call that only sees its own scene will run a self-contained arc, and if every scene does that the
piece comes out flat no matter what the prompt says. `RunPolicy.position_brief(index, total)` maps
each scene onto its movement of the act shape and states the pace and event density for that
movement *relative to the rest of the piece* — a trailer's hook holds one image, its escalation
compresses into montage runs, its button stops dead.

```bash
python scripts/judge_scope_fitness.py sandboxes/<project>
```

Scope adherence asks "is this the right size?". The judge asks "is this the right *kind of thing*?"
— tone clarity, acceleration, montage, withholding and residue for a trailer; a declared center,
concentration and contrast for a short. Checks that can only approximate the real property are
marked `proxy` and reported as evidence rather than verdict.

## Continuity checks

Deterministic, no LLM. Flags land on `frame.continuity_flags` and roll up into `meta.continuity`.

| Kind | Codes | Window |
|------|-------|--------|
| Geometric (`graph/staging.py`) | `eyeline_same_side`, `axis_crossed` | beat |
| Appearance (`graph/continuity.py`) | `appearance_state_jump`, `appearance_age_jump`, `appearance_state_unknown` | scene |
| Props | `prop_state_flicker` | scene |
| Atmosphere | `atmosphere_time_of_day_jump`, `atmosphere_weather_jump`, `atmosphere_light_jump` | scene |

Each check distinguishes intent from drift:

- A prop *changing* state between shots is the story happening; a prop oscillating is an error, so
  only reversion is flagged.
- A cast wardrobe change is legitimate when the beat declares it in `state_changes[]`.
- An atmosphere change is legitimate when the beat declares that channel in its own `atmosphere`
  overlay (or its `time_of_day`) — the prompt asks beats to bend the register, so a declared bend is
  intent. Only an undeclared change is flagged, which means the overlay silently lapsed.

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
- `DEEPSEEK_API` — frames (`DEEPSEEK_MODEL=deepseek-v4-flash`)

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
