# REP Multi-Agent Revival Plan — DeepSeek-Era Richness with Production-Grade JSON

Status: PROPOSED (2026-07-06)
Owner branch: `claude/rep-multiagent-deepseek-plan-vry5j7`
Companion docs: `docs/AGENT_READ_HERE_FIRST/REP_COORDINATION_PROTOCOL.md`,
`docs/PRODUCTION_READINESS.md`, `agent_prompts/README.md`,
`docs/PROMPT_PIPELINE_REFINEMENT_2026-07-01.md`

---

## 1. Purpose and north star

Bring back the specialized multi-agent approach from the
`screenwire-backend-baseline` era (the "Morpheus Swarm") across the whole
pipeline, running on a lightweight model (DeepSeek v4 flash) for rich story
making, frame selection, and shot selection — while making the JSON contract
between agents production-grade: every agent output is either (a) schema-guided
JSON with anchors that let us detect, instruct, and mechanically repair
malformed output, or (b) a demanded plain string bound to a known call id that
Python places into JSON mechanically, so the model never owns the envelope.

The one-line thesis: **the baseline got richness from specialization and
reliability from never trusting the model with structure. The current repo got
cost efficiency from consolidation and lost both the specialization and part of
the reliability story under DeepSeek. We recombine them.**

What "done" looks like:

- Every pipeline stage that authors creative content runs as a population of
  small, specialized REP agents (decisions + sensitivities + consensus), not a
  single consolidated writer.
- DeepSeek v4 is the default text-agent provider with a measured JSON-validity
  rate ≥ 99.5% after the repair ladder, and 100% schema-valid artifacts after
  the marshal pass (hard gate — a phase never advances on malformed JSON).
- Vision steps (frame QC, frame director, prompt refiner) route to a
  vision-capable provider per task, not per deployment.
- Local runs emit a `run_report.json` with per-agent JSON-validity, repair, and
  richness metrics; CI and production emit the same shape via telemetry.

---

## 2. Archaeology: what we had vs. what we have

### 2.1 The baseline Morpheus Swarm (screenwire-backend-baseline / ScreenWire-AI)

The lineage spans two ancestor repos, and both inform this plan:

- **`screenwire-backend-baseline`** holds the swarm-era prompt corpus (the
  five specialists below, verifiers, craft references) driven as Claude-CLI
  subprocesses.
- **`ScreenWire-AI`** (github.com/houseepoch/ScreenWire-AI, `master`) is the
  direct ancestor of morpheuse-wire: it moved the same swarm onto Grok API
  agents via `llm/xai_client.py`, and it already had the machinery this plan
  proposes to restore — a `task_hint`-aware `resolve_model_alias`
  (stage-1 tasks → `grok-4.20-reasoning`, coordinator → the multi-agent
  model, everything else → `grok-4-1-fast-reasoning`; legacy `haiku` model
  ids alias to `grok-4-1-fast-reasoning`, `llm/xai_client.py:16-88`),
  stable prompt-cache keys per agent family
  (`build_prompt_cache_key`, `_agent_cache_family`), and the per-scene
  parallel **prose workers on Grok 4.1** with locked CRITICAL-OVERRIDE
  prefixes (`run_pipeline.py:2637-2680`). §3 layer 0 is a revival and
  extension of that routing seam, not a new invention.

Five sequential/parallel specialists over a Pydantic narrative graph, plus an
upstream narrative architect and downstream verifiers:

| Baseline agent | Role | Where the richness lived |
|---|---|---|
| `creative_coordinator.md` | Narrative architect; authors prose pre-marked with `/// cast \| cam \| dlg \| dur` frame markers | Atomization rule: "one subject + one action + one context = one frame; your `///` count IS the frame count" |
| `morpheus_1_entity_seeder.md` | World/cast/location/prop seeding + relationship edges | Cardinal-direction location views, mandatory wardrobe inference, material palettes, kinship/conflict/authority edges |
| `morpheus_2_frame_parser.md` | **Frame selection**: `///` markers → FrameNodes + absolute per-cast state snapshots | 30+ enumerated cast-state fields, prose-signal → field-mutation table, emotional-arc gradients, formula tagging (F01–F18) |
| `morpheus_3_dialogue_wirer.md` | DialogueNodes, ENV tags | Verbatim rule, ENV-tag taxonomy → `env_location/distance/medium/intensity/atmosphere` |
| `morpheus_4_compositor.md` | **Shot selection**: composition, environment, background, directorial intent | formula → lens/shot/movement table (F04 → close_up/85mm T1.8/subtle_drift), camera_facing ↔ world-space mapping, "why the shot exists" directing block |
| `morpheus_5_continuity_wirer.md` | Overlay merge, cross-domain edges, continuity + dialogue-coverage audit | Mandatory audit checklists; the swarm's consensus step |
| `image/composition/video_verifier.md` | Review-and-fix loops over generated media | PASS-or-fix sentinel protocol |

