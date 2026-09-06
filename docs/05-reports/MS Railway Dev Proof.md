---
tags: [type/report, area/verification, project/morpheus-wire]
updated: 2026-09-05
---
# MS Railway dev proof — ongoing

Target: https://web-dev-7e7d.up.railway.app. Morpheus remains the hosted product;
Story Atom is consumed through its committed submodule and pin.

## Deployed and checked

- Morpheus code: `5c17385e07154c5d9158a416e356a44b048af115`.
- Story Atom pin: `79244797e01b42a8b1505fc47d1050d29b401473`.
- Railway dev web deployment: `4e56bb6a-089c-4737-898e-b22956eaaa42`.
- Railway dev worker deployment: `9467dc21-5c5d-4fe5-b60b-9ff70a81d92a`.
- Both dev deployment triggers follow `dev`; production triggers remain on
  `main`. The branch update was scoped to each dev environment trigger.
- Dev uses Supabase project `srnruvuqzwnqlrwjivmq`, distinct from production.
  Project scratch is `/tmp/morpheuswire/projects`; durable data remains in
  Supabase DB/Storage. Generation and queue claims remain disabled while the
  missing schema and paid-test authorization are unresolved.

Native in-app Browser authenticated the dedicated administrator and opened an
existing real project, showing its outline, scenes, and agent panel. The required
post-deploy probe passed at this revision: three live login/workspace smoke
tests; five samples per route; p95 `/ready` 679 ms, `/version` 573 ms,
`/auth/config` 573 ms, `/auth/lookup` 808 ms (budget 1500 ms); zero gateway
stalls in the sampled logs. This proves the specified smoke, not every feature
or a fully migrated database.

The probe now decodes Windows process output as UTF-8 and fails when Railway
logs are unavailable, empty, or contain an unattributed stall. Seven regression
tests cover these evidence failures. A missing local Playwright browser was
installed before the successful live probe; native Browser testing was also
performed independently.

## Administrator and tenant boundaries

The owner requires admin-only console access. `admin` and `super_admin` may
enter; other roles, including promoter, do not receive the navigation capability
and fail the console API role check. Administrators without a team can reach
global wallet tools; the previous empty-team infinite loading state is fixed.

Native Browser granted the authorized administrator 100 dev credits, changing
the wallet from 13 to 113. Durable transaction
`e0552649-b5a4-4c00-9caf-2e8ac4b8a614` records the grant for user
`860dfe03-3938-450f-89d9-4b53403a552e`, correlated with request
`4264a41afd254294b41c3926d0f6d35e`. Credits are not a USD provider authorization.

An isolated ordinary test account (`fa9c8fdb-9f7e-40b2-b061-13d664857890`) was
created through dev Auth administration with no email sent. Native Browser
completed its test onboarding, displayed its basic-account menu with no Admin
console option, and returned a direct console link to Studio. Real requests:

| Check | Result | Correlation |
|---|---|---|
| Auth bootstrap | basic; admin flags and console capability false | `c0bec959847a434580552af0adf4d983` |
| Team admin API | 403 | `7fc0f0198495458f964f560f18af5d64` |
| Wallet admin API | 403 | `4b92452d66234bfbb9ab76b0b2b532a3` |
| Other account's project concept | 404 | `d1ca899c138f403b82bc3978161dcc97` |

## Open deployment prerequisites

These database findings describe **dev**. [[MS Main Production Proof]] verifies
that current production/main has all 124 main migrations and working SQL access
through its saved pooler connection. The failed management token does not block
that production SQL route.

Supabase CLI authentication returns Unauthorized for the process/user token and
the project token (the same credential). Dashboard authentication also needs a
fresh sign-in. No schema migration or auth configuration push has been claimed.
The live API exposes missing execution-fence, per-item billing authorization/
charge, and agent-plan tables; job queries report a missing column. A read-only
schema census is not a substitute for reconciling the migration ledger.

