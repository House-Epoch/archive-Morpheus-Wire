# SAMO orchestration log

Authoritative design: docs/samo/00-README.md through 11-board-detail-verbatim.md in Story Atom.
This is an execution record, not a spec amendment. Nik authorized supplemental Fieldy/FigJam review on 2026-10-19; evidence is in samo_review_evidence.md.

## Baseline verified 2026-10-19 UTC

- All twelve master documents read in full before builders were assigned; both copies match byte for byte (SHA-256).
- Story Atom began clean on samo at 684af099690508f8b26d685c9355b40bff429f2f.
- Morpheus Wire began clean on samo at 3b834ed.
- No archive/pre-samo merge, paid provider call, deployment, database migration or pregraph service deletion.
- Current user instructions and DECIDED WITH NIK override older prose.
- Passing a bounded package does not establish full pipeline acceptance.

## Approved and pushed

| Package | Repo / commit | Spec | Orchestrator validation |
| --- | --- | --- | --- |
| source_conversion | Story Atom / 8d3d6b6c559b0b0d0969e03cb4b6e7e6b42b7c45 | 03 upload/conversion override; 07 deploy entrypoint | Actual source, tests, upload/server diff and lockfile reviewed. PDF/TXT/MD/FDX preserved; DOCX text/tabs/breaks supported; npm start added. Full current suite: 21 pass, 0 fail. Remote samo equals commit. |
| deterministic_media_geometry | Morpheus / e611ae780f6ff3f5903069660be5a5215c58aaed | 03 section8; 04 dissection; 11 board detail | Actual source/tests/staged diff reviewed. Original six-point batches split by top-level location; cast filtered to board then cap9; exact grid crop/trim/upscale. Synthetic-image tests: 10 pass, 0 fail. Remote verified. |
| specified_media_routes | Morpheus / cc1a502f6af0775e4c27d73f3b5014537d876fc8 | 04 cast/edit/comic/video/voiceover wiring | Actual diff and new tests read. Seedream landscape cast; 2k cast edits; Nano/GPT fallbacks; unsupported video/voiceover fallbacks removed; deterministic quotes reject unknown costs. Orchestrator run: 12 pass, 0 fail. Remote samo equals commit. |

Limits: source storage still filesystem; geometry is not a complete compositor; route changes are not the full production pipeline. No end-to-end or live-host pass is claimed.

## Current packages

| Package | Builder | Status | Checkable acceptance |
| --- | --- | --- | --- |
| source_preparation_background | storyatom_ingest | Building | Immediate existing run id before slow download/conversion; status persists terminal success/failure; existing host-driven submit/next continues. No backend model or new tool names. Restart recovery remains open. |
| shared_forty_kind_registry | contract_audit | Naming audit before edits | One registry drives schema and living kind/level reads; exact40 kinds, Action/Ambience/Wardrobe L6; no invented DAG parents or stage sequencing. |
| four_input_video_contract | morpheus_runtime | Building | plan_clip through job preparation uses only director board, location sheet, cast sheet, prop sheet, in that order; no media style image/text; missing sheets refuse. |
| storage_migration_proposal | deployment_inventory | Preparing review | Exact storage/ownership migration plan from current persistence; no platform mutation; separate implementation plumbing from true missing design rules. |
| complete_media_compositors | media_compositors | Blocked on layout definition | No additional complete compositor can satisfy exact-pixel review without the missing layout decisions below. No unused scaffolding added. |
| deployment_inventory | deployment_inventory | Audit complete | Railway topology, failed SA deployment, preserved pregraph service, Supabase tables and FK dependencies inspected read-only. |
| host_proof_readiness | host_proof_readiness | Audit complete; live proof pending | Existing connectors/tool inventory inspected. Opera extension now connects; no new connectors installed, OAuth completed or widgets verified. |

## Bounces and corrections

1. Geometry grouping initially filled a split batch with points from the next batch. Bounced under 03 section8: take six consecutive workspace points, then split at top-level location changes. Builder corrected; tests cover the boundary.
2. Seedream route initially lacked a deterministic estimate entry. Bounced under 01 section4 and 04 cost wiring: APPROVE must show a real estimate, never silently zero. Builder added specified estimate plus unknown-model rejection test.
3. Cast edit output resolution needed explicit2k to satisfy 04/11 sheet geometry; builder scoped2k to those routes and verified live read-only provider quotes. Other edits retain existing resolution behavior.
4. Source package staged diff check caught a trailing empty line. Returned to same builder; corrected before commit.