Coordination was file-mediated REP-before-REP: one shared cacheable context
seed prepended to all agents, parallel writers writing to **overlays** merged
additively by Agent 5, provenance + confidence on every node as the
sensitivity substrate, and per-phase quality gates with one automatic re-run.

Reliability machinery worth quoting because we are bringing all of it back:

- **Pydantic as the single arbiter**, re-validated on every load AND save
  (`store.py:51-69`), with a graph-wide `@model_validator` enforcing
  provenance, state-registry key shape, and canonical edge ids.
- **Idempotent skills with parseable stdout** (`SUCCESS:`/`ERROR:`): the agent
  reads the validator's error text and fixes its own payload — the schema error
  message *is* the repair prompt.
- **Known-slot plain-string protocol**: `frame_prompt_refiner.py` demands
  "Output ONLY the refined prompt text. No commentary, no markdown," then
  Python places it — `video_prompt["prompt"] = refined` — with a mechanical
  4096-char cap. `frame_correction.py` uses a sentinel grammar (`PASS` or
  `EDIT: <instruction>`) parsed by `startswith`. The model never emits JSON in
  these calls; structure is owned by code.
- **Quality bar prose** (`morpheus_shared.md:134-146`): "Every frame's
  environment must have specific lighting direction, not just 'well lit'…
  If the prose doesn't explicitly state lighting or atmosphere, **infer it**."
  This single block is disproportionately responsible for the old output
  richness and must be ported verbatim into the shared craft modules.

### 2.2 The current state (morpheuse-wire)

- Phases 0–7 orchestrated by `pipeline/orchestrator.py`; Phase 1 hermetic
  manifest (`pipeline/phases/phase_1_outline.py`), Phase 2 node-REP frame
  contracts (`pipeline/graph/phase2_node_rep.py`, ~8.1k lines).
- Phase 2 is a **tiered fan-out of single-shot calls with deterministic
  reconciliation**: Tier 0 spatial/set-design, Tier 1 scene stager + prose
  writer, Tier 2 a consolidated `frame_contract_writer` that emits the frame
  contract *plus all cast/prop bundles and sensitivities in one response*
  (`phase2_node_rep.py:7938-7941`). The "REP coordination wave"
  (`_run_rep_coordination_wave`, `phase2_node_rep.py:5964`) is deterministic —
  it publishes sensitivities and applies bounded repairs but never re-invokes
  the model. There is no critique/consensus loop.
- Six Stage-2 prompts sit in `agent_prompts/stage2/phase2/` marked
  "NOT LOADED — historical reference": `per_cast_bundle_writer`,
  `per_prop_bundle_writer`, `eyeline_coordinator`, `pace_shaper`,
  `prop_continuity_tracker`, `cast_state_tracker`. The standalone bundle-agent
  functions and schemas still exist uncalled
  (`phase2_node_rep.py:4476-4651`). `cast_state_tracker` has **no** live
  replacement (known wardrobe-continuity gap).
- LLM access is one client (`pipeline/llm/xai_client.py`) with a provider
  profile seam (`_ProviderProfile`, `:209-262`): xAI (`grok-latest`,
  json_schema strict, vision) vs DeepSeek (`deepseek-v4-flash`, `json_object`
  only, text-only, 16k min output floor). `resolve_model_alias`
  (`:664-681`) currently flattens every model to one default, with a TODO for
  a `task_hint -> (provider, model)` routing table.
- **Production already runs DeepSeek** (`MORPHEUSWIRE_LLM_PROVIDER=deepseek`,
  `MORPHEUSWIRE_MANIFEST_AUTHORING_FORMAT=dsl` per
  `docs/PRODUCTION_READINESS.md:80-97`) — with relaxed JSON enforcement and
  vision steps failing. So this plan is not "introduce DeepSeek"; it is
  "make the DeepSeek posture we already ship deliberate, routed, and gated."
