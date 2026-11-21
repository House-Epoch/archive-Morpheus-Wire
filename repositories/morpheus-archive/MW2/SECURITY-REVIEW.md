# MW2 security review — incomplete

Applied Supabase guidance: RLS on all created tables, explicit removal of client writes, auth.uid-based account access, composite tenant references, no editable metadata authorization, and no service-role browser credential. Private SQL functions are invoker functions in an unexposed schema with PUBLIC execution revoked.

Tested locally: anonymous denial, cross-account reads, direct-write denial, cross-account foreign-key rejection, closed-account read fencing, immutable financial evidence, overspending rejection, idempotent settlement, lease reclamation, stale-worker publication rejection, and unauthenticated HTTP denial.

Not yet tested: live Supabase RLS/advisors, authenticated API end-to-end, concurrent processes, session revocation, provider/webhook signatures, storage access, upload parsing/SSRF, admin/MCP permissions, rate limiting, browser CSP, retention/deletion, backup restoration. No production security claim is made.

API database connection currently requires an internal privileged role. Narrow API/worker role separation must be established before deployment beyond isolated development. Ledger functions are internal only; no member-facing money mutation routes exist. The SQL queue is a foundation; lifecycle transitions must be reconciled with the full shared operation contract before provider execution.
