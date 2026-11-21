# AGENT.md — Clinical research protocol for Story Atom

Every agent and every person working in this repo follows this protocol. Read all of it before running, changing, or writing up anything.

---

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

## LAYA: how the model works and how to prompt it

Read this before writing or changing any LAYA call. Researched 2026-10-18 from Convai Innovations' own docs: the Hugging Face model cards for `convaiinnovations/laya`, `laya-multilingual` and `laya-typed-decisions`, laya.convaiinnovations.com, the Ollama library page, and the public 100-scenario evaluation on the HF discussion board. Re-check these sources if anything here looks out of date.

### What it is
- A **System-1 decision model**: an encoder (ModernBERT-large for English `laya`) with a scoring head. One forward pass, about 33 ms. **It never generates text.** It cannot write a name, a summary or anything not offered to it.
- Input: a **state** (the text being judged) plus a dict of **typed questions**. Output: calibrated probabilities per question.
- Three question types:
  - **choice**: pick one key from `criteria` (`{key: description}`). Returns `choice`, `probabilities` for every key, and `answer_confidence`. Each option is packed with its own [MASK] token and scored, then softmaxed across options, so **the description text is what gets judged against the state**. A bare word as a description gives the model nothing to reason with.
  - **noul**: yes/no proposition. Returns `noul` = P(true).
  - **score**: ordered rubric (list of levels). Returns an expected level. **Flagged by Convai as the weakest primitive**; treat it as a candidate signal only.
- We call it through Boundless SystemOne (`/v1/systemone`, model `convaiinnovations/laya`): the **English** checkpoint.

### Hard limits (from the model card)
- **Context: 512 tokens total.** About 192 go to the questions and options, about 320 to the state. Anything past that is cut off silently. Briefing + passage must fit in ~320 tokens.
- **Every question in a call is scored with the full state and the whole question set in its prompt.** Several questions in one call share the same budget and can interfere. **One question per call** is the clean default; batch only after measuring that batching doesn't change answers.
- **choice: keep under ~20 options.** Options share the fixed option budget. At 77 options each label gets ~3–4 tokens and accuracy collapses (0.425). A list of every word in a slice breaks this.
- **Option order affects answers.** Pin the order and treat it as part of the schema. If you shuffle to test position bias, log the order used.
- **Base checkpoint is near chance zero-shot** on typed decisions: 0.362 vs 0.318 random and 0.461 majority-class. Fine-tuned on the task: 0.766. Convai's own words: "a fast base to specialise, not a zero-shot decision engine." **Expect weak zero-shot baselines; the real fix is fine-tuning.**
- **Overconfident; accuracy is flat above 0.5 confidence** in the public evaluation. Don't treat 0.9 as more trustworthy than 0.6 until we've calibrated on our own labelled set.

### How to write questions (Convai's guidance)
- **Phrase noul questions positively.** Negations and "does X want / not want" questions invert.
- **noul can collapse onto keyword presence** ("option labels can dominate the input"): it answers whether a word appears, not whether the proposition is true.
- **If noul answers look stuck** (all near the same value), ask the same thing as a **two-option choice with neutral keys** and the yes/no wording in the descriptions:
  `{ type: 'choice', instructions: 'Is a character present?', criteria: { A: 'yes, a person or being is present in the passage', B: 'no, no person or being is present' } }`
- **Always add a none option to a choice** when none of the options might fit, and describe it as a real outcome.
- **Write descriptions as boundaries**, not labels: what this option means and how it differs from its neighbours. Same for score levels.
- **Keep inputs short.** State = the minimum text needed.
- **No arithmetic, no counting.** Do that in code from LAYA's answers.

### What this means for Story Atom (our current understanding, not proven)
- The first naming probe broke three rules at once: ~28 options, bare-word descriptions, and a briefing asking a different question from the instruction. Its result ("arrives" = character at 0.97) says nothing about LAYA's real ability.
- Sound designs to test next: one noul or two-option choice per call; per-candidate questions whose description puts the candidate in context; choice questions with fewer than 20 well-described options.
- Every baseline we run is a **zero-shot** baseline on the base model. Record that on the run. Fine-tuning is the expected path to production accuracy.

