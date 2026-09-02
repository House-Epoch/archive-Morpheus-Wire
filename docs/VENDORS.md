# Vendored repositories (`vendors/`)

Morpheus Wire vendors its sibling engines as git submodules so each one pins
and updates independently in git. SpatialLang tracks the upstream `morpheus`
integration branch; story-atom tracks upstream `main`.

> For story-atom specifically, the README carries the **contact-point map, the
> Python 3.11/3.12 trap, and a before-you-are-done checklist** — start there
> when bumping the pin, and use `scripts/bump_story_atom.py` so the gitlink and
> `vendors/STORY_ATOM_REF` can never disagree. This file explains *why* the
> current pin exists; the README explains *how* to change it safely.

| Path | Upstream | Branch | Runtime role |
| --- | --- | --- | --- |
| `vendors/spatial_lang` | https://github.com/houseepoch/SpatialLang.git | `morpheus` | Provenance + update channel for the inline runtime boundary at `pipeline/spatial/spatiallang/` |
| `vendors/story_atom` | https://github.com/houseepoch/story-atom.git | `main` | Reference implementation; the directing shape is encoded natively in `pipeline/ensemble/spec.py` |

## Runtime contract

**No runtime code imports from `vendors/`** (no `from vendors...` / no
`sys.path` hacks). Behavior differs per vendor:

- **SpatialLang** executes through the in-process Python boundary at
  `pipeline/spatial/spatiallang/` feeding the packaged `native3d` engine. The
  boundary's provenance — source commit plus SHA-256 pins for the registry and
  generated BUILD/ACTS prompts — is recorded in
  `pipeline/spatial/spatiallang/VENDOR.md` and must match the submodule.
  Hashes use LF-normalized content (git blob equivalent), so `core.autocrlf`
  checkouts compare correctly. Fresh clones without the spatial submodule
  still run when spatial is off (default).
- **story-atom** is required for the default story engine (`storyatom`).
  Morpheus spawns it as a **subprocess** (`python -m storyatom`,
  `cwd=vendors/story_atom`, sandbox under each project dir). Without an
  initialized submodule, atom outline / script / frame authoring raises
  `StoryAtomUnavailableError`. Opt-in `storyEngine=ensemble` does not need it.

Verification lives in `core/vendor_pins.py` and is filesystem-only (no git
subprocess, no network), so it stays valid for offline unit tests'
socket blackout:

- `python -m pipeline.testbed --doctor` — `vendor_spatial_pin`,
  `vendor_spatial_artifacts`, `vendor_story_atom`, and warning-level
  `node_runtime` checks, plus a full `vendors` status block in the payload.
- Every recorded testbed run adds a `vendor lineage` check to its stage
  evidence (and therefore to the PDF report). Uninitialized submodules pass
  with a note; an initialized submodule that disagrees with the recorded pin
  fails the check so drift cannot go unnoticed.

## Getting the code

```
git clone --recurse-submodules https://github.com/houseepoch/morpheuse-wire.git
# or, in an existing checkout:
git submodule update --init
```

All three repositories are private: CI and deploy targets (Railway, GitHub
Actions) need explicit access to the vendor repos to clone submodules.

- **story-atom must be present in worker/web images** for the default story
  engine. Railway GitHub clones do **not** populate submodule trees; the
  Dockerfile restores `vendors/story_atom` at build time by cloning the
  pinned `main` commit. Set a service variable **`GITHUB_TOKEN`** (classic
  PAT or `gh` token with **`repo`** scope on `houseepoch/story-atom`) on **web**
  and **worker** so that private clone succeeds. Without the token the image
  build fails early with a clear message.
- **spatial_lang** may stay uninitialized when preferred spatial is off;
  doctor checks report `warning`, not `failed`, for an empty spatial submodule.

## Updating a vendor (pin bump)

1. Land changes upstream on the vendor branch this repo tracks (`morpheus` for
   SpatialLang, `main` for story-atom).
2. In this repo: `git submodule update --remote vendors/<name>` (or
   `git -C vendors/<name> checkout <sha>` to pin an exact commit).
