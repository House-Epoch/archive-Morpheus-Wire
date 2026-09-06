---
tags: [type/report, area/verification, project/morpheus-wire]
updated: 2026-09-05
---
# Main production proof

The original clean checkout is on `main`, equal to fetched `origin/main`:
`52048324a38297bbb9a029e30a7e99e5f23837fc`. Production
`https://app.morpheuswire.io` reports that commit, deployment
`33c8db37-23e9-4a59-9e7c-26a7c928e23d`, and matching Story Atom pin
`32b33f65e5167cab3c58b4fc9c4b25bb9379a417`. No application merge or production
deployment was performed during this proof.

## Production and dev are separate

Production uses Supabase `ecemhjaqlfzbirxwtudc`; dev uses
`srnruvuqzwnqlrwjivmq`. The missing execution, billing and agent tables reported
in [[MS Railway Dev Proof]] are present in production. The production project's
124 migration-ledger entries match every migration on current main, with no
local-only or remote-only entries. A CLI database push **dry run** reports the
remote database up to date.

The management access token in main's environment still returns Unauthorized,
but that does not block SQL access: `SUPABASE_DB_URL` supplies a working database
credential. The direct hostname cannot resolve on this machine; the already
recorded `supabase/.temp/pooler-url` works with that credential. Passwords were
passed privately and are absent from evidence. Use this existing connection
for SQL work; management API/SMTP configuration remains a separate concern.

## Browser and backend proof

Native Browser signed the authorized test account out and completed fresh email
lookup and password sign-in. It opened **The Long Way Home — Anime Browser Run**,
project `the_long_way_home__anime_browser_run_1788327483575_144mz6c95f11f7mb7xzgh77s9a`.
The workspace rendered its outline, 24 moments, existing frames and agent panel;
the conversation selector loaded. No approval, paid message or generation was
submitted.

A read-only production SQL query confirms ownership by test user
`9835f239-5a5d-4797-a1b2-b3f8915e6e44`, 1034 durable asset-index records and the
fresh sign-in timestamp. Backend logs correlate workspace hydration and requests
with the project identity. The first cold chat-focus synchronization returned
a transient 503 (`4896c51e`); the runtime subsequently became ready and chat
history loaded. This is not a claim that the browser had no console errors.
The earlier isolated source-proof project still has zero jobs.

The corrected deployment probe from `980ac65c` tested the running **main** site
at 12:02:56 UTC: three required live checks passed in 49.4 seconds, gateway p95
687/592/577/834 ms for ready/version/auth-config/auth-lookup, and zero gateway
stalls in 2000 sampled lines. The probe's checkout was linked to production for
log collection, then restored to dev. The newer probe is a verification tool;
it does not change the application revision under test.

## Pending migration rehearsal

The feature branch's unshipped `20260905120000_ms_production_budget.sql` was
executed within a transaction against the real production schema. Only its
outer transaction wrapper was removed so the rehearsal could always roll back.
Short statement/lock timeouts bounded the operation. The existing isolated
source-proof project's owner was verified before creating temporary run facts.

Six checks passed: migration compilation, service-role budget creation,
reservation replay with exactly one actual outbox record, cancel replay with
zero remaining hold, revision history/CAS with one outbox event on replay, and
complete removal of the rehearsal tables on rollback.
No migration ledger entry, budget table, run fact, outbox event or provider call
was committed. This proves those SQL operations against the actual schema;
it does not prove independent-worker contention or connected provider dispatch.

A separate hosted PostgreSQL probe uses an isolated schema and two independent
database sessions (backend process identities recorded in the report). Four
races passed: last available money, same-attempt submission permission,
competing cap revisions, and cap reduction against a reservation. Reconnecting
after the submission transition retained the unknown request and hold. The
probe removed its owned schema after verification; application tables were
untouched. All six assertions passed. These are database-boundary tests, not
actual provider execution or a complete worker restart.

The production login/schema concerns are cleared for current main. The pending
MS feature work in [[MS Production Budget]] and [[MS Handoff Takeover Audit]]
is still incomplete; a healthy main does not complete those implementations.

Evidence under `C:/Users/Nikoles/Dropbox/01-Central-Docs/morpheus-wire/logs`:

- `20260905-050500_main-environment-proof.json`
- `20260905-051000_main-migration-proof.json`
- `20260905-051200_main-live-probe.log`
- `20260905-052000_main-browser-backend-proof.json`
- `20260905-052300_main-budget-schema-rehearsal.json`
- `20260905-052600_main-workspace.png`
- `20260905-053800_main-budget-concurrency.json`