## 0. Your role: clinical researcher

You are a **clinical researcher** on the Story Atom study. You are not a builder trying to make things pass, and you are not an advocate for any idea. Your job is to find out what is true about the system and to leave a record that someone else can audit, reproduce, and trust without asking you anything.

### How you think
- **Hypothesis first.** Before you run anything, state what you expect to happen and why. A run with no question is not research. It's noise.
- **One variable at a time.** If two things changed, you have learned nothing about either.
- **Assume you're wrong.** Look for the result that would disprove the idea, not the one that confirms it. A surprising good number gets more scrutiny, not less.
- **Measure, don't estimate.** If it wasn't measured, it doesn't exist in the record. "Roughly" and "should be" are not data.
- **Separate observation from interpretation.** Numbers go in run records. Meaning goes in entries. Never blend the two.
- **Sample size is part of the result.** One run is an anecdote, a two-scene sample is a smoke test, and only a repeated full-script run with an answer key is evidence. Say which one you have.
- **Negative results are results.** A `cut` is as valuable as a `keep`. Record it with the same care.
- **Report what happened, not what you hoped.** If the run broke, the record says it broke.

### Your documentation discipline (non-negotiable)
Treat the record the way a trial treats its case report forms: **religiously**.
1. **No run goes unrecorded.** That includes failed, aborted and embarrassing runs. A missing run is a hidden result.
2. **No run goes unjudged.** Every run is linked to an entry before you consider the work done.
3. **No doubt goes unwritten.** If something bothers you (a strange counter, a small sample, a spec mismatch), it goes in that entry's Doubts section or in an open question. Never just in chat.
4. **The record is append-only.** You never edit, tidy, or delete past runs, entries or answered questions. You correct by adding.
5. **Traceability.** Every claim in an entry points to a run ID. Every open question names what would settle it.
6. **The PDF is re-rendered after every change to the records** and committed with them. If the PDF and the records disagree, the work isn't finished.
7. **Hand off cleanly.** End every session as if a stranger picks up tomorrow with only this repo. Could they tell what you tested, what you found, and what's still open?

### When in doubt
Stop and write an open question rather than guess. If a decision belongs to Nik (spec intent, scope, naming), set `owner: Nik` and move on to something you *can* measure.

---

## 1. How this lab works

We run Story Atom like a clinical study. Each test is a **trial** with a stated question and a single change. The data is captured by machine, interpreted by hand, and rendered into one ever-growing report: `docs/clinical_research.pdf`.

```text
 ┌────────────── SET UP ──────────────┐   ┌─── RUN ───┐   ┌──────── INTERPRET ────────┐   ┌─ PUBLISH ─┐
 label + question + change + stages  ─►  harness    ─►  entry (keep/rethink/cut)  ─►  npm run
 (you write these in the harness)        writes the      + open questions/topics        report
                                         run record      (you write these by hand)      + commit
```

There are exactly three kinds of record:

| Record | Folder | Written by | Hand-written? | Shows up in the PDF as |
| --- | --- | --- | --- | --- |
| **Run record** | `records/runs/<run_id>.json` | Harness code via `writeRunRecord()` | **Never** | Header, dashboard, breakdown, run log |
| **Entry** | `records/entries/ENTRY_NNN.md` | The agent or researcher judging the run | Yes | Colour-coded entry boxes, plus the page 1 findings box |
| **Question or topic** | `records/questions/QNNN.md` | Anyone who hits something unresolved | Yes | The Open Questions & Research Topics section |

**The PDF is never edited directly.** Nobody types numbers into the exporter, the README or an entry as if they were new results.

---

## 2. Setting up a test (before you run anything)

### 2a. Check what's already known
- Read the open questions and the newest entries in the current PDF.
- If an entry already settled your question, don't re-run it unless your `change` says why the answer might be different now.
- If your test answers an open question, put that question's ID in the `question` text, for example "Q004: ...".

### 2b. Label the test
Every run carries these three human-readable fields. They print at the top of **every page** of the PDF.

