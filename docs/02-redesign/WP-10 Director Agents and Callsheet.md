---
aliases: [WP-10, frame director, clip director, callsheet, director agents]
tags: [type/workpackage, area/media, project/morpheus-wire, status/planned]
updated: 2026-09-03
depends_on: "nothing hard; cheaper once [[WP-2 Configuration and Schema Hygiene]] gives `settings()` and [[WP-7 Economy Consolidation]] gives a text-call charge slot"
---
# WP-10 Director Agents and Callsheet

> [!important] MS handoff target supersedes this proposal
> The 2026-09-05 handoff requires observed, accepted media before dependent
> direction, with durable budget and acceptance transactions. This older
> exploration is historical context. [[MS Handoff Takeover Audit]] distinguishes
> the target from the implemented runtime and records open release gates.

Exploration-grade handoff, written 2026-09-03 to be picked up cold. Every
file and line below was read on `main @ f2b12379`; re-check lines before
editing, the numbers drift.

## Goal

Two Grok 4.3 calls that live in Morpheus and run inside the media loop, one
per unit, so the story renders with cinematic quality and natural progress
from one picture to the next:

- **`frame_director_agent`** — the first frame renders exactly as Story Atom
  authored it. For every frame after that, the director sees the authored
  prompt for the next frame, the frame that just rendered (added to the
  **callsheet** of every frame rendered so far), the scene's `chr_` events
  and where this frame sits in the scene's timing. It returns a corrected,
  more specialized prompt for that next frame so it lands with the story,
  the timing and the last frame in mind, and optionally names prior frames
  to ship as references (no reference is a normal outcome). It never
  regenerates anything: one authored frame, one render, better prompting.
- **`clip_director_agent`** — before each clip render it sees the previous
  clip (its last frame and what was actually sent for it), the opening still,
  and Story Atom's motion, acting and event fields for this clip. It returns
  one solid prompt within the provider's character cap that describes the
  motion in terms of the media that actually exists.

Neither agent touches Story Atom. They intake its fields, they never write to
`store.db` or `generation_packages*.json`, and every decision they make is
recorded on the Morpheus-owned side (`production_state.json`, the generation
ledger, the callsheet PDF). Nothing in the Studio's design changes.

## Rules that bound the design

1. **Handlers do not author story.** `docs/01-architecture/Media Layer.md:9-11`:
   "If a prompt is wrong, the fix is in Story Atom's package, never a string
   in a handler." The frame director does not edit `image_<picture>.prompt`
   in Story Atom, and the leaf stays the source of truth for staleness and
   re-renders. What it returns is a Morpheus-side render instruction derived
   from that leaf: validated to keep the authored shot (step 9), composed
   inside the same style and preset envelope (`compose_generation_prompt`,
   `pipeline/media_style.py:182-196`), and stamped next to the authored text
   so the two can always be diffed. The owner chose this over an append-only
   block on 2026-09-03: the point is a corrected prompt, not a longer one.
   Ratified as [[ADR-009 Director agents steer prompts on the Morpheus side]].
   The clip prompt is the same shape: for video v2 the provider prose is
   already assembled by Morpheus from Story Atom fields
   (`clip_runtime.py:987-1009 clip_owned_prompt` → `_v2_motion_prompt`), so
   the clip director rewrites a Morpheus assembly, not Story Atom prose, and
   is validated against the fields it was assembled from (step 9).
2. **Verifiers are advisory** ([[ADR-004 Verifiers are advisory]]). A director
   never fails a job, never adds or repeats a render, never holds a project.
   Any exception inside a director means "render with the unmodified prompt
   and log why".
3. **Money.** One authorized item is at most one provider render
   (`pipeline/media/items.py:1-17`, `execute.py:2471-2523`). The directors
   run inside that lease and change only the text and the reference list.
   Their own LLM cost is recorded through the existing token path
   (`core/usage_tracking.activate_usage_context`, `xai_client._track_xai_usage`);
   no new money code in this package.
4. **Labelled images never reach a provider.** Frames are on the never-tag
   list (`media/image_tagger.py:72-78`) because a burned-in chip was
   reproduced in a render on 2026-09-02. The callsheet is an LLM input only;
   it lives under `reports/`, never under `frames/composed/`, and is never
   appended to `reference_images`.
5. **Sequential.** Frames and clips already execute one at a time in a single
   `for` loop with `save_production_state` after each
   (`execute.py:2578-2645`). The directors depend on that; step 3 makes the
   in-scene order explicit so "the last rendered frame" is well defined.

