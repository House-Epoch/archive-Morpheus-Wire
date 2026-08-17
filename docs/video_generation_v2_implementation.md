# Video Generation v2 — Morpheus Execution Plan

## Purpose

Make Morpheus the deterministic/execution boundary for Story Atom's layered video-directing contract.

Story Atom will author:

1. logical clips and ordered frame-anchor roles;
2. exact dialogue ownership/performance timing;
3. cinematic motion/directing intent;
4. canonical entity/state bindings;
5. a self-contained `storyatom.video_generation.v2` package.

Morpheus must execute that package faithfully. It must not recreate clip plans, infer dialogue ownership from prose, or reopen the Story Atom graph to recover data the package should have carried.

The target behavior is:

```text
Morpheus-rendered approved frame images
             |
             | read-only visual context
             v
     Story Atom Video agents
             |
             v
storyatom.video_generation.v2
             |
             v
      Morpheus executor
   provider capability layer
   reference packing
   provider preset/prefix
   submit / verify / extend / stitch
   persist / alias / export
```

This plan must be implemented together with the companion Story Atom Video Directing Pipeline v2 work.

---

# Architectural ownership

## Morpheus owns

- media generation and storage;
- rendered frame artifacts;
- the read-only rendered-anchor context handed back to Story Atom Video stages;
- provider capability profiles;
- provider-specific prompt/preset syntax;
- provider reference-image limits and packing;
- transport-level segmentation of logical extension budgets;
- generation requests;
- verification;
- continuation/stitching;
- persistence, aliases, audit records, and final export.

## Morpheus does not own

- story inference;
- logical clip boundaries for Story Atom-native projects;
- assignment of dialogue to clips;
- rewriting dialogue;
- character acting/directorial intent;
- entity state decisions;
- deciding which frame is semantically the opening/target anchor when Story Atom already declared it.

If `storyatom.video_generation.v2` exists and is provider-ready, it is authoritative.

---

# Slice A — Feed approved rendered frames back to Story Atom Video stages

The Story Atom Video directing layers need to see the actual approved frame renders they are expected to connect through motion.

Morpheus already owns those images. Add an explicit integration handoff that provides them as **read-only visual realization context**, not graph truth.

## Required visual context shape

The boundary should be able to provide, per container/frame:

```json
{
  "container_id": "scene_0003",
  "frames": [
    {
      "frame_id": "frame_0001",
      "order": 1,
      "artifact_path": "...",
      "mime": "image/png"
    },
    {
      "frame_id": "frame_0002",
      "order": 2,
      "artifact_path": "...",
      "mime": "image/png"
    }
  ]
}
```

After the clip planner declares roles, Story Atom may re-label those same images as `opening_anchor`, `intermediate_anchor`, or `terminal_anchor` for later Video agents.

## Requirements

- frame ID must travel with every image;
- chronological order must be explicit;
- do not rely on attachment order alone;
- missing optional rendered context must not corrupt Story Atom graph execution;
- stale/missing artifact paths must be diagnosed explicitly;
- never write Story Atom story/state truth based solely on what a generated image seems to contain.

Optional: create a storyboard/contact sheet for global scene inspection, but it supplements rather than replaces individually identified frame images.

---

# Slice B — Consume `storyatom.video_generation.v2` directly

Introduce a v2 package parser/runtime model with no graph-reconstruction requirement.

The runtime must consume, at minimum:

- `clip_id` and sequence;
- container ID;
- ordered frame anchors + roles;
- duration;
- acting/dialogue timeline;
- motion direction/timeline;
- canonical entity/state bindings;
- required/optional references;
- extension budget + extension acting/motion;
- tail state;
- blocking findings/provider readiness.

## Hard rule

For v2 packages, remove the need for compatibility enrichment such as reopening Story Atom to overlay missing `timeline`, `voices`, `dialogue`, `frames`, or state bindings.

Current compatibility helpers may remain for legacy packages, but v2 execution should fail loudly if a required field is absent rather than silently reconstructing it from another source.

Target separation:

```text
legacy package -> compatibility enrichment allowed
v2 package     -> self-contained execution only
```

---

# Slice C — Story Atom clip ID is the ship unit

For Story Atom-native v2 execution, do not run a second Morpheus semantic clip packer.

The authored Story Atom `clip_id` is the logical production unit.

Current Morpheus clip-planning/grouping logic may remain for legacy/non-Story-Atom paths, but must be isolated from v2.

