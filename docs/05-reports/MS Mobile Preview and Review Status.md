---
tags: [type/report, project/morpheus-wire, verification]
updated: 2026-09-06
---

# MS Mobile Preview and Review Status

This follow-up is prepared against production `093cae8967f8` (PR #680). It has not been deployed or validated through the live native mobile browser. [[MS Production Workflow Proof]] tracks deployment and generated-story acceptance separately.

The production browser showed working desktop/tablet lightbox portals, but tapping a Props image at 390×844 did nothing. Native evidence is in central `logs/20260905_director-continuation/production-preview-responsive-093cae89.json` and `production-mobile-prop-no-preview-093cae89.png`. A 640px desktop preview was visible; this is not proof of inspecting the 1024px original.

The follow-up connects mobile primary Cast, Props, Locations, Frames and comic images to the existing lightbox. Short press and keyboard open the viewer; long press retains chat focus. Scrolling, cancelled touches and compatibility mouse events after a touch cannot trigger an extra preview. The viewer closes on project change and uses the existing body portal, overlay lock, close control and navigation. Layout and thumbnail styling are unchanged.

Entity and storyboard normalization retain the exact API source separately from the CDN preview. The open viewer signs that source without a transform only when selected, retaining its preview while resolving. This applies to the mobile primary Cast/Props/Locations/Frames and desktop Props/base-location/Frames mappings. Desktop cast state/age and location radial/grid galleries retain their existing preview paths. No source is reconstructed by stripping signatures or resizing parameters. Image replacement clears the previous source identity. This preserves available original detail; it does not add detail when the API itself supplied only a preview.

The worker already stores a typed `pending_review` result under a recoverable queue `error` status. The shared read projection now recognizes only terminal rows with the installed `ms.director` operation/job key, matching run/stage, UUID review identity, user-input marker and matching stored result mirror. It exposes `awaiting_user_gate`, a review action and neutral copy without marking the job complete or retrying it. Directory/workspace read tests preserve all source rows. The header names the actual preparation phase and opens an existing review with review copy; queued/running work keeps its Pause action even if an older review response remains in memory.

Offline checks and logs are under central `morpheus-wire/logs`: `20260906-mobile-review-status-backend` (66 route/projection checks), `20260906-mobile-review-studio-final`, `20260906-mobile-review-touch-final`, and `20260906-mobile-review-build-final`. These checks are not live UI verification. The initial unfiltered Vitest command also collected seven Playwright suites and failed at collection; its log is retained as `20260906-mobile-review-studio.log`. The subsequent `vitest run src` suite passed.

At the next stable review boundary, native verification must exercise mobile image open/close, long press/scroll, original-source loading where supplied, and pending-review/active-preparation copy against the real DB-connected app. Correlate project/API request identifiers and check browser errors. This follow-up introduces no paid dispatch, approval, provider request, durable queue transition or migration.