## What exists today

| Need | Status | Where |
|---|---|---|
| Point where prompt, resolved references and the package are all in scope, after the spend lease | exists | `execute.py:2013-2047` (frame), `execute.py:2143-2212` (clip) |
| Additive prompt envelope | exists | `compose_generation_prompt` (`pipeline/media_style.py:182`), `enveloped_instruction` (`packages/instruction.py:315`) |
| Vision-capable LLM client, JSON schema out | exists | `xai_client.generate_json_with_images` (`pipeline/llm/xai_client.py:1811`), auto-pinned to xAI even when the text provider is DeepSeek (`:1302`) |
| Grok 4.3 seat | exists | `task_routes.specialist_model()` defaults to `grok-4.3` (`pipeline/llm/task_routes.py:58`); the hyphenated id is a 400 |
| Multi-image structured critique precedent | exists | `pipeline/agent/evaluators/visual_consistency_chunk.py:118-124` (post-hoc; the directors are pre-render) |
| Prior-frame reference channel | exists, off | `reference_pack.py:671-678`: `previous` bucket, cap 4, centre-stamped "(prior frame)", gated by `MORPHEUSWIRE_PRIOR_FRAME_REF` which the worker pins to `0` (`workers/supabase_pipeline_worker.py:8786`) |
| Authored reuse channel | exists | `sequential_reference_images` = Story Atom `position.reuse` stills, ships as image 1, exempt from the gate (`reference_pack.py:400-410`) — **not** for director picks, it carries edit-mode semantics |
| Numbered contact sheet of rendered frames + legend | exists | `pipeline/storyatom/video_context.py:127 stitch_numbered_scene_grid` (480×270 cells, 4 columns, ordinal chip, `ImageFont.load_default()`) |
| Paged, captioned PDF grid of frames | exists | `pipeline/export_archives.py:359 write_frame_storyboard_pdf`, `StoryboardPanel(image, heading, caption)` |
| Frame rows in order with availability | exists | `video_context.py:77 _frame_rows` (registry → production_state → sorted by `container_id`, `delivery_order`) |
| Scene → ordered frames accessor | missing | filter `StoryAtomGraph.frames()` by `.scene_id`, order by `delivery_order` (`graph_handle.py:445`) |
| `chr_` events for a picture | exists | `PictureUnit.evt_id` (`graph_handle.py:544-561`); movements carry `chr_events` (`:879-882`); dialogue children point up (`_dialogue_ids_on_picture`, `:564-615`) |
| Last frame of a rendered clip | missing on the clip path | only `pipeline/agent/skills/media_tools/transition_clips.py:117-126 _extract_frame_at` (ffmpeg at `duration - 0.05`) |
| Previous clip in delivery order | missing | join `ClipCut.delivery_order` (`pipeline/media/clip_plan.py:54`) with the clip stamps (`execute.py:1634-1682`) |
| What was actually sent for the previous clip | exists | stamped `submitted_motion_prompt`, `storyatom_motion`, `storyatom_acting`, `dialogue_status` (`execute.py:2265-2287`) |
| Clip prompt cap | exists | `XAI_VIDEO_PROMPT_MAX_CHARS = 4096` (`pipeline/handlers/video_clip.py:92-95`); `_split_xai_video_prompt` (`:133-145`) renders overflow to a prompt PNG; Seedance cap 2000 and overflow is dropped (`:103`, `:749-754`) |
| Pre-render prompt-versus-image steering | **does not exist** | — |
| Story Atom continuity leaf | **does not exist** | `pipeline/storyatom/` has no continuity or prior-frame field; the `pipeline/frame_continuity.py` pointer in `reference_pack.py:557` is stale |

## Design

### A. `frame_director_agent`

New module `pipeline/media/frame_director.py`. One async function:

```python
async def direct_frame(
    root: Path, *, package: dict, item: PlannedItem, state: dict,
    prompt: str, refs: list[Path], callsheet: Callsheet | None,
) -> FrameDirection
```

**When it runs.** The first frame of the project renders untouched; the
director runs from the second frame on. When a scene has no completed frame
yet, the last completed frame of the previous scene is "the last frame": a
scene change is exactly where the director should say what changed.

**Inputs assembled by the caller** (all read-only over Story Atom):

- `prompt` — the enveloped prompt exactly as it would ship (style, preset,
  authored details). The director sees the final text, not the leaf.
