# Pipeline Audit — Logic Errors, Disambiguation, and Story/Visual Cohesion

Date: 2026-06-10. Base: `dev` (HEAD `d3d8bdf`). Scope: `pipeline/` (orchestration,
runtime, graph, handlers), `workers/`, `persistence/` job/asset layers, and the
`agent_prompts/` corpus. Read-only audit; no behavior was changed.

Findings are ordered by severity within each section. Line numbers are from this
branch at audit time.

---

## Cross-cutting root causes

Four architectural weaknesses generate most of the individual findings:

1. **No optimistic concurrency on job state.** `update_pipeline_job` is an
   unconditional upsert with read-modify-write payload merging
   (`persistence/pipeline_jobs.py:33-235`). Every best-effort writer (heartbeat,
   watchdog, stale-repair, recovery sync) can clobber a transition made by
   another actor. This single gap produces findings W1, W4, W5, W9. A
   conditional `UPDATE ... WHERE worker_name = $me AND status = 'running'`
   (RPC) would close the whole family.

2. **The presence contract is enforced nowhere end-to-end.** The parser authors
   `frame_role` (SUBJECT / BACKGROUND / REFERENCED), but serialization erases it
   (`exclude=True`), and prompt assembly never filters on it. "Who is actually
   on screen" — the core visual-cohesion invariant — survives only inside a
   single process run. Findings G1, G2, G11.

3. **Errors are logged and the pipeline keeps walking.** Agent crashes,
   refine-thread exceptions, transcription failures, ffprobe failures, gate
   exceptions — all are warned and bypassed, so the pipeline completes
   "successfully" with silently degraded story content. Findings O1, O7, O9,
   O11, O13, W3, W7.

4. **Three tectonic layers of the prompt corpus drifted apart**: the pre-grid
   screen-space prompts (now orphaned), the Part-A grid/directional-engine
   prompts, and the strict-JSON-schema layer in `phase2_node_rep.py` — the only
   real arbiter. Prompts mandate fields the strict schemas reject, so whole
   instruction blocks are unemittable. Findings P1–P5.

---

## CRITICAL

### W1. Running jobs never re-validate ownership — two workers can run the same job
`workers/supabase_pipeline_worker.py:3374-3592`, `persistence/pipeline_jobs.py:150-235`

The mid-job poll loop checks only `cancel_requested` and row-missing; it never
checks that `worker_name`/`claimed_by` still equals this worker, and every 2s it
blind-upserts `status="running", worker_name=WORKER_NAME`. Heartbeat failures
are only logged (`worker_heartbeat_failed`, line 3593) while the subprocess
keeps running — exactly the condition under which `repair_stale_running_jobs`
(line 474) on another pod requeues the job after 600s and a second worker claims
it. Worker A's next successful heartbeat stamps the row back while B executes
the same phase: double generation, double Replicate/xAI billing, racing
`sync_project_tree` uploads, last-writer-wins terminal status.

### W2. Replicate poll abandonment — timeouts retried as new predictions while the old one still bills
`pipeline/handlers/base.py:749-814, 1008-1022`, `pipeline/phase6_video_clips.py:13-21, 86-105`

`_poll_prediction` fabricates `{"status": "timeout"}` after max attempts and
re-raises any single poll-GET error; the in-flight prediction is **never
cancelled** (no DELETE/cancel call exists in the handler). `"timeout"` is in
`RETRYABLE_VIDEO_TOKENS`, so `generate_video_clip` re-runs the whole clip up to
3 times — each retry creates a brand-new prediction while the previous may
still complete and bill (video is billed per second). The same applies in
`_run_model_chain`, where a poll-raised `HTTPStatusError` is treated as "model
failed, try next in chain" even though the first prediction may have succeeded.

### W3/O1. Phase-6 queue: exceptions silently drop frames and can deadlock the run
`pipeline/phase6_video_queue.py:92-116, 118-170, 201-205` *(found independently by two auditors)*

