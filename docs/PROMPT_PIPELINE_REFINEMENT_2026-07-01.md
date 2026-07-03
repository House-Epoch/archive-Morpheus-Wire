# Prompt & Pipeline Refinement Review — 2026-07-01

> **Execution status (same day):** items 0-12 of section F plus B3/B4 SHIPPED
> in commits `b10413ab` (prompt corpus truth pass), `c55c8eeb` (ledger
> projection, scene-scoped context, FCW fragment slim, Phase-2 truncation
> escalation), `0a018541` (boot-watchdog + demo VIDEO overflow). Live eval on
> the JSON path: skeleton passes all structural checks; 3/3 frames emit
> `camera_intent` + `cast_placements`. Full suite: zero new failures vs HEAD
> (and one pre-existing failure fixed). STILL OPEN: the provider flip
> completion check below, demo Frame 001 curation (owner action — re-render or
> swap via admin console), B2 (drop Phase-1 JSON floorplans), C1 (single
> include mechanism), D1/D2 (wardrobe-continuity validator, voice authoring),
> D3 (advisory events), D4 (frame-scoped Phase-5 retry), and the
> **27 pre-existing directional-engine test failures that have had dev CI red
> since `fc1d45b7`** — a separate investigation (solver behavior vs stale
> expectations).

Scope: the runtime prompt corpus (`agent_prompts/`), the inline prompt fragments in
`pipeline/`, the Phase-1 → Phase-2 authoring flow, token economics, and product
feature quality. Follow-up to `docs/PIPELINE_AUDIT_2026-06-10.md` — most of that
audit's prompt findings (P1, P4, P5, P7, P8, P11, P12) were fixed in the June 19–30
reconciliation; this review covers what that reconciliation missed, what has since
re-drifted, and where the pipeline spends tokens it doesn't need to spend.

Read this first: **the prompt corpus has three authoring layers, and only one of
them is authoritative.**

1. The `.md` files in `agent_prompts/` (what everyone edits),
2. the inline instruction fragments assembled per call in Python
   (`pipeline/graph/phase2_node_rep.py:3971-3995`, `pipeline/manifest_language.py`,
   `pipeline/phases/phase_1_outline.py:350-475`), and
3. the strict JSON schemas (`_frame_contract_schema` et al.) — the only layer the
   transport actually enforces.

The June reconciliation synced (1)↔(3) as of that date; late-June feature work
(camera rig mode, mannequin poses, restored environment/background fields) then
landed in (2) and (3) **without updating (1)**. Every finding in section A is an
instance of this.

---

## A. Contract-truth drift (fix first — these are correctness bugs in prompts)

### A1. `frame_contract_writer.md` is one architecture generation behind its schema — CRITICAL

The live schema (`phase2_node_rep.py:3411` `_frame_contract_schema`) requires
fields the system prompt never mentions, and the system prompt asserts the
opposite of what the user prompt instructs:

| Contract point | `.md` says | Live schema / runtime says |
|---|---|---|
| `background` object | example shows `{background_sound, background_music}` only; "The visible background is NOT a field you emit" (`frame_contract_writer.md:38-41, 372-375`) | **required**: `visible_description`, `background_action`, `background_sound`, `background_music`, `depth_layers` (`phase2_node_rep.py:3554-3566`); runtime user prompt: "Compose background.visible_description from this established view" (`:3894`) |
| `environment` object | example shows `lighting` + `atmosphere` only | **required**: + `materials_present[]`, `foreground_objects`, `midground_detail`, `background_depth` (`:3517-3551`) |
| `camera_intent.mode` | `"focus\|global"` (`frame_contract_writer.md:131-139`) | enum `focus\|global\|rig`, and the runtime prompt says **"PREFER rig"** with `position`/`targets`/`camera_zone`/`height_m`/`orbit_deg`/`also`/`solo`/`look_at` (`:3447-3463`, `:3978`) |
| Mannequin pose | absent | `left_arm`/`right_arm`/`left_leg`/`right_leg` enums, `torso_lean_deg`, `head_yaw_deg`, `head_pitch_deg`, `weight_on` in the cast-bundle schema (`:3766-3780`), instructed only in the runtime fragment (`:3979`) |
| Grid scale | "-1..1 normalized grid" | "-1..1 **fractions of a real-meters stage** … a conversation pair in a 6m room belongs at ±0.15-0.25, NEVER at opposite walls" (`:3974`) |

Net effect: the model gets a system prompt whose worked example would **fail
schema validation** (missing required fields), a system prompt that forbids a
field the user prompt then demands, and its most important new capabilities (rig
camera, poses) explained only in a dense single-paragraph user fragment. This is
audit-P2 re-opened in the opposite direction.

**Fix:** regenerate the `.md` Output block *from* `_frame_contract_schema()` (a
50-line script can emit the JSONC example with enum comments), move the camera
system + pose guidance from `phase2_node_rep.py:3978-3979` into the `.md` (the
runtime fragment then shrinks to per-frame data), and add a truthfulness test
that walks the schema's `required` lists and asserts each field name appears in
the assembled prompt. That test class already exists
(`tests/test_agent_prompt_schema_truthfulness.py`) — extend it.