- The frame that just rendered: the completed frame with the highest
  `delivery_order` below this one whose `production_state` status is in
  `_FRAME_READY_STATUSES` (`video_context.py:40`), read through
  `_artifact_path`. Full resolution.
- Timing: this frame's position in the container (n of N by
  `delivery_order`), its `beat_id` with the beats before and after, and
  which of the container's `chr_` events are already visible on the
  callsheet versus still to come.
- The scene's events: the picture's `evt_id` and the `chr_` rows of the
  container, with their `dlg_`/`dlgx_` children resolved by
  `_dialogue_ids_on_picture`, serialized as short text lines
  (who, action, spoken line, delivery). Cast identity lines from
  `frame_reference_ids(picture)` (`graph_handle.py:1131`): cast at age in
  state, props in mode, location.
- The callsheet contact sheet(s) for the project so far (section B) plus
  their legends.

**Model call.** `xai_client.generate_json_with_images(image_paths=[last_frame,
callsheet_jpg...], schema=FRAME_DIRECTION_SCHEMA, prompt=..., system_prompt=...,
task_hint="director.frame", max_tokens=1024)`. Add
`"director.frame": "specialist"` to `_TASK_HINT_ALIASES`
(`task_routes.py:105`) so it resolves to `grok-4.3` on xAI; the vision
auto-reroute already handles a DeepSeek default. Wrap the call in
`activate_usage_context(tier="director", handler="frame_director")` so the
tokens land on the job like every other agent call.

**Output schema** (strict JSON schema, xAI supports it):

```json
{
  "prompt": "the corrected prompt for this frame, <= authored length + 600 chars",
  "changes": ["one line per correction and why: light, continuity, timing, framing"],
  "reference_frame_ids": ["0-4 frame ids from the callsheet; empty when none helps"],
  "skip": false,
  "reason": "why skip=true, else empty"
}
```

The system prompt states the contract in the model's terms: the authored
prompt is the shot and stays the shot; the corrected prompt may only sharpen
it with what the last frame, the callsheet and the timing make necessary
(match the established key light, the lantern is already lit, she is now
standing because the previous frame ended with her rising, this is the beat
before the reveal so hold the wide) and may never add characters, change the
location, alter the shot type, or restate appearance that the reference
plates carry (the anti-caption rule at `frame_prompt.py:153-160` applies to
the director too). It is not a critic: it never asks for a re-render.

**Composition.** The director's `prompt` takes the authored-details slot
inside the same envelope: `compose_generation_prompt(style, preset,
direction.prompt)`; style and preset stay Morpheus's. Implement as
`packages/instruction.py::enveloped_instruction(..., details_override="")`
so the caller substitutes the render instruction without touching the
package dict; an empty override is byte-identical to today. The authored
text is kept verbatim in the stamp.

**Validation before use (mechanical, no LLM).** Accept the director's prompt
only if: every cast, prop and location id that `frame_reference_ids(picture)`
names is still present; no id outside the package appears; the shot type and
camera line of the authored slice (`assemble_storyatom_shot_prompt`,
`frame_prompt.py:125`) are preserved; length is under the cap. Otherwise ship
the authored prompt unchanged and log `frame_director_rejected` with the
first failed check.

**Reference selection.** `reference_frame_ids` resolve to
`frames/composed/<id>_gen.png` and are appended to `reference_images`. They
classify into the `previous` bucket by path (`reference_pack._classify_ref`),
so they get the "(prior frame)" centre stamp and the 4-cap for free. Two
changes in `reference_pack.build_reference_pack`: accept
`prior_frames_allowed: bool` on `FrameInput` (default `False`) and honour it
alongside the env gate at `:671-678`, so director picks ship without turning
the global ladder on for every frame. Director picks never go into
`sequential_reference_images`; that slot means "edit this still" and flips
the prompt into `reuse_edit_prefix` mode.

**Recording.** `_stamp` for the frame gains `extra={"director": {...}}` with
model id, the authored prompt, the submitted prompt, `changes`,
`reference_frame_ids`, callsheet artifact path, tokens and USD from the
usage handle, and `applied`/`rejected`/`skipped` with `reason`. The same dict
goes into the `generation_ledger` context so the API-call row carries it.
Events, registered in `core/event_registry.py`: `frame_director_applied`,
`frame_director_rejected`, `frame_director_skipped`, `frame_director_failed`.