- Existing JSON tolerance: `_parse_json_response` (`xai_client.py:26-162`)
  strips fences, walks past preambles, falls back to `json_repair`; truncation
  and empty-response errors are classified and retried once; Phase 1 doubles
  the token cap once on truncation.
- No eval harness in-repo; agent telemetry (`observability/agent_telemetry.py`)
  records every call to `morpheuswire_agent_runs`.

### 2.3 The mapping (what comes back, where it lands)

| Baseline concept | Revival target in morpheuse-wire |
|---|---|
| Morpheus Swarm 5-agent split | Phase 2 tier re-expansion: re-wire per-cast/per-prop bundle agents, add cast-state tracker, eyeline coordinator, pace shaper as LLM passes (§4) |
| Creative Coordinator `///` frame markers + atomization | Phase 1 skeleton + scene-stager prompt enrichment with frame-density rules (§5) |
| Parallel Grok 4.1 prose workers per scene | Phase 1/Tier-1 prose fan-out on DeepSeek v4 flash with per-scene locked overrides (§5.3) |
| Shared cacheable context seed | Already exists as beat-scoped ledger projections; extend to a per-wave REP context seed with stable prefix ordering for provider prompt caching (§4.4) |
| Overlay merge + Agent-5 audit | Upgrade the deterministic REP wave into a true consensus wave with an LLM adjudicator for unresolved sensitivities (§4.3) |
| Pydantic-arbiter + error-message-as-repair-prompt | The Format Marshal repair ladder (§3, layers 4–5) |
| Known-slot plain-string / sentinel protocol | New `generate_string_slot` client primitive + STRING_SLOT call registry (§3, layer 6) |
| Verifier agents (image/composition/video) | Keep frame_qc/frame_director but give them regenerate authority under a bounded loop (§4.5) |
| smoke_summary.json + key_expectations fixtures | `run_report.json` + eval harness + CI gates (§6) |

---

## 3. The JSON reliability stack for DeepSeek ("schema agents" + guidance anchors)

DeepSeek v4 flash does not enforce `json_schema`. Instead of pretending it
does, we build a **seven-layer ladder** where each layer is cheap, most
responses exit at layer 2, and nothing malformed ever reaches an artifact.
Layers 0–3 exist in some form today; layers 4–6 are new; layer 7 is the gate.

**Layer 0 — Per-task model routing.** Replace the flatten in
`resolve_model_alias` (`xai_client.py:664-681`) with an explicit table:

```python
TASK_ROUTES = {
    # task_hint            (provider,  model,               format_mode)
    "story.skeleton":      ("deepseek", "deepseek-v4-flash", "anchored_json"),
    "story.prose":         ("deepseek", "deepseek-v4-flash", "string_slot"),
    "frame.contract":      ("deepseek", "deepseek-v4-flash", "anchored_json"),
    "frame.cast_bundle":   ("deepseek", "deepseek-v4-flash", "anchored_json"),
    "shot.composition":    ("deepseek", "deepseek-v4-flash", "anchored_json"),
    "coord.adjudicator":   ("deepseek", "deepseek-v4-flash", "anchored_json"),
    "vision.frame_qc":     ("xai",      "grok-latest",       "json_schema"),
    "vision.director":     ("xai",      "grok-latest",       "json_schema"),
    "repair.marshal":      ("deepseek", "deepseek-v4-flash", "anchored_json"),
}
```

Every `generate_json`/`generate_text` call site passes a `task_hint`. Env vars
override rows, not the whole deployment — this ends the current "one env var
flips the entire pipeline to text-only" failure mode
(`docs/PRODUCTION_READINESS.md:176` names this exact seam).

**Layer 1 — Anchored envelope in every schema.** Every agent contract gains a
mandatory anchor block, and validators key on it:

```json
{
  "rep": {
    "call_id": "p2.fcw.s03.f012.r1",      // echoed verbatim from the request
    "agent_id": "frame_contract_writer",
    "contract": "frame_contract@v3",
    "confidence": 0.92
  },
  "payload": { ... the actual contract ... }
}
```

The `call_id` echo is the cheapest possible integrity check: if the model
echoes the wrong id (or none), we know it lost the thread before we even
validate the payload — reject and retry without parsing further. The
`contract` version string lets the marshal (layer 4) select the right schema
without guessing. This is the "consistent json guidance anchors in the schema"
requirement made concrete: anchors are *in the schema*, required, closed-enum
where possible, and every prompt states them in the same canonical order.

