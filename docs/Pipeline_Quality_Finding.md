# Pipeline Quality Finding — Log

> Append-only log of pipeline-output quality findings, grouped per
> project + analysis date. Each finding is a logic / pattern observation
> that should be detectable on **any** future project, not a
> per-project bug fix. Logged here only. Fixes are deliberated
> separately.

---

## 2026-05-03 — `powerrangers_test_1777775319330`

**Source pitch:** "POWER RANGERS: RISE OF SOLSTICE" — uploaded
screenplay, 1608 source lines, 8 scenes, 13 named speaking
characters in `source_files/scene_map.json`.

**Pipeline state at audit time:** `phase_5_complete` (Phase 6
ready, Phase 7 pending). Worker reported 50 frames composed across
8 scenes. Manifest carries `worldGrounding` ("Contemporary Angel
Grove, California, 2020s Power Rangers universe") and an
`autoResolved.entity_enrichment` stamp.

**Artifacts inspected:**
- `creative_output/outline_skeleton.md` (63,122 bytes, ///CAST=12,
  ///LOCATION=15 + 19 ///LOCATION_DIR, ///PROP=4, ///BEAT=8,
  ///BEAT_STAGING=8)
- `creative_output/creative_output.md` (174,702 bytes, 50
  ///FRAME_CONTRACT, 8 ///CONTRACT, 8 ///SENSITIVITY)
- `graph/narrative_graph.json` (1,132,157 bytes, 13 cast nodes,
  15 locations, 4 props, 50 frames, 26 dialogue, 142
  cast_frame_states, 20 prop_frame_states, 52
  location_frame_states)
- `project_manifest.json` (525,845 bytes)
- `source_files/POWER RANGERS RISE OF.txt` (88,881 bytes,
  source screenplay)
- `source_files/scene_map.json` (deterministic Phase-1 scene map)

### Grade summary

| Axis            | Grade | One-line read                                                                                                |
|-----------------|:-----:|--------------------------------------------------------------------------------------------------------------|
| **Continuity** | C+    | Identity resolves via cast_id at the graph layer, but speaker-name drift, fabricated group nodes, and missing source-named extras leak into dialogue + image render. State-variant coverage is shallow (base + one transformation only) and misses mid-arc states. |
| **Logical**    | C     | Frame-contract field shape is internally consistent, but the FrameNode schema carries dead fields (`description`, `position_block_token` always null) while real per-frame state lives at top-level `cast_frame_states[]`. Cast↔prop association allows hallucinated IDs to persist (`cast_all_rangers`). No validator gates `associated_cast` against the cast roster. |
| **Alignment**  | C-    | Frame budget is allocated as a flat divide (50/8 ≈ 6 per scene) regardless of arc position; climax scenes (`scene_06`, `scene_07`) receive the same allowance as setup scenes and end up with one-line prose. Cinematic-tag distribution is heavily skewed toward drama (D01.det = 27/50) for a movie whose source is action-heavy. World-lock consistency directives sit in the manifest but never feed a per-frame validator. |
| **Appearance** | C     | World-lock fields are stored as `None` rather than empty-string sentinel even when populated upstream (live bug — already addressed in commit `ac9ccf3`). Schema-field misuse persists (hair_length holding qualifiers like "wild", separator drift `green_streaked`). Background-cast / extras has no structured roster, so Phase 4 hands the renderer ad-hoc "spectators cheering" prose without identity or wardrobe consistency. |

---

### CONTINUITY findings

#### C1 — Parser fabricates a `cast_team` group node for unattributed chorus lines

**Observed.** Graph contains `cast.cast_team` with
`name="Team"`, `role="supporting"`, all identity fields null,
`provenance.source_prose_chunk = "Auto-created from creative_output
usage for cast_team"`, and two dialogue lines (`dlg_010` and
`dlg_023`, both `"It's morphin' time!"`) attributed to it.

**Why it happens.** Phase 2 prose attributes the chorus line to a
generic "TEAM:" speaker tag. `graph/cc_parser.py` resolves the speaker
through `_resolve_cast_id` and, when no name match exists, generates a
fallback id (`cast_team`) and synthesises an empty `CastNode`. The
fabricated node has no era / wardrobe / voice — it cannot render in
Phase 4, but it now occupies a slot in the cast roster and the graph
edges.

**Pattern-level suggestion.**
- Treat unresolved speakers as a parser **diagnostic**, not a
  silent node-creation. Surface them in `narrative_graph.json:warnings`
  and require the prose-REP loop to either (a) re-attribute to a real
  cast member, (b) emit a structured `crowd:` / `chorus:` line that
  the dialogue layer renders without spawning a cast node, or
  (c) explicitly declare the group as a `///CAST: id=cast_<x> |
  group=true | members=...` in the outline.
- Independently: any `CastNode` whose `provenance.source_prose_chunk`
  starts with `Auto-created from creative_output usage` should be a
  hard signal in the schema-staleness detector — a real project
  should never have one.

#### C2 — Speaker name drift inside dialogue rows ("Rita" vs "Rita Repulsa", "Zoe" vs "Zoe Price")

**Observed.** `graph.dialogue` carries `dlg_007.speaker = "Rita
Repulsa"` and `dlg_016.speaker = "Rita"` for the same `cast_id =
cast_rita_repulsa`. Same for Zoe (`dlg_008/dlg_012` "Zoe Price"
vs `dlg_020` "Zoe"). The cast_id resolution is correct; the
free-text `speaker` field drifts.

**Why it happens.** Phase 2 prose lifts the speaker label
verbatim from how the writer addressed the line. The CC parser
resolves `cast_id` from a name map but stores the *raw* prose
label in `DialogueNode.speaker`. Downstream consumers that group
by `speaker` (caption layer, dialogue audio batcher, voice cast
report) see two distinct speakers.

**Pattern-level suggestion.**
- After cast_id resolution, **canonicalize** `DialogueNode.speaker`
  to `cast_node.display_name` (or `name`). Keep the raw label in
  `DialogueNode.raw_speaker_label` for forensics. Lucid Lines AI's
  `frameComponents` table (`/src/db/schema.ts:320–349`) keeps
  `speaker` (varchar) and `speakerEntityId` (fk) as separate fields
  but always renders from the entity, not the varchar — Morpheus
  should do the same.
- Add a deterministic Phase 3 validator: any DialogueNode whose
  `speaker` differs from `cast[cast_id].display_name` (after
  case/whitespace normalization) is a continuity warning, not a
  hard error — the writer can still author "Rita" intentionally,
  but the surface always shows the canonical name.

#### C3 — Mid-arc state variants are missing for characters who change condition during the story

**Observed.** Source script: Rita is "currently powerless" while
training Gregory in the warehouse (scenes 2 & 5), then resumes
full power, then transforms into a "celestial giant" for the
final battle. The graph carries
`cast_rita_repulsa.state_variants = ["base", "celestial_giant"]`
only — the powerless and restored states are absent. In
`cast_frame_states` for scene 5, `active_state_tag = "base"` for
every Rita frame, even though her wardrobe and posture should
read distinctly weakened versus the cosmic-form finale.

**Why it happens.** Phase 1's outline declares
`state_tags=base,celestial_giant` for Rita based on the most
visually distinct moments. The mid-arc "powerless" state is
narrative, not visual, so the LLM didn't surface it as a state
tag. There is no second pass that asks "does this character pass
through a meaningful condition (injured / powerless / restored /
transformed) between scenes?" Phase 2's per-scene
`cast_states=...:base` only references already-declared tags.

**Pattern-level suggestion.**
- Add a deterministic **arc-state inference** sub-pass at the
  outline tail (after entity_enrichment, before advance to Phase
  3): walk the source `arc_notes` + per-scene `summary` and look
  for state-shift verbs (powerless, restored, injured, healed,
  morphed, transformed, betrayed, redeemed). For every match, if
  the affected character's `state_tags` doesn't carry the implied
  state, emit a `staleness` warning + auto-append the tag with
  empty visual fields the Stage 2 node-REP contracts can fill.
- Borrow Project Greenlight's `FrameContinuityNotes` shape
  (`/greenlight/core/storyboard_models.py:303–314` —
  `costume_continuity`, `prop_continuity`, `lighting_continuity`)
  as a per-frame slot that the validator compares against the
  scene-level `cast_states` declaration. Drift between the two
  is a continuity signal.

#### C4 — Source-named speaking characters (REPORTER 1 / REPORTER 2) dropped from the cast roster

**Observed.** Source screenplay opens on a sports-bar scene where
**REPORTER 1** and **REPORTER 2** trade lines about Marvin Crane.
`scene_map.json` lists "REPORTER 1" in the scene-1 cast hint.
`narrative_graph.json:cast` has 13 nodes — none of them is a
reporter. Their lines were either dropped, merged into prose, or
re-attributed.

**Why it happens.** Phase 1's outline-skeleton normalization treats
named-but-minor source speakers as setting flavor and folds them
into the prose without spawning a `///CAST:` tag. There is no
deterministic "cast_hint coverage" check that scene_map's
`cast_hint[]` is matched 1:1 by outline ///CAST declarations.

**Pattern-level suggestion.**
- After Phase 1 produces the outline, run a deterministic check:
  `set(scene_map.scenes[*].cast_hint) ⊆ set(outline.///CAST.id)`
  modulo a configurable allow-list of background roles
  ("REPORTER", "EXTRA", "BYSTANDER", "VOICE"). On miss, emit a
  warning that names the dropped character and forces the writer
  to either declare them or explicitly mark them as
  background-only.
- Provide a first-class `///CAST: id=cast_X | role=background |
  function=reporter | named_in_source=true | speaks=true` shape
  so the renderer can give them a consistent generic appearance
  (Lucid Lines AI's `pointEntityPresence.origin = 'pipeline' |
  'user'` distinction is the right precedent — origin tracking
  separates "the LLM thought up this character" from "the
  source script named them").

#### C5 — World-lock fields land as JSON `null` in the graph rather than the empty-string sentinel the schema declares

**Observed.** `CastIdentity.era` is declared as `str = ""` in
`graph/schema.py`. Power-rangers graph nodes carry
`identity.era = None`. The staleness detector reads `None` as
"missing" and the banner fires. The bug is already addressed at
the persistence layer (commit `ac9ccf3`) but the underlying
schema/serializer mismatch is general.

**Why it happens.** Pydantic serializes a default-string field as
`""` in `model_dump_json()`. Somewhere in the asset-overlay /
storage-pointer-patch pipeline, the field is being explicitly set
to `None` (or the upstream JSON is constructed from a dict that
omits the key, then re-serialized through a less-strict path that
substitutes `null`).

**Pattern-level suggestion.**
- Treat the empty-string sentinel as a **shape contract**: any
  graph load that finds `null` in a field declared as
  `str = ""` should auto-coerce to `""` on read AND log a
  shape-violation warning naming the writer (via `provenance.
  last_modified_by`). The writer that produced the `null` is the
  one to fix.
- A deterministic schema-shape validator should run as part of
  Phase 3c (continuity validator). The same validator catches all
  future "Pydantic-default vs JSON-null" drift, not just era /
  cultural_grounding.

---

### LOGICAL findings

#### L1 — Cast↔prop associations accept hallucinated cast IDs

**Observed.** `graph.props.prop_power_coin.associated_cast =
["cast_gregory", "cast_all_rangers"]`. `cast_all_rangers` does not
exist in the cast roster — it is a generic group reference the
LLM emitted for "all the Rangers". No validator rejected it.

**Why it happens.** Phase 1 prose can mention props in
group-association language ("the morphers, assigned to the team")
and the LLM emits a synthetic group id. Phase 3's parser writes
the list verbatim into `PropNode.associated_cast`. There is no
foreign-key check between `props[*].associated_cast[]` and
`cast.keys()`.

**Pattern-level suggestion.**
- Add a deterministic **referential-integrity validator** in the
  Phase 3 continuity validator, modelled on Lucid Lines AI's
  graph edge taxonomy (`/src/db/schema.ts:688–699` —
  `edgeType in [possession, containment, ...]`). Every
  cross-entity reference (`PropNode.associated_cast[]`,
  `LocationNode.scenes_used[]`, `DialogueNode.cast_id`,
  `SceneNode.cast[]`) must resolve to an existing node id;
  unresolved refs land in `narrative_graph.json:warnings` and
  block Phase 4 entry until the writer either declares the
  missing entity or removes the reference.
- For genuine group references ("all rangers", "the team",
  "the crowd"), provide an explicit `group:` schema slot:
  `PropNode.associated_groups: list[str]` whose values resolve
  against a `groups` collection (with `group.members[]` listing
  the real cast ids). Don't let groups masquerade as cast.

#### L2 — `FrameNode.description` is null on every frame; the prose lives in `narrative_beat`

**Observed.** All 50 FrameNodes carry `description = None`. The
prose actually lives in `narrative_beat`. The `description` field
is declared in the schema but never written.

**Why it happens.** The frame schema evolved — at some point
`narrative_beat` was added as the canonical prose anchor for
prompt assembly, but `description` stayed in the schema for
back-compat. Nothing populates it; nothing reads it. It's dead
weight that confuses any consumer that goes by the schema.

**Pattern-level suggestion.**
- Run a periodic **schema-field-utilization sweep** (script can
  live under `tools/`): for every FrameNode field declared in
  `graph/schema.py`, count non-null occurrences across the live
  prod corpus. Fields with zero non-null occurrences across N
  shipped projects are candidates for retirement. Conversely,
  fields with 100% non-null but never read by any consumer are
  candidates for removal.
- Until retired, FrameNode `description` and any other zombie
  fields should be flagged in `narrative_graph.json:warnings` as
  "schema field present but never populated" so a future
  consumer doesn't write code that relies on them.

#### L3 — `FrameNode.position_block_token` is null on every frame; the real per-cast positioning lives at `cast_frame_states[*].position_block_token`

**Observed.** Every FrameNode has `position_block_token = ""`
(or null). The non-empty `position_block_token` strings live one
level deeper in `cast_frame_states[<cast>@<frame>]`, e.g.
`"///castzane_base_variant-base_frame-right-third_face-profile-right_head-turned-glancing-left_looking-at-cast-koa-villet"`.

**Why it happens.** The architecture is correct — staging is
per-cast-per-frame, so the token belongs on the cast_frame_state.
But the FrameNode also declares `position_block_token` (probably
intended as a per-frame composite). The composite is never
computed.

**Pattern-level suggestion.**
- Either populate `FrameNode.position_block_token` deterministically
  as the concatenation of all cast tokens in the frame
  (sorted by `screen_position`, separated by ` || `), so the
  prompt assembler has one place to read; or remove the field
  from `FrameNode` entirely and document
  `cast_frame_states[*].position_block_token` as the only
  source of truth.
- The schema-utilization sweep from L2 catches this same class
  of issue.

#### L4 — Dialogue compression ratio is not tracked per scene; long source scenes silently collapse to one-line prose

**Observed.** Source scenes 6 ("Datacenter rooftop confrontation")
and 7 ("Pyramid steps battle") collapse to one prose paragraph
each in `creative_output.md`, while scenes 1–5 carry 5+ paragraphs.
The source line ranges in `scene_map.json` show scenes 6 and 7 are
larger than scenes 2–4. There is no metric in the manifest or graph
that flags "this scene's prose density is N% of the source line
count" — so the writer / REP loop has no signal to push back.

**Why it happens.** Phase 2 REP loops on schema convergence, not on
prose-density convergence. A scene that satisfies all
`///FRAME_CONTRACT` shape rules with one paragraph is "done" —
even if the source had 200 lines for that scene.

**Pattern-level suggestion.**
- Add a deterministic **prose-density signal** to the Phase 2 schema
  counterwave: `scene_prose_density_ratio[scene_id] =
  len(scene_prose_chunk) / (scene_map.scenes[i].source_lines[1] -
  source_lines[0])`. If any scene's ratio falls below 0.15 (or some
  configured floor), surface as a sensitivity to the writer for
  that scene's next round. The cap exists already (REP_ROUND_CAP
  = 22); this just adds a non-mechanical signal that it's still
  worth a round.
- Same shape would catch dialogue compression: 26 dialogue lines
  vs ~150 source speaking lines → log a manifest stat
  `dialogue_compression_ratio = 0.17` and let the operator decide
  whether that's an intentional adaptation or a quiet drop.

---

### ALIGNMENT (to story) findings

#### A1 — Frame budget is allocated flat across scenes regardless of arc position

**Observed.** 50-frame budget split as roughly 6–7 frames per
scene across all 8 scenes. Scene 6 (climax confrontation) and
scene 7 (climax battle) each receive ~6 frames — the same as the
opening sports-bar exposition. `scene_map.json` carries
`arc_position` ("opening", "climax", "resolution") but it does
not weight frame allocation.

**Why it happens.** The frame budget allocator (Phase 1) splits
evenly. There is no mapping from `arc_position` → weight
multiplier. The result is that climax scenes get the same
visual real estate as setup scenes, which contradicts standard
screenplay pacing.

**Pattern-level suggestion.**
- Introduce an **arc-position weight table** (e.g., `opening=0.8`,
  `inciting=1.0`, `rising=1.1`, `midpoint=1.2`, `climax=1.5`,
  `resolution=0.8`) and apply as a multiplier on the per-scene
  frame allocation, then renormalize to the project's total
  budget. The signal is already in `scene_map.scenes[*].arc_position`;
  it just isn't consumed.
- Lucid Lines AI's three-tier hierarchy (CP3/CP2/CP1 series →
  GP1/GP2/GP3 frame, `/src/db/schema.ts:265–293`) carries
  `startOrdinal`/`endOrdinal` for range containment; that
  same structure could anchor a `narrative_arc_intensity[i]`
  curve across the project so frame allocation follows a real
  story-shape function rather than a flat divide.

#### A2 — Cinematic-tag distribution skews heavily toward drama for an action-oriented source

**Observed.** Across 50 frames: D01.det = 27, C01.det = 8,
A01.det = 7, E01.det = 5, R01.det = 3. The source is a Power
Rangers action / fantasy combat film with battle climax. Action
tags account for 14% of frames. Drama tags are 54%.

**Why it happens.** The deterministic cinematic-tag assigner
infers the tag from the per-frame action verb / dialogue
density. Frames that carry a dialogue line are tagged as drama
by default; frames without dialogue but with action become
A01.det. Because the prose collapsed many action beats into
single paragraphs, dialogue-bearing frames dominate the count.
The tag distribution mirrors the prose collapse described in L4.

**Pattern-level suggestion.**
- Make the tag assigner read `scene.mood` and `scene.pacing`
  declared on `///BEAT:` (already populated — scene 7 is
  "tense, mentoring, ominous", scene 8 is "epic, climactic")
  and bias the tag distribution per-scene rather than globally.
  An "epic, climactic" scene should not produce 4 D01.det
  frames; the assigner should refuse to over-allocate dialogue
  tags relative to the scene's declared pacing.
- Add a **tag-distribution alignment check**: compute
  `tag_distribution_per_scene[scene_id]` and compare to a
  pacing-derived expectation. Significant drift (e.g. an
  "explosive" scene with >50% dialogue tags) lands in
  `manifest.alignment_warnings[]`.

#### A3 — `manifest.worldGrounding.consistency_directive` is a soft constraint with no per-frame validator

**Observed.** Manifest carries:
> "no spandex suits visible in base states, no historical
> costumes, ethnic robes, or futuristic full-body armor"

This rule is never compared against per-frame
`environment.materials_present`, `cast_frame_state.clothing_current`,
or `background.visible_description`. A future LLM-generated frame
that says "Marvin in red Ranger spandex suit" in base state would
satisfy every shape rule and ship.

**Why it happens.** `consistency_directive` is freeform prose. It
isn't lifted into a structured rule the validator can apply.

**Pattern-level suggestion.**
- After entity_enrichment writes the world lock, run a small
  deterministic **constraint extraction** pass that turns the
  prose `consistency_directive` into a structured set:
  `forbidden_tokens=["spandex", "historical costume", "ethnic robe",
  "futuristic armor"]`, `required_tokens_in_base_state=[]`,
  `era_anchors=["20th century", "21st century", "Southern California"]`.
  Store as `manifest.worldGrounding.constraints`.
- Phase 3 continuity validator runs a token-membership check
  against every frame's `clothing_current[]` /
  `background.visible_description` / `environment.materials_present`
  for forbidden tokens. Hits become Phase 2 sensitivities so the
  REP loop can repair before frame generation runs in Phase 4–5.
- This generalises: any field on `manifest.worldGrounding` that
  reads as a directive ("no X", "always Y") should be liftable.
  Project Greenlight's `WorldContext.setting_rules: list[str]`
  (`/greenlight/core/models.py:64–111`) is the closest precedent —
  but Greenlight stores them as flat strings without machine-readable
  predicates, and so doesn't catch violations either.

#### A4 — Source `arc_notes` is read once, never again

**Observed.** `scene_map.json:arc_notes` carries the plot spine:
"Legacy Rangers recruit and train... Gregory's secret past lead
to betrayal... epic celestial battle where Gregory's redemption
restores the Grid and defeats Rita." This is the single most
condensed expression of intent for the project. It is consumed
by Phase 1 to seed the outline but is not stored on
`graph.project` or referenced by the validator at any later phase.

**Why it happens.** The arc text is upstream input only. There is
no "intent registry" that survives all phases.

**Pattern-level suggestion.**
- Persist `arc_notes` as `graph.project.intent_summary` and add a
  Phase 5 (frame-render) and Phase 6 (clip-render) preflight that
  asks: do the assembled frame prompts collectively express the
  beats in `intent_summary`? Cheap path: keyword presence
  ("redemption", "betrayal", "celestial") across the union of
  frame `narrative_beat` strings. Expensive path: an LLM scorer.
  Either way, the intent stays addressable from any later phase.
- Same shape applies to `creativeFreedomPermission` and
  `creativeFreedomFailureModes` from `onboarding_config.json` —
  these are explicit "rules of engagement" the user typed and
  they should be consultable by every phase, not consumed once.

---

### APPEARANCE findings

#### AP1 — Schema-field misuse: `hair_length` carries qualifier text instead of a length

**Observed.** `cast_rita_repulsa.identity.hair_length = "wild"`,
`hair_color = None`, `hair_style = "green_streaked"`. "Wild"
describes condition; "green_streaked" describes color. The
length field is empty.

**Why it happens.** Phase 1's outline tag uses
`hair=length,style,color` triple-comma syntax, but the writer
emits `hair=wild,green_streaked,...` for Rita where the first
slot is condition rather than length. The parser splits on
comma and assigns positionally, so the wrong field gets each
value.

**Pattern-level suggestion.**
- Replace the positional `hair=a,b,c` shape with explicit keyed
  shape: `hair_length=long | hair_style=wild,streaked |
  hair_color=green-streaked-black`. The current parser already
  reads `hair_length=` / `hair_style=` / `hair_color=` directly
  when present (see `cc_parser.py:_parse_hair`); the legacy
  positional shape is the failure mode. Either retire it or add
  a vocabulary check on the first slot ("if value not in
  {long,short,medium,shoulder-length,...}, swap to a different
  slot").
- Lucid Lines AI's atomized character schema
  (`/src/context_engine/types.ts:40–60`: 14 separate fields —
  `hairLength`, `hairStyle`, `hairColor` distinct) is the
  precedent — strict per-field shape, no positional packing.

#### AP2 — Underscore drift inside human-readable string fields

**Observed.** `cast_rita_repulsa.identity.hair_style =
"green_streaked"`. Underscore is the slug separator, not a
human-language separator. The model picked it up from neighbour
field id-style values and used it inside prose.

**Why it happens.** The prose-side LLM doesn't always cleanly
separate "id-shape" tokens (`cast_rita_repulsa`) from
"prose-shape" tokens ("green-streaked"). Underscore leaks across.

**Pattern-level suggestion.**
- Add a deterministic **prose-shape sanitizer** for any string
  field that ultimately renders into an image prompt
  (everything in `CastIdentity` except `*_id` fields, every
  `description` / `wardrobe_description` / `physical_description`,
  every `background.visible_description`). Transform underscores
  to hyphens or spaces depending on a per-field policy. Catches
  the leak regardless of which writer round produced it.
- The sanitizer can also catch other small leaks: double spaces
  ("ageless female,  slender build" — observed in Rita),
  trailing comma residue, lowercase IDs accidentally embedded
  in prose ("the cast_gregory walks in").

#### AP3 — Background extras have no structured roster, so visually-recurring crowd elements drift between frames

**Observed.** Frame 1's `background.background_action =
"spectators cheering waving flags"`. Frame 2's same field for the
same Angel Grove location says nothing about flags. There is no
`background_cast` schema slot — extras live as freeform prose
inside `background.background_action` / `background.visible_description`.
Phase 4 reference build cannot generate consistent crowd
appearance because there is no anchor.

**Why it happens.** The schema has rich primary-cast tracking
(`cast_frame_states[*]` with state, posture, clothing, position)
but treats background as scenery, not as cast. Crowd is described
fresh for each frame.

**Pattern-level suggestion.**
- Introduce a `background_cast` collection at the project level
  (group nodes: arena_crowd, school_students, sports_bar_patrons,
  reporter_pool, alien_minions). Each is a `CastNode` with
  `kind=background_cohort`, an `appearance_envelope` (palette,
  era, dress code), and an explicit `populates_locations: [loc_*]`.
  Phase 4 renders one composite per cohort per location and the
  prompt assembler references the composite from any frame whose
  scene is in that location.
- Lucid Lines AI's `pointEntityPresence` table
  (`/src/db/schema.ts:351–369`) carries an `origin` field
  (`pipeline | user`) — the same shape lets background cohorts
  be either auto-detected (LLM) or operator-curated (user
  drops a real photo as the cohort anchor) without losing the
  distinction.

#### AP4 — Voice / accent / delivery_style fields exist on `CastVoice` but are empty on every cast

**Observed.** Every `CastNode.voice` block has `tone=null,
pitch=null, accent=null, delivery_style=null,
emotional_range=null`. The schema declares them; nothing
populates them. Dialogue rendering (Phase 6 audio) has no per-cast
voice signature to thread.

**Why it happens.** This finding was written against the retired
Phase 2 enrichment path; the old entity enrichment pass lifted era +
cultural_grounding but not voice.

**Pattern-level suggestion.**
- Extend Stage 2 node-REP cast bundle authoring to resolve voice
  fields per cast. The world-lock prompt already infers era;
  the same pass can infer accent ("Contemporary Southern
  Californian for adults; classical-trained authoritative for
  Rita") without a separate Phase. Cost is one extra structured
  output per character, identical infrastructure.
- Lucid Lines AI exposes `vocalStyle` as a single field
  (`/src/context_engine/types.ts:40–60`); Project Greenlight's
  `CharacterAppearance.voice` (`/greenlight/core/models.py:118–140`)
  groups vocal qualities, accent, cadence into one nested
  object. Morpheus has the schema (`CastVoice` already
  decomposed) — the gap is generation-side, not schema-side.

#### AP5 — No image QA result on rendered props / cast composites

**Observed.** `prop_power_coin.image_status = "generated"`,
`storage_object_path` set. There is no per-image quality score,
no era-fit check, no palette-fit check. If the rendered Power
Coin came back looking medieval, no automated signal flags it.

**Why it happens.** The current pipeline trusts the renderer
unless a frame fails outright. There is no "did the rendered
image satisfy the world lock" check.

**Pattern-level suggestion.**
- Introduce an `image_qa` slot per generated entity image
  (cast composite, location primary, prop generated). Lucid Lines
  AI has this exact pattern: `beatShots.qaResult: jsonb` typed as
  `ImageQAResult` (`/src/db/schema.ts:601`). The QA shape would
  carry: `era_fit_score`, `palette_distance_to_world_lock`,
  `forbidden_token_hit[]`, `manual_override_at`, `model_used`.
- A small, cheap deterministic version: for each generated image,
  re-prompt the same model with "List the 5 most prominent
  visual features of this image" and token-match the response
  against `manifest.worldGrounding.constraints.forbidden_tokens[]`.
  Hits flag the asset for regen. The expensive vision-model
  scorer is optional; the cheap version catches the obvious
  failures (medieval coin, spandex suit in a non-morph frame).

---

### Cross-cutting observation: provenance-by-default

A pattern emerges across many of the findings above: the things
that drift (cast_team fabrication, speaker label inconsistency,
hallucinated cast_all_rangers, era=null, hair_length="wild") are
all things where **the writer of the field is not durably
recorded next to the value**. The graph carries `provenance` on
`CastNode` (run_id, last_modified_by, source_prose_chunk) but not
on individual *fields* of the node.

The reference projects both lean on field-level provenance:
- Lucid Lines AI's `pointEntityPresence.origin` (`'pipeline' |
  'user'`) — Lucid's runHandler can selectively wipe pipeline
  rows on rerun while preserving user edits.
- Project Greenlight's `FrameContinuityNotes` (per-frame state
  dict) is implicitly the writer of those continuity strings.

**Pattern-level suggestion.** When the audit framework gets
attention, add per-field provenance to the most failure-prone
nodes (CastIdentity, CastVoice, FrameContract, DialogueNode):
each writable field carries `(value, written_by, written_at)`.
Then every finding here becomes addressable by *who wrote the
wrong value*, and the fixer (REP round, operator action,
deterministic validator) can target precisely that writer.
Without per-field provenance, every drift looks like "the LLM
did it" — which is true but useless.

---

*End of 2026-05-03 power-rangers entry.*
