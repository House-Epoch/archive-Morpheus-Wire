# NarrativeGraphV5 Retirement and Story Atom Package Cutover

This document is the implementation northstar for removing NarrativeGraphV5 from Morpheuse Wire's live runtime and replacing it with direct Story Atom package consumption.

## Core boundary

Morpheuse Wire must stop maintaining a second authored/narrative graph between Story Atom and media generation.

Northstar:

> **Story Atom owns story inference, authored creative truth, and deterministic generation packages. Morpheuse Wire owns the user-guided production/orchestration domain around that truth: package intake, reference/media binding, approval/gates, jobs/queues, providers, storage, spend, production state, artifact lifecycle, and UI production state. No Morpheuse Wire runtime layer may re-author or reconstruct Story Atom meaning.**

Target architecture:

```text
STORY ATOM
  authored graph
       |
       v
  deterministic packages
       |
       +-- cast_base_package
       +-- cast_variant_package(age/state)
       +-- image/frame_package
       +-- clip/video_package
       +-- comic/page_package
       |
       v
MORPHEUSE WIRE
  package intake / validation
       |
  reference + artifact resolver
       |
  production_state
       |
  spend + queue/job orchestration
       |
  provider handler inputs
       |
  external media providers
       |
  generated artifacts
```

There is no `NarrativeGraphV5` layer in the target runtime.

## What is being retired

Retire NarrativeGraphV5 as all of the following:

- media-generation input;
- workspace production source;
- provider prompt reconstruction source;
- cast/location/prop render-plan source;
- frame render-plan source;
- video-clip render-plan source;
- comic-page render-plan source;
- dirty/invalidation truth;
- spend-plan semantic input;
- export semantic input;
- agent edit/render shadow graph;
- cross-service contract between Story Atom and Morpheuse Wire.

A compatibility or historical migration helper may exist only if it is completely isolated from live production imports. The end state should make deletion of `pipeline/graph/v5/` possible and desirable.

## What survives

### Story Atom subprocess/vendor boundary

`pipeline/storyatom/adapter.py` remains the process boundary to the vendored Story Atom service. It should evolve to harvest/package Story Atom's canonical package outputs rather than translating them into graph-v5.

### Morpheus production state

`pipeline/storyatom/production_state.py` is directionally correct and survives as Morpheus-owned operational truth keyed by Story Atom CIDs/package item ids.

It should contain things such as:

- generated artifact id/path;
- storage bucket/object path;
- generation status;
- provider/model used;
- media style / execution settings;
- input package hash;
- reference-binding hash;
- cost/spend metadata;
- retry/error metadata;
- dirty/stale reason;
- production timestamps.

It must not become a new narrative graph.

Remove v5 backfill from live flow once migration is complete.

### Provider handlers

Preserve the provider-handler layer and its routing infrastructure:

- cast image generation;
- cast state/variant img2img;
- frame/image generation;
- comic page generation;
- video clip generation/extension;
- provider/model routing;
- resolution/aspect rules;
- external API adapters;
- execution retries/error handling where appropriate.

Handlers execute already-authored packages. They do not reconstruct Story Atom semantics.

### Spend / queue / storage / observability

Morpheuse Wire continues to own:

- quoting and spend authorization;
- queued generation jobs;
- concurrency;
- retries;
- storage upload/persistence;
- production progress;
- provider telemetry;
- UI status;
- generated artifact lifecycle.

These layers should key off package items / Story Atom canonical ids instead of NarrativeGraphV5 nodes.

## Story Atom package intake

Introduce a first-class package reader/registry in Morpheuse Wire.

It must:

1. locate the current Story Atom package artifacts for a project;
2. validate package family/schema/version structurally;
3. expose typed Morpheus-side package views;
4. preserve Story Atom package ids and canonical ids exactly;
5. never rewrite authored prompt strings;
6. never infer missing creative data;
7. fail/report an upstream package gap if required package content is absent;
8. support deterministic package hashes for staleness/dirty checks.

The package reader is a transport/validation layer, not an authoring layer.

## Package families Morpheus must consume

### Cast base package