### A2. `manifest_hermetic_frame.md` never names the room-intent fields it demands

`MANIFEST_FRAME_BATCH_SCHEMA` carries optional `camera_intent {mode: global|focus,
x, z, facing, on, ots}` and `cast_placements[] {entity_id, x, z, facing,
looking_at}` (`manifest_language.py:893-918`). The prompt's own Final Self-Check
requires "Every frame authors room intent (grid x/z + a camera intent)"
(`manifest_hermetic_frame.md:251-255`) and ~90 trailing lines describe the concept
— but the Output Shape (`:30-70`) omits both fields and **no line in the file ever
names `camera_intent`, `cast_placements`, `entity_id`, `on`, or `ots`**. The model
cannot emit fields whose key names it was never given; because they're optional in
the schema, nothing forces them either. In production (DeepSeek `json_object`
mode) there is no schema assist at all. Result: frames silently ship without room
intent and fall to the legacy screen-space path — the exact drift the trailing
sections warn against.

Also: `props[].active_state_tag` exists in the schema (`:859`) but not the prompt.

**Fix:** add both blocks to the Output Shape with the real key names, delete the
three prose restatements (see C1), and keep one 10-line "how the engine consumes
this" note.

### A3. Phase-1 prompts still carry the retired engine-authority regime

The June fix for audit-P6 unified "the engine never overrides the authored
placement" across the four Stage-2 prompts and the canonical
`shared/output_chain_discipline.md`, with a sync test — but the test's file list
(`tests/test_agent_prompt_schema_truthfulness.py:170-183`) **excludes the two
Phase-1 prompts**, and both still ship the retired wording:

- `manifest_hermetic_skeleton.md:727` — "the engine's solved values WIN over anything free-authored"
- `manifest_hermetic_frame.md:314-315` — "the engine's camera_facing + blocking WIN over any authored screen-space"

So Phase-1 and Phase-2 agents currently receive opposite conflict-resolution
rules. **Fix:** replace the copies with the canonical text and add both files to
the sync test — or better, single-source the block (C1).

### A4. `manifest_canonical_cleanup.md` whitelists a retired dialect — destructive-repair risk

The cleanup agent rewrites malformed manifest blocks using "use ONLY these"
lists. Those lists predate the current serializer:

- Embedded nodes allowed: `//:State, //:Sub_Locations, //:Principles, //:Frames`
  (`manifest_canonical_cleanup.md:34-39`) — but the serializer emits **`//:Age`,
  `//:Species`, `//:Landmark`** (`manifest_language.py:711-714, 737-747, 787-792`).
  A compliant cleanup pass is instructed to normalize age/species/landmark blocks
  away.
- Field lists omit `/:summary` (required on every entity by the skeleton
  contract), world `/:visuals`, beat `/:title` and `/:source_anchor`, sublocation
  `/:views`, and the frame-level `/:cast_active_age` line
  (`manifest_language.py:979-981`) — while still listing retired-monolith cast
  fields that no longer exist (`/:display_name, /:role, /:personality,
  /:arc_summary, /:story_summary, /:relationships`, `manifest_canonical_cleanup.md:67`).
- `cast_visible` is specified as six tags (`:109-111`); the serializer emits six
  tags **plus** the separate `cast_active_age` line — fine — but the prompt never
  says the extra line is legal.

**Fix:** regenerate the Canonical Markers / Canonical Fields sections from the
serializer's literal emit lists (they are plain tuples in
`manifest_skeleton_json_to_marker` / `manifest_frame_batch_json_to_marker`), and
add a test asserting every serializer-emitted marker/field appears in the cleanup
prompt's whitelist.

### A5. Skeleton JSON prompt demands floorplan `shape`/`size` its schema doesn't have

The inlined discipline block orders "Every set object/prop must carry its correct
rough FORM + SIZE — box|low_box|…" (`manifest_hermetic_skeleton.md:713-719`), and
the directional-method section repeats it (`:80`), but neither the prompt's JSON
example (`:219`) nor `_MANIFEST_FLOORPLAN_SCHEMA` (`manifest_language.py:214-227`)
declares `shape`/`size` on floorplan objects. Those fields belong to the Phase-2
set-designer (`set_designer_agent.md:146-164`), whose schema has them. The copied
block misdirects the skeleton agent about fields it cannot emit. Subsumed by B2
(drop Phase-1 floorplan authoring) — otherwise align schema + example.

### A6. Two numeric conventions for grid distance

