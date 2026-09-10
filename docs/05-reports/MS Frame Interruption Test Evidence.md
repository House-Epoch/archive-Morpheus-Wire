---
tags: [type/report, project/morpheus-wire, reliability, testing]
updated: 2026-09-06
---

# Frame interruption test evidence

The new composed tests exercise recovery across one dependent frame's paid direction, rendering, observation, acceptance, and next-frame input preparation. They use real Python services, the installed Story Atom SDK, decoded image bytes, and the actual PostgreSQL migrations. Provider responses, Storage, project rows, and owner review actions are explicitly synthetic. This report does not establish live provider quality or a production restart; that evidence belongs in [[MS Production Workflow Proof]]. No application behavior, financial policy, or migration changes accompany these tests.

## Composed Python path

`tests/test_ms_frame_interruption_chain.py` starts with a synthetic accepted predecessor and an authored three-slot lane. The real image director service produces a recorded decision through an intercepted transport; the real image compiler creates the renderer request; the paid media service saves and decodes a JPEG; the paid observer attaches that exact JPEG and prior context; and `ProductionBoard.commit` checks the resulting SDK and cloud evidence. Explicit test owner approval is supplied separately from model output.

Seven boundary cases kill execution after the durable provider receipt, output index write, wallet settlement, run-budget settlement, observer response, observer settlement, or acceptance. An eighth case retains both target and exact attached-predecessor comparison citations across observer-response interruption. A process-exit exception bypasses normal error handlers. Each restart destroys the scratch directory and creates fresh service objects. Exact request, media, diagnostic, direction, and observation bytes are read from the surviving Storage double. The next frame is prepared from the saved acceptance and reread source manifest, with the exact accepted JPEG and observation.

Each chain asserts one image POST, one image-wallet reservation and settlement, one image-budget settlement, one director POST, one observer POST, and one new accepted result. The third slot remains unaccepted; preparing its context does not purchase or accept it. The RPC and wallet doubles model durable transaction results but are not proof of database locking or real credit movement.

`tests/test_ms_frame_storage_interruptions.py` adds failed object writes, lost upload responses, failed index writes, lost index responses, and process death after POST without a saved provider ID. Known uploads recover without overwriting bytes or making another image purchase. An unknown submission remains an unreconciled hold across three fresh executors; no ID, price, output, or refund is fabricated.

## PostgreSQL composition

`tests/postgres/frame-interruption.test.mjs` runs the actual per-item billing, budget, manifest, usage, receipt, media-contract, acceptance, and original-media-usage migrations through PostgreSQL/PGlite. Its baseline relations and provider/index facts are synthetic, and it does not claim to verify Storage bytes. The real per-item reserve and settlement functions produce one credit debit and retain it across lost-result replays. The media usage row remains linked to that same wallet item so later job billing can exclude it.

Eight scheduled service-level begin calls yield exactly one submission permission; subsequent calls yield none. A stale fence fails. A submitted request without a provider ID remains held. Five settlement and acceptance calls recover the same identities. Acceptance before observer settlement fails without advancing the lane; after settlement, exactly one acceptance advances to the correct next slot. The current composition includes migration `20260907042000`: the same queue job receives a replacement usage after its image-wallet debit, while the original usage closes. Image settlement retains its creation-time usage and immutable journal; the subsequent observer uses the new usage. The full financial result is one image debit, three attributed usage rows (director, image, observer), one completed image attempt, and one accepted frame. These are database facts for synthetic fixtures, not actual provider purchases.

PGlite serializes requests in one PostgreSQL engine. These tests exercise duplicate callers below the UI but do **not** establish independent-session lock contention, queue-claim timing across pods, Railway restarts, or hosted Supabase behavior. The live two-frame/restart proof must cover those operational boundaries separately.

## Reproduction

The original source baseline was `eeb9e2314586437d96de2ed40a2c6bf24720dbfa`. The current test PR is rebased onto merged main `ee5513ee164d7679e434ddbc11179bdce3029503`, including the observer citation correction and creation-time usage binding. Both use genuine Story Atom submodule `51043b819dbd67cc40c7a8c0dea5d19b6fdf7907`. Use Python 3.12, disable network/live tests, and do not inherit provider credentials. Run the two new Python files with the existing paid-media, media-archive, cloud-artifact, observer, frame-acceptance, and media-creation-usage tests. Run the new PostgreSQL file with `media-attribution.test.mjs`, `media-usage-lineage.test.mjs`, `board.test.mjs`, and `media-creation-usage.test.mjs`.

The focused run passed **86 Python checks** in 108.50 seconds and **75 PostgreSQL checks** in 2.06 seconds, including the twelve new Python cases and two new SQL compositions. The central log prefix is `20260906-ms-frame-interruption`; the JSON records contain source-file hashes, commands, Python version, and the explicit non-live classification. Scratch paths in those records are test scratch only. The existing live project, provider receipts, and wallet were not accessed by this test run.

The source-baseline run used target-only observation evidence. The added valid comparison-citation case reproduced `needs_input` on that baseline. It passed the full cold observation → acceptance → next-context chain with the exact observer correction `86819dd8` (PR #699), without altering saved input or output bytes. The focused citation/observer/acceptance run passed 19 checks in 51.08 seconds, including unseen-reference and invalid-timestamp negatives from the correction.

The prospective dependency composition used temporary local head `435c429b` containing exact observer correction `86819dd8` and creation-time usage change `a26c7e24` (PR #698), plus only the test changes in PR #697. It passed **98 Python checks** in 122.73 seconds and **101 PostgreSQL checks** in 2.32 seconds. Evidence is under `20260906-ms-frame-interruption-followup`; the production commits are not duplicated in the test PR. Its new SQL fixture requires `20260907042000` to be present.

After both dependencies merged, the unchanged test code at rebased head `f6c47ec4ca8b724b6f0c3bb75d5ed46041679494` passed **98 Python checks** in 125.81 seconds and **101 PostgreSQL checks** in 2.40 seconds. Central evidence uses prefix `20260906-ms-frame-interruption-merged-ee5513-followup`, with the exact commands and hashes recorded in JSON and Python JUnit output. This validates the current merged dependency composition; it remains an offline synthetic-provider/Storage test, not a public migration, real debit, live-worker restart, or media-quality proof.
