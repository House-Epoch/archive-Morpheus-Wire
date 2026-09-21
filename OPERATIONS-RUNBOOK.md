# MW2 development operations

Requires Node 22 or later. Install locked dependencies with `npm ci`. Run `npm test`, `npm run typecheck`, and `npm run build`.

Local API: supply `.env` with DATABASE_URL, SUPABASE_URL, and SUPABASE_PUBLISHABLE_KEY for the **fresh MW2 project only**, then run `npm run dev:api`. Never commit credentials. API production entry point is `npm start`, using injected environment variables.

`GET /health` proves process liveness. `GET /ready` checks the accounts table and returns 503 on failure. It does not certify provider, queue, auth-email, or payment readiness. Authenticated endpoints live under `/api`; writes to project/source/production endpoints require an `Idempotency-Key` of 8-200 characters. Responses include a server-generated `x-request-id`. Successful mutation audit events store that ID with operation and target IDs. No private source text or tokens are logged.

Railway target must match BUILD-NOTES.md before any upload. The checked-in railway.json starts the API and requires `/ready` health. The development environment has no running deployment until the real database is available. Do not deploy fake env values merely to get a green build.

Migration is additive and unapplied. Before applying, confirm the linked Supabase project is named MW2 and newly created. Review the SQL, apply to development, run database advisors and live account-isolation/concurrency/lease tests, and record evidence under `C:/Users/Nikoles/Dropbox/01-Central-Docs/MW2/logs`.

Recovery is not certified. Queue claim/reclaim and stale-token rejection are tested in embedded PostgreSQL; multi-process recovery, backup restoration, object recovery, and reconciliation remain release gates. Roll forward with corrective migrations after deployment; do not drop the schema to fix defects.