Two Story Atom source modes are expected:

- `generated`: full visual construction prompt/details supplied by Story Atom;
- `supplied`: user reference image is identity truth and no competing physical reconstruction prose is used.

Morpheus responsibilities:

- bind supplied asset when source mode is supplied;
- execute generated base when source mode is generated;
- persist resulting root reference artifact in production state;
- expose the root reference to child variants.

### Cast variant package

Variant kinds:

- age;
- state/wardrobe.

Each variant is stateless and declares an explicit parent reference/package.

Morpheus responsibilities:

- resolve parent artifact;
- send parent reference + Story Atom delta prompt to provider;
- persist child artifact keyed to its canonical variant target;
- never re-expand full character physical identity after the parent reference exists;
- never choose age/state/wardrobe itself.

Generation tree:

```text
cast_base
   |
   +-- age(primary)
   |      +-- state A
   |      +-- state B
   +-- age(other)
          +-- state C
```

### Image/frame package

Morpheus receives:

- package metadata identifying canonical entities and final age/state/mode bindings;
- one Story Atom-authored plaintext image prompt;
- canonical reference ids needed for asset lookup.

Morpheus responsibilities:

- resolve cast age/state reference artifacts;
- resolve xtr/crd reference artifacts where available;
- resolve location/sublocation references;
- resolve prop/mode references;
- pass those reference images separately to the provider;
- pass the Story Atom plaintext prompt unchanged apart from provider-envelope formatting that does not alter semantics;
- persist the resulting image artifact to production state.

Do not mechanically inject entity descriptions into the frame prompt.

### Clip/video package

Clip, not frame, is the video generation ownership unit.

Morpheus receives:

- clip id and sequence;
- ordered `frames_consumed[]`;
- primary duration;
- optional extension and extension duration;
- visible/referenced entity bindings;
- Story Atom-authored primary/extension prompt strings;
- resolved exact dialogue/voice/audio FX already serialized by Story Atom package compilation;
- provenance metadata for trace/debug.

Morpheus responsibilities:

- resolve ordered frame image artifacts as video references;
- execute one primary provider call per clip;
- execute optional continuation/extension according to the package;
- preserve explicit durations;
- preserve reference order;
- persist clip-family primary/extension artifacts/status;
- never repartition clips or rewrite timing/performance.

Remove one-frame-per-video assumptions from runtime and API models.

### Comic/page package

Comic generation is page-level:

```text
page_
  -> panel_
```

Morpheus receives:

- page sequence/id/number/side/spread/tiling;
- page-level entity/reference union;
- ordered panel records;
- each panel's visual prompt and structured lettering/SFX-lettering data;
- final age/state/mode/reference metadata.

Morpheus responsibilities:

- resolve the page's required reference assets;
- map package page/panel structure to the selected comic provider workflow;
- preserve Story Atom-authored tiling, panel order, dialogue text, lettering style and SFX lettering;
- persist the final page artifact keyed by `page_` id.

Do not create a second public frame hierarchy for comics.

## Production state becomes the operational join

The live join is:

```text
Story Atom package item
        +
Morpheus production_state[item/cid]
        +
resolved reference artifacts
        =
current generation job readiness
```

Production state should record package/input identity using hashes/version fields, e.g.:

```text
input_package_hash
reference_binding_hash
artifact_id
status
provider
model
```

When either package content or referenced parent assets change, Morpheus can mark/regenerate the affected production item without maintaining a narrative shadow graph.

## Dirty and invalidation replacement

Replace graph-v5 dirty/invalidation semantics with package-item production invalidation.

The runtime may determine staleness mechanically from:

- package id/cid;
- package hash/version;
- reference asset ids/hashes;
- production-state input hashes;
- explicit user replacement/edit events;
- provider artifact status.

Runtime may not infer a creative dependency that Story Atom did not declare.

Where dependency propagation is required, consume Story Atom's declared package/reference relationships rather than reconstructing story semantics in Morpheus.

## Workspace / Studio read model

The Studio should stop reading NarrativeGraphV5 as the combined source of authored + production truth.

Target UI read model:

```text
Story Atom canonical artifacts/packages
          +
Morpheus production_state
          +
artifact storage metadata
          =
Studio project view
```

Authored information comes from Story Atom.
Production information comes from Morpheus.
Do not copy authored Story Atom prose into another mutable narrative graph merely so the UI can display it.

## Edits and regeneration

Do not preserve v5 merely as an edit surface.

Classify edits by ownership:

- authored/semantic edit -> Story Atom / Story Atom-owned override/invalidation path;
- production-only edit (retry, provider, selected output, artifact replacement, supplied reference upload, generation settings allowed by product policy) -> Morpheus production state;
- image-local edit that intentionally changes only an artifact -> Morpheus artifact/edit lane, with explicit lineage to the canonical Story Atom package item.

Never silently bake a Morpheus artifact edit back into Story Atom authored truth.

## API / job model migration

Replace graph-node-shaped generation APIs/jobs with package-shaped requests.

Preferred conceptual request units:

```text
GenerateCastBase
GenerateCastVariant
GenerateFramePackage
GenerateClipPackage
GenerateComicPagePackage
```

Exact route names are implementation detail, but job identity must be package/cid-centered.

Internal handler inputs may remain provider-specific (`CastImageInput`, `FrameInput`, `VideoClipInput`, etc.). A package job builder deterministically maps package + resolved references into those handler inputs.

## Spend planning migration

Spend estimation/authorization should operate on planned package executions rather than NarrativeGraphV5 nodes.

Examples:

- count pending cast base/variant generation steps;
- count pending frame packages;
- price clip primary + extension durations directly from clip packages;
- count pending comic pages;
- skip package items whose matching production-state hashes are already complete/current.

Spend code must not need to understand Arc, Movement, Chrono, or other Story Atom semantics.

## Export migration

Exports should derive authored ordering/identity from Story Atom package/canonical data and generated asset paths from production state.

Do not require graph-v5 to build the final frame sequence, video sequence, comic page sequence, or reference-asset export.

## Retirement slices

### Slice A — Package intake foundation

- add typed Story Atom package discovery/reader;
- add structural validation/version handling;
- add deterministic package hashing;
- expose package collections to runtime/tests;
- no provider behavior change yet where avoidable.

Success: Morpheus can inspect all supported Story Atom packages without graph-v5 translation.

### Slice B — Production-state authority

- expand production state with package/reference hashes and provider execution metadata;
- stop writing new render artifact/status fields back into NarrativeGraphV5;
- make render status reads prefer production state exclusively;
- isolate historical v5 backfill.

Success: production artifacts have one Morpheus-owned persistence home.

### Slice C — Cast/reference generation cutover

- drive cast base + age/state variants from Story Atom cast packages;
- support generated vs supplied root identity;
- remove v5 cast/age/state render planning/hydration from live path.

Success: cast generation does not import/use NarrativeGraphV5.

### Slice D — Frame generation cutover

- drive frame jobs directly from image/frame packages;
- resolve references through production state/assets;
- remove v5 frame prompt assembly/render planning.

Success: frame generation does not import/use NarrativeGraphV5.

### Slice E — Clip/video cutover

- drive video from clip packages;
- remove one-frame-per-video assumptions;
- primary/extension requests are package-owned;
- remove v5 video clip planning/reconstruction from live flow.

Success: no video generation path requires NarrativeGraphV5 or `video_clip_plan.py` semantic reconstruction.

### Slice F — Comic cutover

- drive page rendering from comic/page packages;
- preserve page tiling/panel order/lettering from package;
- remove v5 page/panel/frame reconstruction from comic render path.

Success: comic page generation does not use NarrativeGraphV5.

### Slice G — Spend/export/workspace cutover

- migrate spend planning to package execution plans;
- migrate export ordering/data joins;
- migrate Studio/workspace authored reads to Story Atom and production reads to production state;
- migrate edit invalidation away from v5 dirty records.

Success: user-facing production flow no longer needs a v5 read model.

### Slice H — Delete v5 runtime

Remove all live imports/usages of:

- `pipeline.graph.v5.*`;
- `NarrativeGraphV5`;
- `narrative_graph.v5.json`;
- v5 render/read SDKs;
- v5 overlays/identity projections/invalidation;
- v5-specific workspace adapters;
- v5-specific semantic render helpers.

Any historical migration utility must live outside runtime import paths and be clearly labeled temporary/offline. If existing projects no longer require migration, delete that too.

Success: repository search shows no production import of graph-v5 symbols/files.

## Known current hotspots to audit

At minimum audit/migrate:

- `pipeline/graph/v5/`;
- `pipeline/agent/render_v5.py`;
- `pipeline/agent/graph_read_v5.py`;
- `pipeline/agent/graph_sdk.py`;
- `pipeline/ensemble/media_runtime.py`;
- `pipeline/ensemble/spatial_slices.py`;
- `pipeline/ensemble/spend.py`;
- `pipeline/video_clip_plan.py`;
- `pipeline/export_archives.py`;
- `pipeline/agent/edit_cost.py`;
- `web/workspace_graph_v5.py`;
- `web/sidecar_app.py` call sites;
- media spend routes;
- Story Atom translation/hydration code whose only purpose is populating v5;
- tests/fixtures/docs that make v5 a current contract.

This list is a starting audit, not permission to stop after these files. Use repository-wide search before claiming completion.

## Authority rules

### Story Atom owns

- semantic/authored graph;
- entity identity definitions;
- age/state/mode canonical selection;
- frame composition prompt;
- clip ownership, timing, dialogue/performance prompt;
- comic page/panel authorship;
- deterministic generation packages and their metadata.

### Morpheuse Wire owns

- user-supplied media assets;
- generated media assets;
- reference asset resolution;
- package execution readiness;
- provider/model selection according to product policy;
- spend approval;
- queueing/concurrency/retries;
- storage;
- production state;
- production UI state;
- artifact-local edits and lineage.

### Runtime must not

- reconstruct Story Atom prompts from raw semantic graph nodes;
- infer Arc/Movement/Chrono meaning;
- choose clip boundaries/durations;
- choose page tiling/panel count;
- invent age/state/wardrobe;
- expand physical identity into frame/video prompts;
- use NarrativeGraphV5 as a compatibility shadow after package cutover.

## Completion gates

Do not claim this retirement complete until all are true:

1. No live media generation path requires `NarrativeGraphV5`.
2. No live workspace production path requires `NarrativeGraphV5`.
3. No spend plan requires `NarrativeGraphV5`.
4. No export path requires `NarrativeGraphV5`.
5. Cast base/variant generation is package-driven.
6. Frame generation is package-driven.
7. Clip/video generation is package-driven and multi-frame capable.
8. Comic page generation is package-driven using page -> panel.
9. `production_state` is the sole Morpheus-owned durable production truth.
10. Generated artifacts/status are not written back into Story Atom authored graph.
11. Dirty/stale decisions are package/reference-hash based, not v5 semantic-graph based.
12. Story Atom package prompts pass through without Morpheus semantic rewriting.
13. Studio can render the project from Story Atom authored data + Morpheus production state.
14. Repository-wide search proves no production imports of `pipeline.graph.v5`, `NarrativeGraphV5`, `workspace_graph_v5`, `render_v5`, or `graph_read_v5` remain.
15. `pipeline/graph/v5/` and other obsolete v5 runtime files are deleted, or any explicitly retained offline migration utility is isolated and not imported by runtime.
16. Architecture snapshot/docs are refreshed per `AGENTS.md` after implementation.
17. Regression/integration tests cover generated and supplied cast trees, frame refs, multi-frame clips/extensions, comic pages, spend, dirty/regeneration, exports, and workspace reads without v5 fixtures.

## Implementation discipline

This is a retirement, not a compatibility expansion.

Do not solve failures by adding a new package path while leaving v5 as an equal fallback. During staged implementation, temporary adapters may exist behind explicit migration seams, but each slice must remove the old live dependency it replaces.

The final architecture has one authored source and one production source:

```text
Story Atom = authored truth + generation packages
Morpheus   = production truth + execution
```

Everything else is plumbing.