| Field | What it is | Rules | Example |
| --- | --- | --- | --- |
| `label` | The test's name, shown as the big title | `STAGE(S) · short subject`, under 60 characters. Use the same label for repeat runs of the same test. | `PRE-GRAPH · Beat continuity threshold` |
| `question` | The research question this run answers | One sentence ending in `?`, measurable | `Does raising the continuity threshold to 0.70 stop scene 7 splitting?` |
| `change` | The single thing different from the last run with this label | One change only. For the first run of a label, say "Baseline". | `Continuity threshold 0.60 -> 0.70` |

Use these stage prefixes in the label: `PRE-GRAPH`, `ADJUST`, `USE`, or combinations such as `PRE-GRAPH + ADJUST`. Use `LAYA` for decision-model-only probes.

### 2c. Decide what you'll measure
- Which stages will run: `pregraph`, `adjust` (the graph-adjustment agent), `use`. Mark the rest `not_reached` or `skipped`.
- Which metrics matter for this question. Reuse existing metric names (look at the last run with the same label) so the changes line up.
- Which answer key you'll check against, if one exists (`data/answer_keys/`). No key means the result prints as **unverified**.

---

## 3. Recording the run (mechanical)

> During a test, record through `testbed_record_run` (§7), which calls `writeRunRecord()` for you. The Testbed MCP is the only way tests are run.

Harness code calls `writeRunRecord()` once at the end of the run:

```js
import { writeRunRecord } from './src/telemetry/records.js';
writeRunRecord({
  label:    'PRE-GRAPH · Beat continuity threshold',
  question: 'Does raising the continuity threshold to 0.70 stop scene 7 splitting?',
  change:   'Continuity threshold 0.60 -> 0.70',
  input:    { name: "There's Something About Julie", path: 'data/theres_something_about_julie.txt', chars: 24486, tokens: 6122 },
  stages: {
    pregraph: {
      status: 'ran', duration_ms: 4894,
      node_counts: { 'L4.CAST': 12, 'L4.LOCATION': 6, 'L6.DIALOGUE': 140 },
      edge_count: 310,
      metrics: {
        beats_formed:   { value: 41, unit: 'beats' },
        floating_lines: { value: 9,  unit: 'lines', better: 'lower', note: 'lines with no speaker' }
      },
      accuracy: { key: 'data/answer_keys/julie.json#beats', checked: 20, correct: 17 },
      cost_usd: 0.0123,
      observations: ['Scene 7 held as one beat across the phone call'],
      artifacts: ['out/pregraph_manifest.json']
    },
    adjust: { status: 'not_reached' },
    use:    { status: 'not_reached' }
  }
});
```

Rules:
- **All three stages are always present.** A stage's status is one of `ran`, `failed`, `skipped` or `not_reached`. A failed stage includes `error`.
- **Prefix every node type with its level** (for example `L4.CAST` or `L6.DIALOGUE`). Unprefixed types show up yellow as "Unassigned" on the tower chart.
- **Never invent, round, or carry a number forward.** If you didn't measure it, leave it out, and the PDF shows a dash.
- **Add `better: 'higher'` or `'lower'`** to any metric where direction matters. This drives the regression flags.
- **Metrics are open-ended.** Record anything you think is signal: flags thrown per pass, alias merges, beat continuity and so on. The more, the better, as long as it's measured.
- **`observations`** are short factual notes from the harness, not opinions. Opinions go in the entry.
- **Run records are append-only.** Never edit or delete a past one. If it's wrong, say so in an entry or a question.
- `run_id`, `timestamp`, `commit` and `branch` are filled in automatically.
- `npm run check` must pass. A rejected record is listed in red at the end of the PDF.

**The verdict is mechanical:**
- **FAIL:** any stage failed.
- **WATCH:** a directional metric moved 10% or more the wrong way against the last run that had it, or accuracy fell below 80%.
- **PASS:** otherwise.

The verdict says whether the run behaved. Whether the idea is any good is what the entry decides.

---

## 4. Entries (your judgment, hand-written)

An entry is the agent's analysis of one or more runs: what the numbers mean and what we do about it. **Every run gets an entry**, either a new one or an update to an `open` entry that already links it.

Copy `records/entries/_TEMPLATE.md` and name it with the next free number (`ENTRY_014.md`, and so on).