**Failure posture.** Any exception, timeout (30 s), schema miss, or a
`reference_frame_ids` entry that is not on the callsheet → `FrameDirection.empty()`,
log `frame_director_skipped` with the cause, render unchanged. The director
can never cause a second render or a retry.

**Insertion.** `execute.py` frame branch, after `refs = _resolved_paths(...)`
and before `payload = FrameInput(...)` (`:2030-2046`). The item's spend lease
is already held at this point (`_execute_one_or_grid`, `:2489`), so the
director adds latency to a render that is already paid for and can never run
for a frame that is not.

### B. Callsheet

The callsheet is two artifacts from one source, built by a new
`pipeline/media/callsheet.py`:

1. **Contact sheet JPEG(s)** for the model. Start from
   `stitch_numbered_scene_grid` (`video_context.py:127`) with three changes:
   the chip text is the frame id, not the ordinal; the font is
   `media.image_tagger._ui_font(size)` so the label survives the vision
   model's downscale; 24 cells per sheet (4 × 6 at 480 × 270), newest last,
   one sheet per 24 frames. The legend JSON (`cells: [{n, frame_id,
   container_id, delivery_order}]`) ships to the model as text alongside the
   image so identity never rests on OCR (`video_context.py:110-114` is
   explicit that the ordinal is not identity).
2. **PDF** for people, registered in the Reports hub. Use
   `write_frame_storyboard_pdf` with `heading=<frame id>` and
   `caption=f"{container_id} · {delivery_order} · {shot}"`; the two-line clip
   at `export_archives.py:338-352` and the `set_auto_page_break(False,
   margin=pdf.b_margin)` rule at `:371-378` stay as they are.

Source rows: `video_context._frame_rows` (`:77`), all containers, `available`
only. Ordering: `container_id`, then `delivery_order`. Never derive the scene
from the frame id string (`_container_id` doctrine, `video_context.py:47-52`).

Placement: `<project>/reports/callsheet/<container_id>.jpg` and
`reports/callsheet/legend.json`, rebuilt after every completed frame (cheap:
PIL over already-thumbnailed cells; cache thumbnails by
`artifact_content_hash`). `reports/` is classified `report_artifact` and sits
in the non-fatal sync set (`persistence/assets/core.py:777-805`), which is the
right class for a derived artifact. The PDF is written once per completed
`frame_generation` job as `reports/Callsheet_<job_key>_<stamp>.pdf` and
registered with `insert_pipeline_report(report_kind="callsheet",
local_pdf_path=...)`; `report_kind` is the upsert discriminator
(`persistence/pipeline_reports.py:70-84`), so it coexists with the
`test_report` row. Register from the same block as the Test_report
(`workers/supabase_pipeline_worker.py`, after the job completes), same
best-effort try/except.

What the frame director receives from the callsheet: the sheet for the
current container and the most recent sheet overall (two images at most),
plus the legend text. The clip director receives no callsheet in the first
cut; it works from the previous clip.

### C. `clip_director_agent`

New module `pipeline/media/clip_director.py`, one async function
`direct_clip(root, *, package, spec, state, prompt, opening_image, refs,
primary_dialogue) -> ClipDirection`.

**Inputs.**

- The assembled prompt as it stands at `execute.py:2199` (after
  `lead_with_video_clip_prefix(enveloped_instruction(...))`).
- The opening still (`opening_image`, the composed frame at slot 0).
- The previous clip in delivery order: find it by joining
  `ClipCut.delivery_order` with the clip stamps
  (`video_artifact_id` on the frame cids, `execute.py:1645-1647`), extract
  its last frame with a new `media/ffmpeg_runner`-based
  `extract_last_frame(clip_path, at=duration - 0.05)` (lift
  `_extract_frame_at` from `transition_clips.py:117-126`), and read its
  stamped `submitted_motion_prompt`, `dialogue_status`, `dialogue_warning`.
- Story Atom fields, read-only: `motion.direction`, `motion.timeline`,
  `acting.dialogue[]` rows (speaker, text, delivery, `start_s`/`end_s`,
  pauses, overlaps), `extension.*`, `duration_s`, camera keys from the
  opening still, the picture's `evt_id` and `chr_` rows as in A.
- The must-keep set: every quoted line from
  `whisper_check.quote_dialogue_for_video_request` and every `t=a-b` marker
  produced by `format_v2_provider_prose`.

