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

1. Land changes upstream, then advance the vendor's `morpheus` branch.
2. In this repo: `git submodule update --remote vendors/<name>` (or
   `git -C vendors/<name> checkout <sha>` to pin an exact commit).
3. `vendors/spatial_lang` only: run the spatial sync/check flow documented by
   `scripts/sync_spatial_vendor.py` and review the inline boundary changes.
4. Validate `python -m pipeline.testbed --doctor` and focused tests.
5. Commit the submodule gitlink and all Story Atom pin declarations together.

Rolling back is the same flow with an older `<sha>` in step 2.

## Vendor quick reference

### SpatialLang (`vendors/spatial_lang`, Node >= 22)

- `npm ci` inside the submodule is a hard prerequisite.
- HTTP surface: `node server.mjs` (default port 4173).
- Library surface is exposed through the vendored implementation and the inline
  Morpheus boundary.

### story-atom (`vendors/story_atom`, Python >= 3.10)

- Canonical pin: **`main`** @ `8ccce262e84e25589752c31b59474e1ccc6bcdb6`.
- This includes #50 generation packages, #56 authored-handoff alignment, and
  #57 clip-local video opener prompt enforcement.
- `video_prompt_plan` is container-wide structured clip ownership and may be
  copied identically onto clip opener leaves.
- `video_prompt` is clip-local provider-facing prose on exactly the opener of
  that primary clip. Covered frames do not get their own primary prompt.
- `video_extension_prompts` contains at most one continuation for that same
  clip, derived from its own extension contract/timeline.
- Story Atom validation now rejects sibling-clip dialogue leakage in opener or
  extension prompt prose before packages are considered provider-ready.
- Morpheus still defensively consumes structured clip timeline/dialogue so
  historical handoffs cannot make sibling speech authoritative.
- This SHA must match all authoritative Morpheus pins:
  - `vendors/story_atom` gitlink
  - `Dockerfile ARG STORY_ATOM_REF`
  - `core/vendor_pins.py::STORY_ATOM_PINNED_REF`
  - `scripts/restore_story_atom.sh` default
- Railway images stamp the installed Story Atom commit in
  `vendors/story_atom/.story_atom_ref`; `core.vendor_pins` compares that stamp
  against the pinned ref so deploy override drift fails visibly.
- Runtime dependency for the default story engine: Morpheus spawns
  `python -m storyatom` with `cwd=vendors/story_atom`; this remains a subprocess
  boundary, not a Python import boundary.
