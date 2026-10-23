# Pre-graph research harness

Directive 14 / 14a / 14b (Nik, 2026-10-23): research the whole pre-graph overnight. Media is off. Default model is Codex
gpt-6-luna at MEDIUM effort. Changes are limited to prompts and pass order. Doctrine 13d/13f/13j holds: no validators, no forced fixes, no deletions.
Results and findings: [`RESEARCH.md`](../../RESEARCH.md).

## Run it

From `apps/morpheus-studio` (needs the three engine dependencies the app uses: Story Atom, Morpheus Wire, cli-route; see
`engine/deps.mjs`; and a signed-in Codex and/or Claude CLI):

```bash
node research/harness.mjs list                                   # variants and scripts
node research/harness.mjs run --variant charslice-v6x2 --script power-rangers --repeat 5 --parallel 3
node research/harness.mjs run --variant asbuilt --script power-rangers --repeat 3 --provider claude --model haiku --effort medium
node research/harness.mjs report                                 # ranked table of every recorded run
node research/harness.mjs measure <runDir>                       # re-measure one run (e.g. after a gold correction)
```

Stage 1 batching variants (`s1-w2`, `s1-w4`, `s1-w8`, `s1-w16`, `e2e-w4-proposed3`) use Story Atom's own extract window,
which `pass.mjs` reads from the environment at import. Start those runs with the matching setting, e.g.
`SA_EXTRACT_WINDOW=4 node research/harness.mjs run --variant s1-w4 --script power-rangers-s1 --repeat 3`. The harness stops
with an error if the setting and the variant disagree.

Options: `--provider codex|claude`, `--model` (default `gpt-6-luna`), `--effort` (default `medium`), `--repeat N`,
`--parallel P` (repeats running at once), `--tag` (free text stored with the run).

Each run:
1. copies the script's Stage 1 baseline graph (Story Atom store after extract, before any Stage 2 pass) into a fresh
   folder `RESEARCH_RUNS/<runId>/store` (default `<workspace>/_research_runs`). The baseline is never written.
2. runs the variant's passes in order. Every model call is one tool-free single call through cli-route, the same call
   shape as the app's Stage 1 fan-out. Each call gets Story Atom's own job (prompt, source, forms) or a slice job built
   from Story Atom's own forms. The reply goes in through Story Atom's own writers (`submitJob` / `applyForms`).
   Code builds every id. Write-time integrity is Story Atom's. The harness checks, repairs, retires and deletes nothing.
3. writes `calls.jsonl` (every call: stage, job, attempt, input/cached/output tokens, ms), `applies.jsonl` (written and
   rejected entries per job), `replies.jsonl` (raw replies) and `run.json` (variant, model, step timings, metrics).
   The summary is also written to `research/results/runs/<runId>.json`. That folder is committed; the stores are not.
4. `report` aggregates all runs into `research/results/summary.{md,csv,json}`.

A failed or unreadable reply is retried up to 3 times. After that the job is submitted empty, so the gap shows in the
log and nothing is repaired.

## Scripts

| name | baseline | gold |
|---|---|---|
| `power-rangers` | `_local_state/p4d/baseline_pr` (460 time points, 1,185 nodes, 105 characters) | `research/gold/power-rangers.json` |
| `julie` | `_local_state/p4d/baseline_julie` (935 time points) | none (graph metrics only) |

## Variants

Variants live in `research/variants.mjs`. Extra ones can go in `research/variants.local.json` without a code change.
A variant is a list of steps:

| step | what it is |
|---|---|
| `sweep` | Story Atom's own loop as built: CLEANUP on a 30-time-point window, then the L5 pass on the same window, repeated to the end |
| `living` | Story Atom's own living-stage job (whole story). If it runs before the sweep, it is applied without moving the cursor. When the cursor reaches it later, it is marked complete without a second call. |
| `slice <kind>` | HORIZONTAL SLICE: every node of one kind in the whole story at once. Each node comes with up to `max` source excerpts (±`radius` time points) from where it appears, plus Story Atom's form for that kind. Optional `batch` splits the slice into name-sorted batches, each with the full roster. |
| `relationships` | Characters in batches. Each sees its wider branch: excerpts from across the story and the nodes in those time points. It writes relationships nodes and semantic facts (spoken_by, done_by, held_by, positioned_at, involves). |
| `speakers` | The source in chunks of `span` time points (default 40) with the dialogue nodes and characters there. Writes `spoken_by` facts only, through Story Atom's semantic_relation form |
| `finish` | Closes the cursor if living already ran |