**Layer 2 — Prompt-side guidance anchors (DeepSeek `json_object` mode).**
Extend `_augment_messages_for_json_object` (`xai_client.py:565-597`) from
"inline the schema as prose" to a structured guidance block that is identical
across all agents (one shared include, `agent_prompts/shared/json_discipline.md`):

- The schema, rendered compactly with required/enum callouts.
- One minimal valid example instantiated with the *actual* call_id.
- Terminal anchor instruction: "Your reply is exactly one JSON object.
  First character `{`, last character `}`. Echo `call_id` exactly."
- Negative examples of the three DeepSeek failure shapes we observe
  (markdown fence, preamble prose, trailing commentary).

**Layer 3 — Tolerant parse + mechanical repair.** Keep
`_parse_json_response` + `json_repair` as-is, but **instrument it**: every
exit path (clean / fence-stripped / preamble-walked / json-repaired / failed)
increments a per-agent counter into telemetry. Today repair is silent; we
cannot manage what we don't measure.

**Layer 4 — The Format Marshal (the "schema agent").** New module
`pipeline/llm/format_marshal.py`. When layer 3 yields JSON that parses but
fails schema validation, we do NOT re-run the expensive creative call.
Instead a small, cheap, zero-temperature marshal call receives: the schema,
the validation error list (Pydantic's messages, truncated to first 20 — the
baseline proved error-message-as-repair-prompt works), and the offending
JSON — and returns corrected JSON under the same anchored envelope. Rules:

- The marshal may fix structure only: it must not invent creative content.
  Missing required creative fields → it fills the anchor
  `"payload.<field>": {"$unresolved": true}` and the caller decides between
  a targeted STRING_SLOT call (layer 6) or a creative retry.
- Max 2 marshal attempts, then one full creative retry, then the phase's
  quality gate blocks. Every marshal invocation is a telemetry event.

**Layer 5 — Classified retry (exists, keep).** Truncation → escalate token
cap once (`phase_1_outline.py:231`); empty → retry once
(`xai_client.py:1019-1030`); 429/5xx → breaker + jittered backoff
(`:911-949`). Unchanged, but now attributed per task_hint.

**Layer 6 — STRING_SLOT: plain string demanded to a known call id.** This is
the baseline's strongest trick, generalized. New client primitive:

```python
def generate_string_slot(call_id, instruction, *, max_chars, sentinel_grammar=None, task_hint)
```

The prompt demands: "Output ONLY the text. No JSON, no markdown, no
commentary." Python owns placement: the caller registers
`call_id -> (artifact, json_path, post=strip/cap/collapse_ws)` in a slot
registry, and the return value is placed mechanically —
`contract["payload"]["blocking_notes"] = result[:max_chars]`. Optional
sentinel grammars reproduce the PASS/`EDIT:` protocol for verifier agents.