`spatial_distance_agent.md:75-77` teaches normalized rules of thumb ("adjacent ≈
0.2-0.4 apart, conversational ≈ 0.5-0.8, across-the-room ≈ 1.0-1.6") that ignore
room scale, while the FCW runtime fragment teaches meters-grounded fractions
("the stage is REAL METERS wide … a conversation pair in a 6m room belongs at
±0.15-0.25", `phase2_node_rep.py:3974`). On a 16-24-unit hall
(`set_designer_agent.md:29-34`) the spatial agent's "conversational 0.5-0.8"
becomes 4-6+ meters. Two Tier-0/Tier-2 agents placing the same cast use different
distance semantics. **Fix:** one convention, stated identically in both prompts —
recommend the FCW form ("x/z are fractions of a real-meters stage; anchor to
physical distances: conversation 1-2m, across-room 4m+, then divide by the room's
grid scale").

### A7. `scene_stager.md` residue

- Input list includes `scene_staging` (`:33`) — nothing in `phase2_node_rep.py`
  provides it (grep: zero hits). Dead input the model is told to expect.
- "no two consecutive frames may share `cam_direction`; a deterministic post-pass
  … will rotate any repeat" (`:122-125`) sits against the FCW/engine which
  **derives** the final cardinal from `camera_intent` (`phase2_node_rep.py:3975`)
  and the FCW's supported `match_cut` relation. Two deterministic authorities for
  the same value; the rotate-on-repeat guarantee does not hold end-to-end. Pick
  the owner (the engine) and reword the stager's rule as "vary your seed
  cam_direction; the engine derives the final cardinal from the frame writer's
  camera."

### A8. Phase-2 has no truncation-adaptive retry

Phase-1 got the "escalate the cap once on `finish_reason=length`" fix
(`phase_1_outline.py:231-260`), but `phase2_node_rep.py` has **no**
`LLMResponseTruncatedError` handling (grep: only comment hits) and caps every node
call at `PHASE2_NODE_MAX_TOKENS=2400` (`:127-129`). The FCW schema meanwhile grew
required verbose fields (A1) + poses + sensitivities; a 3-cast/2-prop frame's JSON
plausibly exceeds 2400 output tokens → truncation → same-cap retry churn, the
exact loop the production-readiness review fixed for Phase-1. **Fix:** port
`_manifest_generate_with_escalation` to `_phase2_generate_json` (or raise the FCW
cap specifically; the tiny Tier-0/Tier-1 outputs are fine at 2400).

---

## B. Token economics — where the run actually spends

Cost anatomy per project (defaults; grok-latest):

| Stage | Calls | System prompt | Per-call context | Output cap |
|---|---|---|---|---|
| Scene map | 1 | ~97-line inline | source | 4096 |
| P1 skeleton | 1-2 | 211 ln (DSL, prod) / 731+134 ln (JSON) | charter + full source | 49152 |
| P1 frame waves | ~beats × (1 + repair share) | 357+134 ln (~4.5k tok) | **full skeleton text every call** + charter + slice | 16000 |
| P1 cleanup | 2 waves × blocks | 156 ln | issue-scoped blocks | 6000 |
| P2 spatial / stager / prose | 1 × scene each | 146-252 ln + includes | manifest.md + outline + projection (≤48k chars, `phase2_node_rep.py:1692-1731`) | 2400 |
| P2 set designer | **3 rounds** × scene (`:4616-4619`) | 221 + cinematic_grammar (302) | same context block | 2400 |
| P2 frame contract | **3 rounds × every frame** (`:4700-4712`) + vision (floorplan render, camera view, 3×3 board per round) | 629 ln + **7 includes ≈ 2,100 ln ≈ ~19k tok** | context block + ~60-line inline fragment + per-frame data | 2400 |

The FCW is the whale: a 60-frame project ≈ **180 vision calls × (~19k system +
~10-13k context + fragment + images)**. Every one of the following cuts multiplies
by ~180:

### B1. Deduplicate the FCW system prompt (~25-30% of its tokens)

`frame_contract_writer.md` explains the identical author-coordinates-engine-derives
method **four times**: "Grid-derived blocking (THE SHIFT)" (`:57-79`), "Camera +
Cast Coordinate Authoring" (`:80-110`), "Directional-engine method" (`:527-589`,
opening with an "Additive method note — do not remove the guidance above"), and
Output-chain discipline point 3 (`:613-626`). That's ~130 redundant lines (~1.2k
tokens × 180 calls ≈ 200k+ tokens/project) plus real ambiguity cost — additive
patching is how A1's contradictions survive. Collapse to ONE method section.

### B2. Stop authoring floorplans in the Phase-1 JSON skeleton

Production (DSL mode) already skips them ("Geometry (floorplans) is NOT authored
here — it is owned by the Phase-2 set-designer", `manifest_language.py:1094-1095`,
`manifest_hermetic_skeleton_dsl.md:29`), and the set-designer re-authors and
overrides via `room_intent.json` in all modes (3 rounds/scene). The JSON skeleton
prompt still carries ~100 lines of floorplan + directional-method instruction
(`manifest_hermetic_skeleton.md:69-98, 333-356, 698-731`) and pays verbose
floorplan output tokens for geometry that gets replaced. Keep SUBLOCATION
COVERAGE (the engine genuinely needs it); drop floorplan authoring + the
directional-engine/output-chain tails from the skeleton, matching the DSL
variant. Also resolves A5.

### B3. Send the frame workers a ledger, not the whole skeleton

`_request_frames_for_beat` prepends the **entire** canonicalized skeleton to every
per-beat call (`phase_1_outline.py:451-455`) — at the 49k skeleton cap this is by
far the largest Phase-1 input item, × beats × repair waves. The frame agent needs:
entity ids + one-line summaries, each cast's age/state ids with one-line state
descriptions, sublocation ids under the beat's location, prop ids + state ids, and
the target beat's own header. A deterministic ledger projection (the prompt
already *calls* it "a fixed entity ledger") cuts 50-80% of that block with no
information the frame contract actually consumes lost. Cheap to build: it's a
filter over the already-parsed beat/entity blocks.

