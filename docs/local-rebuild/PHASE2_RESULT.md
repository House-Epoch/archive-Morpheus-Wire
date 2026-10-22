# Phase 2 ? local Story Atom graph core

Date: 2026-10-22. Domain: Business. Operation: `morpheus-local-rebuild-build-20261021-r2`. Task: `morpheus-local-graph-core-20261022-01`.

Status: **Historical partial implementation; original Phase 2 parity gate NOT met.** Nik did not authorize an explicit-gap option. The prior independent review accepted a weaker exercise/limitations criterion, which did not satisfy PLAN.md. Phase 2b corrections and current operation status are in [PHASE2B_RESULT.md](PHASE2B_RESULT.md) and [the checklist](PHASE2_OP_PARITY_CHECKLIST.md).

## Scope and preserved baseline

Nik authorized direct takeover as the single writer. Branch: `codex/morpheus-local-rebuild-r0-20261021`; starting HEAD: `2b092839a408d3f39e4e774e9b4d6f10da9ea4a8`. Existing tracked changes and untracked evidence were copied to `D:/Luna Portal/Tools/state/NK-Onyx/phase2-takeover-baseline-20261022-040315` before editing. Older attempt directories remain untouched and are not current proof.

The handoff named `storyatom-cloud-mcp`, but `r0/SOURCE_FREEZE.json` identifies that path as a dirty, excluded sibling at `882f23aca3a698cff3c1f56493cc8f1527903e01`. It was preserved. The actual frozen source is `storyatom-cloud-mcp-build` at `7daa83ce17c476923e1b1dbf39bd0765e1af859b`. `npm ci --no-audit --no-fund` installed its locked dependencies; importing `service/sa/tools.mjs` then returned its 19 real tools. Git status remained empty.

The frozen Morpheus source is `morpheus-cloud-mcp-build` at `83d73be9a99d84e2d70b49838d70aa1565026f98`. Its locked dependency install and build generated ignored dependencies/build-data only; the build verified 361 reference hashes. Git status remained empty. Both frozen commits and current cleanliness are retained in `evidence/phase2/direct-gates.json`.

Business PLAN.md, GAP_REVIEW.md and PLAN_VERIFY.md were read from their canonical local files after `vault_search` returned `Invalid source query` twice. No Personal or private Luna context was read.

## Changes and actual behavior

- The schema extractor imports the real pinned Story Atom tools, evaluates the exact declarative SDK alias block and converts the real frozen Morpheus Zod declarations. All 70 source schemas are now captured under `sourceInputSchema`. The narrower per-operation local `inputSchema` is separate, with explicit deviations. `--check` compares the complete regenerated snapshot without writing it.
- All frozen stage form kinds, definitions and required fields are exported from the pinned form builders. `story_atom_next` returns them with a durable job ID and job lease, including after reopening the project.
- `story_atom_submit` rejects stale revisions, missing/invalid leases, wrong stage forms, invalid field types and unknown references. Supported level, time-point and flag forms persist together with job completion in one atomic canonical-file revision. Parent replacement updates fields and edges together. Failure leaves the graph unchanged and releases the writer slot.
- Local operation-specific handlers persist/read graph, source, workflow, media-link and intent records. Their exact limits are in every checklist row. Provider execution fails closed. Record-only board/audio/review handlers are not represented as generated media, valid spend approval or completed provider work.
- Fixed missing unlink revision enforcement, short idempotency-key validation, stranded writer leases after rejected writes, mismatched reservation IDs and malformed-first-line JSONL crashes. Regression tests exercise each against real disposable files/stores.
- Ten copied Story Atom skill/agent files match the pinned source byte for byte.

## Fresh gate evidence

| Gate | Result and evidence |
|---|---|
| Source schema comparison | PASS: 70/70 exact captured declarations, 0 unresolved; extractor `--check` and source-comparison pytest. |
| Operation exercise | PASS: 70/70 pinned names, 68 local read/write results and 2 explicit provider rejections; 73 total receipts including import/export/reopen. |
| Parity accounting | NOT FULL PARITY: all 70 names have a concrete limitation/reason in `PHASE2_OP_PARITY_CHECKLIST.md` and `evidence/phase2/parity-limitations.json`. Full cloud parity is not claimed. |
| Bulk import | PASS: nodes, edges and project identity round-trip at revision 1; wrong lease, stale revision and root escape rejected. |
| Focused contracts/graph suite | PASS: 65 tests plus the new next-recovery regression separately verified. |
| Full pytest | PASS: 712 passed, 5 skipped in 50.76 seconds; `evidence/phase2/direct-pytest.log`. Skips are not passes. |
| Frontend npm test | PASS: 11 files, 62 tests; `evidence/phase2/direct-npm-test.log`. |
| TypeScript app | PASS: `npx tsc -b tsconfig.app.json --noEmit --incremental false`, exit 0. |
| TypeScript node | PASS: `npx tsc -b tsconfig.node.json --noEmit --incremental false`, exit 0. |
| Vite build | PASS: `npm run build`, exit 0; `evidence/phase2/direct-vite-build.log`. |
| Diff whitespace | PASS: `git diff --check`; only configured line-ending notices. |

Current dispatch project: `evidence/phase2/operation-dispatch-project-852a404ca8`. Current bulk project: `evidence/phase2/bulk-roundtrip-project-222b70c3f4`. The fixtures are labelled local test inputs, not live provider data. Canonical graph JSON and exact import/export files are retained; SQLite indexes are rebuildable and excluded from delivery.

## Remaining parity limitations

The generated checklist is the exhaustive operation-by-operation account. Material open work includes semantic-relation/node-retire/state form application, full frozen DAG/version/staleness rules, forms-based change, source-window orchestration and stage progression, full workspace/rebase semantics, document extraction and exact source segmentation, provider account discovery and job reconciliation, approval-to-spend binding, and actual media/audio/board composition. No paid/provider call, cloud deployment or Electron/UI end-to-end acceptance was performed. Later-phase capabilities are not certified by these tests.

## Independent validation

The GPT-6.1 Sol checkpoint independently compared all 70 source schemas with no mismatches. Its initial checkpoint was FAIL pending corrections to unlink guards, lease cleanup, JSONL handling, reservation identity, schema constraint enforcement, time-point selectors and parent-edge replacement. All seven findings were corrected and have regression coverage. Final review found one additional failed-next lease leak; that too was corrected and its recovery re-exercised. GPT-6.1 Sol then returned **PASS for Phase 2 delivery under the explicit-gap option**. It independently verified source schemas, skill bytes, operation exercise, bulk roundtrip and fixes; ran 711 Python tests with 5 skips before the final regression was added, then ran that regression separately (1 passed). It inspected the successful frontend logs rather than rerunning unchanged frontend checks. The final root run includes all 712 tests. See `evidence/phase2/independent-validation.md`.

## Delivery

Historical review accepted the weaker exercise criterion, not the plan parity gate. Staged-file inspection found no browser profiles, graphify output, dependency directories, SQLite indexes or credential-pattern matches. Commit/push follow that inspection; the immutable commit SHA is recorded in the external delivery report rather than a self-referential committed file. Browser profiles, graphify-out, dependency installs, unrelated old evidence and secret files are excluded from the staging scope. The requested external report will be written to `D:/Luna Portal/Tools/state/NK-Onyx/morpheus-phase2-direct-report.md` with final gate status and the actual commit SHA.