The v2 runtime must never regroup frames because of local duration heuristics, continuity keys, or legacy per-frame assumptions.

If a provider cannot execute the logical clip in one request, the provider capability layer may segment **execution** while retaining one logical clip ID.

---

# Slice D — Provider-neutral reference roles

Do not pass one anonymous list of images and hope the provider infers which are chronological anchors versus identity plates.

Normalize references into explicit roles before provider adaptation.

Required roles should support at least:

- `opening_anchor`;
- `intermediate_anchor`;
- `terminal_anchor`;
- `cast_identity`;
- `cast_state`;
- `extra_identity` where useful;
- `prop_reference`;
- `location_reference`;
- optional prompt/storyboard sheet if a provider path still needs one.

Recommended internal shape:

```json
{
  "reference_id": "...",
  "role": "terminal_anchor",
  "frame_id": "frame_0003",
  "entity_id": null,
  "required": true,
  "priority": 100,
  "artifact": "..."
}
```

## Reference packing rule

Provider limits must never silently drop a required authored target anchor because lower-value plates happened to appear earlier in a list.

Packing should be deterministic and capability-aware.

Default priority semantics:

1. opening anchor;
2. terminal target anchor;
3. required canonical cast-state references not already embodied reliably in anchors;
4. critical prop/location state required for continuity;
5. intermediate anchors in chronological order;
6. optional identity/location/prop references;
7. optional prompt sheet.

Exact provider adapters may refine this ordering based on supported reference semantics, but required authored anchors may not disappear silently.

If all required references cannot fit, the adapter must either:

- use a provider-supported alternative strategy;
- split provider execution while retaining one logical clip;
- or fail with an explicit provider-capability finding.

Do not quietly truncate.

---

# Slice E — Morpheus provider preset/prefix

Morpheus should prepend a provider-facing instruction that explains how to interpret Story Atom's image roles.

This instruction is execution syntax, not story semantics, and therefore belongs here.

## Baseline semantic preset

The exact provider wording can be adapter-specific, but the xAI/native-style baseline should communicate the following:

```text
[VIDEO CONDITIONING INSTRUCTION]

Generate one continuous video clip.

Treat OPENING_ANCHOR as the exact visual condition at the first moment of the clip.

Treat INTERMEDIATE_ANCHOR and TERMINAL_ANCHOR images as ordered chronological visual destinations. Progress naturally toward their composition, subject state, blocking, framing, and visual relationships through continuous motion. Do not interpret the later anchors as simultaneous reference images and do not restart the scene simply because a later anchor is present.

Identity/state reference images establish canonical appearance only. They are not additional chronological moments in the clip.

Preserve character identity, wardrobe/state, props, location continuity, and authored spatial relationships.

Follow the supplied motion direction and acting timeline as one coherent performance. Do not add, duplicate, paraphrase, or reassign dialogue.
```

The user-facing application does not need to expose this as editable prose, but it must be recorded in the generation audit.

## Audit requirement

Persist separately:

- `provider_preset`;
- compiled Story Atom motion prompt;
- exact acting/dialogue block;
- final submitted prompt/request fields;
- ordered reference list + role + whether accepted/dropped and why;
- provider/model/capability profile.

A hidden instruction that cannot be inspected after a bad generation is merely future archaeology.

---

# Slice F — Compile exact dialogue + motion into provider requests

Dialogue authority comes from Story Atom's structured Acting ledger, not prompt scraping.

For each provider invocation, Morpheus receives already-separated primary or extension acting data.

Construct the request deterministically from:

```text
provider preset
+
motion direction
+
exact canonical dialogue/timestamps/delivery for THIS invocation only
+
provider-safe structured metadata
```

## Hard dialogue rules

- never harvest all `Speaker: line` patterns from scene prose;
- never infer dialogue ownership from motion prose;
- never include a sibling clip's exact line as contextual quotation;
- never repeat primary dialogue in an extension unless Story Atom explicitly assigned a separate canonical line there;
- never paraphrase exact words;
- preserve canonical speaker;
- preserve timestamps/delivery as far as the provider supports.

If a provider has a separate dialogue/audio field, use structured acting data for that field while ensuring the motion prompt does not accidentally repeat the same spoken words.

## Example compiled request semantics

```text
[MOTION / VISIBLE PERFORMANCE]
Begin directly from OPENING_ANCHOR ...
During dlg_0041 Lyron slows ...
After dlg_0041 hold Lyra's reaction ...

[DIALOGUE / SPOKEN PERFORMANCE]
00:01.20-00:03.70  cast_lyron  quietly, concerned
"Don't look too long."

00:05.10-00:05.60  cast_lyron  soft, grounding
"Come."
```

