# Phase 2b: native local Story Atom semantics

Date: 2026-10-22. Domain: Business. Worktree: `morpheuswire-local-r0-recovery`. Branch: `codex/morpheus-local-rebuild-r0-20261021`. Baseline: `2103198da8a5d8fab507f628c7ff2a4ea157b647`.

**Independent PASS for 20 native local graph/read operations. Original Phase 2 full parity remains incomplete: 20 closed, 46 deferred to Phase 4, four host/UI operations unclosed.** Nik never chose an explicit-gap option; that claim has been corrected in the previous result and direct report. See the exhaustive [operation checklist](PHASE2_OP_PARITY_CHECKLIST.md).

## Implementation and provenance

`contracts/story_atom_core/SOURCE.json` pins 31 exact Git blobs from Story Atom commit `7daa83ce17c476923e1b1dbf39bd0765e1af859b`. Includes forms, semantic relations, retirement, states, DAG validator, version writes, stale propagation, source segmentation, run state, pass orchestration, workspace lifecycle, read semantics, flags, prompts and DOCX decoding. No frozen checkout was edited. Runtime imports only the local copy and Node builtins, not the frozen checkout, hosted database or provider clients.

The Python adapter takes the same SQLite immediate writer lock as existing imports. The pinned storage implementation acts as the transaction working set; canonical rows, historical versions, run/pass state, source metadata, job lease and navigator projections are written together by one fsync/atomic file replace. JSON remains authoritative; SQLite index recovery does not invent graph data. Successful submission preserves the pinned partial-acceptance/rejection-flag semantics rather than treating any rejected entry as a clean success. New jobs carry persistent revision-bound leases, including direct continuations; restart reads and competing process writes were exercised.

The old simplified core handlers and form implementation were removed. Their record-only tests were superseded by semantic tests; independent preexisting storage and media-boundary regressions remain. Native auxiliary records are preserved across graph writes.

## Proven behavior

- All 40 LEVEL kinds write through real pinned forms to disposable local projects and read back.
- Semantic facts group per source/version, preserve idempotent adds, remove cited evidence and reject stale or invalid targets. Mixed LEVEL/semantic writes require reread.
- Retirement refuses incoming references and media; retired history and reserved identities remain. State forms reject state-from-state; base edits propagate stale along born_from.
- Pinned allowed-parent, pending/resolved, missing-timepoint and living-stage repair behavior. Zero structural rejects is required for satisfied; source completeness is not implied.
- Two-point and 31-point real passes: extract -> cleanup windows of 30 -> L5 -> living; source extension -> rehydrate. Prompt/reference options and canonical stages are live, not fabricated LLM results.
- Workspace form/create/read/list/select/reorder/style/delete; deletion preserves graph. Rebase uses the pinned stale-set preview and draft choice semantics. A draft does not roll back versions, rebuild media or authorize spend.
- Actual TXT/MD/PDF/DOCX conversion and source metadata; DOCX tables/nested/merged cells retain order. Narrative windows and exact 25-word slices come from pinned source logic.
- Twenty distinct operations exercised in a retained disposable project, including the five SDK read aliases. [Receipts](evidence/phase2b/operation-results.json) and [canonical export](evidence/phase2b/local-project-export.json).
- Bulk export/import/reopen with subsequent native submit; failed atomic writes preserve state; independent eight-process startup race yielded exactly one winning writer.

## Deliberate local adaptations and remaining limits

Mutations require expectedRevision; submit additionally requires a job lease. Identity is local ownership within one selected project folder. Ingestion commits synchronously as one transaction; cloud background timing/event streaming is not reproduced. Node is required on the local host. Source URLs/upload handles are rejected in favor of confined local files or text. DOCX decoding is pinned; PDF decoding uses pypdf and complex PDF layout equivalence is not certified.

Prior arbitrary Phase 2 graph records are preserved, but automatic migration is unimplemented: records may lack pinned node kinds, source spans and version histories, so a lossless conversion cannot be inferred. A native project must start empty or import a native export. No existing project was reset or migrated.

Phase 4 owns paid approval binding, actual rebase/media/audio jobs, provider discovery/reconciliation, media delivery/composition and Morpheus policy/workflow adapters. Four SDK host/UI operations are still not ported: open_workspace (picker/navigator/stream), get_connection_status, verify_workspace and service_status (local readiness/connection contracts). Exact per-operation reasons remain in the checklist. No Phase 3 agent execution, UI/Electron acceptance, paid call, deployment or full 70-operation acceptance is claimed.

## Validation and delivery

Final gate counts are recorded in [gates.json](evidence/phase2b/gates.json). [Independent review](evidence/phase2b/independent-validation.md) passed the native20 scope after correcting every concrete finding. The final commit SHA and verified remote push are recorded outside the commit in `D:/Luna Portal/Tools/state/NK-Onyx/morpheus-phase2b-report.md` to avoid a self-referential SHA.