## Questions for Nik

1. RESOLVED with Nik2026-10-19: retain Culture→World, Existence→World, Advancements→World, Events→World as explicit same-level exceptions.
2. RESOLVED with Nik2026-10-19: Time of Day→Setting is the fifth explicit same-level exception.
3. RESOLVED with Nik2026-10-19: only applicable specific parents required. Singular prefixes confirmed for the nine previously ambiguous plural level labels. Both spec copies updated to contractv0.3 with the complete40row table.
4. State scoring:11 says deterministic hints sum to confidence and flag at50%; exact weights, normalization and temporal-gap rule are absent. What formula is intended?
5. Visual contract:06 requires agreed Figma mockups and marks the prototype unreviewed. Which approved snapshot governs widgets and remaining compositor placement/typography?
6. Geometry:04 cast crop heights total1146 inside1152 without origins/gap placement;11 single-cast sidebar differs by2px;3–5-cast internal layout and reference sheet item dimensions/drop threshold are undefined. Tags and text bands lack placement/typography/overflow details.
7. Partial storyboard: splitting a six-point batch by location can leave fewer than6 frames, while generation still specifies a six-frame grid. What occupies unused cells, and how is clip duration/prompt adjusted?
8. Cover prompt: Fieldy confirms the cover workflow was approved, but10 still lacks the frozen GATHER PROJECT COVER prompt. Need the exact prompt text or approval of a concrete draft before freezing it.
9. Interrupted ingestion: after process restart during source preparation, should a persisted run resume automatically or become failed/interrupted? Existing loop has no recovery lease policy. No new policy chosen.

Resolved by supplemental evidence: the dependency table was recovered (no longer a missing-file question). Fieldy confirms the host or host sub-agent fills forms and repeats the loop; no server-side model should be invented. Already approved L5/workflow decisions do not need reapproval. Immediate source preparation is being ported independently of reasoning.

## Deployment observations

- Railway project20c05602-a62b-42ce-88a0-dddac63a07a2, environment8a9f7113-32e4-427e-b0cb-b4e25b7a6cef.
- Story Atom latest main deployment3cf6d734-05c9-45cf-b344-f5c81c1bfd0e failed: No start command detected. Entrypoint is fixed on samo, not deployed.
- Ordinary services still follow main; pregraph test follows test/cloud-pregraph-loop and is successful.
- No shared variables currently present. Supabase kvxxkubbdhexasypmvil healthy; no sa_* or sh_observations yet.
- Old media/job foreign keys depend on mwcp projects/story nodes; ownership must be inverted before dropping their targets.
- New storyatom-cloud-sdk repository absent. Existing unrelated dirty SDK files were left untouched.
- Existing connectors expose legacy tools, not the required new SAMO set.
- Required remaining gates: integration tests, deploy, acceptance on Julie, test-project reset, two-connector ChatGPT OAuth/tool/widget/live APPROVE proof. Then flag Claude testing for Nik with API-key fallback.

## Preserved pregraph provenance

- Branch test/cloud-pregraph-loop:8f3181bd00f7f25f163cf10e0bc78ca9747dc417.
- Baseline service/core.mjs, server.mjs, file-start.mjs, upload.mjs match that branch.
- Proven behavior is start → issue form → host submit → next, with status/SSE; it is not an autonomous inference worker.
- Pregraph service and volume remain until the required behavior is demonstrably ported and validated.

## Latest review gate

- Immediate-source preparation package bounced: new preparation function still generated T_ ids, violating01/02. Same builder is migrating the generator and direct callers to time_point_* with the shared-registry builder.
- Video input package bounced: four-image order passed, but actual prompt retained superseded floor-plan/anchoring-moment directions and non-snake-case clip storage key. Same builder must implement04's frozen genre/verbatim-source template and canonical key.
- Additional open question: how should a required cast or prop reference sheet be represented when a board contains none of that category? No blank-sheet rule was invented.
- Registry builder is now implementing the confirmed v0.3 parent/prefix rules; storage builder is implementing the reviewed SA transaction foundation. Neither package has passed root review yet.