Where STRING_SLOT applies (fields where DeepSeek's prose is *better* when it
isn't thinking about JSON):
- Phase 1 per-scene prose bodies (the old Grok 4.1 prose-worker role).
- Frame-contract long-text fields: `environment.description`,
  `directing_notes`, `background.visible_description` — authored as follow-up
  slot calls when the anchored-JSON pass returns `$unresolved` or when the
  richness score (§6.3) of the inline value is below threshold.
- Frame QC / verifier verdicts (sentinel grammar `PASS | EDIT: <instruction>`).
- Prompt refiner output (already conceptually a slot; formalize it).

A JSON-mode model writing a 60-word lighting description inside a string
literal spends attention on escaping; a string-slot call spends it on light.
That is the mechanism by which a lightweight model recovers the old richness.

**Layer 7 — Pydantic finalization + quality gates.** Adopt Pydantic models as
the single contract source for the anchored envelope + per-agent payloads
(the TODO at `xai_client.py:479-480`), mirroring the baseline's
validate-on-save discipline: artifacts are written only through a
`save_validated(artifact_model, path)` helper. Quality gates
(`pipeline/quality_gates.py`) gain JSON-integrity criteria: a phase cannot
advance if any agent output reached layer 4+ and remained unresolved.

---

## 4. Re-specializing the agent population (Phase 2 first)

### 4.1 Re-wire the retired bundle agents

The consolidation ("all bundles in one frame-contract response",
`phase2_node_rep.py:7938-7941`) traded richness for cost. Reverse it behind a
flag `MORPHEUSWIRE_REP_SPECIALISTS=full|consolidated` (default `consolidated`
until evals pass):

1. Re-load `per_cast_bundle_writer.md` and `per_prop_bundle_writer.md`; call
   the still-present `_run_per_cast_bundle` (`:4513`) and
   `_run_per_prop_bundle` (`:4609`) per entity per frame, in the existing
   asyncio fan-out. `_normalize_frame_writer_bundles` (`:4652`) becomes the
   merge point: specialist output wins per-field over the frame writer's
   inline bundle (the baseline's "richer data wins" overlay-merge semantic).
2. The frame writer's schema keeps its inline bundles as the *fallback* so
   consolidated mode remains a one-flag rollback.

Cost control: DeepSeek v4 flash per-call cost is what makes this affordable
again — the original consolidation happened under a pricier model. The eval
harness (§6) must report cost per project side-by-side so the trade is
explicit, not vibes.

### 4.2 New and restored coordinator agents

- **`cast_state_tracker`** (the acknowledged gap): an LLM pass per scene that
  walks frames in order and emits state deltas + violations
  (wardrobe/injury/held-prop continuity) as REP sensitivities. Restore the
  prompt from the retired file; its schema is a small anchored contract.
- **`eyeline_coordinator`** and **`pace_shaper`**: keep the deterministic
  passes as the always-on floor; add the LLM variant behind the same
  specialists flag to author *intent* (why an eyeline break is acceptable,
  where pacing should breathe) that the deterministic pass can't produce.
- **`prop_continuity_tracker`**: deterministic coordinator stays; LLM pass
  only adjudicates conflicts the deterministic pass flags.

### 4.3 True REP consensus wave

Upgrade `_run_rep_coordination_wave` (`:5964`): after deterministic
publication + bounded repairs, any **unresolved sensitivity cluster** (two
agents' decisions in genuine tension — e.g. set designer's floorplan vs frame
writer's blocking) goes to a single **adjudicator** LLM call
(`coord.adjudicator` route) that receives both decisions + both sensitivities
and returns a ruling under an anchored contract, applied via the existing
repair plumbing. Protocol string becomes
`"rep_coordination_wave/v2+adjudicated"` so summaries distinguish waves.
Cap: ≤ N adjudications per wave (default 8), else the gate reports.

### 4.4 Cacheable REP context seed

Reintroduce the baseline's shared-prefix discipline: each wave builds one
context seed (world_lock, rosters, scene ledger) serialized with **stable key
order and byte-identical across all calls in the wave**, always the first
system block — so provider prompt caching amortizes it across the fan-out.
The per-agent specialization arrives as an appended override block, exactly
the baseline's prepend-seed/append-override pattern (`run_pipeline.py:701-715`
in the baseline).

### 4.5 Verifier authority

`frame_qc` today is advisory (`phase_5_frames.py:515-589` emits status, never
regenerates). Restore the baseline verifier loop with bounds: on `EDIT:`
verdict (STRING_SLOT sentinel), apply the edit instruction through the
existing frame edit path, re-QC once; two failures → flag for human review in
the report. Flag: `MORPHEUSWIRE_FRAME_QC_MODE=advisory|corrective`.

---

## 5. Richness restoration (prompt corpus work)

### 5.1 Port the baseline craft modules

Create/extend `agent_prompts/shared/` from the baseline references, adapted to
current vocabulary and pinned by `tests/test_agent_prompt_schema_truthfulness.py`:

- `frame_density_rules.md` — Narrative Atomization ("story atom = one subject
  + one action + one context"), Kinetic Parsing ("A camera does not see
  punctuation; it sees VERBS"), the Anti-Compression Rule, implied-action
  extraction table, minimum densities (e.g. `ceil(dialogue_lines * 1.5)`).
  Included by the scene stager and skeleton prompts — this is the **frame
  selection** richness lever.
- `frame_formulas.md` — ONE reconciled taxonomy (the baseline shipped three
  conflicting ones: parser F01–F18, reference F01–F13, assembler F15; pick the
  reference set, extend deliberately, and enum it in the schema so formula
  tags are validated, not vibes). Included by scene stager + frame contract
  writer + compositor — the **shot selection** lever: each formula maps to
  lens/shot/movement defaults the writer must either adopt or explicitly
  override with a reason field.
- `quality_bar.md` — port the baseline block near-verbatim ("specific lighting
  direction, not 'well lit'… if the prose doesn't state atmosphere, infer
  it"). Included by every Tier-1/Tier-2 prompt.
- Merge the cast-state **mutation table** (prose signal → field mutation) and
  the camera_facing ↔ world-space table into `field_definitions.md` /
  `cinematic_grammar.md` where they don't already exist.

### 5.2 Single include mechanism

Close open item C1 from `docs/PROMPT_PIPELINE_REFINEMENT_2026-07-01.md`:
collapse `pipeline/runtime/agent_invoker.py:_expand_includes` and
`agent_prompts/__init__.py:load_system_prompt` into one loader before growing
the corpus. Two include implementations with a bigger corpus is how prompts
silently diverge.

### 5.3 Phase 1 story richness on the lightweight model

- Keep the hermetic skeleton pass (anchored JSON) — structure suits JSON.
- Move per-beat/per-scene **prose bodies to STRING_SLOT calls** at temperature
  ~0.8 on `story.prose` (the old parallel Grok 4.1 prose-worker role, now
  DeepSeek),
  each with a locked override: scene ledger excerpt + density rules + quality
  bar + "output only prose". Prose quality goes up precisely because the call
  has no JSON obligations; structure is re-attached by call_id.
- Frame waves keep anchored JSON but their long-text fields become
  slot-eligible (§3 layer 6).

---

## 6. Test reporting: local runs and production grade

### 6.1 Eval harness (new, `pipeline/evals/`)

The readiness doc's #1 ask. Seed corpus: 6–10 fixture projects (reuse
`tests/audit_seeds/ten_frame.yaml`; port 2–3 baseline fixture projects from
`tests/projects/test-*Z/` as golden references for shape, not bytes).
Runner: `python -m pipeline.evals.run --stage phase2 --provider deepseek
--specialists full --seeds all` executes real model calls (env-gated) or
recorded cassettes (default, for CI determinism).

### 6.2 `run_report.json` (the local test report, one shape everywhere)

Every orchestrated run (local, eval, production job) writes
`reports/run_report.json`, the direct descendant of the baseline's
`smoke_summary.json` + `key_expectations`:

```json
{
  "run_id": "...", "provider_routes": {"frame.contract": "deepseek/deepseek-v4-flash"},
  "json_integrity": {
    "per_agent": {"frame_contract_writer": {
      "calls": 142, "clean": 131, "fence_stripped": 6, "json_repaired": 3,
      "marshal_fixed": 2, "creative_retries": 0, "failed": 0,
      "call_id_echo_failures": 0}},
    "ladder_exit_histogram": {"L2": 131, "L3": 9, "L4": 2}
  },
  "richness": {
    "lighting_specificity_rate": 0.97,
    "directing_block_presence": 1.0,
    "avg_env_description_words": 54,
    "formula_tag_coverage": 0.99,
    "state_snapshot_field_fill": 0.93
  },
  "continuity": {"cast_state_violations": 1, "adjudications": 3, "unresolved": 0},
  "cost": {"tokens_in": 0, "tokens_out": 0, "usd_estimate": 0.0},
  "key_expectations": [
    {"check": "every frame_contract echoes its call_id", "pass": true},
    {"check": "no artifact written from ladder L4 unresolved", "pass": true},
    {"check": "every frame has camera_intent in enum", "pass": true}
  ]
}
```

Richness metrics are deterministic (regex/enum/length checks against the
schema fields the craft modules demand) plus one optional LLM-judged rubric
pass in eval mode only — never in the production path.

### 6.3 Gates

- **CI (cassette mode, no live calls):** ladder exits at L3+ must not exceed
  recorded baseline +2%; `key_expectations` all pass; prompt-corpus
  truthfulness tests pass; marshal unit tests (feed it the three canonical
  DeepSeek failure shapes + 10 mutated-schema fixtures) pass.
- **Pre-deploy (live eval, manual trigger):** side-by-side
  consolidated-vs-specialists run over the seed corpus; promote the
  specialists flag only if richness metrics improve ≥ X% with json `failed=0`
  and cost within budget. Publish the comparison via the existing
  `scripts/generate_phase_comparison_report.py` machinery.
- **Production:** `run_report.json` fields flow into
  `observability/agent_telemetry.py` events (new event names registered in
  `core/event_registry.py`); anomaly detector alarms on json-repair-rate
  spikes per task_hint (a repair-rate spike is the early signal of a provider
  model change).

### 6.4 Local developer loop

`bin/local-dev.sh` gains `bin/local-dev.sh eval` (runs the harness on
cassettes and pretty-prints `run_report.json` deltas). Port the baseline's
`train_agent.py` idea as `scripts/train_agent.py --agent frame_contract_writer
--seed ten_frame`: run ONE agent interactively against a fixture wave for
prompt iteration — the canonical way to tune a specialist without a full run.

---

## 7. Workstreams and sequencing

**M0 — Foundations (unblocks everything)**
1. Task-hint routing table in `resolve_model_alias` + `task_hint` threaded
   through all call sites (census in §2.2; ~20 sites).
2. Anchored envelope (`rep.call_id/agent_id/contract/confidence`) added to all
   live schemas + echo validation in `generate_json`.
3. Instrument `_parse_json_response` exit paths into telemetry.
4. Single include mechanism (§5.2).

**M1 — Reliability ladder**
5. `format_marshal.py` + `$unresolved` protocol + unit fixtures.
6. `generate_string_slot` + slot registry + sentinel grammars.
7. Pydantic envelope models + `save_validated` helper; extend quality gates
   with JSON-integrity criteria.

**M2 — Reporting before richness (we measure before we change output)**
8. `run_report.json` writer + eval harness skeleton + cassette recorder.
9. Baseline run recorded on current consolidated pipeline (both providers).

**M3 — Richness**
10. Craft modules ported (§5.1) + prompt truthfulness tests extended.
11. Phase 1 prose → STRING_SLOT; frame-wave long-text slot eligibility.
12. Re-wire per-cast/per-prop specialists behind flag; cast_state_tracker new.

**M4 — Coordination + verifiers**
13. Adjudicated REP wave (§4.3) + cacheable context seed (§4.4).
14. Corrective frame QC loop behind flag (§4.5).

**M5 — Promotion**
15. Side-by-side eval, flag promotion, production telemetry dashboards,
    update `docs/PRODUCTION_READINESS.md` (closes its #1 and #4 findings).

Each milestone is independently shippable; M0–M2 change zero creative output
and are pure de-risking. M3+ are flag-gated with one-flag rollback.

---

## 8. Risks and honest trade-offs

- **Cost regression** is the reason consolidation happened. Mitigation:
  DeepSeek routing for all text specialists, cacheable wave seeds, and the
  eval harness reporting `usd_estimate` per project before flag promotion.
- **Latency**: specialists add calls but ride the existing asyncio fan-out;
  barrier rounds in `_run_frame_authoring_rounds` bound wall-clock. Track
  wall-clock per phase in `run_report.json`.
- **Marshal hallucination**: bounded by "structure only, `$unresolved` for
  content" + zero temperature + unit fixtures asserting it never adds
  creative fields.
- **DeepSeek model drift**: the repair-rate alarm per task_hint (§6.3) is the
  tripwire; routing table makes per-task fallback to xAI a one-row change.
- **J-cut/L-cut dialogue spans are OUT OF SCOPE.** The ancestor graph schema
  let a dialogue line span multiple visual frames (audio leading or trailing
  the cut). The current video generation path cannot honor that, so the
  restored dialogue-wiring role binds each dialogue line to a single frame —
  no J/L-cut span fields in any revived schema or prompt.
- **Do not revive** the xAI Responses `generate_multi_agent` transport
  (`xai_client.py:1321-1333`) — intentionally retired and test-pinned closed.
  All multi-agent behavior composes from `generate_json`/`generate_string_slot`
  fan-out, which the code's own docstring endorses (`:660`). Also drop the
  dead `DEFAULT_MULTI_AGENT_MODEL`/`is_multi_agent_model` exports and the
  retired SKU rows when convenient (M0 hygiene).

---

## 9. Open questions for the owner

1. Specialist scope for launch: cast+prop bundle writers + cast_state_tracker
   first (recommended), or the full six retired prompts at once?
2. Richness-vs-cost promotion threshold: what uplift justifies what cost
   multiple? (Eval harness will produce the actual numbers.)
3. Should the adjudicator (§4.3) run on DeepSeek (cheap, consistent with the
   population) or xAI (stronger referee)? Plan defaults to DeepSeek with a
   routing-table override available.
4. STRING_SLOT prose temperature (0.8 proposed) and whether Phase 1 prose
   fan-out should be per-scene (baseline style) or per-beat (current ledger
   granularity). Plan defaults to per-scene.
