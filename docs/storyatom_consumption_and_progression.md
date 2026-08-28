# Story Atom Consumption and Studio Progression

This is the runtime contract for the Story Atom → Morpheus boundary.

Story Atom authors. Morpheus executes. Studio displays.

There is one consumption path and one progression policy. Stage-specific
patches that re-interpret Story Atom output are not allowed.

## Layers

```text
Story Atom agents
        ↓
Canonical Store truth
        ↓
Mechanical graph / package compilation
        ↓
authoring_revision  (immutable contract)
        ↓
pipeline.storyatom.readiness     ← one graph-shape monitor
pipeline.storyatom.consumption   ← one package adapter
        ↓
Morpheus control (schedule / gate / spend)
        ↓
Production runtime (providers)
        ↓
Durable project state (operations, artifacts, diagnostics)
        ↓
pipeline.storyatom.progression   ← one policy
        ↓
Studio (view + user commands)
```

| Layer | Answers |
| --- | --- |
| Story Atom | What should exist? |
| Consumption | What is the exact packaged contract? |
| Control | What should happen next? |
| Runtime | How do we execute this work? |
| Durable state | What actually happened? |
| Progression | Which operation is current? |
| Studio | What does the user see, approve, retry, or cancel? |

## Authority hierarchy

1. **Authored** — package `authoring_revision` and package identities
2. **Production** — durable artifacts and completion facts
3. **Execution** — *active* worker attempts only
4. **Presentation** — workspace overlay and Studio

A stale queue row cannot override a durable completion fact.

A web pod must not recompute `storyatom revision` and rewrite a worker result.

Studio is a projection. It is not a truth source.

## One consumption path

`pipeline.storyatom.consumption.consume_handoff()` is the only mechanical
read of packaged Story Atom truth for Morpheus control, recovery, overlay,
retry, and Studio.

It:

* reads clip identity, count, and order from the package list;
* reads reference role, requiredness, optionality, and order exactly;
* requires the current authored Video v2 contract to carry exactly one logical clip per approved frame;
* preserves that explicit 1:1 clip/frame identity without regrouping;
* never calls the vendor `revision` CLI.

Reference execution enters through
`pipeline.storyatom.consumption.consume_package_authority()` and consumes the
same revisioned registry. Current Story Atom packages carry explicit
`supplied_reference` and `gen_reference` branches for cast, props, and
locations. The generated branch transports one complete agent-authored
renderer description; Morpheus adds only mechanical provider/style
constraints. A declared but missing supplied asset fails closed. Unversioned
projects keep the isolated compatibility serializer. Malformed v1
reference contracts never invent story facts. When a current video package is missing a plate, or names a place-view
cell (`loc_*_orb_*`) as `location_reference`, Morpheus may mechanically
index the parent `loc_*`, unique `state_*`, unique `xtr_*`, or unique
prop `mode_*` already authored on that clip's wave 1–3.5 frames or
scene. That is pointer recovery, not reconstruction: it does not rewrite
the package, flip `provider_ready`, or choose a fact when frames
disagree. Waiting siblings do not fail chargeable work. After export,
durable stills are not regenerated on an `authoring_revision` fence.

The packaged fingerprint *is* the authored revision. Workers that hydrate
the Store may pass an explicit Store hash to fence execution. Web pods use
the handoff.

Paid media never rewrites Story Atom. `script_generation` runs Story Atom
stages 3 and 4 (beats, then `image_` leaves). `frame_generation` only
renders that frozen handoff. `video_generation` may still invoke Story Atom
waves 9-11 because clip packages need rendered-frame context; after that
child exits, Morpheus adopts the new packaged `authoring_revision` and
renders. It does not fail-close on the planned next-wave stamp.

## Graphing-done is one monitor

`pipeline.storyatom.readiness` is the only read of Story Atom CID prefixes
for "has this stage been authored?". It does not change Story Atom data.
It inventories the prefixes and fields image/video generation consume.

| Fact | Graphing-done contract | Not this |
| --- | --- | --- |
| `outline_authored` | `chr_` + `cast_` + `loc_` + at least one node | a `store.db` or `project_graph.json` file existing |
| `script_authored` | film/short-film `beat_`; comic `page_` + `panel_`; trailer `cut_` | outline `chr_` or `mov_` nodes |
| `pictures_packaged` | every `frame_`/`evt_`/`panel_` has an `image_` leaf | a rendered PNG existing |
| video packages | current provider-ready Video v2 packages | a `video_prompts.json` file existing |

Approvals stay in progression. Durable renders stay in production state.
`has_story` still means "the graph has nodes"; it is not outline-complete.

`adapter.stage1_complete`, `stage3_complete`, `stage4_complete`,
`StoryAtomGraph.gate_facts()`, the worker outline contract, and
progression all read this monitor. Stage-specific reinterpretation of
Story Atom output is not allowed.

## Operations vs attempts

```text
Operation: reference_build   status = COMPLETE
  Attempt #1 FAILED
  Attempt #2 COMPLETE
```

The failed attempt remains observability. It does not make the operation
failed after a later success.

`classify_job()` maps a queue row onto:

* `failed_blocking`
* `failed_nonblocking`
* `incomplete`
* `waiting`
* `degraded`
* `cancelled`
* `credit_stop`
* `complete` / `generating` / `queued`

Purple in Studio is a presentation of one of those classes.

## Durable machine

Retries live inside operations. They do not rename project progression.

```text
OUTLINE_RUNNING → OUTLINE_READY
PREPRODUCTION_RUNNING → ENTITY_READY
REFERENCES_RUNNING → REFERENCES_READY
SCRIPT_RUNNING → SCRIPT_READY
FRAMES_RUNNING → TIMELINE_READY
VIDEO_RUNNING → VIDEO_READY
EXPORTING → EXPORTED
```

Recovery asks: what is the earliest genuinely incomplete or actively failed
operation for the current authoring revision?

## Artifacts

`pipeline.storyatom.production_state.durable_artifact_exists()` is the only
existence test. Object storage plus the canonical record is existence.
A missing local file is not absence.

## Diagnostics

`pipeline.storyatom.diagnostics.ExecutionDiagnostic` is the envelope Studio
renders. `/workspace` must stay readable and attach this record when an
operation is broken.

## Tests

`tests/test_storyatom_progression_contract.py` is the ladder matrix.
Individual stage workarounds are not a substitute for that contract.