(a) In `_refine_and_enqueue`, any exception from `refine_phase6_video_item`
means `gen_queue.put(...)` never executes — the frame is silently removed from
clip generation, no stats counter increments, and the phase can finish with a
missing clip. (b) In `_gen_from_queue`, an exception from
`process_generation_item` propagates out of the `while True` loop and kills the
daemon worker thread; each exception permanently removes one of the
`video_gen_concurrency` workers. If all die (systematic error, e.g. disk-full
in the step-audit writer), `gen_queue.join()` at line 201 blocks forever — the
sentinel `None`s are only enqueued *after* `join()` — and the job hangs until
the 600s stuck-watchdog kills it, then the retry hits the same code.

### G1. Schema round-trip erases `frame_role`, `looking_at`, `emotion` — presence and eyeline state lost on every save/load
`pipeline/graph/schema_support.py:517-536`, `pipeline/graph/store.py:320`

`FrameCastVisible` marks `frame_role`, `looking_at`, `emotion`,
`emotion_intensity`, `screen_position`, `facing_direction` as
`Field(..., exclude=True)`, and `GraphStore.save()` uses `model_dump_json`,
which honors the exclusion. The parser still authors these
(`parser/core.py:3504-3548`) and downstream code branches on them everywhere
(`validators/continuity.py:168,427,489-509,663-768`, `api.py`,
`context_packs.py`). The alias-sync on load restores `screen_position` and
`facing_direction` but never `looking_at`, `emotion`, or `frame_role`. After
any reload: every cast member becomes `BACKGROUND` (off-screen REFERENCED cast
become "physically present"; SUBJECT cast lose the focal required-field
bundle), and all eyeline checks guarded by `if cs.looking_at` go vacuous.
Validation results differ depending on whether the graph was reloaded — the
exact stale-state failure this layer exists to prevent.

### P1. `profile_left`/`profile_right` mean opposite directions in two modules included into the same prompt
`agent_prompts/shared/controlled_vocabularies.md:58-81` vs
`agent_prompts/shared/cinematic_grammar.md:75-77`; code arbiter
`pipeline/graph/phase2_node_rep.py:4403-4408`

controlled_vocabularies' eyeline example implies a `profile_left` looker faces
screen-**right**; cinematic_grammar says the target is on the **left** — and
the deterministic repair pass (`_facing_toward_half("left") = "profile_left"`)
uses the cinematic_grammar convention. Both files are `#include`d into
`frame_contract_writer.md` and `scene_stager.md`, so the model receives both
definitions in one system prompt. Result: ~50% of authored profile facings
point away from their `looking_at` target, then the repair pass "fixes" them
with the opposite convention — oscillating gaze geometry and broken 180°
coverage. controlled_vocabularies.md is the outlier vs code.

### P2. Frame Contract Writer mandates `environment`/`background` fields the strict schema rejects — the LOCKED background contract has no output channel
`agent_prompts/stage2/phase2/frame_contract_writer.md:38-42, 148-171, 572-576`
vs `_frame_contract_schema` (`pipeline/graph/phase2_node_rep.py:~3119-3152`)

The prompt requires `environment.materials_present/foreground_objects/
midground_detail/background_depth` and `background.{visible_description,
background_action, depth_layers, ...}` ("Every field below is required"), but
the strict schema (`additionalProperties: false`) allows only
`environment.{lighting, atmosphere}` and `background.{background_sound,
background_music}`. The heavily emphasized rule that `background.
visible_description` MUST be composed from the directional engine's
"Camera-facing location view (LOCKED)" block targets a field the model
**cannot emit** — the locked-view background-continuity contract is dead at the
structured-output layer.

---

## MAJOR

### Orchestration / phase logic

**O2. Scene-map "repair" destructively rewrites the entire authored skeleton on a one-frame budget mismatch.**
`pipeline/phase1_blueprints.py:1179-1191, 1254-1423`. `needs_repair` includes
`frame_count != frame_budget`; a single-frame LLM overshoot triggers the
deterministic rebuild that replaces **every** `///BEAT`/`///FRAME` block —
authored descriptions, dialogue, staging, emotional beats — with synthetic
boilerplate ("Advance the source-mapped action while preserving…") and
round-robin camera ladders. One stray frame degrades the whole story to filler.