Main variants:

| variant | order |
|---|---|
| `asbuilt` | current Stage 2: sweep (cleanup → L5 per window), then living |
| `charslice-v1` … `-v6`, `-v4x2`, `-v6x2`, `-v4-wide/-lean/-batch40` | the character slice alone, for fast identity-prompt iteration (1–2 calls) |
| `s1-asbuilt`, `s1-context1*`, `s1-kindline` | Stage 1 alone on the first 120 time points (scripts `*-s1`) |
| `s1-w2` … `s1-w16` | Stage 1 with Story Atom's extract window of N time points per job (prompt and forms unchanged) |
| `e2e-proposed3`, `e2e-w4-proposed3`, `e2e-asbuilt` | the whole pre-graph: Stage 1 on every time point, then a Stage 2 order |
| `slices-rel-sweep-living` | experimental (Nik): slices (characters, props, locations) → relationships → 30-point sweep → living |
| `slices-rel-living-sweep` | the same, with living before the sweep |

Prompts are in `research/prompts/`. `{{sa:cleanup.md#N}}` includes line N of Story Atom's own prompt word for word, so
"Story Atom verbatim" variants stay in sync with Story Atom.

## Metrics (per run; the report gives mean ± sd over repeats)

| metric | meaning |
|---|---|
| F1 / precision / recall (gold) | Same-identity PAIRS among the script's source character nodes, scored against the hand-checked gold. Precision = how many of the model's pairs are right. Recall = how many gold pairs it found. Nodes created in Stage 2 (a new canonical "Zak Taylor") link their members but are not scored. Group nodes and ambiguous references listed as `neutral` are not scored. |
| identities complete | gold identities whose every scored member ended up in one group (of 11) |
| groups / grouped nodes | identity groups (character → character born_from, or identity_of) and the member nodes under them |
| consistency (Jaccard) | mean pairwise overlap of the scored pair sets across repeats of the same variant (1 = identical every time) |
| floating nodes | active nodes with no born_from edge in or out |
| relationship nodes / semantic facts | `relationships` nodes, and `_semantic_relations` facts on nodes (spoken_by, done_by, ...) |
| dialogue byte-exact % | dialogue nodes whose text occurs byte-for-byte in the source. `dialogue_changed` = dialogue nodes whose text differs from Stage 1. |
| Stage 1: fragment characters | character names with a word that never occurs whole in the source (a split cue such as "OMMY") |
| Stage 1: dialogue tagged right % | dialogue lines whose text occurs in their own time points' text, each widened by one neighbour (a line can cross an edge). Checks time-point attribution when one job covers several points |
| Stage 1: dialogue chars | total characters of dialogue text captured (lines split at a time-point edge capture less) |
| speaker cues agree % | read-only heuristic for screenplays: the speaker chosen for a line against the cue line printed above it in the source (lines of 12+ characters with a cue found) |
| retired | retired nodes (13j: should stay 0) |
| locations nested / props owned | locations with a `parent`, props with an `owner` |
| tokens in/out, calls, failed calls, wall min | from cli-route usage per call; wall time per run and per step in `run.json` |

Ranking score = mean F1 − sd F1 (a steady variant beats an erratic one with the same mean), then consistency.

## Gold

`research/gold/power-rangers.json` lists who is who, read from the source text. It is only for scoring and is never shown to a
model or written to a graph. Corrections must cite source evidence and be logged in its `revisions`. After a change, every run is re-measured
(`measure`).

## Harness versions

`harness: 2` fixed the reply parser. gpt-6-luna often ends a complete reply with one stray extra `}`, and v1 threw the whole
reply away (`engine/pregraph.mjs` `parseForms` now takes the first complete JSON object; transport only). v1 runs stay
in `results/runs` marked `excluded` and are not ranked.