Exact formatting is provider-specific; ownership is not.

---

# Slice G — Provider capability adapter

Create/strengthen a provider capability layer so Story Atom stays provider-neutral.

A capability profile should be able to describe:

- maximum primary duration;
- maximum extension/continuation duration per request;
- maximum reference images;
- support for opening image lock;
- support for multiple chronological image anchors;
- start/end transition support;
- reference-to-video support;
- continuation support;
- audio/dialogue support;
- prompt length/format constraints;
- accepted image roles or provider-specific reference semantics.

Recommended execution strategies:

- `single_take_r2v`;
- `anchored_i2v`;
- `multi_segment_continuation`;
- `start_end_transition`;
- provider/media-style premium route where configured.

The Story Atom package declares logical intent. Morpheus chooses a compatible execution strategy without changing semantic ownership.

---

# Slice H — Logical extension budget vs transport segmentation

Fix the current mismatch where Story Atom can authorize a longer continuation but transport clamps it to a smaller hard maximum.

Morpheus must accept a logical extension budget and segment provider execution when necessary.

Example:

```text
Story Atom logical extension: 14s
provider max continuation request: 10s
Morpheus transport plan: 10s + 4s
```

Requirements:

- retain the same logical `clip_id`;
- maintain continuation state/tail frames across transport segments;
- divide extension acting/motion according to Story Atom's authored timestamps rather than duplicating the whole extension prompt on every segment;
- verify dialogue coverage after all segments;
- stitch to one logical clip artifact.

Do not silently clamp 11-15 seconds to 10 seconds.

---

# Slice I — First-run/retry path must be identical

The v2 path must not behave differently on the first execution because packages were checked before Story Atom's Video stage/package refresh had completed.

Required orchestration:

```text
ensure Story Atom Video directing layers complete
        -> refresh/compile v2 packages
        -> validate provider_ready
        -> execute v2 packages
```

Do not:

```text
check for packages
 -> find none
 -> run Story Atom Video stage
 -> fall into legacy Morpheus clip planner
```

A retry of the same project must select the same authoritative v2 lane as the first run.

Add regression tests proving this.

---

# Slice J — Alias semantics and unique clip export

Frame aliases may continue to resolve a clip artifact for Studio/UI lookup, but aliases do not define export ordering.

A multi-frame logical clip may intentionally map:

```text
frame_A -> clip_X.mp4
frame_B -> clip_X.mp4
frame_C -> clip_X.mp4
```

Final film export must concatenate `clip_X.mp4` **once**, not once per frame alias.

## Required export source of truth

Export ordered unique authored logical clips by Story Atom package `sequence`/clip order.

Do not derive film concatenation order by iterating every frame artifact.

Add a regression fixture where one clip owns three frames and prove the final export contains the clip once.

---

# Slice K — Prompt sheet compatibility

Legacy prompt-sheet behavior may remain where a provider path benefits from it, but v2 semantic correctness must not depend on scraping or stripping giant legacy prose sections.

The v2 package already separates:

- motion;
- acting/dialogue;
- entities/state;
- references;
- provider preset.

Prompt sheets should therefore be an adapter optimization, never the only place where critical cast/state/location constraints exist.

If a provider adapter generates a prompt sheet, record its source fields and include it as an explicitly typed reference.

---

# Slice L — Legacy isolation and migration

Keep recent defensive fixes for old packages while v2 rolls out.

## Legacy only

- graph overlay/enrichment to recover missing package fields;
- dialogue sanitation required because old prose leaked sibling lines;
- Morpheus semantic clip packing/grouping for Story Atom projects;
- old frame-centric export assumptions.

## V2

- self-contained package;
- structured dialogue ownership;
- Story Atom clip IDs authoritative;
- explicit image roles;
- provider capability adaptation only;
- unique logical clip export.

Recommended migration:

1. add v2 parser/runtime beside current clip runtime;
2. prefer v2 packages whenever present and provider-ready;
3. keep legacy compatibility lane for older projects/artifacts;
4. add metrics/audit indicating which lane executed;
5. once v2 is proven, mark Story Atom-native use of legacy clip planner deprecated;
6. remove compatibility reconstruction only after no supported project requires it.

---

# Expected code areas

At minimum inspect/update:

- `pipeline/storyatom/adapter.py`
- `pipeline/storyatom/packages/clip_runtime.py`
- `pipeline/storyatom/packages/execute.py`
- `pipeline/storyatom/packages/instruction.py`
- `pipeline/handlers/video_clip.py`
- `pipeline/phase6_video_clips.py`
- `pipeline/ensemble/clip_dialogue.py`
- `pipeline/ensemble/media_runtime.py`
- `pipeline/video_clip_plan.py`
- `pipeline/media/export.py`
- `pipeline/ensemble/export_runtime.py`
- video/provider capability/config modules
- generation audit/production state records
- tests for package runtime, provider request assembly, references, extension, dialogue, first-run orchestration, and export.

Prefer a dedicated v2 runtime/adapter model rather than layering more conditionals into legacy `ClipRuntimeSpec` until ownership is impossible to see.

---

# Required tests

## Package/runtime

- parse complete v2 package;
- reject missing required v2 data rather than graph-overlaying it;
- execute v2 without reopening Story Atom graph;
- legacy packages still use compatibility lane.

## Rendered-frame handoff

- container frame artifacts are passed with exact frame IDs/order;
- missing frame artifact produces useful diagnostic;
- Story Atom Video can run without image context where allowed;
- image context cannot be confused with canonical source truth.

## Dialogue

- only owned primary lines enter primary request;
- only owned extension lines enter extension request;
- sibling dialogue cannot leak through motion prose;
- no dialogue prose harvesting;
- speaker and exact words preserved;
- Whisper/verification validates coverage without changing ownership.

## Reference packing

- opening + terminal anchors survive reference limits;
- required state plate survives optional intermediate plates where appropriate;
- impossible required reference set fails explicitly;
- dropped optional refs are recorded with reason;
- chronological anchors remain distinguishable from identity/state plates.

## Extension

- 14s logical extension executes as provider-supported segments rather than clamping to 10;
- dialogue/motion is partitioned across transport segments without duplication;
- final artifact remains one logical clip.

## Orchestration

- first run and retry both choose v2;
- no v2 project falls through to legacy semantic clip packing after Wave 9 completes.

## Export

- a clip owning three frames exports once;
- multiple logical clips export exactly once each in package sequence;
- frame aliases continue to resolve for UI lookup without changing film ordering.

## Audit

- provider preset recorded;
- Story Atom motion recorded;
- acting block recorded;
- final submitted prompt/request recorded;
- ordered references + roles + packing decisions recorded;
- provider/model/capability strategy recorded.

---

# Implementation order

- [ ] Add v2 package/runtime types and explicit legacy-v2 dispatch.
- [ ] Add rendered frame visual-context handoff into Story Atom Video execution.
- [ ] Make Story Atom `clip_id` authoritative for v2; isolate `video_clip_plan.py` from v2.
- [ ] Add reference-role normalization and deterministic capability-aware packing.
- [ ] Add provider preset/prefix composition and complete request audit.
- [ ] Compile motion + structured exact dialogue without prose ownership inference.
- [ ] Add provider capability profiles/execution strategies.
- [ ] Implement logical extension transport segmentation beyond one provider call.
- [ ] Fix orchestration so Video stage/package compilation completes before v2 package selection.
- [ ] Fix export to use ordered unique logical clip packages rather than frame aliases.
- [ ] Keep legacy compatibility defenses scoped to legacy path.
- [ ] Add full regression matrix and update architecture docs.

---

# Definition of done

This implementation is complete only when:

1. Morpheus can provide approved rendered frame images back to Story Atom Video agents with explicit frame identity/order.
2. A `storyatom.video_generation.v2` package executes without Story Atom graph reconstruction.
3. Story Atom's logical clip ID is the v2 ship unit.
4. Provider requests use explicit anchor/reference roles.
5. The first frame is treated as the opening moment and later frame anchors are treated as ordered visual destinations, not simultaneous anonymous reference images.
6. Exact dialogue comes only from structured Acting ownership and appears only in the correct provider invocation.
7. Motion prose cannot accidentally duplicate sibling dialogue.
8. Provider limitations alter execution strategy, not Story Atom semantics.
9. Logical extension budgets larger than one transport call are segmented rather than silently clamped.
10. First run and retry follow the same v2 path.
11. Multi-frame clips export once in authored clip sequence.
12. Every hidden provider preset and reference-packing decision is auditable after generation.

The northstar is simple: **Story Atom directs. Morpheus executes. Frame images are chronological anchors, dialogue ownership is structural, and provider syntax never becomes story truth.**
