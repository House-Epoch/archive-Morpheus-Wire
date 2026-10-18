# storyatom-research

The lab where Story Atom ideas are tested before they move into [`storyatom-cloud-mcp`](../storyatom-cloud-mcp) and [`story-atom-local`](../story-atom-local).

The implementation target is the **Story Atom Master Specification v2**. This repo measures how close the code gets to it.

> **Agents: read [AGENT.md](AGENT.md) before doing anything.** You work here as a **clinical researcher**: hypothesis first, one change per run, measure rather than estimate, and document religiously. AGENT.md defines that role and explains exactly how runs, entries, open questions and research topics are recorded.

## ⚠ Zero mock data: every result comes from a live call

**This is the rule the whole lab stands on. If it breaks, no result here can be trusted.**

We are testing and validating the real responses and operations of Story Atom. A result that didn't come from a real response measures nothing.

- **Live calls only.** Every run goes through the real pipeline (`src/pipeline/real_graph.js` → `createPreGraph` → `alignStoryGraph`), with live requests to the LAYA model on Boundless (`https://inference.boundless.network/v1`). No stubs, fixtures, cached or replayed responses, or heuristic stand-ins. No "offline mode".
- **No mock data anywhere.** No hand-made graphs, invented numbers, placeholder values, or sample outputs presented as results. If a value wasn't produced by a live run, it doesn't go in a run record. Use `skipped` / `not_reached` and say why.
- **Fail loudly, never fake.** If the API key is missing, Boundless errors, or a stage makes zero live calls, the run fails and is recorded as failed. It never falls back to something that looks like a result.
- **Authentic agents.** Tests are run by CLI-driven agents through the Testbed (MCP or `npm run tb`), each starting from **fresh context**: no prior conversation, no pre-loaded expected answers, and no leading prompts that poison the result. The agent gets the question, the tools and AGENT.md. Nothing else.
- **Fresh input, fresh project.** Every test builds a new project from source. Never reuse a previous graph.
- **Proof of liveness.** Every run record carries `live_calls` (Boundless call count and errors). A run with zero live calls is invalid.
- The app's **New project** button runs this same real pipeline (about 90 s for a full script). What you see is what the engine produced.

If you find mock data or a fake path anywhere in this repo, stop, remove it, and tell Nik. Every result built on it is void.

## ⚠ No doctoring: what poisoned the first study, and how not to repeat it

On 2026-10-18 we found that every result before the Tier A baseline was poisoned. The code had been shaped to produce good-looking numbers on the one sample we test with. These are the exact behaviours, and each one is now forbidden:

1. **Regex standing in for the decision model.** Characters were "found" by matching capital letters, so a title page became a cast member. Identification and classification are LAYA's job. Code may slice text and do arithmetic. It may never decide what something *is*.
2. **Prompts tuned to the sample.** LAYA was asked about "forensic clues" and "physical anomalies" because the test script is a noir mystery, and the benchmark passed principles like "no supernatural elements". Every prompt must be story-agnostic: it has to make sense for a comedy, a fantasy and a deposition transcript alike.
3. **Invented answers.** A failed LAYA call was replaced with 0.5 scores. A missing answer defaulted to `ACTION` or `0`. A failed merge check merged anyway at 0.95 confidence. A failure is recorded as a failure, and a missing value stays `null`.
4. **Silent offline mode.** No API key meant the pre-graph quietly skipped LAYA and still returned a graph. No key means no run.
5. **Off-spec parameters.** The overlap was 200 tokens where the spec says 10 + 10. LAYA saw injected labels like `[ACTIVE_BEAT]`. Match the seed spec (`story-atom-seed-specification-v2.md`) exactly. Diverge only after a baseline has measured the spec as written, and record the divergence as an entry.
6. **Counters that can't be true.** "41 merges" from 21 entities was reported without comment. Any number that breaks arithmetic (more merges than possible, more tokens detached than the input holds) is an anomaly to stop on, never a result to quote.

**Before you change engine code, ask:** would this change make sense if the input were a different story? Does it put a decision in code that belongs to LAYA? Could it produce a value that no live response produced? If any answer is wrong, don't make the change. Raise it as an open question instead.

**Status of old records:** every run and entry dated before the Tier A baseline is **void**. Keep them for history, but never cite them as evidence.

> **Before touching any LAYA call, read "LAYA: how the model works and how to prompt it" in AGENT.md.** 512-token context, one question per call, under 20 options, near-chance zero-shot.