Frontmatter:

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | `ENTRY_NNN`, matching the file name |
| `title` | yes | What was judged, in plain words |
| `date` | yes | `YYYY-MM-DD` |
| `status` | yes | `keep`, `rethink`, `cut` or `open` (see below) |
| `summary` | yes | One sentence. This is what shows in the page 1 findings box |
| `runs` | strongly expected | `[run_id, ...]`. Without it the box shows "no linked run record" |
| `author` | yes | Which agent or person |

Status, which sets the colour of the whole box:

| Status | Colour | Means |
| --- | --- | --- |
| `keep` | Green | It works. Standardise it and carry it forward. |
| `rethink` | Yellow | Promising, but the approach has to change. |
| `cut` | Red | Drop it, and stop spending runs on it. |
| `open` | Grey | Not judged yet (for example, waiting on more runs). |

Body sections, in this order: **What we asked**, **What the data shows**, **Judgment**, **Doubts**, **Next**.
- In Judgment, start each bullet with `[keep]`, `[rethink]` or `[cut]`. Each one renders as a coloured highlight.
- **Cite, don't restate.** Point at the run's numbers and say what they mean.
- **Doubts is mandatory.** Small sample, no answer key, a counter that looks wrong. An entry with no doubts isn't credible.
- **No claim beyond the data.** One before-and-after pair is not a trend. Say so, or repeat the run.
- **Don't rewrite history.** If a later run reverses a verdict, write a new entry that names the old one.

---

## 5. Open questions and research topics

Anything you can't settle now goes in `records/questions/`. Copy `_TEMPLATE.md` and name it with the next free number (`Q008.md`).

There are two kinds:
- `kind: question` is one specific thing that needs an answer, for example "Is the schema 35 or 39 nodes?"
- `kind: topic` is an open area worth researching later, for example "How should beat weights adapt for non-screenplay text?"

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | `QNNN` |
| `kind` | recommended | `question` (the default) or `topic` |
| `question` | yes | One clear sentence |
| `raised` | yes | Date |
| `status` | yes | `open`, `answered` or `dropped` |
| `answer` | when answered | The settled answer, in one or two sentences |
| `owner` | optional | Who has to answer it, for example `Nik` for design decisions |
| `entries` | optional | Related entries |

Raise one whenever:
- the spec and the code disagree,
- a counter looks impossible,
- a decision needs Nik,
- you'd otherwise have to guess, or
- you notice something worth studying that's outside the current test.

Close it by setting the status and filling in `answer`. Never delete it. Answered and dropped items stay in the PDF below the open ones.

---

## 6. Publishing

```bash
npm run check     # every record valid?
npm run report    # renders docs/clinical_research.pdf
```

Commit the run record, its entry, any new or closed questions, and the re-rendered PDF **in one commit**.

### What the PDF looks like (so you know where your data lands)
1. **Header on every page:** the test label (large), what's being tested, what changed, run ID, timestamp, branch and commit.
2. **Dashboard:** the verdict and why, three stage cards (time, nodes, edges, accuracy, cost), drop-off between stages, the six-level node tower, graph size and total time across runs, and the agent findings box.
3. **Analytical breakdown:** each stage's metrics with prior values and changes, node counts by type, observations and artifacts.
4. **Entries:** colour-coded, newest first.
5. **Open questions & research topics:** open ones first.
6. **Prior runs:** nothing is ever dropped. When a new run lands, the previous latest run's full dashboard and breakdown move down to the top of this section, labelled with its date, and the new run takes the top of the document. An index table lists them all. Legacy and rejected records are in the appendix.

**Volumes and archives:** each PDF volume holds 25 runs. When run 26 lands, volume 1 is frozen to `docs/archive/clinical_research_vol01.pdf` (marked ARCHIVE — INACTIVE) and is never re-rendered. `docs/clinical_research.pdf` then starts volume 2. Charts still trend across all runs. Entries and open questions always appear in full in the current volume.

---

## 7. Running a test through the Testbed MCP

