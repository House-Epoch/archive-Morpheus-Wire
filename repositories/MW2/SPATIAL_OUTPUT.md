# Spatial and output implementation handoff

Implemented in the shared workspace by the spatial/output agent. No provider spend or application fixtures were created by this agent.

## Integration still required by the root agent

`apps/api/src/comic.ts` exports `registerComicRoutes(app, context)`. Register it alongside the existing spatial/animatic/storyboard routes in `apps/api/src/app.ts`.

`apps/api/src/comic-worker.ts` exports `ComicWorker(db, log)` with `start()` and asynchronous `stop()`. Add it to the dedicated ordinary worker and optional API development-worker lifecycle. It claims only `comic.page` and `comic.export`; it does not belong in the Chromium render worker.

Apply migration `20260919200515_comic_pages_editions.sql` and canon agent's `20260919202917_humanoid_rigging_profiles.sql` before restarting the live stack. The latter owns `rig_profiles`; the model catalog now reads reviewed profiles when representations exist. Earlier spatial, scoped worker claim, and motion-plan migrations were already reported ready.

At the final inspection on 2026-09-19, the running API had not yet loaded the comic routes. Native Comic UI correctly reported unavailable service/404 and disabled planning. Code builds successfully, but comic live roundtrip is not verified. Source uploads also returned 404 in that pre-restart process; notify the canon agent when restarting.

## Delivered behavior

- Shared Three.js evaluation of independently placed primitive and real GLB instances, actual hollow rooms/openings, normalized transforms and parent-cycle rejection.
- Authenticated persisted scene, production camera, immutable clean PNG moments, reusable storyboard placements, timing and pinned canonical dialogue cues.
- Real storyboard PDF and ordered-original-PNG ZIP exports with pinned manifests and hashes.
- Explicit camera/rigid-root motion authoring and a separate headless Chromium/ffmpeg worker producing measured full-duration H.264 animatics. Camera and scene evaluation use the same package as the viewport.
- Reviewed static skeletal poses: exact rig/representation/artifact pins, original GLTF bone names, independent SkeletonUtils clones, local rest-delta joint rotations, reviewed angle limits, hierarchy/rest validation. Viewport, clean capture and animatic rendering use the same evaluator. Scene save/capture/render authorize the pinned profiles.
- Static comic page plans from ordered saved moments, selected identity references and style revision. Plans retain narrative brief, reading direction, canonical dialogue associations, image input identities and provenance. A revised-art plan retains `replaces_page_id`; it never overwrites prior art or silently reuses lettering.
- Separate durable `gpt-image-2` multi-image edit jobs: provider allowance reservation, pre-dispatch journal, no automatic replay after uncertain submission, captured raw output/usage recovery, exact image count/dimensions/decode validation and private immutable output publication.
- Separate immutable lettering layouts and edition revisions. Canonical dialogue resolves its exact saved revision; captions have explicit authored origin. Drag/numeric placement, box size, font size, reading order, layer, colors, tail, zoom and page order controls. New art must be reviewed and starts without verified lettering geometry.
- Comic PDF and lettered-PNG ZIP export uses the exact same glyph-path layout as the preview, retaining source art, overlay and dialogue references in the manifest. Private signed downloads appear only after real artifacts are published.
- Creative workers recheck account/legal/role authority, project state, operation intent, cancellation and live lease before dispatch/publication. Unknown provider outcomes retain allowance until reconciliation.

## Declared bounds and remaining acceptance work

- No paid comic or Meshy rigging call was executed by this agent. A real approved multi-reference comic job, lettering changes and exported-page comparison still require live acceptance. Generated rig UI also needs a real reviewed humanoid artifact before claiming live pose verification.
- Comic adapter: 1–6 saved moments, up to 8 selected references, at most 10 combined input images, 40 MB combined input bytes; exact 1152×1536 or 1024×1536. At most 40 exported pages and 45 MB of composed PNGs; shared artifact helper caps final files at 50 MB.
- Lettering currently uses bundled DejaVu Sans and an explicit Latin/Greek/Cyrillic glyph profile. Missing glyphs, contextual scripts and overflow produce conflicts; they are not silently rendered with substitutions. `opentype.js` 2 has an unsupported contextual lookup in this font, so the shared implementation uses its low-level glyph paths/kerning for the declared profile. Font license is retained under `packages/spatial/assets/`.
- Animatic renderer: 24 fps, 60 seconds, 1,440 frames, whole-frame moment durations, matching camera aspects; no generated dialogue or audio in this staging render. The separate composition editor owns final audio/media editing.
- Pose UI supports reviewed local joint rotations. IK, grounded contacts, anchors/attachments, look-at constraints, skeletal action clips and walking are not implemented by this slice and remain explicitly unavailable. These are required broader handoff work, not proven by successful rigid-root interpolation.
- Additional handoff MSR construction work remains: route/path/road recipes, modifier recipes, richer surface authoring, grounding/collision observations and explicit occurrence/point realization. This document is not a declaration that the full handoff is complete.

## Checks and evidence

- Spatial package: 14 isolated tests including physical doorway rays, transforms/cycles, original GLB names, actual independent skinned-mesh deformation, incompatible rig and angle rejection.
- Render worker: two actual Chromium/ffmpeg tests. A full 24-frame moving-camera MP4 passes ffprobe measurements. Real self-contained skinned GLB rest and posed renders produce distinct measured frame hashes. These are isolated unit artifacts only.
- Comic API: five tests for actual PDF/PNG packaging, immutable revisions, tenant boundaries, archived canonical dialogue authority and refusal to repeat an uncertain paid dispatch. No provider response mock is used to assert live success.
- Spatial DB and creative worker-fence suites: six additional tests.
- API/web/spatial typechecks and web/render-worker builds passed. The web build reports the existing large shared spatial chunk warning.
- The actual isolated comic test PDF was rendered with bundled Poppler and visually inspected for clipping and parity with the PNG composition.
- Native read-only browser inspection confirmed a real connected DB, existing saved storyboard PDF and 108-frame/4.50-second animatic. It also found and fixed white-on-white comic headings by aligning the comic palette with the dark app. The corrected dark form and truthful unavailable-service state were re-inspected. No DB mutation was made during this inspection.
- Central evidence: `C:/Users/Nikoles/Dropbox/01-Central-Docs/MW2/logs/20260919-134213_spatial-comic_verify-summary.md`. Root owns the full native responsive/mutation acceptance pass after route registration and restart.