3. `vendors/spatial_lang` only:
   - `python scripts/sync_spatial_vendor.py` (check mode) shows which pinned
     artifacts drifted.
   - Review `git -C vendors/spatial_lang diff <old-pin> <new-pin>` and port
     engine/renderer changes into `pipeline/spatial/spatiallang/` by hand —
     `src/render/softpng.mjs` and `spec/v38-conformance-matrix.json` carry
     deliberate wire-side adaptations and are never blind-copied.
   - `python scripts/sync_spatial_vendor.py --apply` copies the pinned
     artifacts (registry + BUILD/ACTS prompts), refreshes the
     `agent_prompts/spatial3d/` copies and prompts manifest, and rewrites the
     `VENDOR.md` pin block from the new submodule state.
4. Validate: `python -m pipeline.testbed --doctor` and `python -m pytest`.
5. Commit the submodule gitlink, synced artifacts, and `VENDOR.md` together in
   one commit so the pin history stays atomic.

Rolling back is the same flow with an older `<sha>` in step 2.

## Vendor quick reference

### SpatialLang (`vendors/spatial_lang`, Node >= 22)

- `npm ci` inside the submodule is a hard prerequisite (three.js is served
  from `node_modules`).
- HTTP surface: `node server.mjs` (default port 4173) — `GET /health`,
  `GET /api/status` (returns the per-process request token that all
  `POST /api/*` calls must echo in `x-spatiallang-token`),
  `POST /api/compile`, `POST /api/storyboard`, `POST /api/bundle`,
  `POST /api/agent/generate` (needs `XAI_API_KEY`).
- Library surface (bypasses HTTP size clamps): deep-import
  `src/mtl/compiler.mjs` (`compileSpatialLang`), `src/registry.mjs`
  (`loadRegistry`), `src/render/softpng.mjs` (`buildStoryboard`). Internal
  paths resolve via `import.meta.url`, so submodule placement is safe.
- GLB export is browser-only (viewer `exportWorldGlb`); there is no
  server-side GLB path.
- `scripts/agent-eval-10.mjs` and the xAI bench scripts write evidence inside
  the repo and will dirty the submodule tree — avoid running them from
  `vendors/spatial_lang`.

### story-atom (`vendors/story_atom`, Python >= 3.10)