### B4. Same idea in Phase-2: scene-scoped context

Every Phase-2 call carries `manifest.md` + `derived_outline_from_manifest.md` +
`manifest_frame_projection.md` truncated to 48k chars (`phase2_node_rep.py:1692`).
`pipeline/graph/context_packs.py` already builds scoped packs. Swapping the three
full documents for a scene-scoped pack (this scene's cast/prop/location subtree +
its frame projections) is a 5-10× context cut on 180+ calls. At minimum, drop
`manifest.md` from FCW calls — the projection + briefs already carry the ledger,
and truncation at 48k chars silently loses the manifest tail today (mid-story
projects likely already exceed it).

### B5. Prune the dead prompt corpus (maintenance + confusion, and some tokens)

Confirmed dead at runtime (code evidence via loader greps):

- `manifest_agent_prompt.md` (536 ln) — loaded by nothing; kept alive by one test
  and a parser doc-comment. Move to `docs/archive/`, repoint the test at the
  parser grammar it actually guards.
- Six `stage2/phase2/` orphans (~700 ln) — README already labels them; the two
  "absorbed" ones also have dead twins in code: `_run_per_cast_bundle`
  (`phase2_node_rep.py:4133`) and `_run_per_prop_bundle` (`:4229`) have zero call
  sites. Delete files + functions.
- `shared/voice_craft.md` (194 ln) + `shared/field_definitions.md` (516 ln) —
  never `#include`d, never loaded (only docstring/test mentions). Either wire them
  in (voice: see D2) or move to `docs/` so the prompt library contains only
  runtime prompts.
- Dead code path: `phase_1_narrative` is unreachable (`_single_manifest_mode_enabled`
  always True, `manifest_language.py:1313`), which makes the whole
  `runtime/agent_invoker.py` → `pipeline/agent/runner.py` subprocess path dead and
  leaves dangling references to a nonexistent `creative_coordinator.md`
  (`phase_1_outline.py:744, 931`). Delete or quarantine.

### B6. Right-size the craft includes per agent

- `cinematic_grammar.md` (302 ln) is included by 4 agents, but the set-designer
  places no cameras and the spatial agent emits only coordinates. Split it into
  `cinematic_core.md` (eye-line geometry, 180°, match/smash-cut — what Tier-0
  needs, ~60 ln) and the FCW-specific field craft (angle/shot tables, lighting,
  coverage rules). Tier-0 agents include only the core.