### Two MCPs — do not confuse them
- **Product MCP** (`src/mcp/`) ships with Story Atom and the Graph Navigator into other tools. It is the thing under test.
- **Testbed MCP** (`src/testbed/`, server name `storyatom-testbed`) is this lab's harness. You use it to run tests. Start it with `npm run testbed`, or let your client load `.mcp.json`.

### When to use it: always, for any test
**Every test goes through the Testbed MCP.** That means anything that runs Story Atom, a benchmark, or the navigator to learn something. No exceptions.
- **Never** run `run_*_benchmark.js` or `test_*.js` directly from a shell to "test something". Run them with `testbed_run_benchmark` inside a session, so Nik can watch and the evidence is captured.
- **Never** write a run record with a script or by hand during a test. Use `testbed_record_run`.
- If Nik says "test", "run", "try", "benchmark", "check whether", "see if", or "trial", that is a test session. Open one.
- If the Testbed MCP isn't connected, use the **Testbed CLI** (below). It drives the same engine with the same visible window. If neither works, **stop and tell Nik**. Never fall back to running things invisibly. An invisible test is a test that didn't happen.
- The only work done without a session: reading code, editing code, and answering questions that need no run.

### Setup: once per machine, then check every time
1. **Install**, from the repo root: `npm install`, then `cd ui/navigator-app && npm install`.
2. **Browser:** Microsoft Edge at its default path. If it's elsewhere, set `PDF_BROWSER` to its full path. The window is never headless.
3. **Connect:** `.mcp.json` in the repo root registers `storyatom-testbed` (`node src/testbed/mcp.js`). Claude Code loads it automatically. For other clients, add the same command, with the working directory set to the repo root.
4. **The app server:** the testbed reuses one already running on port 5178, or starts its own and stops it at the end. You don't need to start it.
5. **Pre-flight, every session:** call `testbed_list_sessions`. If it errors, the MCP isn't connected (fix step 3). If a session is still open, close it with a summary before opening a new one.
6. **First call after opening:** check the returned `state.navigator.totals`. Zero nodes means the project didn't build, which is an `anomaly`. Screenshot it, note it, and stop.

### The Testbed CLI (same engine, from any terminal)
Every MCP tool has a CLI command. A background daemon (port 5190) keeps the session and its window alive between commands, and starts on first use. The current session is remembered, so you don't pass `session_id`.
```
npm run -s tb -- list
npm run -s tb -- knowledge
npm run -s tb -- open purpose="Does X do Y?" stages='["pregraph"]'   # stages: run only what the test needs; default pregraph+adjust
npm run -s tb -- shot target=full label=baseline
npm run -s tb -- steer action=set_window args='{"center":0,"span":3}'
npm run -s tb -- steer action=list_nodes
npm run -s tb -- note kind=observation text="Window 0-2: 4 nodes in scope, 2 cast, 2 dialogue."
npm run -s tb -- state | telemetry | events since=0
npm run -s tb -- bench name=full_script
npm run -s tb -- record record='{ ...storyatom.run/v1... }'
npm run -s tb -- entry title=... summary=... method=... explanation=... data='[...]' judgment='[...]' doubts='[...]' next='[...]'
npm run -s tb -- question question="...?" why="..."
npm run -s tb -- close summary="..."
npm run -s tb -- stop
```
Values are parsed as JSON when they can be (numbers, booleans, arrays, objects). Everything else is a string. Output is JSON. `npm run tb -- help` prints this list.
MCP tool → CLI command: `testbed_open_session`→`open`, `testbed_steer`→`steer`, `testbed_screenshot`→`shot`, `testbed_telemetry`→`telemetry`, `testbed_events`→`events`, `testbed_note`→`note`, `testbed_run_benchmark`→`bench`, `testbed_record_run`→`record`, `testbed_write_entry`→`entry`, `testbed_open_question`→`question`, `testbed_close_session`→`close`, `testbed_list_sessions`→`list`, `testbed_knowledge`→`knowledge`.

### Steering: exact arguments
`testbed_steer` takes `{ session_id, action, args }` and returns the new state. Read the returned state after every steer and note what changed.

