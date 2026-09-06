# Morpheus localhost cloud proof — 2026-09-05

Morpheus is the tested application. Story Atom is consumed only through its
committed vendor pin. No separate Story Atom server or editable sibling install
was used. The native Codex In-app Browser drove the actual localhost app.

Tested code: Morpheus 466f068dede63606dc578705b3331faa8b81148e; Story Atom
79244797e01b42a8b1505fc47d1050d29b401473. The served frontend was rebuilt from
that source. The local /version reports dev (no build-revision environment was
set), and correctly reports the pinned Story Atom revision with pinMatches true.

## Implemented corrections

- Local gateway startup skips global database maintenance and bucket provisioning.
  Real auth, authenticated project routes and existing cloud storage stay active.
- Local generation requires explicit MORPHEUSWIRE_LOCAL_ALLOW_GENERATION opt-in.
  Without it, job dispatch fails before leases, prelaunch or queue/spending rows,
  and polling does not auto-dispatch. Hosted behavior is unchanged.
- A submitted source alone does not imply active local generation. Unstarted
  local projects remain drafts rather than showing false outlining progress.
- Reopened onboarding loads the saved concept through Morpheus's real API,
  restores source/settings and preserves saved visual references. Failed reads
  block submission instead of allowing saved source to be overwritten.

## Live evidence

Isolated browser-created project:
ms_local_cloud_proof_20260905_1788602943818_1ayz1cncvzdjvppqp6k98dhcmp

1. Real test-account email/password sign-in through Studio succeeded. The auth
   bypass was disabled. /ready reported Supabase and auth healthy.
2. Browser project creation completed; request 30557dacd95f49118ef53ccd297a45c3
   recorded mirror_create_complete: eight uploaded, zero failed.
3. Browser submitted ms-local-cloud-source.txt (243 bytes). Upload request
   7700b43f581344dc8bfef7c06facfef4 returned 200. The original and normalized
   source objects are indexed in project-assets with stable object paths.
   Both Storage downloads exactly match SHA-256
   d3515b3ef0e89abd7de2ee0775fff1b483b4f70528632f7a920f99fce0319c14.
4. The source text is also present in the cloud project concept. No local paths
   or signed URLs are needed as source artifact identities.
5. The first gateway and its runtime were stopped. Replacement gateways used
   entirely new ms-local-cloud-b and ms-local-cloud-c scratch roots, with no
   files copied from prior roots. The final browser reopened the draft and
   displayed its saved source and settings; hydration and concept GET 200
   are recorded in the instance-C log. The rehydrated source file has the same
   SHA-256 as the upload. Old scratch was retained as disposable evidence, not
   read by the replacement instance.
6. Browser submission after recovery returned the intended local-generation
   403 under request 26808b7af7304667be87f23421696228. The operator-action message
   is visible, source remains saved, and a fresh database query finds zero jobs
   for this project. No provider keys were loaded and no generation occurred.
7. A browser navigation to the private concept API without an Authorization
   header was denied: gateway 401, request 81ff21c689124406b9363ba747fa7b84.
   The browser reported the navigation blocked. This proves unauthenticated
   denial, not second-user/cross-project security.
8. At 1440x900, 1024x768 and 390x844 the recovered input and controls are visible,
   no horizontal document overflow was measured, and mobile Next/submit was
   exercised. The existing frozen layout was retained.

The final gateway log has zero event_loop_stall events. Browser console entries
are the two expected local-generation refusal messages; these are not hidden as
"no errors." The raw earlier instance-B trace includes the recovery defects
found and fixed in this work.

## Evidence files in this log directory

- 20260905-031400_local-cloud-db-evidence.json: source object paths, byte checks,
  project existence, saved source text check and final zero-job census.
- 20260905-032600_browser-cloud-correlations.json: sanitized selected requests.
- 20260905-032200_local-cloud-c.out.log: final native-browser/backend correlation.
- 20260905-032300_recovered-1440.png, recovered-1024.png, recovered-390.png:
  screenshot suffixes share the full 20260905-032300_ prefix.
- 20260905-032400_final-generation-block.png and browser-console.json.
- 20260905-031800_frontend-build.log and frontend-tests.log: production build
  passed; all 476 frontend tests passed. Changed-component lint passed.
- Targeted backend startup/local-dispatch/phase-status tests: 21 passed.
- Vendor pin check: committed gitlink, vendor HEAD and pin file agree.

## Scope limits

This is real Morpheus browser/source-storage/cold-instance proof. It is not a
claim that all production paths are audited or that the unfinished adaptive
release is complete. No real generation, cinematic evaluation, full generated
media recovery, catalog/PDF/boards, accepted-predecessor or adaptive video proof
was performed. Run-wide transactional budgets remain implementation work; the
local opt-in is a dispatch guard, not a replacement for spending enforcement.
No merge or production deployment occurred. Both PRs remain drafts.

The corrected application remains at http://localhost:3000, with real cloud
storage and generation disabled. Python project scratch is disposable; Supabase
DB and Storage are durable authority.
