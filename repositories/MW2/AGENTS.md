# MW2 project rules

## Real data only — explicit user instruction

- Never seed or insert synthetic accounts, projects, sources, productions, assets, balances, or other sample records into MW2 databases or storage.
- Do not use mocks, fake provider responses, canned generated content, or fabricated success states to represent working product functionality.
- Use actual user-provided content and configured providers. Keep unavailable features explicitly unavailable.
- Verification against shared/live systems must be read-only unless it exercises an actual user-requested mutation. Obtain explicit authorization before creating any future test fixture.
- Existing isolated unit fixtures are not application data and must never be imported or seeded into the platform.
- Follow the user's global native-browser, real-database, credential, and central-log conventions.

## Authorized story-source verification exception (2026-09-19)

- The user explicitly requested original random story sources to prove variability and flexibility. Agent-authored fictional source documents are now authorized for this purpose.
- Keep them labeled as verification content and isolated from production stories. This does not authorize fabricated accounts, balances, provider responses, generated assets, or passing test results.
- Treat these documents as actual creative inputs; run real providers and record actual outcomes. Creating the documents alone is not end-to-end verification.
- The user subsequently authorized one admin-confirmed verification test user and storing its credentials in the project's ignored `.env`. This permits the isolated verification workspace and its story/project/production records, not fabricated provider results or balances. Never deploy or expose these login credentials to the client.

## Explicit billing exception and audio scope

- The user authorizes isolated Stripe stubs based on Stripe sandbox documentation until credentials are supplied after platform acceptance. Label stub outcomes; never use them to grant real credits, change real subscriptions, or insert fabricated application records.
- No Suno integration or generated-music requirement. Support user-supplied audio tracks, placement, and non-destructive editing. Preserve native audio from actual video outputs where available.
