# Independent Phase 2b validation

Date: 2026-10-22. Reviewer: independent GPT-6.1 Sol agent `/root/phase2b_validator`; read-only, root remained single writer.

## Final verdict

**PASS: native 20-operation local graph semantics.** Full 70-operation parity, host/UI SDK behavior and deferred media/paid execution are not certified. Local synchronous-ingestion and selected-folder adaptations apply.

Reviewer independently ran `python -m pytest -q -p no:cacheprovider tests/test_story_atom_phase2b.py` with bytecode writes disabled: **67 passed in 41.61 seconds**. All 31 vendored files matched manifest hashes and pinned Git blob bytes exactly. The DOCX nested/merged/table-order regression passed. Eight simultaneous initializations of a real disposable directory produced one successful start and seven stale-revision rejections; source remained intact. Retained live evidence covered all 20 CORE names, and the actual project JSON matched the exported evidence at revision 9.

## Findings and corrections

1. Early checkpoint FAIL: start/add-source continuations lacked submit leases. Fixed by persisting and returning the same lease in the ingestion continuation and subsequent next read.
2. Early checkpoint FAIL: auxiliary media records blocked later core commits. Fixed by preserving native auxiliary nodes/edges, while refusing ambiguous legacy migration and ID collisions.
3. Early checkpoint FAIL: source filename/format was discarded. Fixed by recording extracted source provenance in canonical source and run rows.
4. Second checkpoint FAIL: Python paragraph-only DOCX extraction omitted tables. Replaced with the exact pinned DOCX decoder; nested/merged/table-order regression added.
5. Second checkpoint FAIL: copied working-tree files matched after line-ending normalization but not raw Git bytes. Recaptured all source files with binary `git show`; raw manifest hashes and .gitattributes now preserve exact pinned bytes.

The reviewer returned the final PASS after re-exercising those corrections. No repository files were written by the reviewer. This file records its actual returned findings and result; it does not represent self-certification by the implementer.