Both dev services now have `RESEND_API_KEY` copied from production's
`RESEND_API` and `MORPHEUSWIRE_APP_URL` set to the dev URL. The key's domain-list
request succeeds, but lists no domains. No verified sender or actual email
delivery is claimed. Supabase SMTP/auth redirect settings still need review
with working management access. Production variables were not changed.

No real generation was run. A USD ceiling is still pending. The full MS release
gates in [[MS Handoff Takeover Audit]] remain open, including transactional run
budgets, complete authoring producers, catalog/boards, dependent accepted-frame
generation, video/finishing, and their recovery proofs.

## Regression evidence

- Full backend at `423f02d4032f443d832e6b1f60a36a6067d16664`: 3274 passed,
  seven failures matching the documented baseline, eight skipped, one deselected.
- Subsequent probe regressions: seven passed.
- Admin capability/API/split regressions at the current code: 35 passed.
- Full frontend at the current code: 478 passed in 74 files; production build
  and changed-component lint passed.

Central evidence directory:
`C:/Users/Nikoles/Dropbox/01-Central-Docs/morpheus-wire/logs`.
Relevant files: `20260905-045200_dev-post-deploy-probe.log`,
`20260905-050000_dev-role-evidence.json`, `20260905-045000_dev-schema-census.json`,
`20260905-045600_dev-credit-grant.png`, `20260905-050300_member-menu.png`,
and `20260905-050700_member-admin-link-denied.png`.

Localhost source/recovery evidence is recorded separately in [[MS Localhost Cloud Proof]]. A historical report's old environment blockers should be read with this
later report; clearing a runtime blocker does not complete the release.

## Replacement-instance source recovery

Native Browser created `ms_dev_cloud_proof_20260905_1788607744441_5d0kgd5jjxrbnd7n8bfynw2zb5`
and uploaded a synthetic 243-byte source. The original and normalized Storage
objects both have SHA-256 `d3515b3ef0e89abd7de2ee0775fff1b483b4f70528632f7a920f99fce0319c14`.
Generation remained disabled; the project has zero jobs.

Web replacement `3a257ad2-babe-4826-aab3-528445939402` at `5c17385e0715`
rehydrated the project on a fresh instance. Event `mirror_rehydrate_complete`,
request `dae9f42607bd45faa48aa8105590fd0b`, records three downloaded scaffold
files, zero missing or failed files, and 2846 bytes. Native Browser displayed
the recovered source and enabled Next. This proves cloud source/scaffold
recovery, not a paid generation job's checkpoint resume.

The first replacement probe failed because its agent-panel test selected the
new onboarding project. The corrected probe selects the existing workspace
with `TEST_WORKSPACE_PROJECT_ID` and requires three executed passing checks;
skips cannot produce a pass. It passed against that replacement: three live
smoke checks, zero gateway stalls in 342 sampled lines, all gateway p95 values
under 1500 ms. Eleven probe regression checks passed. The probe fix is published
on dev as `980ac65cc598f4943f23cad9d6f4d16737d8a36b`.

That commit's web deployment `639bd71d-12b9-459f-a034-f49a17d5bfef` and worker
deployment `2d6df41f-2a72-4a6a-b352-3f99d0892e90` both reached SUCCESS.
`/version` confirms the commit and matching vendor pin. Its separate final
probe at 11:45:47 UTC passed all three live smoke checks in 41.8 seconds,
with p95 679/570/573/776 ms for ready/version/auth-config/auth-lookup and
zero gateway stalls in 45 sampled log lines. Native Browser independently
opened the console and confirmed the test account's `super_admin` role.
Evidence: `20260905-054700_dev-980ac65c-probe.log` and
`20260905-054900_dev-admin-980ac65c.png`.

Evidence: `20260905-053200_dev-source-evidence.json`,
`20260905-053500_dev-cold-source-recovered.png`, and
`20260905-055600_dev-explicit-workspace-probe.log` in the central directory.

Full backend at feature commit `4c13f3f6`: 3302 passed, eight failed, eight
skipped, one deselected. Seven failures match the earlier baseline; the eighth
was a broken documentation link in this report. That link was repaired and its
targeted regression passed. This does not claim a fresh full-suite pass.