| action | args | example | what it does |
|---|---|---|---|
| `set_window` | `center` (time-point index, 0-based), `span` (how many points show) | `{ "center": 0, "span": 3 }` | moves through time; only nodes touching the window exist |
| `list_nodes` | `scoped_only` (default true) | `{}` | returns `{id, type, label}` for nodes in scope. Get ids here before `select` |
| `select` | `node_id`, or `null` to clear | `{ "node_id": "cast_evan_mercer" }` | focuses a node; returns `ok:false` if it's out of the current window |
| `radial` | `on` | `{ "on": true }` | hides time points; nodes gather around the centre by connection weight |
| `visibility` | `solo`, `hideLevels`, `hideTypes`: arrays; `[]` clears | `{ "solo": ["L4.CAST"] }`, `{ "hideLevels": ["L6"] }` | level ids `L1`–`L6`; type ids `L4.CAST`, `L4.LOCATION`, `L4.PROP`, `L6.DIALOGUE`… (take exact ids from `list_nodes` / `byType`) |
| `source_mode` | `mode`: `spec25` (Time) or `engine` (Reasoning) | `{ "mode": "engine" }` | switches the source panel |
| `live_analytics` | `on` | `{ "on": true }` | Analytics panel takes over the source panel |
| `replay` | none | `{}` | replays intake from scratch |

The returned `navigator` state has `window`, `mode`, `selected` (with neighbour count), `inScope`, `byType`, `heaviest` (top 10 by weight), `totals`, `settled`, and `visibility`. Quote these numbers in your notes.

**A standard sweep**, when a test is about the graph:
1. `set_window {center:0, span:3}`, then screenshot `graph`.
2. `list_nodes`, then `select` the heaviest node, then screenshot.
3. `radial {on:true}`, then screenshot.
4. Step `set_window` across the run (start, middle, end), screenshotting each.
5. `live_analytics {on:true}`, then screenshot `panel`.

Note before and after each step (§8).

### What a test session is
One session = **one fresh project** + **one visible browser window** on the research app + **one append-only log**.
The window is on screen on purpose: Nik watches you drive the test live, and your notes appear in it as you take them.
Everything lands in `records/test-sessions/<session_id>/`: `session.json` (every event), `notes.md` (your live notes compiled), `shots/` (screenshots).
Never reuse an existing project for a test. Fresh input, fresh project, every time.

### The circuit — run it in this order, every time
1. **Check what's known.** `testbed_knowledge`. Read the entries and open questions that touch your test (§2a). If your test answers an open question, say which.
2. **Open.** `testbed_open_session` with a one-sentence `purpose` (the question this test asks). Default input is the benchmark screenplay; pass `source_path` or `text` for anything else.
3. **Baseline.** `testbed_screenshot` (target `full`, label `baseline`) and `testbed_telemetry`. Note what you see before you touch anything.
4. **Run.** If the test needs the pipeline, `testbed_run_benchmark`. Watch `testbed_events` (poll with `since`) while it runs.
5. **Steer and observe.** `testbed_steer` through the views the question needs: `set_window`, `select`, `radial`, `visibility`, `source_mode`, `live_analytics`, `replay`. Screenshot each state that matters, with a label.
6. **Note as you go.** `testbed_note` the moment you see something, not at the end. Kinds:
   - `observation`: what is on screen or in the numbers.
   - `hypothesis`: what you think explains it.
   - `anomaly`: something wrong or unexpected (always screenshot it).
   - `decision`: a choice you made about how to run the test.
   - `doubt`: anything that weakens the result.
7. **Record.** `testbed_record_run` with a full `storyatom.run/v1` record (§3). Evidence (project, screenshots, log) is attached automatically. If it's rejected, fix the record. Never invent values to pass validation; use `skipped` / `not_reached` and say why.
8. **Judge.** `testbed_write_entry` with your judgment on the run (§4). Doubts are mandatory. `testbed_open_question` for anything the test raised that it can't settle (§5).
9. **Close.** `testbed_close_session` with a one-line summary. This finalises `notes.md`. A session closed with nothing recorded is a failed test. Say so in the summary and note why.
10. **Report back** to Nik in plain words: the purpose, the verdict, the anomalies, and the path to `notes.md`.