**Model call.** Same client, `task_hint="director.clip"` → specialist seat,
images `[previous_last_frame, opening_image]`, `max_tokens=2048`.

**Output schema.**

```json
{
  "prompt": "one prompt, <= 3400 chars",
  "kept_lines": ["every quoted dialogue line, verbatim"],
  "continuity": ["facts carried from the previous clip"],
  "skip": false,
  "reason": ""
}
```

3400 leaves room for `VIDEO_DIALOGUE_LEAD` and the overflow notice under the
4096 provider cap; the Seedance cap (2000) is enforced by the same validator
when `video_model_for_media_style()` picks Seedance.

**Validation before use (mechanical, no LLM).** Accept the director's prompt
only if: every must-keep dialogue line appears verbatim; every `t=` marker
appears and stays monotonic; the declared duration is unchanged; length is
under the cap for the routed model; no cast id, prop id or location that is
not in the package appears. Otherwise log `clip_director_rejected` with the
first failed check and ship the assembled prompt unchanged. This is what
keeps rule 1 honest for clips: Story Atom's motion and acting fields remain
the source of truth, the director may only make the prose more concrete
about the media that exists.

**Insertion.** Between `execute.py:2199` and `:2200`, before
`VideoClipInput(...)`. `_split_xai_video_prompt` at `video_clip.py:748` still
runs downstream, so the cap holds even if the validator is bypassed.

**Recording.** The `dialogue_extra` stamp (`execute.py:2265-2287`) gains
`director: {model, applied, prompt_chars, kept_lines, continuity, tokens,
usd, reason}`. Events: `clip_director_applied`, `clip_director_rejected`,
`clip_director_skipped`, `clip_director_failed`.

### D. Configuration and scope

- Two flags read in the media CLI process (the worker passes its env through):
  `MORPHEUSWIRE_FRAME_DIRECTOR` and `MORPHEUSWIRE_CLIP_DIRECTOR`, default
  `0` until the canary in Acceptance passes, then `1`. After WP-2 they become
  `settings().frame_director` / `.clip_director`. Document both in
  [[Environment Variables]].
- Scope: the frame director runs for `kind == "frame"` only in the first
  exploration cut. Comics are not "skip directors": [[ADR-012 Comic panel and page direction]]
  uses the same engine as **Panel Director**, then a later Page Director.
  The clip director remains film-only.
- Studio: no change. ADR-005 freezes the design; the Reports tab already
  lists any registered PDF.

### E. Cost

One text+vision call per frame and one per clip, each with two images and a
short JSON reply. Price it on the canary, not by guess: read
`morpheuswire_api_call_logs` rows for `handler in ("frame_director",
"clip_director")`, sum `estimate_token_cost`, and compare against the
per-frame and per-second media rates in `core/financials.py`. The directors
are worth shipping if the LLM cost per unit is a small fraction of the render
it steers; if it is not, drop the callsheet images to one sheet and the
last frame only. Credits flow through the existing token path
(`USD_PER_CREDIT_PAYG` at `core/financials.py:42-43`); no new charge slot is
needed for text calls.

## Steps

1. **Route.** `pipeline/llm/task_routes.py`: add `"director.frame"` and
   `"director.clip"` to `_TASK_HINT_ALIASES` mapped to `"specialist"`; export
   nothing new. Confirm `grok-4.3` accepts image parts with one call before
   anything else; if it does not, pin the director seat to the multimodal
   default via a `MORPHEUSWIRE_DIRECTOR_MODEL` seat.
2. **Envelope override.** `packages/instruction.py::enveloped_instruction`
   gains `details_override: str = ""`; when set it is passed to
   `compose_generation_prompt` in place of `package_instruction(package)`.
   `compose_generation_prompt` itself does not change. Test: an empty
   override produces byte-identical output for every existing fixture.
3. **In-scene order.** `pipeline/storyatom/packages/planner.py:278`: within a
   container, order frame items by `delivery_order` before the authored
   sequence, and add `StoryAtomGraph.frames_for_scene(scene_id)` returning
   frames sorted by `delivery_order` then cid. Test on the stress fixture that
   the planner order equals `video_context._frame_rows` order.
4. **Callsheet.** `pipeline/media/callsheet.py` with `build_contact_sheets(root,
   state, registry) -> list[Sheet]` (JPEG + legend) and
   `write_callsheet_pdf(root, job_key) -> Path`. Rebuild sheets after each
   `_stamp` of a frame; write the PDF from the worker's completion block and
   register it with `report_kind="callsheet"`. Tests: chip text equals the
   frame id; a sheet never contains a frame whose status is not ready; the
   PDF paginates at 6 per page and never writes under `frames/`.
