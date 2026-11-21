# Knowledge v3 independent review

Read-only review at 2026-09-20T05:34:40.653Z. No application records, provider requests, or shared database writes occurred.

- OpenAI strict schema compilation: all three compiled.
- Reciprocal section/event coverage validator probe: REJECTED correctly.
- Empty background exclusion reason probe: REJECTED correctly.
- Dialogue decision hash after PostgreSQL JSONB round trip: stable.
- Label-only story-page scopes: 0. Requiring narrative Events from an empty page-label scope would be invalid; story-page scopes must include their narrative.
- Minimal 64 cast/Event dialogue bindings: 14864 JSON bytes before useful reasons or delivery descriptions. The revised profile limits batches to 32 and allows 6000 output tokens. Token count is not assumed from bytes.

Both real source manifests retain exact speech spans; see JSON for deterministic counts and stage plans. Source selection is tenant/project/revision scoped and sources are immutable. Dispatch and publication use the shared current-authority, project and lease fence. One known measured incomplete output can repair; unknown submission cannot automatically retry.

Resolved review findings: Event evidence must resolve inside each claimed section; reciprocal coverage and nonblank reasons are enforced; JSONB replay hashes are canonical; strict schema compilation succeeds; page scopes include narrative. SQL coverage now checks exact source revisions against run source refs and exact dialogue run, candidate and literal text. No cross-tenant API path was identified.

Focused source/parser/provider/v3 tests passed: 21 tests in 4 files. This does not assess generated Bible quality.
