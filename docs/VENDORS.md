# Vendored repositories (`vendors/`)

Morpheus Wire vendors its sibling engines as git submodules so each one pins
and updates independently in git. Every submodule tracks a dedicated
`morpheus` branch on its upstream repository — upstream development continues
on its own main line, and the `morpheus` branch is the integration line this
repo consumes.

| Path | Upstream | Branch | Runtime role |
| --- | --- | --- | --- |
| `vendors/spatial_lang` | https://github.com/houseepoch/SpatialLang.git | `morpheus` | Provenance + update channel for the inline runtime boundary at `pipeline/spatial/spatiallang/` |
| `vendors/story_atom` | https://github.com/houseepoch/story-atom.git | `morpheus` | Reference implementation; the directing shape is encoded natively in `pipeline/ensemble/spec.py` |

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
  pinned `morpheus` commit. Set a service variable **`GITHUB_TOKEN`** (classic
  PAT or `gh` token with **`repo`** scope on `houseepoch/story-atom`) on **web**
  and **worker** so that private clone succeeds. Without the token the image
  build fails early with a clear message.
- **spatial_lang** may stay uninitialized when preferred spatial is off;
  doctor checks report `warning`, not `failed`, for an empty spatial submodule.

## Updating a vendor (pin bump)

1. Land changes upstream, then advance the vendor's `morpheus` branch (for
   example `git checkout morpheus && git merge main && git push` in the vendor
   repo — story-atom merges from `v.002`).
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

- Branch pin: **`morpheus`** @ `d17dcce181ffbfafa4ad509dd9d57cea543a5d9a`
  (*Merge pull request #24 from houseepoch/main* — canonical naming, staging and
  composition contracts on top of the authored-units / knowledge-state and
  dialogue work of the previous pin). Bump only via deliberate submodule update
  + MW translate tests. Must match `STORY_ATOM_REF` in `Dockerfile` and the
  default in `scripts/restore_story_atom.sh` for Railway.
- What this pin adds over `1349dfc` (28 commits). Every graph change is
  **additive and optional** — `policy.py` is untouched, so `PHASE_ORDER` and
  the per-scope plans below are unchanged, and MW reads the same file contract:
  - Entities carry `aliases`: every other spelling the source uses (speaker
    cues, short names, nicknames). Mechanical passes resolve source text to an
    id through these, so a spelling that fits two entities resolves to neither
    — a shared surname must not be listed on both.
  - A location that is the inside of an object the story enters (a shuttle, a
    carriage, a lift) carries `prop_id`, and the `prop_*` node carries
    `location_id`; both nodes exist and point at each other.
  - Frames may declare `position_sector` (which of six sectors the lens stands
    in; omitted means the ordinary coverage setup opposite `facing_direction`)
    and `cross_axis` (a deliberate 180-degree line cross). `axis_flags` reads
    `cross_axis` exactly, so an *undeclared* 3-step camera jump between
    consecutive frames of a beat is reported as `axis_crossed` rather than
    passed through as intent.
  - Agent prompt blocks are ordered by how often each changes, for prompt-cache
    hits, and `beats` no longer pays twice for the same two blocks.
  - The world prompt is tightened around the scout role, culture prose and
    extras. Culture stays **agent-internal** — it feeds wardrobe authoring and
    does not belong on the graph or in Studio.
- **Railway *does* carry a `STORY_ATOM_REF` service variable, on both `web` and
  `worker` in `production`.** This section previously asserted the opposite.
  Measured 2026-08-06 with `railway variables --service web --environment
  production --kv` and the same for `worker`: both were set to
  `1349dfcceedeef6268a23204a3c08b25992e0a78`, the pin *before* this one.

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
  one side of the merge whichever order you choose.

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