**O3. Hard-coded Power Rangers prop rules in the generic repair path.**
`pipeline/phase1_blueprints.py:1038-1052`. `_phase1_props_for_scene` maps tokens
to literal ids (`prop_red_ranger_poster`, `prop_power_coins`, …). For any other
project nothing matches, so the repaired skeleton emits empty `props=` for
every scene — prop continuity dropped wholesale whenever repair runs.

**O4. Fuzzy entity resolution binds scenes to wrong locations and splits one character into two cast ids.**
`pipeline/phase1_blueprints.py:1229-1252`. `location_id_for_hint` does
bidirectional substring matching ("park" ⊂ "Parking Garage") with dict-order
tie-breaking; `cast_id_for_name` only matches exact compacted names, so hint
"Tommy" vs declared "Tommy Oliver" mints a synthetic `cast_tommy` — the same
character exists as two cast nodes with independent wardrobe and composites: a
direct visual-identity split.

**O5. Unknown/ambiguous cast references silently become phantom cast ids.**
`pipeline/manifest_language.py:2709-2763`. When a state alias is owned by two
cast members, or a name variant matches nothing, `_manifest_gate_entity_id`
fabricates `cast_armored`/`cast_bruce` into `cast_present`/dialogue with no
warning — a cast member with no identity sheet, no composite, no wardrobe,
instead of a healer flag.

**O6. `--resume` can never resume past phase 2.**
`pipeline/phase_reuse.py:112-113, 190-232`. `phase_2_reuse_issues`
unconditionally returns a blocking issue, so `detect_resume_phase` always
returns ≤ 2; phase 2 has no in-loop reuse skip (`orchestrator.py:992` covers
only 1, 3–6), so every resume re-runs the expensive phase-2 prose/REP wave, and
rerun nondeterminism can desync phase-2 outputs from the already-built phase-3
graph.

**O7. Agent failures logged, pipeline continues with whatever is on disk; no timeout either.**
`pipeline/runtime/agent_invoker.py:52, 245-276`. `check_agent_result` logs
"Agent failed — continuing pipeline" — a crashed prose agent leaves truncated
skeletons whose next consumer is the destructive repair (O2), quietly turning
authored story into synthetic filler. `PHASE_TIMEOUT = None`, so a wedged agent
also hangs the phase forever.

**O8. Frame normalization silently discards authored scalar emotion/action values.**
`pipeline/phase1_blueprints.py:286-296, 481-500`. A scalar `emotion=fearful` on
a single-cast frame parses to `{}` and gets replaced by canned defaults
(`focused`, `posture=standing`, `acting_cue=play the beat cleanly`) before
validation runs, so no issue is raised and the healer never sees it. Authored
intent is systematically flattened.

**O9. Mid-family dialogue-extension failure ships a truncated clip as the frame's final video.**
`pipeline/phase6_video_generation_worker.py:524-539, 584-591, 643-709`. When
family *k* of a capped dialogue turn fails, the loop breaks, concat is skipped,
and the family-0 partial clip is persisted via `mark_frame_video`; the clip
gate passes because *a* clip exists. The rest of the authored dialogue is
silently dropped from the final cut.

**O10. Transition manifest rebuilt from empty each run; missing sources overwrite completed transitions.**
`pipeline/phase6_transitions.py:298-339`. An interrupt after pair 3 of 40
leaves a 3-record manifest — prior `complete` records lost, forcing
regeneration or a phase-6 block on resume. A pair whose source clip is now
absent is stamped `skipped_missing_source` even when a previously generated
`pair_id.mp4` is complete, so the stitcher drops a good transition.

### Workers / queue / handlers

**W4. Stuck-progress recovery force-writes `status="queued"`, able to yank a re-claimed running job back to queued (triple execution).**
`workers/supabase_pipeline_worker.py:3528-3553`. The post-requeue sync
heartbeat unconditionally writes `status="queued", worker_name=None` every 30s
during a multi-minute tree sync; if another worker has already claimed the job,
this flips it back for a third claimant. The stale local tree is also uploaded
*after* release, so the new claimant can hydrate a mixed-version tree.