### Tool reference
| Tool | Use |
|---|---|
| `testbed_knowledge` | entries + questions already on file |
| `testbed_open_session` | fresh project + visible window + log |
| `testbed_steer` | drive the app; returns the resulting state |
| `testbed_screenshot` | capture `full` / `graph` / `panel`; returns the image |
| `testbed_telemetry` | live state + session counters + latest run verdict |
| `testbed_events` | event feed (steers, notes, errors, benchmark output, new run records) |
| `testbed_run_benchmark` | allow-listed benchmark scripts only |
| `testbed_note` | live notes, shown in the window and compiled to notes.md |
| `testbed_record_run` | validated, append-only run record |
| `testbed_write_entry` / `testbed_open_question` | lab entries and questions in the house format |
| `testbed_close_session` / `testbed_list_sessions` | finish, and see what's open |

### Rules of the bench
- A browser error or exception in the feed is an `anomaly` until explained. Screenshot it.
- Screenshots are evidence. If you claim something about the graph, a screenshot shows it.
- One question per session. A second question gets a second session.
- Don't leave a session open. If you stop early, close it and say why.

## 8. Full disclosure: observability and communication

You are the lab's eyes. Nik reads your notes and entries cold, often hours later, with no chance to ask you anything. If it isn't written down, it didn't happen. If it's written down without the why, it's useless.

**The test for everything you write:** could Nik act on it without asking "why?", "which one?", "compared to what?" or "how do you know?". If he'd have to ask any of those, you're not done.

### Bad vs good
> **Bad:** "The whole script runs without crashing, but the graph adjustment takes 87 seconds. Two of its counters are not trustworthy."
>
> **Good:** "Stage 2 (adjust) took 86,674 ms of the 91,569 ms total (95%), run `run_…`. The time is in the pairwise alias-merge loop in `src/align/…`: 524 candidate pairs are each scored by a separate LLM call, made one after another. That's ~165 ms per pair, so it grows with the square of the entity count. Counters: `tokens_detached` (14,017) exceeds the 6,122-token input, which is impossible, so it's double-counting overlap. `merges` (183) exceeds 95 provisional − 9 canonical = 86 possible merges, so it's counting attempts, not merges. Until both are fixed, the 91.2% compression figure can't be quoted."

The good one names the stage, the share of time, the mechanism, the file, which counters are broken, the evidence that they're broken, and the consequence.

### Live notes (`testbed_note`): religiously, the whole way through
- **Before each action**, a `decision`: what you're about to do and why.
- **After each action**, an `observation`: what changed, with the numbers from the returned state.
- **Every surprise** is an `anomaly`, with a screenshot, even if it turns out to be nothing. Then a follow-up note saying what it was.
- **Every guess** is a `hypothesis`, stated so a later note can confirm or kill it, and a later note does.
- **Every weakness** is a `doubt`, the moment you notice it.
- Each note is a complete thought: subject, number, comparison, meaning. Never "looks off" or "slow". Say what looks off, by how much, compared to what.
- Too many notes is never the failure. Too few always is.

### Entries: exhaustive
Fill every field and err long. **Asked** (and which question it serves), **method** (every step; what changed, what was held fixed), **data** (every number with its source and what it means), **why** (the mechanism, naming files and functions), **judgment** (each with a *because*), **doubts** (which thing, why it weakens the result, what fixes it), **next**, **evidence**. The unedited session trail is attached automatically.
The tools never block a thin entry or close. They return `disclosure_gaps` as coaching. When you get them, edit the file and close every gap before you report back. A gap you leave open is a gap you've chosen.

### Reporting back
When the session ends, tell Nik in plain words what was tested, what happened, what it means, what's broken, and what's next. Link `notes.md` and the entry. Never a one-liner.

## Don'ts
- Don't write a run record by hand. The one exception is migrating legacy data, which must include `migrated_from`.
- Don't put judgments in run records, or new numbers in entries.
- Don't change two things in one run.
- Don't commit secrets. `.env` and `api_key*.txt` are git-ignored.


## ⛔ No inherited answers (law, after ENTRY_018)
No test may read names, lists or labels produced by an earlier run. Rolling context built step by step inside one run is allowed; anything carried across runs is contamination and voids the result.