- Tracks **`main`** @ `9bcb6ca3075d27a5b44e348310610b83c3386d88`. Bump via
  `python scripts/bump_story_atom.py` after checking out the vendor sha.

  `9bcb6ca` (current story-atom main) keeps the merged Clip Acting/Motion agent,
  clears stale hydrated failure state after a successful resumed run, and uses
  Windows-safe filenames for long dialogue source-slice calls. The earlier
  `8d933f7` baseline merges Clip Acting and Motion into one
  `video_performance_agent`, validates Motion/speech contracts, and keeps the
  on-screen-text clause in the performance reasoning seat. Live video_generation
  no longer dies on a structurally unreadable `video_acting_agent` wave while
  Motion is a separate call. Morpheus still consumes packaged leaves and does
  not invent story meaning.

  `bea1017` makes the video plan frame aligned:
  exactly one ordered clip per approved frame, 2–10 second primary durations,
  and a 2-second preference for quick visual beats. Planner and the performance
  agent receive the same rendered storyboard context; validation fails closed on
  multi-frame clips. Morpheus still consumes packaged leaves and does not
  invent story meaning.

  `3dfd617` retires `video_prompt_agent` and rewrites Acting / Motion prompts
  for clip-local generation prose. The live video path is the v2 trio: Clip
  Planner, Acting, Motion. Morpheus still consumes packaged leaves and does
  not invent story meaning.

  `23513e1` keeps the SPK/DLGX speech model and removes the old Wave-8
  video-leaf blocker. Source `dlg_` is chunked into mechanical `spk_` tags
  (<=15 words); native `dlgx_` stays `dlgx_`. Chrono spaces each tag as its
  own happening. Clip Planner / Acting / Motion patch
  `video_{first approved frame}` as a mailbox and no longer refuse when a
  pre-existing Wave-8 opener leaf is missing. Expand writes one `exp_main`
  prose node. Morpheus consumes packaged leaves and does not invent story
  meaning.

  `ae812c0` (story-atom #89) adds optional `expand_prompt_agent` at wave 0.5.
  Intake `--expand-prompt` writes one `exp_` prose treatment before Wave 1.
  STRICT and an unset flag leave the existing pipeline unchanged. Morpheus
  still does not invent story meaning.

  `2ed971d` (story-atom #88) refactors agent prompts around role / thinking /
  emit ownership. Wave 8 is mechanical `assemble()` only — no `package_agent`
  LLM. Chrono treats each `chr_` as one happening; DLGX is one whole-story
  pass and BALANCED may write playable lines for implicit verbal interactions.
  Frame stays one stateless still per `evt_`. The clip-plan mailbox is
  `video_{first approved frame}`; a missing older Wave-8 opener leaf is not a
  packaging fault. Morpheus still consumes packaged leaves and does not invent
  story meaning.

  `7d472e1` (story-atom #87) indexes existing `age_` and `mode_` nodes when
  packaging references. A wardrobe that cites an age the cast already wrote,
  or a `mode_` whose owned cid names its prop, is packaged even if the parent
  list omitted it. Morpheus still does not invent ages or modes.

  `35f6f9d` (story-atom #86) makes location interiors and exteriors mandatory
  in the role and emit prompts. When a roster declare is refused for unpaid
  wrap bags, those exact `loc_` ids are asked again to author the views.
  Morpheus does not invent wrap prose.

  `c5d48f8` (story-atom #85, merged) tells Motion to write photographed
  time-stamped action that fills the planner duration, Acting to stamp spoken
  lines on the same clock, and the runner to attach one numbered scene grid.
  Tags stay on `references.required` plates. Morpheus merges both halves into
  one clip prompt and does not paste `timeline[]` JSON into the provider
  request.

  `2f7c512` (story-atom #84, merged) tells `location_agent` that flags bind
  bags: an entered building with no minted rooms must carry a radial wrap on
  the `loc_` itself, and the runner refuses the 0824 flag-without-bag emit.
  Frame and blocking picture prompts stay stateless and name-and-tag only;
  location wrap prose remains allowed.

  `1c8967c` (story-atom #83, merged) tells `clip_planner_agent`, `video_acting_agent`,
  and `video_motion_agent` that timestamps, dialogue IDs, and bearing keys are
  scheduling, never on-screen text, and that clip planner must put bound
  `cast_state` and `location_reference` plates on `references.required`. Motion
  was allowed to write `during dlg_0041` as directing prose; a video model
  reads that literally.

  `64d430e` carries two frame-package fixes that MW consumes directly:
  `frame_prompt()` walks `position` into prose instead of `str()`-ing the dict
  (live prompts were shipping a Python repr complete with the `mark`/`from`
  authoring provenance), and `picture_reference_bindings()` now emits the
  `reuse` binding Blocking already authored, so a shot declared a continuation
  can render from the picture it continues. The binding is optional, so frames
  without a continuation keep their existing reference hash — verified: the
  package smoke trace hash is unchanged across this bump.

  **Pin source of truth (since 2026-08-19): `vendors/STORY_ATOM_REF`.** That
  one file is what the image build reads (`scripts/restore_story_atom.sh`,
  when no `STORY_ATOM_REF` deploy variable is set), what the runtime reads
  (`core.vendor_pins.STORY_ATOM_PINNED_REF` is loaded from it), and what
  `tests/test_story_atom_vendor_pin.py` compares to the submodule gitlink.
  The Dockerfile `ARG STORY_ATOM_REF` is deliberately empty and the restore
  script has no baked default — those used to be two further hand-edited
  copies, and #530 bumped the submodule without them, shipping a stale vendor.
  **A bump is exactly two edits: `git submodule update`/commit the gitlink, and
  write the same sha into `vendors/STORY_ATOM_REF`.** `core.vendor_pins`
  compares the installed stamp against that value at runtime, so a mismatch
  fails phase 1 on `vendor lineage` rather than on anything that points at the
  real cause.
- This pin also retains the changes introduced after `d17dcce`. **`policy.py`
  did change in that earlier line** — the previous two bumps left it alone — but only by *deleting* the
  comic page budget. `PHASE_ORDER` and both `phase_plan`s below are byte-for-byte
  what they were, so the phases MW sends are still the phases the vendor knows
  and the file contract is unchanged:
  - `ScopePolicy.page_count` (22 for comic) and `RunPolicy.page_band()` are
    **gone**, not retuned. A page budget failed in both directions on live runs:
    a 52-line pitch told a complete story in 13 pages and reached the 18-page
    floor by replaying five pages of its own middle, and a 479-line script
    dropped 356 lines to stay under the 33-page ceiling — 356 errors, re-asked
    four times, unfixable, because 479 lines do not fit 33 pages at any
    believable balloon density. Padding and dropping were both the *compliant*
    answer, which is the tell that the constraint was wrong rather than the
    agent. What bounds an issue now is coverage — every sequence drawn, every
    supplied line placed — and the revision loop re-asks on those instead of on
    a page count. Both symbols are replaced by comments explaining why they must
    not come back; a band that always evaluates to nothing invites somebody to
    set 22 again. **Nothing in MW read either symbol**, and short film is
    untouched — its scene and beat bands still bound it, because committing to a
    length is what a short is.
  - Scope adherence still reports how long an issue ran, now marked `unbanded`:
    worth knowing, never drift, since a measure with no band cannot drift from
    one.
  - A supplied image is read once by the world phase and becomes a graph node
    routed to the agents working on the entity it pictures. Images used to
    arrive as an ordered run of unlabelled parts while the prompt asked for an
    `asset` field naming one, so with more than one image that field was a guess
    — and a guess there files one character's description under another's
    picture. A `SUPPLIED IMAGES` manifest now names them in attachment order and
    `asset` resolves by id, filename or stem. `references` is added to
    `world.schema.json`, where the prompt was already asking for it.
  - An image that was uploaded and never written down used to look identical to
    an image never sent; `reference_asset_unread` now says so, alongside
    `reference_asset_unknown` and `reference_asset_unnamed`. The 8-image cap was
    a bare slice, so a run that uploaded twelve read eight in silence — it now
    reports what it dropped. (These are Story Atom graph error codes; they are
    unrelated to MW's own similarly-named `reference_asset_*` state reasons.)
  - The page prompt names dialogue coverage in its opening charge rather than
    leaving it to the lettering section, and rule 9 adds a per-page ceiling of
    300 characters of dialogue with the remedy stated. **Prompt guidance only —
    nothing measures it**, so an issue that exceeds it is not reported.
- **Railway *does* carry a `STORY_ATOM_REF` service variable, on both `web` and
  `worker` in `production`.** Re-measured 2026-08-06 with Railway CLI 4.37.3,
  `railway variables --service web --environment production --kv` and the same
  for `worker`: both read `d17dcce181ffbfafa4ad509dd9d57cea543a5d9a`. They were
  moved with #316, not left at the `1349dfc` recorded there, so the drift is one
  pin and not two. `dev` and `stable-checkpoint` do not carry the variable at
  all — this is a `production`-only override on those two services.

  **2026-08-07 (`b54fd35` bump): the variable is being DELETED on both
  services**, which is the preferred fix below rather than another hand-moved
  value. Sequencing matters and is the safe direction: the code pin
  (now `vendors/STORY_ATOM_REF`; at the time `ARG`, `STORY_ATOM_PINNED_REF`
  and `restore_story_atom.sh`) merges to `main`
  first, and only then is the variable removed. The rebuild that the delete
  triggers installs whatever the `ARG` names, which by then is `b54fd35` — the
  sha the merged code expects — so there is no lineage window in that order.
  Deleting first would leave the running services rebuilding onto the old
  `ARG` value.

  Confirmed empirically on this bump: after #324 merged the `ARG` and the
  submodule pointer, `GET /version` still reported
  `storyAtomRef = storyAtomPinnedRef = 78b8745`, i.e. the production image was
  still built from the variable's sha and not the repo's. That is exactly the
  override this section warns about, observed rather than inferred.

  `railway.json` builds the Dockerfile, but a service variable is mapped to the
  matching build `ARG`, so **the dashboard value wins over the `ARG` default
  above** and pins the image to whatever vendor it names. It has to be moved by
  hand with every bump here, or the deploy installs a Story Atom the repo is not
  written against. This is the deploy variable the `core.vendor_pins` comment
  blames for four days of trailer `cut` / comic `pages` argparse deaths; it was
  never removed, only set to a value that happened to agree.

  **Preferred fix: delete the variable on both services** so the Dockerfile
  `ARG` is the single source of truth and the pin tracks this repo forever. It
  is also the only sequencing with no mismatch window — the `ARG` on `main` is
  correct both before and after a bump merges, whereas a variable is wrong on
  one side of the merge whichever order you choose. Failing that, set both to
  `110a6016c4879ec41d534b5cc857feed529e5bfa` when this merges:

  Syntax below is Railway CLI 4.x, which took `variables set` / `variables
  delete` subcommands. There is no `--unset` flag, and the top-level `--set`
  flag is legacy; earlier revisions of this section documented both and neither
  would have run.

  ```sh
  # preferred — the ARG then tracks the repo forever, and no future bump needs this step
  #             ← preferred after the code pins merge
  railway variables delete STORY_ATOM_REF --service web    --environment production
  railway variables delete STORY_ATOM_REF --service worker --environment production

  # or, keeping the override, move it with this bump
  railway variables set STORY_ATOM_REF=110a6016c4879ec41d534b5cc857feed529e5bfa \
    --service web    --environment production --skip-deploys
  railway variables set STORY_ATOM_REF=110a6016c4879ec41d534b5cc857feed529e5bfa \
    --service worker --environment production --skip-deploys
  ```

  **`delete` does NOT trigger a rebuild — measured, 2026-08-07, CLI 4.37.3.**
  This section previously claimed it always does, reasoning from the absence of
  a `--skip-deploys` flag. It does not: after deleting the variable on both
  services, `railway deployment list` showed no new deployment on either, and
  the running image kept the vendor the deleted variable had named
  (`storyAtomRef` `78b8745` against `storyAtomPinnedRef` `b54fd35`, i.e.
  `storyAtomPinMatches: false` — a live lineage mismatch that fails phase 1).

  So the delete must be followed by an explicit rebuild. `railway redeploy` is
  NOT it: that re-releases the existing image digest, so the cached vendor
  layer comes back with it. Land a commit on `main` instead — a real build is
  the only thing that re-reads the `ARG`.

  `set` takes `--skip-deploys`. Deleting is still safe to do at any time on a green
  `main` — the rebuild installs whatever the `ARG` names, which is by definition
  the sha the checked-out code expects.

  `core.vendor_pins` compares the installed stamp against
  `STORY_ATOM_PINNED_REF` at runtime and the phase-1 evidence check fails on
  drift, so an override shows up as a `vendor lineage` failure naming both shas
  rather than as mismatched output. `GET /version` answers it directly:
  `storyAtomRef`, `storyAtomPinnedRef`, `storyAtomPinMatches`.
- **Runtime dependency for the default story engine:** the ensemble runner
  spawns ``python -m storyatom`` with ``cwd=vendors/story_atom`` (subprocess;
  no Python import of the package). Deploy images and local checkouts must
  include an initialized submodule or atom outline / script / frame authoring
  fails with ``StoryAtomUnavailableError``.
- Script-driven, not pip-installable: run `python -m storyatom ...` with
  `cwd=vendors/story_atom` (or put the submodule root on `PYTHONPATH`).
- Phases are **per scope**, not one list. `PHASE_ORDER`
  (`world story enrich scenes cut beats pages frames package`) is the superset
  across every scope; the plan a run actually executes is
  `policy.SCOPES[<scope>].phase_plan`:
  - film / short-film: `world story enrich scenes beats frames package`
  - comic: `world story enrich scenes pages package` — `pages` replaces **beats
    and frames**, authoring the whole issue in one pass
  - trailer: `world story enrich cut frames package` — `cut` replaces **scenes
    and beats**, selecting and reordering shots instead of decomposing a story
  `cut` and `pages` both write the same graph paths their replaced phases did
  (`graph/scenes.json`, `graph/beats.json`, and for `pages` also
  `graph/frames.json`), so the file contract MW reads is unchanged.
  `--phases` is validated for membership and DAG order but is **not** filtered
  against the scope, so asking a trailer for `scenes` silently runs the wrong
  pipeline. `--from-phase` *is* scope-checked and raises. Intake must have
  happened once per project (`source/source_grid.json`).
- Contracts MW must honor after this pin: speaker-blocked `dialogue_block`,
  nested `cast_age_state` / `prop_state`, hierarchical location
  interior/exterior + scale, scene-scoped beat ids, and `atmosphere` as an
  **object** of named channels (`mood`, `light`, `sound`, `life`, `palette`,
  `weather`, `tone`, …) resolved down the world → scene → beat → frame cascade.
  The old free-prose `atmosphere` string is now the `life` channel; a
  translator that stringifies the object emits a dict repr into the prompt.
  `pipeline/storyatom/translate._atmosphere_text` renders the object to the
  prose slot `BeatNode.atmosphere` / `FrameNode.atmosphere` still hold, in a
  fixed channel order because the graph content hash covers that text.
- **How MW splits the plan across its three delegation stages**
  (`pipeline/storyatom/adapter._SCOPE_STAGE_PHASES`, asserted against the
  vendor's own `policy.SCOPES` by `tests/test_storyatom_scope_contract.py`):

  | scope | stage 1 (atom outline) | stage 3 (post-reference) | stage 4 (post-script) |
  | --- | --- | --- | --- |
  | film / short-film | `world story enrich scenes` | `beats` | `frames` |
  | comic | `world story enrich scenes` | `pages` | — |
  | trailer | `world story enrich` | `cut` | `frames` |

  A trailer's stage 1 stops after `enrich` because `cut` selects across the
  whole graph and has nothing to segment beforehand; its stage-3 precondition
  is therefore `graph/entities.json` rather than the scenes it never authors.
  A comic has no stage 4 — re-running `frames` would overwrite the authored
  issue with per-event shots — so `run_stage4` reports a no-op result.
  Comic page geometry (`beat.layout.page`) is translated into `graph.pages`,
  which `media_plan.comic_page_render_set` prefers over its mechanical scene
  buckets.
- **Because `pages` replaced beats *and* frames, a comic renders differently.**
  The page is the render unit, not a composite of separately rendered panels:
  `media_runtime.render_pages` draws each page in one call from the panel prose
  Story Atom authored onto the frame records, plus the cast / location / prop
  references, at the `comic_page` spec (3:4, 4K — a page is the deliverable
  and nothing conditions on it, which is what caps a frame at 1K). A
  comic-only mix therefore renders no frame images at all
  (`media_plan.FRAME_RENDER_SCOPES`), spends nothing on the `frames` stage,
  and shows neither a Frames tab nor a Video tab in Studio. A mix that also
  ships film or a trailer still renders frames for those lanes, and the pages
  pick that panel artwork up as extra references.
- Set `STORYATOM_SANDBOX_ROOT` to an **absolute path outside the submodule**
  so project sandboxes never pollute the vendored checkout.
- Provide `XAI_API_KEY` (phases world/story/scenes/beats/cut/pages, plus the
  DeepSeek fallback) and `DEEPSEEK_API` (frames) through the parent process
  environment — the submodule ships no `.env`, and values are referenced by
  key name only, never copied into configs or logs. As of this pin `enrich`
  routes to xAI rather than DeepSeek, xAI takes over any call DeepSeek cannot
  serve, and provider key names are resolved case-insensitively, so a variant
  spelling like `Deepseek_api` no longer silently reroutes a whole phase.
- `package`, `status`, and `usage` subcommands are offline and safe anywhere.
