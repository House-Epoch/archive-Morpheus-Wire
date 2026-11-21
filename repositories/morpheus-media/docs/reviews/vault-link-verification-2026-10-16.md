---
permalink: luna-portal/repos/morpheus-media/docs/reviews/vault-link-verification-2026-10-16
title: vault-link-verification-2026-10-16
type: note
---

# Vault link verification checkpoint

Date: 2026-10-16. Coordination: issue #3.

## Scope and authority

This branch adds verification-only code. It does not change runtime behavior, migrate a database, alter the Electron pin, sync the SDK, deploy, or generate media. It does not replace the other agents' unpublished `feat/six-level-story-vault` work.

Authoritative input: Nik's `Cloud Story Atom vault — developer handoff`, uploaded as `Pasted markdown.md`, SHA-256 `f04f1615753c3a97cff3fbc2a36eec5f1a7bc6f34b77c1c3bfa0a166e15adc35`. Latest direction: prove relationships, pointers and edges as an Obsidian-like cloud knowledge graph, complete L1-L6 before scoped/board context, preserve the pinned creative process across Higgsfield MCP and CLI.

Base inspected: `3b3789d4d447b0be1ffc9aee18df3d087c387c6a`. The raw row field names were checked against `migrations/20261016010000_mwcp_v06_story_atom.sql`.

## Implemented here

`tests/support/vault-link-oracle.mjs` is a read-only test oracle over a complete single-project SQL snapshot. It consumes node_id/project_id/cid/scope/fields, and edge from_node_id/to_node_id/type/derived/derived_from. Supply atom_class from the authoritative SQL classifier, not a private type-prefix mapping.

It checks resolvable shared-vault pointers, endpoint project isolation, duplicate identities and edges, at/during target classes, dependency levels, unresolved dependencies, envelope-versus-derived-edge fidelity, provenance, obsolete edges, and dependency cycles. It returns incoming and outgoing indexes over the SAME edges. Backlinks do not create reverse dependencies. Partial, truncated or over-budget snapshots are refused rather than presented as success.

`tests/vault-link-oracle.test.js` supplies a hand-authored seven-node fixture spanning levels 1 through 6 with eleven explicit edges, then corrupts it to exercise the oracle. This fixture is not a user story and has no persisted level confirmations or media.

## Tests actually run

**Initial baseline, commit `02b97022ca2f4ad32cf4ddb014d893b171f7571b`**: isolated assistant container, Node v22.16.0, `node --test tests/vault-link-oracle.test.js`: **19 pass, 0 fail, 0 skipped**. The original SHA-256 source hashes were `28a9604d81ea217d651612755de4123a35f20102dc8f7d26b79293c1b0d5705d` (helper) and `7aa4d637f30b134c9cf20802f88959366fb567130e802a5228749eaa2dd17b80` (tests). **These hashes describe only that earlier commit, not current files.**