**W5. Reclaim backoff destroyed by the 2-second heartbeat payload replacement.**
`persistence/pipeline_jobs.py:33-76`, `workers/supabase_pipeline_worker.py:2371, 2413, 3581-3592`.
`update_pipeline_job` replaces the JSONB payload wholesale, preserving only
correlation keys — `last_claim_at`/`circuit_breaker` are wiped by the first
heartbeat, so `_is_backoff_elapsed` fails open and the documented exponential
reclaim backoff never defers anything; failing jobs re-claim at full poll speed
until the attempt cap, burning model spend.

**W6. `size > 5000` is the only artifact-validity check — truncated MP4s become permanent checkpoints.**
`pipeline/phase6_video_clips.py:55, 125, 176, 216`, `pipeline/phase6_frame_worklist.py:133-157`.
ffmpeg concat/extension steps write directly to final paths; a SIGKILL
(watchdog, OOM, deploy) can leave a >5KB truncated MP4 that every subsequent
claim treats as a valid clip forever. No ffprobe/duration/moov-atom validation
anywhere.

**W7. Phase 6 success without completeness — dropped frames never block completion.**
`pipeline/phase6_frame_worklist.py:100-103`, `phase6_video_driver.py:154-217`,
`phase6_video_generation_worker.py:702-707`. `worklist_result.missing` is never
consumed by the driver; a zero-exit generation that produced no file still
counts as "generated". Only phase 1 has an output-contract check, so the final
stitched story can silently miss frames/clips.

**W8. Safety-filter "retries" resend the identical payload; chain walking ignores `is_retryable: False`.**
`pipeline/handlers/base.py:831-885, 967-991`. Up to 3 re-POSTs of the same
input (no rephrase despite computed `rephrase_hints`), then the chain continues
on every terminal failure including SAFETY_FILTER — worst case ~10 billed
attempts for a prompt that can never pass.

**W9. Stale-running repair fail-open swallows the race check.**
`workers/supabase_pipeline_worker.py:550-571`. The TOCTOU re-read is wrapped in
`except Exception: pass # fail-open` — if verification fails (during the very
Supabase flakiness that makes rows look stale), the repair flips a possibly
live `running` row to `queued`. Entry point for W1's duplicate-runner scenario.

**W10. The `status="complete"` write has no retry — finished work reported as error and fully re-run.**
`workers/supabase_pipeline_worker.py:3697-3740` vs `4680-4705`. The error mark
is retried; the success mark is bare. A transient failure after
`sync_project_tree(unlink_uploaded=True)` already deleted local media marks the
job `error/worker_exception` and a retry regenerates assets.

### Graph / prompt assembly

**G2. REFERENCED (off-screen) cast emitted as VISIBLE CAST and counted in "Exactly N visible subject(s)"; membership filter is a tautology.**
`pipeline/graph/prompt_assembler/core.py:2222-2235, 2251, 2888`.
`_frame_visible_cast_ids` merges all sources with no `frame_role` filter, and
`if cast_id in graph.cast or cast_id` makes the membership test dead (typo'd
ids pass too). A frame where Sarah takes a phone call from Marshall renders
"Exactly 2 visible subjects" — the image model draws the absent character.

**G3. `_resolve_cast_id` first-match-wins prefix/substring collisions.**
`pipeline/graph/parser/core.py:2315-2331, 3050-3063`. "Sam" resolves
arbitrarily between Samantha/Samuel; "Sarah" can resolve to "Sarah's Mother"
depending on dict order. Used for dialogue speakers, staging, and `looking_at`
targets — a collision mis-attributes lines and blocking project-wide. A
prop/location with the same display name can overwrite a cast member's keys in
`build_name_to_id_map` (props written last).

**G4. RESTAGING_GUARD validation is vacuous — role list actually carries dialogue IDs.**
`pipeline/graph/validators/prompt_pair.py:783-784` vs
`prompt_assembler/core.py:2921, 3412`. The validator matches
`dialogue_coverage_roles` against role strings, but assemblers populate that
key with dialogue text coordinates (`dlg_f_014_01`), so the guard check can
never fire and a regression dropping the "Do not restage" line ships
undetected.