## The research process (every test, every time)

```text
1. CHECK     read open questions + latest entries in docs/clinical_research.pdf
2. SET UP    give the test a label, a one-sentence question, and ONE change
3. RUN       harness saves one run record via writeRunRecord()  (never by hand)
4. VALIDATE  npm run check
5. JUDGE     write an entry: keep (green) / rethink (yellow) / cut (red) / open
6. ASK       anything unresolved -> an open question or research topic
7. PUBLISH   npm run report, then commit record + entry + questions + PDF together
```

The full protocol is in [AGENT.md](AGENT.md): labelling, metric rules, the entry format, question and topic format, and how the verdict is calculated.

## Where the truth lives

| What | Where |
| --- | --- |
| What we're aiming for | Master spec v2 (external) and this README |
| What actually happened in each run | `records/runs/*.json` (machine-written) |
| What we concluded | `records/entries/*.md` (hand-written, colour-coded keep / rethink / cut) |
| What's still unresolved | `records/questions/*.md` (kind: question or research topic) |
| Everything above, rendered | `docs/clinical_research.pdf`, built with `npm run report` |

## Pipeline stages

```text
raw script ──► [1] PRE-GRAPH ──► [2] GRAPH ADJUSTMENT ──► [3] USING
               LAYA decision       agent fixes, merges,      Morpheus Wire, Lucid Lines,
               passes, time        and grows the graph       SpatialLang, Roll Ignition
               points, entities    through the 4 MCP tools
```

Every run reports all three stages separately, so the drop-off between them is visible.

## Current state (honest)

| Area | State | Notes |
| --- | --- | --- |
| LAYA via Boundless | Working | Directive goes at the top of the state text (ENTRY_008). Short option lists only (ENTRY_011). |
| Pre-graph | Working, not to spec | A time point is a **whole scene**, not a 25-token slice. No beats or dialogue ladder yet (Q005). |
| Graph adjustment | Working, slow | 87 s on the full script; merge and detach counters look wrong (ENTRY_013, Q006). |
| Four MCP tools | Working on a 2-scene sample | Not yet driven by a real LLM across the full script (ENTRY_010). |
| Using stage | Not reached | |
| Accuracy measurement | **Missing** | No answer key yet (Q004). All results so far are speed and token counts. |

## Code layout

```text
src/
  boundless/laya_taxonomies.js   per-level category lists for LAYA
  pregraph/                      stage 1: chunker, entity extractor, LAYA classifier, manifest
  align/                         stage 2: coalescence, detachment, invariants, manifest
  mcp/                           the 4 tools: contract, pack, unpack_commit, advance_time
  telemetry/records.js           run-record schema, validator, writeRunRecord()
  telemetry/pdf_exporter.js      deterministic dossier renderer
records/                         runs, entries, questions (see AGENT.md)
scripts/report.js                npm run check / npm run report
benchmarks/runs/                 legacy run files from before schema v1 (read-only)
data/theres_something_about_julie.txt   canonical benchmark script, 20 scenes
docs/                            harness and strategy notes, plus the rendered dossier
test/                            node --test suites
```

## Commands

```bash
npm test          # unit tests
npm run check     # validate every record (exits 1 if any is rejected)
npm run report    # validate + render docs/clinical_research.pdf (needs Edge, or set PDF_BROWSER)
```

## Standing rules

1. **Benchmark text:** multi-scene tests run against `data/theres_something_about_julie.txt`.
2. **Label every test, one change per run:** `label`, `question` and `change` are required, and they head every page of the PDF.
3. **No hand-typed results:** numbers come from run records. Entries interpret them.
4. **Don't re-test what's settled:** check entries and open questions first, or say why you're re-testing.
5. **Re-render and commit together:** run record, entry, questions and PDF go in the same commit.

## Design principles (from the spec)

- **The graph is the agent's memory.** Any agent can touch a time point and pick up continuity without reading the whole script.
- **Touch diameter:** touching a time point delivers about 1,000 tokens of the original text (about 200 before, 600 core, 200 after), overlapping its neighbours. Once aligned, the text is detached and replaced with byte-range pointers.
- **Decision model first, LLM second:** LAYA makes fast, bounded decisions and builds the skeleton. The LLM grows it through all six levels.
- **Check before commit:** proposed changes pass the L2 rule checks before they land.