**After independent review corrections, commit `24d196d2cadc43f3f9ab53088aa15e32540cb659`**: GitHub Actions [Cloud execution contracts run 38901456731](https://github.com/House-Epoch/morpheus-cloud-mcp/actions/runs/38901456731) completed successfully on Node 24. Actual log of `npm test`: **79 tests, 78 passed, 0 failed, 1 skipped**, including all **25** vault-link fixture tests. This is CI-run evidence, not a new local run. The two corrected source Git blob identifiers (content-addressed Git SHA-1, **not SHA-256**) are:

- `tests/support/vault-link-oracle.mjs`: `d3c4a7b1fc85c47a8cdffa958453ddea353c0224`
- `tests/vault-link-oracle.test.js`: `0c2b66498257639892ab375ae63e597e8314fd08`

The post-review tests cover malformed level values, malformed peer structures, bounded pointer counts/characters, unexpected participation, and forged optional perspective-edge provenance. Perspective's optional edge existence is intentional **only until** the contradictory source contracts are reconciled; if an edge exists it must be derived by its own source note. No reviewer finding is silently treated as live acceptance.

These results prove the verification helper detects its fixture cases. They do **NOT** prove v07 writes, SQL enforcement, full L1-L6 persistence, graphic rendering, deployed connector behaviour, or provider dispatch. No such completion claim is made.

## Required integration after v07 is accessible

Use `tests/stack.js` / `tests/helpers.js`, real PGlite SQL and the registered tool handlers. After each confirmed test level, read `mwcp_story_nodes` plus `public.mwcp_atom_class(type)` and `mwcp_story_edges` for exactly one synthetic project in a consistent transaction. Include exact node/edge totals and `complete: true`, only after all rows are obtained. Feed those rows to `auditVaultLinks` and assert `ok`.

Then remove a dependency through the actual note-write tool, query again and assert the edge disappeared. Test rollback of a mixed valid/invalid batch, revision conflicts, idempotent retries, unresolved notes, cycles, same-level/L6 restrictions, and project/scope isolation through the real write paths. Reopen in a fresh session to prove persistence and context recovery. Test time/peer staleness separately from dependency staleness. Do not manufacture user confirmations and call them live acceptance.

Still outside this helper: interval-overlap semantics for peer links, full kind/envelope validation, root-span invariants, revision and idempotency enforcement, viewer filtering, stage confirmations, graph UI, all production planners, Obsidian export, and MCP integration. Perspective participation is not newly specified here; resolve the handoff's contradictory statements before making it a new assertion.

## Direct connector observations

SDK service status returned online, version 0.4.0, role sdk, host chatgpt. Authenticated get_profile and list_projects succeeded.

Read-only inspection of Lighthouse project `9333a92b-3a60-4dce-a66f-7bd500fabc8b`: verify_workspace returned ok=true, issues=0, graph revision 12 and counts Characters=2, Places=3, Props=1, Story=6. However query_graph returned only a node count and project revision; read_graph returned a truncated content string for an 11,366-character document. Therefore the host did not receive enough data from those calls to independently audit every edge or reconstruct context. Current MCP source retains legacy compact() alongside the newer digest; correlate deployed SDK/source before attempting a fix.

The currently connected tool catalog does not expose vault_pack, complete_level or get_time_window. Authenticated connectivity is verified; the new vault flow is not.

GitHub did not list `feat/six-level-story-vault`; both registered Desktop Commander machines were offline at inspection. Local work is unverified, not assumed absent. The inspected Morpheus Railway project exposed a production environment only. No dev environment was created.

## Higgsfield MCP catalog observations, no generation

Read-only models_search returned:

- seedance_2_5: t2v, omni_reference, video_edit, video_extension; 480p/720p/1080p; generate_audio boolean; bitrate_mode standard/high. Default resolution is 720p, so the pinned 480p setting must be explicit.
- gpt_image_2_5: flare/sunburst; low/medium/high/xhigh/max quality; 1k/2k/4k; reference images; supported 3:4, 16:9 and 21:9 ratios. Defaults are low quality and 1k, so pinned state/board choices must be preserved explicitly.
- Searching text2image_soul_v2 returned soul_2 and soul_v2 (plus soul_cinematic), not an exact text2image_soul_v2 catalog id. Soul 2 exposes quality=2k, rather than the GPT resolution setting. Record and test the exact CLI-to-MCP mapping; a name resemblance is not semantic-parity proof.

The general MCP generation tool accepts canonical media roles while model metadata describes backend reference role names. The adapter must map these deliberately, preserve order and identity-versus-style purposes, inspect adjustments, and never silently downgrade intent. A transport timeout must not trigger blind resubmission because the first job may exist. Catalog support is not proof of actual dispatch. No credits or media were used.

## Acceptance remains open

The full handoff requires PGlite tests, separately approved dev DB/server/connector, a real L1-L6 confirmation-and-graphic walkthrough with SQL/server-log correlation, an organic edit, correct media-style-next state, scoped/board context and independent reviewer evidence. This branch closes none of those gates by itself.