**G5. Image vs video `dialogue_present` computed from different sources → contradictory pair, hard pipeline halt.**
`pipeline/graph/prompt_assembler/core.py:2920` vs `:3105`,
`frame_dialogue.py:260-285`, `prompt_pair.py:583-598`. The video side ORs in
span-membership/legacy-registry records the frame doesn't own; a bridge frame
inside a legacy span gets image=False / video=True, raised as a
pipeline-blocking ERROR — or, if validation is skipped, a silent-staged image
with a clip demanding spoken audio.

**G6. Multi-speaker dialogue collapses into one mis-attributed line in `VideoPromptNode`.**
`pipeline/graph/video_prompt_node.py:31-39`,
`prompt_assembler/core.py:3199, 3362-3423`. `_single_frame_from_state` reads
`dialogue_turns`, which the assembler never sets; the fallback produces
`Sarah, Marshall: "line one line two"` — both turns merged under a merged
speaker. Lip-sync/voice attribution in two-person exchanges is structurally
wrong; the per-turn data exists at assembly but is never passed through.

**G7. `cast_to_cast_relations` per-beat last-writer-wins, never cleared — stale spatial constraints leak across frames.**
`pipeline/graph/context_packs.py:160-171, 456-457`,
`prompt_assembler/core.py:2840-2847`. Built from one frame, keyed by beat,
injected into every frame of the beat: frame B can carry frame A's "X facing Y
across the table" after they've moved. `_carve_cast_to_cast` also substring-
matches tags, so `cast_mei` is "mentioned" by `cast_meilin`.

**G8. Phase-6 REP refiner overwrites duration without dialogue-fit recheck, hard-truncates at 1000 chars, leaves `video_prompt_node` stale.**
`pipeline/graph/prompt_assembler/refiner.py:591-600`. An 8-second line can get
a 4-second clip while `dialogue_fit_status` still says "fits"; mid-sentence
`[:1000]` truncation can sever the motion instruction's ending.

**G9. Parser writes horizontal screen position into the `depth` field.**
`pipeline/graph/parser/core.py:3545-3547`. The CC path stuffs "frame_left" into
`depth` (vocabulary: foreground/midground/background); prompts then emit
`position: frame_left | depth: frame_left` — a contradictory spatial directive
in every frame's VISIBLE CAST block, and depth continuity is untrackable.

**G10. Scene-level cast-state tokens never resolved through the name map (frame-level ones are).**
`pipeline/graph/parser/core.py:3119, 3353-3359` vs `:3440-3444`. Display names
at scene level ("Sarah:wet") miss the resolved-id lookup, so the wardrobe state
silently reverts to `base` for the whole scene; scene grammar uses `:` where
frame grammar uses `=`.

**G11. SUBJECT_COUNT validator inflated by REFERENCED cast → false pipeline-blocking errors on valid frames.**
`pipeline/graph/validators/prompt_pair.py:310-320, 521-523, 828-845`. Same
no-role-filter merge as G2 on the validation side; focal-presence check uses
bare substring matching (`cast_mei` masked by `cast_meilin`).

### Agent prompt corpus

**P3. Spatial-Distance Agent's entire POSTURE section is unemittable.**
`agent_prompts/stage2/phase2/spatial_distance_agent.md:91-114`,
`set_designer_agent.md:95-98` vs `_spatial_distance_schema`
(`phase2_node_rep.py:2516-2551`, `additionalProperties: false`, no `posture`).
Tier-0 seated/kneeling/lying intent is silently lost; the seat-snap handshake
both prompts promise cannot be coordinated.

**P4. Scene Stager's `camera_intent` instruction block is dead.**
`scene_stager.md:52-58, 119-134` vs `_scene_stager_schema`
(`phase2_node_rep.py:2832-2885`). ~15 lines of camera doctrine the model cannot
emit under strict mode; the "keep cam_direction consistent with any
camera_intent you author" rule is unfulfillable.

**P5. Eye-direction enum drift inside one prompt: `away` vs `at_camera`.**
`frame_contract_writer.md:223` vs `EYE_DIR_VOCAB`
(`phase2_node_rep.py:149-153`) and the included vocab file. `at_camera`
(direct-address) is unreachable because the prompt never offers it; `away`
fails schema validation → retry churn.

