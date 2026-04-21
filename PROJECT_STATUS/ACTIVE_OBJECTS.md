# Active Project Objects

> Open work items being tracked. When an item is completed, it is
> recorded with a commit reference and removed from this list.

Last refreshed: 2026-04-20.

---

## OBJ-010: CC parser `///PROP_RELATION` directive
- **Status:** OPEN — schema landed, parser side missing
- **Priority:** Medium
- **Context:** `StagingBeat.prop_positions` and `StagingBeat.prop_cast_relations`
  fields exist in `graph/schema.py` (commit `0617272`), and the frame_enricher
  populates `PropFrameState.screen_position` + `interacting_cast` from the LLM
  per frame. But the CC parser doesn't yet read a `///PROP_RELATION` line out
  of the skeleton, so cast↔prop relations have no scene-level seed and the
  enricher invents them from prose alone.
- **Work:**
  1. Add `///PROP_RELATION prop_id cast_id verb beat=start|mid|end` syntax
     to `agent_prompts/creative_coordinator.md` skeleton spec.
  2. Parse it in `graph/cc_parser.py` into `SceneNode.staging_plan[beat]
     .prop_cast_relations`.
  3. Plumb scene-level relations as a hint into the frame_enricher input
     alongside `staging_anchor.by_cast` so the LLM has explicit guidance.

## OBJ-011: Prop-relation propagation across frames
- **Status:** OPEN — partially mitigated by enricher prompt
- **Priority:** Medium
- **Context:** When the enricher's per-frame call sees Lyra holding the needle
  in frame N's `previous_frame_state`, the system prompt instructs it to
  default to "still holding" in N+1 unless prose breaks the relation. Works
  most of the time but has no enforcement — a flaky model emit can drop
  the relation silently.
- **Work:** Add a deterministic propagation pass after frame_enricher returns:
  if N has `cast_state.prop_relations[X] = "holding"` and N+1's enriched
  state lacks `X` AND the prose has no explicit drop verb (sets, drops,
  passes, places, releases), copy the relation forward. Mirror to
  `PropFrameState.interacting_cast` to keep the bidirectional invariant
  (see REMEMBER.md → "Prop Blocking + Cast↔Prop Relations").

## OBJ-012: "Second loop" symptom audit
- **Status:** OPEN — user reported residual loop after commit `2d3118b`
- **Priority:** Medium
- **Context:** Commit `2d3118b` ("Fix pipeline loop: mark skipped phase
  complete in manifest") closed the most obvious infinite-skip path, but
  the user reports they still occasionally see the pipeline re-entering a
  completed phase. No specific project ID captured yet.
- **Work:**
  1. Ask the user for a project ID + symptom description next time it
     reproduces, with timestamps so we can pull the right `events.jsonl`
     window.
  2. Trace `events.jsonl` for back-to-back `phase_started` events on the
     same phase number; cross-reference with `manifest.json` advance-phase
     calls.
  3. Suspects to rule out: phase 4 frame-budget retry, phase 2c validator
     re-entry on staging_anchor mismatch, asset hydration causing a
     workspace re-snapshot that re-fires `_ensure_pipeline_catchup`.

## OBJ-013: User-uploaded refs into the cast bible
- **Status:** OPEN — not yet investigated
- **Priority:** Low
- **Context:** When the user uploads a cast composite via
  `upload_entity_image`, the file is tagged + stored + reflected in
  `graph.cast[cast_id].composite_path`. But the cast bible
  (`build_cast_bible` in `graph/reference_collector.py`) builds appearance
  notes from `CastIdentity` fields, not from the uploaded image. If the
  upload depicts a different wardrobe / hair / age than the identity says,
  the bible's textual prompt and the visual ref drift apart.
- **Work:** Decide policy — either (a) re-derive identity from the upload
  via a Grok vision pass and rewrite `CastIdentity`, or (b) add an
  `appearance_overrides` block on `CastNode` populated from upload metadata
  that the prompt assembler prepends to the identity description. (b) is
  less invasive; (a) is more accurate but expensive.

---

## Recently shipped (2026-04-20 sprint)

Tracked here as a pointer for agents reviewing recent context. Full
architectural notes live in `AGENT_READ_HERE_FIRST/REMEMBER.md`.

| Object | Commit | Summary |
|---|---|---|
| Scene mapper pre-pass | `cf0fe0f` | `graph/scene_mapper.py` — direct xAI call producing `source_files/scene_map.json`; CC reads it as authoring spine; ≥80% scene-coverage gate. |
| `mediaStylePrefix` sync | `6abc051` | `set_project_concept` refreshes prefix from `MEDIA_STYLE_PREFIX` whenever slug changes. |
| Hydration debounce + inline upload tagging | `24abf7b`, `4de8f66` | Per-project 30s TTL on `_hydrate_project_assets_for_replica`; uploads tagged inline before Supabase sync; label sourced from `entity["name"]`; `tag_image(force=True)` for re-uploads. |
| Prop blocking + cast↔prop relations | `0617272`, `e7afc9a`, `bef61bd` | Schema additions (`PropRelation`, `PropFrameState.screen_position`, `CastFrameState.prop_relations`, `StagingBeat.prop_*`); enricher emits `prop_states` + bidirectional mirror; prompt assembler renders verb-grouped phrases + per-prop blocking lines. |
| Timeline dialogue overlay readability | `6db626d` | Drops `-webkit-line-clamp`, raises min font 9 → 12, exposes `dialogueIds[]` per frame. |
| Preview / Export / Clip surface separation | `ba587d0`, `aca163e` | `MainStage.FullVideoPreview` plays full video with seek-on-frame-select; `VideoExportWizard` drops clip option; `TimelineBar` clip modal stays the single-clip surface. |
| Dialogue as time-block | `bcf2581` | Duration-based spill decision (~2.5 wps) + duration-weighted word distribution; UI filters use authoritative linkage exclusively; reaction frames silent. |
| Docs catch-up | `08c0bab` | `AGENT_READ_HERE_FIRST/{README,REMEMBER}.md` updated for everything above. |

---

## Archived

### OBJ-001: CC-First Deterministic Graph Construction
- **Status:** SHIPPED — fully implemented and live in production
- **Spec:** `build_specs/cc_first_deterministic_spec.md` (1072 lines)
- **Note:** All 10 implementation steps complete. The pipeline runs through
  Phase 2a (cc_parser) → 2b (frame_enricher) → 2b.5 (grok_tagger) → 2c
  (validators) → 2d (prompt_assembler/materializer) on every project run.
  Refer to `REMEMBER.md` "ARCHITECTURAL DECISION: CC-First" for the
  current architecture overview.

### OBJ-002 / OBJ-003: Corrective fixes / NAC test run
- **Status:** Superseded by months of subsequent work; no longer relevant
  trackers for current development.
