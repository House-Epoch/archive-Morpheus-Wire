# MS native browser proof attempt — 2026-09-05

Result: baseline availability established; draft implementation browser proof
remains blocked by the absence of a running target at the draft revisions.

Native Codex In-app Browser opened localhost:5173: ERR_CONNECTION_REFUSED.
No listeners were found on local ports 3000, 5173, 8000 or 8080.

The existing configured development domain, https://web-dev-7e7d.up.railway.app,
does respond. Browser DOM inspection found the Morpheus Creative Studio landing
page. Clicking its Sign in link exposed the visible Email address form. A native
browser screenshot was captured in the task. Browser error/warning inspection
returned no entries. No credentials were submitted, no project mutated and no
generation requested. This is landing/navigation evidence only.

Read-only backend readiness returned healthy with Supabase and auth status ok.
The version endpoint identifies deployment 99299417-a555-488b-9f76-7039eb5ef295:
- Morpheus commit 52048324a382.
- Story Atom ref and pin 32b33f65e5167cab3c58b4fc9c4b25bb9379a417.
- Build timestamp 2026-09-04T22:36:18Z.

These are old main revisions, not the delivered draft implementation. Therefore
this attempt proves neither the new authoring guard through Studio nor any
accepted-predecessor, cloud recovery, generation or cross-user denial behavior.
No correlated UI mutation/backend/DB evidence exists for those scenarios.

The development environment block provides a domain but no Railway project,
environment, service or token identifiers, and no isolated Supabase target.
The local gateway startup still performs global idempotency pruning, stalled
project sweeping, payment reconciliation and outbox publication. It was not
started against production under authorization restricted to isolated records.

Next prerequisite: an identified isolated nonproduction runtime/database capable
of running Morpheus a60fea246db51dbe6886e9be1c14c9752d0a64f1 and pinned Story Atom
79244797e01b42a8b1505fc47d1050d29b401473. An explicit budget is additionally needed
for actual paid-generation scenarios. This does not block unpaid browser checks
once the correct runtime exists. No production deployment was performed.