**P6. Engine-authority contradiction: "engine WINS" vs "engine never overrides".**
`shared/output_chain_discipline.md:24-31` (inlined into four agent prompts) vs
`frame_contract_writer.md:53-75, 519-528, 604-613`. The shared canonical file
and four agents describe the pre-Part-A regime; the FCW describes the new one.
Agents resolve placement conflicts in opposite directions. The shared file is
also never `#include`d — its content was copy-pasted and has already forked.

**P7. Time-of-day vocabulary: the vocab doc's canonical tokens are dropped by the parser.**
`controlled_vocabularies.md:165-176` (14 tokens) vs `schema_enums.TimeOfDay`
(6 values; `midday` not `noon`) and `parser/core.py:2501-2511` (silently
returns `None` for unmapped spellings). `field_definitions.md:395` contradicts
the vocab doc in the same directory; the section header targets a field
`schema.py:461` marks deprecated.

**P8. Six orphaned stage2 prompts describe an architecture that no longer runs; README mislabels the active set.**
Only 5 prompts load at runtime (`phase2_node_rep.py:6705-6710`):
prose_writer, scene_stager, frame_contract_writer, spatial_distance_agent,
set_designer_agent. `per_cast_bundle_writer`, `per_prop_bundle_writer`,
`eyeline_coordinator`, `cast_state_tracker`, `prop_continuity_tracker`,
`pace_shaper` are orphans with drifted contracts, and
`agent_prompts/README.md:28-37` lists the dead six as "Active", omits two live
ones, and lists a nonexistent `creative_coordinator.md`. Anyone fixing a
continuity bug will edit dead files.

**P9. Wardrobe-state continuity has no checking agent at all.**
`cast_state_tracker.md:14-18, 51-66` consumes `clothing_state`/
`clothing_current` (no producer emits them) and the deprecated `state_phase`
(`schema_support.py:386`, `exclude=True`). Even if re-wired in, three of its
five finding kinds can never fire — wet/torn/bloodied continuity across frames
(a core physics_grounding demand) is unchecked.

---

## MODERATE

- **O11.** Phase-6 clip gate wrapped in blanket `except Exception` →
  gate errors let the pipeline advance with missing clips
  (`pipeline/phase6_video_finalize.py:102, 177-180`).
- **O12.** REP video-prompt checkpoint reuse keyed only on file-vs-image mtime —
  graph edits that don't re-render the image never invalidate the cached video
  prompt; `>=` also reuses same-second regenerations
  (`pipeline/phase6_frame_worklist.py:106-113`).
- **O13.** `video_duration_seconds` returns `0.0` on any ffprobe failure, so
  "extract the last 3 seconds" silently extracts the *first* 3 — transitions
  bridge from the wrong moment (`pipeline/phase6_video_media.py:51-66`).
- **O14.** Healer frame targeting falls back to the **global** frame ordinal as
  `local_frame`, so unhealable frames and patches applied to the wrong frame
  (`pipeline/phase1_blueprints.py:612-642, 831-836`).
- **O15.** Phase-3 media snapshot merges locations and sublocations into one
  namespace (shared id silently overwrites) and reattaches old image paths by
  id with no description-staleness check (`pipeline/phase3_media_snapshot.py:50-54, 105-113`).
- **P10.** physics_grounding's four-required-field sensitivity contract
  (`physical_basis` axis citation) can't be satisfied by the FCW strict schema
  (`physics_grounding.md:101-115` vs `phase2_node_rep.py:3257-3289`).
- **P11.** cinematic_grammar recommends camera angles the schema rejects
  (`over_the_shoulder`, `pov`, `birds_eye` vs 4-token `ANGLE_VOCAB`) and cites
  a shot-vocabulary section of controlled_vocabularies.md that doesn't exist.
- **P12.** `looking_at` is schema-required non-empty, but two included modules
  instruct nulling it — agents invent gaze targets, which the deterministic
  eyeline-repair pass then acts on (`phase2_node_rep.py:3322, 5469-5502`).
- **P13.** controlled_vocabularies' "mirrored in code at graph/schema.py" claim
  is false; `CastStateTag` (`schema_enums.py:174-188`) is disjoint from the
  vocab doc's state list and never used.

## MINOR (noteworthy)

- **W11.** Hydrate downloads written non-atomically (`persistence/assets/core.py:1491-1505`);
  a truncated `project_manifest.json` passes the exists() fast path forever.