5. **Frame director.** `pipeline/media/frame_director.py` as in A, with the
   schema as a module constant and a pure `compose_frame_direction_messages(...)`
   that tests can assert on without a network. Insert at
   `execute.py:2030-2046` behind the flag; skip when no completed frame
   exists yet (the first frame). `FrameInput.prior_frames_allowed` and the
   `reference_pack` gate change. Register the four events.
6. **Last-frame extraction.** `media/ffmpeg_runner.extract_last_frame(clip,
   out, *, offset_s=0.05)`; move `transition_clips._extract_frame_at` onto it.
7. **Previous clip lookup.** `pipeline/media/clip_plan.previous_clip(root,
   state, spec) -> PreviousClip | None` joining `ClipCut.delivery_order` with
   the `video_artifact_id` stamps and the `dialogue_extra` record.
8. **Clip director.** `pipeline/media/clip_director.py` as in C, inserted at
   `execute.py:2199-2200` behind the flag; extend the `dialogue_extra` stamp;
   register the four events.
9. **Validators.** `frame_director.validate(direction, *, required_ids,
   package_ids, shot_line, cap)` and `clip_director.validate(direction, *,
   must_keep_lines, markers, duration_s, cap)`, each returning the first
   failing check or `None`. Unit tests for each check, including a frame
   prompt that drops a cast id or changes the shot type, a clip prompt that
   drops one quoted line, and one that reorders `t=` markers.
10. **Flags and docs.** Worker child env passes both flags; `.env.example`
    and [[Environment Variables]] gain them; [[Media Layer]] gets a
    "Director layer" paragraph under the leaf → handler table saying the
    directors compose around leaves and never replace them; this note's
    `status:` moves to `active` when step 5 lands.

## Acceptance

- On a film canary with both flags on, the first frame's submitted prompt
  equals the authored envelope byte for byte; every later frame's
  `production_state` entry carries both the authored and the submitted
  prompt with `director.applied`, `rejected` or `skipped` and a reason; and
  the count of provider image renders equals the count of authorized frame
  items (no frame rendered twice, verified from `morpheuswire_api_call_logs`
  and `morpheuswire_media_item_charges`).
- Where the director named prior frames they shipped as `previous`
  references, visible in `input_asset_manifest`; where it named none, none
  shipped; no callsheet image appears in any provider request.
- `reports/Callsheet_<job>_<stamp>.pdf` exists, is registered as
  `report_kind="callsheet"`, lists every ready frame with its frame id as the
  heading, and contains nothing from a frame whose status is not ready.
- Every clip's `dialogue_extra.director` records `applied` or `rejected` with
  a reason; every quoted dialogue line in the package appears verbatim in the
  submitted prompt (`submitted_motion_prompt`); no submitted prompt exceeds
  4096 characters, and `xai_video_prompt_truncated` is never logged.
- With both flags off, prompts, reference lists and stamps are byte-identical
  to `main` on the same fixture (the envelope slot and the gate change are
  inert when empty).
- A comic canary runs neither director and registers no callsheet row.
- Director LLM cost per frame and per clip is recorded and reported in the
  PR against the render cost it steered.

## Open questions for the implementer

- Does `grok-4.3` accept image parts on the chat endpoint the client uses, or
  does the director seat need the multimodal default model? Answer with one
  call before step 5.
- Corrected-prompt length: authored length + 600 characters is a guess. The
  frame prompt has no cap of its own but the reference pack may spill text
  into a prompt-sheet image when `MORPHEUSWIRE_ENABLE_PROMPT_IMAGE` is on
  (`reference_pack.py:428-435`); measure whether the director pushes prompts
  over that threshold.
- Callsheet density: 24 cells at 480 × 270 assumes the vision model reads a
  1968 × 1700 sheet reliably. If frame ids are misread, drop to 12 cells and
  lean on the legend.
- Whether the clip director should also see the current container's
  contact sheet (cheap, adds one image). Left out of the first cut so the
  measured cost is the minimum.

Related: [[ADR-009 Director agents steer prompts on the Morpheus side]] · [[Media Layer]] · [[Story Atom Runner]] · [[ADR-004 Verifiers are advisory]] · [[WP-9 Sound Handler]] (same insertion discipline) · [[Execution Plan]]
