# Audience context migration verification

Draft reviews: [Story Atom #137](https://github.com/House-Epoch/story-atom/pull/137) and [Morpheus #789](https://github.com/House-Epoch/morpheus-wire/pull/789).

Candidate work only; no protected-main merge, production deployment, database migration or paid canary was performed.

Frozen comparison revisions: Story Atom `d9438e1f2ca211553c9360845e029eedeb173814`; Morpheus `cab1385e34027a1518db43c798969e24ac0029d3`. Published Story Atom candidate: `e395db5a011ad6bbff8089cee2e8014db5e9476c`. Implementation branch in both repositories: `codex/audience-context-migration-20260913`.

Viewer has no active agent specification, namespace owner, downstream dependency, transport decoder, capacity gate or replacement grant. Historical records remain readable and are excluded from current canonical projections, completeness and recovery. The explicit `storyatom.graph/v2` capability communicates this boundary; historical serialization remains recognized.

Audience context is an optional text producer with input/prompt/model-bound cache identity, strict runtime metadata, non-blocking failure handling, and isolated downstream prompt injection. Morpheus supplies a Supabase Storage-backed cache through CloudArtifacts. Enabling generation requires the embedding host to provide its authorized single-submission text callback; no paid generation is enabled by this change. There is no disk-only production cache or audience node type.

Semantic acceptance now rolls back rejected response batches atomically, retaining raw response evidence. Semantic sibling payloads are frozen before dispatch and accepted wave snapshots are recorded in checkpoint metadata. See [[2026-09-13 Semantic Emit Audit]] for the 22-agent audit and its validation limits, and [[2026-09-13 Audience Reference Audit]] for the reference classification.

## Verification

- Morpheus migration/recovery/cache/worker tests: 168 passed.
- Director cache and historical paid transport tests: 30 passed, including the frozen legacy transport hash and graph v2 reading rules.
- Story Atom focused regression and migration suite: 120 passed (CLI, scorecards, diagnostics, routing, optional context, atomic acceptance, single-call behavior, historical Chrono publication and body reference validation).
- Story Atom Store, retirement, routing and production/visual boundary suite: 126 passed.
- Morpheus historical package and package smoke suite: 79 passed.
- Vendor pin checks: 15 passed; pin file, committed gitlink and submodule HEAD agree.
- Studio `npm run build:web`: TypeScript and production Vite build passed.
- Baseline full Story Atom suite: 1,927 tests, 166 failures and 20 errors. Final candidate full suite: 1,913 tests, 164 failures and 19 errors, with zero newly failing case names relative to baseline. The 183 remaining failures/errors also fail on the frozen baseline. Exact failure sets and log hashes are recorded in `evidence/2026-09-13-audience-context/suite-comparison.json`; this is not a green full-suite claim.

## Browser proof

The Codex in-app browser opened a provider-free fixture using the actual Studio OutlineStoryBrief, ProjectScriptSurface and workspace hydration. Fixture snapshots were generated through Morpheus graph reading after a Storage-interface upload, scratch discard and fresh hydration. Both graph v2 with zero Viewer nodes and a historical Viewer fixture displayed the chronology and script. Browser error/warning logs were empty. This is local rendered behavior proof, not a signed-in production smoke or live Supabase proof.

![Graph v2 without Viewer](evidence/2026-09-13-audience-context/audience-v2.png)

![Historical Viewer project remains readable](evidence/2026-09-13-audience-context/audience-historical.png)

Production acceptance still requires the repository's authorized release process and live post-deploy probe. Full per-field schemas and live provider compliance for all domain fields are not claimed by the common-envelope validation audit.
