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