- **W12.** Frame 4K→2K capacity rescue is dead code since the 1K resolution
  change (`handlers/base.py:1046-1047` vs `handlers/models.py:94`).
- **W13.** Local special-frame rendering keys off prompt substrings ("output
  clean pure black only" etc. anywhere in a prompt ships a locally drawn frame)
  (`handlers/frame.py:51-59, 204-220`).
- **W14.** xAI image and cast-image post-process write final artifacts
  non-atomically / tolerate JPG-behind-.png drift (`handlers/xai_image.py:269`,
  `handlers/cast_image.py:128-131`).
- **G12.** Manifest v3 top-level duplicate ids silently shadow earlier entities;
  the dedup-warning helper `index_entity` is dead code (`manifest_parser_v3.py:263-269, 337-346`).
- **G13.** Manifest v3 tokenizer fragments prose values containing ` ::tag=`
  (`manifest_parser_v3.py:133, 177-183`).
- **G14.** `load_and_merge_overlays` contradicts its "never overwritten"
  docstring (overlay replaces populated base fields) and silently drops
  sublocations/prompt registries (`store.py:612-737`).
- **G15.** `_infer_referenced_cast_ids` false-positives on common-word name
  tokens ("The Stranger" → token "the") (`parser/core.py:2475-2484`).
- **G16.** Continuity auto-fixer regex-extracts ids back out of formatted
  human-readable messages (`validators/continuity.py:991-1036`).
- **G17.** REP rolling window sorts frame files lexicographically — breaks
  past 999 frames (`prompt_assembler/refiner.py:628`).
- **O16.** Sidecar reuse via bare `/health` probe can adopt an orphaned sidecar
  from a different project; `stop_server()` never resets `_server_proc`
  (`runtime/server.py:65-89, 154-167`).
- **O17.** Empty transcription (every failure returns `""`) makes dialogue
  extension re-prompt lines that may already be spoken → duplicated audio
  (`phase6_video_transcription.py:262-285`, `phase6_dialogue_extension.py:142-159`).
- **O18.** Worklist filename prediction and worker family plans compute
  dialogue-family capacity from independently-defaulted constants — divergence
  causes perpetual regeneration or false skips (`phase6_video_extension.py:84-101`
  vs `phase6_video_generation_worker.py:188-192`).
- **O19.** `_strip_audio_dialogue_lines` drops any AUDIO bullet containing both
  `"` and `:` (e.g. `- SFX: metal "clang"`), erasing sound design
  (`video_prompt_projection.py:54-61`).
- **P14.** `field_definitions.md:71-77` mandates composite `cast_age_state` IDs
  that every live schema forbids; the "single source of truth" file is included
  nowhere.

---

## Highest-leverage fixes (recommended order)

1. **Concurrency token on job transitions** (closes W1, W4, W5, W9): make
   running-state writes conditional on `worker_name = me AND status='running'`.
2. **Stop excluding `frame_role`/`looking_at`/`emotion` from graph dumps** (or
   backfill them in `_sync_frame_cast_aliases`) and add a role filter in
   `_frame_visible_cast_ids` (closes G1, G2, G11 — the largest visual-cohesion hole).
3. **Harden the phase-6 gen queue**: catch-all inside `_gen_from_queue`'s loop,
   count refine failures, fail the phase on dropped frames (W3/O1, W7).
4. **Cancel Replicate predictions on timeout/abandonment** before retrying (W2),
   and honor `is_retryable: False` in the chain walk (W8).
5. **Make phase-1 repair surgical** (add/remove frames instead of full rewrite)
   and remove the project-specific prop table (O2, O3).
6. **Reconcile the prompt corpus with the strict schemas**: fix the `profile_*`
   convention in controlled_vocabularies.md, re-channel or delete unemittable
   fields (FCW background block, stager `camera_intent`, spatial `posture`),
   `away`→`at_camera`, unify engine-authority language from one real
   `#include`, and mark the six orphaned prompts as inactive in the README
   (P1–P8).
7. **Validate media artifacts** with ffprobe (duration > 0, moov atom) before
   accepting checkpoint skips (W6, O13).