- `wardrobe_craft.md` + `physical_craft.md` are included **only** into the FCW,
  but they document field sets (`clothing[]/clothing_fabric/clothing_fit/…`,
  `identity.hair_length/…`) that the FCW schema doesn't contain — a third field
  dialect matching neither the FCW nor the Phase-1 skeleton
  (`clothing::top/bottom/…`, `head::eyes/…`). Their genuinely reusable content
  (anti-correlation, era-anchored materials, cohort envelopes) is craft the
  **skeleton/entity passes** need. Retarget: include them (field tables rewritten
  to the skeleton's field names) into `manifest_hermetic_skeleton*.md`, and leave
  the FCW a 10-line "wardrobe/physique affects posture and blocking" note.
- `writing_craft.md`'s "Ownership boundaries" section (`:116-134`) names
  FCW-only fields (`acting_cue`, `voice_quality`, `visual_flow_element`,
  `emotional_arc`) and is included into Phase-1 prompts where those fields don't
  exist — and where `emotional_arc` is a *forbidden removed field*. Make the
  section an FCW-side note, and remove the dangling "per `voice_craft`"
  references (`:56, :130`) until voice_craft is actually loaded.
- The cinematic-tag families section (`controlled_vocabularies.md:159-176`,
  A/C/D/E/R + suffixes) has no live author or consumer in the Stage-2 schemas
  (only legacy `schema_migrations.py` / `refiner.py` references). Delete or move
  to docs.

### B7. Keep the wins that already exist

Tier-filtered charter injection (`agent_prompts/__init__.py:90-117`), the
context-block truncation guard, Phase-1 truncation escalation, the local response
cache keyed on prompt content, and static-context-first user prompt ordering
(`phase2_node_rep.py:3938-3939`) are all correct — don't regress them. Worth a
follow-up check: whether xAI bills cached input for the repeated identical system
prompt + context prefix across the 180 FCW calls; if not, B4 is the mitigation.

---

## C. Structural refactors that prevent the next drift

### C1. Single-source the shared method text; unify the two include mechanisms

There are two include syntaxes with two loaders — `#include shared/x.md`
(`agent_prompts/__init__.py:30`, Stage 2) and `{{include:shared/x.md}}`
(`pipeline/reporting.expand_includes` via `manifest_language.py:88`, Phase 1) —
and the highest-drift text (`output_chain_discipline.md`, the directional-engine
method) is **inlined by copy-paste into six prompts** precisely because the
canonical file predates a working include everywhere. Consequence: a byte-equality
test across six copies (`test_agent_prompt_schema_truthfulness.py:162-184`) that
still missed the two Phase-1 files (A3).

Refactor: one loader, one syntax; turn the discipline + method text into a real
include with a one-line role parameterization (each agent file states its own
"your slice" sentence, the mechanics live once). The SHAPE point then also stops
being sent to five agents that emit no `shape`/`size` field (only the set-designer
does) — today 5 of 6 copies instruct fields outside the agent's contract.

### C2. Generate schema-derived prompt sections

Every "Output" example block in the corpus is hand-maintained and every A-finding
is a hand-maintenance failure. Add a small generator (`scripts/` or a pre-commit
step) that renders each writer schema to the JSONC example + enum lists embedded
between markers in the `.md` files. The truthfulness tests then compare generated
text, not hand-synced prose.

### C3. Unify terminology across layers

`cast_visible` (Phase-1) / `cast_bundles` (FCW) / `cast_frame_states`
(controlled_vocabularies:121) name the same concept; prop bundles carry both
`state` and `active_state_tag` with identical values (`frame_contract_writer.md:239-240`);
manifest "beats" become Stage-2 "scenes" without either corpus saying so. One
glossary paragraph in `agent_prompts/README.md` + one rename pass (or explicit
"aka" notes) removes a whole class of model confusion.

### C4. Fix `agent_prompts/README.md`

- "model-authored marker/DSL output is retired" (`:63-69`) is wrong: DSL is the
  live production path (env still forces `deepseek`+`dsl`; the code default now
  *derives* format from provider capability, `manifest_language.py:1043-1067`).
- The tree listing omits `manifest_hermetic_skeleton_dsl.md` entirely.
- Add a "prompt text also lives in code" section listing the inline fragments
  (`phase2_node_rep.py:3971-3995` FCW fragment, `:3890-3898` LOCKED-view block,
  scene-map/QC/refiner/Morpheus inline prompts) so prompt editors know the `.md`
  is not the whole story. This gap is how A1 happened.

---

## D. Coverage gaps (quality of the delivered product)

### D1. Wardrobe-state continuity is still unchecked (open since the June audit)

`active_state_tag` transitions (wet/torn/bloodied…) have no validator —
`cast_state_tracker.md` is retired with no deterministic replacement
(`agent_prompts/README.md:53-59`). Cheapest real fix: a deterministic pass over
frame contracts that flags (a) a state tag change with no motivating
action/sensitivity in between, and (b) reversion to `base` after a
damage/wet-class state without a cleanup beat. The physics_grounding axes (3, 4)
already define the rules; this is a ~150-line validator, not an LLM agent.

### D2. Voice has no authoring path — native-audio consistency risk

`voice_craft.md`'s nine per-cast voice fields have **no producer** anywhere live;
the only live voice-adjacent field is FCW's per-frame `voice_quality`, invented
frame-by-frame with no stable signature. For a product whose Phase-6 dialogue
clips carry native audio, per-cast voice consistency across clips is a visible
quality dimension left to chance. Recommend: add a compact `voice` object to the
Phase-1 cast schema (tone, pitch, accent, delivery_style, quality_prefix),
include a slimmed voice_craft in the skeleton prompt, and thread the signature
into the video/dialogue prompt assembly.

### D3. Advisory manifest issues are invisible — confirmed live

The gate demotes completeness gaps to advisory and logs to stdout only
(`manifest_language.py:2000-2041`); Supabase shows **zero** advisory-related
pipeline events (query 2026-07-01: 0 rows matching `*manifest*` events or
`*advisory*` messages in recent history). Nobody operating from the admin console
can see quality dilution. Emit one `manifest_gate_advisory` event per demoted
issue (project-scoped, info level) and add an admin-console count.

### D4. Single-frame Phase-5 failures dead-end whole projects

Live failure 2026-07-01 20:49: `frame_generation` errored with "Phase 5 final
frame generation failed for 1 frame(s); not advancing to video generation" after
attempts were exhausted; root cause was a Supabase Storage 400 on a ref-pack
upload (`frames/ref_packs/f_028/previous_1.jpg`), i.e. infrastructure, not
authoring. A single flaky upload should not strand a 36-frame project in `error`.
Recommend: (a) frame-scoped retry of only the missing frames on job retry (the
checkpoint layer already knows which composed frames exist), (b) treat mid-phase
sync failures as retryable within the run before failing the phase.

### D5. QC economics are healthy but opaque

Of the last 800 `frame_qc_status` events: **pass 292 / corrected 26 / skipped 82**
(73% pass, 6.5% corrected, 20.5% skipped; zero hard fails). The corrective-edit
loop earns its cost. Make the skip policy explicit (env/config note + event
detail) so a 20% unreviewed-frame rate is a choice, not a surprise.

---

## E. Product / frontend feature quality

Static findings (code-verified):

- **Marketing-template carcass:** the entire `apps/morpheus-studio/src/sections/`
  folder (Hero, Pricing, Services, Testimonials, Works, Blog, FAQ, Contact…) is
  imported by nothing; `config.ts:328-332` still advertises intake paths and
  pricing that don't exist in the product. Delete the folder or the copy will
  eventually leak into a route.
- **Inert account controls:** `Navigation.tsx:376-409` — "Subscription manage"
  and "Preferences" are disabled "Coming soon"; "Social handle / Watermark",
  "Billing", "Balance" render with no handlers; the Premium watermark toggle
  flips local state only. Either wire them or remove them from the menu — inert
  controls read as broken to paying users.
- **Contradictory affordance:** `IdeaContextReview.tsx:479-484` says "Reference
  image uploads … coming soon" while onboarding already accepts 14 labeled
  reference images. Align the copy (or enable the upload at the review gate —
  the backend path exists).
- **Aspirational tier copy:** the creativity-level cards
  (`OnboardingWizard.tsx:37-95`) promise per-feature controls ("Exact color
  grading per scene", "Character continuity enforced") that map to no discrete
  backend feature. Soften to describe what tiers actually change (fidelity,
  invention permissions, dialogue policy — which the charter genuinely enforces).
- **Stale comment:** `GapContextMenu.tsx:6-9` claims gap actions are stubs; they
  are fully wired in `TimelineBar.tsx:1081-1160`. Fix the comment before someone
  "finishes" a finished feature.

### Live-drive addendum (REP-Box, read-only, unauthenticated — 2026-07-01)

Target `https://app.morpheuswire.io` (prod), viewports 1440×900 / 1024×768 /
390×844. The central env library has service keys only (no app email+password),
so the authenticated studio was not assessed. Evidence: screenshots + logs under
`01-Central-Docs\morpheuse-wire\` (`screenshots\20260701-155221_*.png`,
`logs\20260701-161500_verify-summary.md`).

**BUG (serious) — boot-watchdog false positive can permanently mask a working
app.** The served `index.html` runs a single-shot check 4.5s after load
(`#root` has children AND body text non-empty); on failure it appends
`#morpheus-boot-fallback` (`position:fixed; inset:0; z-index:2147483647`,
opaque, "The studio did not finish rendering.") — and **nothing ever removes
it**. Reproduced on a cold first load: the fallback covered a fully rendered
landing page (`#root` populated, full text present) and blocked all scrolling
and clicks; a warm reload was clean. Cold first-time visitors — the entire
audience of a private-beta landing — are the population most at risk, and the
~6-9s cinematic intro (a text-light window) makes the 4.5s one-shot check
fragile by design. Fix: re-check on an interval and self-dismiss the fallback
once content appears.

**BUG (visual) — storyboard-strip VIDEO mode overflows.** The clip player
renders 1498px wide starting at x=552 in a 1440px viewport: ~60% of the video
is clipped off-screen with no horizontal scroll, and `object-fit: cover` turns
the poster into a zoomed crop. (Measured at 1440×900 only.)

**Generated-content quality (the demo is the product's proof):**

- *Coverage variety: strong.* Of six visible tour frames: medium single,
  wide two-shot, tight two-shot, wide doorway entry, close-up insert, extreme
  close-up insert — only one conventional centered medium shot. The prompt
  texts confirm the variety is authored ("camera positioned slightly low to
  emphasize authority"), i.e. the anti-"TV coverage" machinery in
  cinematic_grammar/FCW is demonstrably working in production output.
- *Identity consistency: good, one drift.* Mei and Madame Chou hold face,
  wardrobe, and hair across frames and the video reel; the cover-art Mei reads
  slightly older and gains a beauty mark (recognizable, mild drift). The
  bring-your-own-reference row (modern mirror-selfie → three era-correct
  wardrobe states, same face) is the strongest identity demonstration on the
  page.
- *Staging coherence: good.* The red chamber and the florist shop each stay
  internally consistent across frames and the reel; the cover matches both.
- *Flagship frame contradicts its own prompt.* Frame 001's displayed prompt
  stages "Madame Chou remains motionless at the right… her sharp gaze rests on
  the girl," but the render is a clean single of Mei — the second character is
  absent. On a landing page whose pitch is prompt-faithful direction, the first
  frame shown undermines the claim. Either re-render the frame or curate a
  frame whose render matches its prompt. (Mechanically this is the G2-class
  visible-cast fidelity issue from the June audit surfacing in the shop window.)
- *Story reads.* Cover tagline, per-frame prompts, and the attributed dialogue
  card communicate a legible, era-consistent story.

**Everything else:** landing performance is good when the watchdog doesn't
fire (FCP 847ms, 0 console errors, 0 a11y flags); the request-access flow is
coherent (email-first, private-beta note; `required` is JS-side only);
`/login`, `/news`, `/profile` all render the landing for anonymous users
(consistent guarding — URL not normalizing to `/` is a nit); responsive
layouts are correct at tablet/mobile. Two headless-renderer crashes during the
session point at the landing page's weight (canvas wave + auto-cycling media +
multiple videos) — likely container-memory-bound in the sandbox rather than
user-facing, but worth a memory-profile pass.

---

## F. Suggested execution order

**Quick (same-day):**
0. E — make the boot-watchdog fallback self-dismiss once `#root` has content
   (it currently masks a *working* app for cold first-time visitors), and fix
   the storyboard-strip VIDEO-mode overflow. Highest user-facing value found
   today; both are small frontend fixes. Also swap or re-render demo Frame 001
   so the flagship frame matches its displayed prompt.
1. A3 — swap retired discipline copies in the two Phase-1 prompts; extend the sync test.
2. A4 — regenerate cleanup whitelist from the serializer; add coverage test.
3. A7 — delete `scene_staging` input line; reword cam_direction ownership.
4. A6 — unify distance semantics in `spatial_distance_agent.md`.
5. C4 — README truth pass (DSL status, tree, inline-fragment index).
6. Typo/garble pass on `manifest_hermetic_skeleton.md:5-9` and
   `manifest_hermetic_frame.md:5-7, 22, 229` (the two worst-written passages in
   the corpus are the first thing both Phase-1 agents read; the frame prompt's
   atmospheric-sound sentence at `:229` is unparseable).

**Medium (1-2 days):**
7. A1/C2 — schema-derived Output blocks for FCW (+ move rig/pose guidance into the `.md`); extend truthfulness tests to walk `required` lists.
8. A2 — room-intent fields into the Phase-1 frame Output Shape; delete restatements.
9. A8 — port truncation escalation to Phase-2.
10. B1 — collapse FCW's four method sections into one.
11. B5 — dead-corpus and dead-code deletion.
12. D3 — advisory events + console surfacing.

**Larger (scoped projects):**
13. B3 — Phase-1 ledger projection for frame waves.
14. B4 — scene-scoped context packs for Phase-2 calls.
15. B2 — retire Phase-1 JSON floorplan authoring.
16. C1 — one include mechanism; parameterized shared method include.
17. D1 — wardrobe-state continuity validator.
18. D2 — per-cast voice signature authoring.
19. D4 — frame-scoped Phase-5 retry + sync-failure retryability.

Items 1-6 are pure prompt/doc edits with test coverage and zero runtime risk;
they remove the live contradictions. Items 7-12 close the drift class
structurally. Items 13-15 are the token-bill work — on current defaults they cut
the per-project LLM input volume by an estimated 40-60% with no quality loss
(most of the cut is text the model receives 3-180 times per project without
needing it).

---

## G. Production drive findings (2026-07-02, post-flip verification runs)

Observed while driving real jobs through the flipped (grok+JSON) production
stack. All are pre-existing behaviors surfaced by the drive, not regressions
from the 2026-07-01 changes.

- **G1. Phase-1 room intent has no persistence path.**
  `_persist_frame_intent_sidecar` is called only from `phase2_node_rep.py`
  (7133, 7435). The Phase-1 frame batch schema carries `camera_intent` /
  `cast_placements` and its comment promises "carried out-of-band to
  frame_intent.json … re-attached in the parser," but no Phase-1 code extracts
  them — `manifest_frame_batch_json_to_marker` drops them. Likely reason it
  was never wired: `_manifest_renumber_frames` rewrites frame ids after
  stitching, so per-beat persistence would key intents to pre-renumber ids.
  Either wire extraction at renumber time (ids known) or remove the fields
  from the Phase-1 prompt/schema to save output tokens. Phase-2's FCW authors
  the authoritative room intent either way.
- **G2. Manifest re-authoring does not invalidate the persisted graph —
  Phase 3 hard-fails on the count mismatch.** Re-running skeleton_generation
  on a project that already has `graph/narrative_graph.json` produced
  "manifest.md declares 125 //:Frames block(s) but graph has 171 frame(s)"
  (the stale graph resumed/overlay-merged instead of rebuilding; the
  simplified-graph contract gate correctly refused to continue). Contributing
  mechanism: the asset-sync process writes storage keys INTO
  `narrative_graph.json` after media unlink (`persistence/assets/core.py:956,
  1033`), refreshing its mtime — which can defeat the
  text-sources-newer-than-graph staleness check. Also: hydration is additive
  (`target.exists()` fast path), so deleting Supabase asset rows cannot clear
  a stale local file on the worker volume; and the worker payload maps no
  flag to the orchestrator's `--rebuild-graph`. Recommend: invalidate/delete
  the graph artifacts whenever Phase 1 re-authors manifest.md (the
  skeleton edit/new_seed flow should do this server-side), and add a
  `rebuildGraph` payload passthrough for ops.
- **G3. A non-Railway dev machine polls the production job queue.** Events
  from `C:\Users\thriv\…` (local Windows checkout) appear in production
  `morpheuswire_pipeline_events` (`assets_hydrate_on_spawn_failed`, recurring
  since at least 2026-07-01). It did not claim the drive jobs (the Railway
  worker did), but an off-revision claimer is exactly what
  `dispatch_revision` pinning exists to prevent — and requeued/legacy jobs
  without pins are claimable by it. Its hydration also fails on Windows
  MAX_PATH for `creative_output/phase2_node_rep_checkpoints/<ns>/…` paths
  (WinError 206). Recommend: stop it, or isolate it behind its own queue/env
  flag, and consider long-path support (`\\?\` prefix) for local dev.
- **G4. Supabase write-reliability, second instance.** The graph snapshot
  upsert (`morpheuswire_project_graph_snapshots`) failed with Postgres 57014
  `statement timeout` on a large graph JSON during the Phase-3 run —
  same class as the storage-400 ref-pack PUT that stranded the earlier
  Phase-5 job (D4). Large-payload writes need chunking/timeout raise/retry.
- **G5. What the flip verified clean.** Fresh Phase-1 run on grok+JSON with
  the rewritten prompts: exit 0 in 7m56s; 115k-char manifest; 10/10 cast with
  age→state chains; 9 sublocations; 23 beats / 125 frames; `cast_active_age`
  pins; zero removed-field leaks; floorplans in `room_intent.json`; no
  truncation escalations; no cleanup rejections; the only warning-level event
  during the run was G3's unrelated local-machine noise.
- **G-FIXES (2026-07-02, same night):** G1 wired (Phase-1 room intents now
  persist to frame_intent.json keyed by final ids, stale sidecars cleared);
  G2 fixed (content-fingerprint graph staleness + stale-graph set-aside +
  stale Stage-2 prose guard — mtime games can no longer resume a stale
  graph); G4/D4 fixed (retry policy widened to 5xx/57014/429/timeouts,
  storage-PUT 400 re-read retry, non-essential ref-pack/report uploads
  degrade to warnings instead of failing the sync/frame, post-failure sync
  guarded so it can't mask the real failure cause); set-designer prompt
  rewritten schema-true (full stage vocabulary: wall kinds, zones,
  buildings, barriers, stairs, paths, floor patches, marks, 10-shape enum,
  real-meter dims, claimed_props) with schema-walking guard tests; the
  retired 6-shape enum swept from all prompt copies; `.local/requeue.py`
  normalizes workerOrigin.
- **3D SCENE-CONSTRUCTION BYPASS (owner directive, 2026-07-02; DEFAULT
  REVERTED TO `full` 2026-07-03** after the frame-intent sidecar attach fix —
  the bypass era shipped a north/south camera rut + 58% fallback location
  refs while the engine, fed the recovered intents, solved 102/112 frames
  with 4-wall coverage and a real depth axis on the same data)**:** the
  in-process 3D layer was to be extracted into a separate microservice.
  `MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE` = `full` (DEFAULT) | `bypass`
  (canonical helper: `pipeline/graph/directional.py`). Bypass = no Tier-0
  scene-construction agents, single text-only frame-authoring round (no
  previs renders, no Chromium DirectionalProvider), engine solve gated OFF
  (`build_engine_inputs`/`apply_frame_geometry` return None), parser
  floorplan attach skipped, location prompts drop floorplan conditioning —
  location images are generated purely from the per-cardinal SEMANTIC view
  descriptions (`northfacing`/… → new `cardinal_views` panel source in the
  grid handler, threaded through assemble → skill → route → handler), and
  the deterministic cam_direction → cardinal view/image selection stays
  live. Phase-1 room-intent data is still authored + persisted (the future
  microservice's input). Tests pin `full` in conftest for the 3D-machinery
  suites; `tests/test_scene_construction_bypass.py` covers the mode.
- **G-FIXES VALIDATED IN PRODUCTION (2026-07-02 03:42 UTC):** the exact
  job that hard-failed twice on "manifest declares 125 //:Frames but graph
  has 171 frame(s)" completed on the fixed worker: the stale graph was set
  aside (`graph/narrative_graph.stale.20260702T034224941122Z.json`), the
  graph rebuilt from the manifest (125 frames, matching), the contract gate
  passed, and phases 2+3 ran in scene-construction BYPASS mode (~4 min vs
  ~18 min for the previous full-3D run). Validation itself surfaced one more
  operational finding: an ORPHANED old worker container
  (`worker:7827c5fb:492293c83a4b`, alive across multiple deploys since
  2026-07-01 evening) claimed the first requeue and ran it on pre-fix code —
  revision-pinning the job (`payload.dispatch_revision`) routed it to the
  new worker. Operator action: kill the orphan in the Railway dashboard;
  hand-requeued jobs during deploy windows should pin the target revision.
- **G6. Full fresh-clone drive (project `drive_grokjson_…`): phases 1-3 clean
  end-to-end on the new stack.** Phase 1 ≈3 min; phases 2+3 ≈18 min for 113
  frames; ZERO warning/error events during the successful runs. The Phase-2
  outputs show the rewritten FCW prompt working: `frame_intent.json` carries
  107/113 frames with authored placements, camera modes split **76 focus /
  31 rig** (the rig mode exists only in the new prompt), and arm-pose detail
  used sparingly (3 frames) as instructed. The set designer authored 6
  floorplans with REAL varied scale (6×5, 5×5, 12×14 — not the 8×8 default)
  and shape-typed objects. Two small observations: one object shipped shape
  `tall_box` (not in the documented `box|low_box|cylinder|pillar|sphere|cone`
  enum — the set-designer schema evidently does not enum-enforce `shape`),
  and hand-enqueued jobs MUST carry `payload.workerOrigin =
  'deploy-hermetic-v2'` (or omit the key) — the claim RPC filters on origin,
  so a custom label makes a job silently unclaimable. The worker's
  hydration-completeness gate also requires a root `project_manifest.json`
  scaffold before any job runs (good guard; relevant to ops-created
  projects).
