# Comic Package Contract

## Boundary

`comic_package` is a deterministic page-level handoff assembled from the completed comic branch of the Story Atom graph.

Story Atom does not generate comic media. The package is consumed by an external comic/image/layout service.

The public comic hierarchy is:

```text
page_
  -> panel_
```

`panel_` is the comic picture unit. Do not create a second public frame hierarchy for comics. If the current implementation still uses a temporary 1:1 `frame_` compatibility node so Wave 7 lenses can patch comic pictures, packaging may mechanically resolve those patch fields back onto the owning `panel_`, but the package and provider handoff remain page -> panels.

## Package ownership

One `comic_package` entry is produced per `page_`, in canonical page/reading order.

The page is the package root because it owns:

- physical page number and recto/verso identity;
- spread behavior;
- page-turn hook/payoff;
- tiling/panel budget;
- lettering budget;
- disclosure/page rhythm;
- the ordered panel set.

Each package contains:

1. page-level metadata;
2. a page-level union of all entities/reference variants used by its final panels;
3. ordered panel entries containing their own metadata, visual prompt, dialogue/lettering and visual SFX lettering.

## Required Page-agent adjustment: emit tiling

`page_agent` already chooses one canonical tiling (`spread`, `splash`, `two_stack`, `three_tier`, `feature_pair`, `four_grid`, `feature_row`, `five_beat`, `six_grid`, `seven_beat`) and derives `panel_budget` from it, but the current emitted page schema does not explicitly preserve the tiling name.

Add required `tiling` to `page_` output.

This is authored page-layout truth, not something packaging may reconstruct from panel count after the fact.

`panel_budget` remains the exact count implied by the selected tiling.

## Page-level metadata

Each `comic_package` page carries at least:

- package/page sequence;
- `page_id`;
- `number`;
- `recto_verso`;
- `spread`;
- `tiling`;
- `panel_budget`;
- `balloon_budget`;
- `lettering_chars`;
- `turn_hook`;
- `turn_payoff`;
- `events[]` / represented `chr_` ids;
- page-level `dialogue[]` ids as provenance;
- `movements[]` ids as provenance;
- disclosure / `vw_` reference;
- any other canonical page trace fields required for debugging.

### Page-level entity/reference union

The package compiler mechanically derives a union from the **final ordered panel records**, after state/presence assignments are known.

The union includes distinct referenced combinations used anywhere on the page:

- cast with `cast_id`, `age_id`, `state_id`;
- represented `xtr_` ids;
- represented `crd_` ids;
- props with `prop_id`, `mode_id`;
- locations and sublocations used by panels;
- carried relationships when relevant to reference binding.

Do not make `page_agent` rewrite entity descriptions just to populate this union. This is deterministic package metadata.

No entity physical description is expanded into the comic package visual prompts. Reference assets/variant assets are resolved from these ids separately.

## Ordered panel entries

The package contains every `panel_` on the page in `delivery_order`.

Each panel entry carries structured metadata plus one plaintext **visual panel prompt** and separate lettering data.

### Panel metadata

Carry at least:

- `panel_id`;
- `page_id`;
- `delivery_order`;
- `size`;
- `shape`;
- `source_events[]` / represented `chr_`;
- location / sublocation id;
- visible cast with final age/state assignments;
- applicable/represented `xtr_` / `crd_`;
- visible props with mode assignments;
- carried relationships where applicable;
- `motion_phase` / linked `mov_` provenance;
- active `arc_` provenance for participating cast;
- `gutter_jump`;
- dialogue ids + lettering style provenance;
- `sfx_lettering[]` provenance;
- other trace/debug refs.

### Panel visual prompt

The panel's main visual body is `panel.description`.

Compile renderer-facing visual Wave 7 fields onto that body in the same ownership discipline as the frame/image package:

From Panel:

- `description` — main visual prompt body.

From Blocking:

- all renderer-facing per-panel staging/body/prop placement;
- pose;
- orientation to camera/picture;
- gaze;
- relative visible placement;
- visible fixture relationships;
- crop/stage-relative staging.

From Atmosphere:

- `hour`;
- `light`;
- `shadow`;
- `temperature`;
- `air`;
- `mood`;
- `palette_shift`;
- `weather`;
- applicable `scene_condition` / `progression` when it materially applies to that picture.

State-tracker assignments remain metadata/reference binding only and are not expanded as wardrobe/body prose into the panel prompt.

Do not print `size`, `shape`, `gutter_jump`, ids, entity lists, state ids, raw Arc prose, raw Movement prose, raw Chrono prose, dialogue, voice, or auditory SFX into the visual image prompt merely because they exist in metadata.

`panel.description` is already Panel-agent's natural-language realization of the chosen comic instant from `chr_` + `mov_` + active Arc/presence context.

### Conceptual visual prompt shape

```text
<panel.description>

Blocking:
<complete renderer-facing per-panel blocking prose>

Lighting:
Hour: <hour>
Light: <light>
Shadow: <shadow>
Temperature: <temperature>
Air: <air>
Mood: <mood>
Palette shift: <palette_shift>

Weather:
<weather>

<scene_condition / progression only when materially applicable>
```

## Dialogue / lettering

Comic dialogue is lettering, not audio.

For every structured panel `dialogue[]` item:

```json
{"id":"dlg_0042","lettering":"balloon"}
```

package compilation mechanically resolves the id to:

- exact canonical text;
- canonical speaker id/name;
- the Panel-authored `lettering` style;
- original dialogue id for traceability.

Do not paraphrase, summarize, or rewrite dialogue.

Keep this as a structured panel lettering block rather than mechanically injecting dialogue into the panel's visual image prompt. An external comic service may use the visual prompt to generate panel art and the structured lettering data to place balloons/captions cleanly.

## SFX lettering

`panel.sfx_lettering[]` is visual comic typography, not an auditory soundtrack.

Preserve it as structured panel lettering/art data, in the authored panel placement/order semantics. Do not convert it into audio and do not mix Wave 7 auditory ambience into the comic package.

## Gutter

`gutter_jump` remains panel metadata because it expresses what the reader supplies between the preceding panel and this panel. It is essential comic semantics but is not automatically inserted into the image prompt; the Panel description should already depict the destination instant.

## Routing of current architecture PR changes into comic

### Thematic / Narrative merge

- merged upstream thematic still authors `nar_`;
- `page_agent` continues to consume `nar_` as a legitimate story-thread/page-turn input;
- Page also retains viewer/disclosure context;
- do not introduce raw `thm_` as a new direct panel-rendering authority;
- Panel consumes downstream concrete event/character/action context instead.

### Choreography / Movement split

- pre-chrono `cho_` informs Chrono; Page/Panel do not need raw choreography as a competing staging instruction;
- `mov_` is a direct first-class `panel_agent` intake;
- Page may bag/carry `movements[]` mechanically/contextually, while Panel uses Movement to choose the drawn instant, `motion_phase`, visible action and gutter compression.

### Arc evolution

- Page receives relevant active `arc_` progression across the page's `chr_` set for character-continuity awareness when deciding emphasis/page turns;
- Panel receives active Arc for cast participating in each panel's `source_events[]`;
- Panel uses Arc as character truth alongside Movement, but does not copy raw Arc prose into the final package prompt when `panel.description` already expresses it.

### Presence / early body roster

- `xtr_` / `crd_` are canonical body/presence nodes, with event applicability available after Presence maps them to `chr_`;
- for every panel's `source_events[]`, deterministic context assembly resolves applicable `xtr_` / `crd_` by inverse `applies[]` join;
- `panel_agent` decides how much of canonical presence the drawn picture rationally manifests;
- Page does not need to invent or rank presence;
- package page-level entity metadata is the union of final panel manifestation.

### State / Wave 7 compatibility

Under the intended comic ontology, Wave 7 visual patches should resolve onto the comic picture (`panel_`). If the current runner temporarily uses 1:1 `frame_` compatibility nodes, the package compiler may mechanically join those patches back to the owning panel. It must not expose that compatibility frame as a second public comic picture.

## Page -> Panel load-bearing expectations

`page_agent` must have the semantic context required to make page-level decisions:

- canonical `chr_` order;
- preserved `nar_` threads;
- viewer/disclosure trace;
- exact `dlg_` / `dlgx_` for lettering budgets;
- relevant Arc context;
- movement refs where already carried.

`panel_agent` must receive, for this page's event set:

- `chr_`;
- page-owned exact `dlg_` / `dlgx_` claims;
- direct `mov_`;
- active `arc_` for participating cast;
- event-applicable `xtr_` / `crd_`;
- cast/age/state availability;
- locations/sublocations;
- props/modes;
- page layout/budget/turn-hook context.

Panel remains the authority that chooses the comic drawing(s) within the page's fixed tiling. None of these upstream layers may independently create panels.

## Deterministic package authority

Packaging may:

- order pages and panels;
- gather page fields;
- build the page-level entity union from final panels;
- resolve final age/state/mode assignments;
- resolve dialogue ids to exact text/speaker;
- carry lettering style and SFX lettering;
- gather final renderer-facing Panel + Wave 7 visual prose;
- normalize temporary 1:1 comic frame patches back to Panel where the as-built system still requires them;
- validate counts/order/ids/references.

Packaging may not:

- choose tiling;
- choose panel count;
- author or resize panels;
- choose which event lands in which panel;
- choose a motion phase;
- rewrite panel description;
- invent presence;
- choose age/state/mode;
- move balloons or invent lettering style;
- rewrite dialogue;
- invent lighting/blocking;
- reinterpret Arc/Movement/Theme.

## Success criteria

1. One comic package exists per page in canonical reading order.
2. Page metadata preserves page-turn/layout/lettering truth, including explicit `tiling`.
3. Page-level entity metadata is a deterministic union of final panel references.
4. Every panel is present in order with size/shape/source-event/reference metadata.
5. `panel.description` plus renderer-facing visual Wave 7 patches forms the panel visual prompt.
6. Dialogue is rehydrated exactly into structured lettering data, not paraphrased.
7. SFX lettering remains visual comic data; no auditory track is added.
8. Arc, Movement and Presence reach Panel as direct context where appropriate.
9. `nar_` remains available to Page after the thematic/narrative merge.
10. Raw Theme/Choreography do not become competing panel-rendering authorities.
11. Comic public ontology remains page -> panel even if temporary 1:1 frame compatibility exists internally.
12. Package compilation is deterministic and never repairs creative gaps.