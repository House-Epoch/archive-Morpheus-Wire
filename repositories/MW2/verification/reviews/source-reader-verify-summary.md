# Stage 1 source intake and native reader review

Scope: actual user-supplied InterKnotted DOCX in the live MW2 app, connected to the project Supabase database. This review does not accept a generated Bible.

Expected output: original bytes preserved privately; all text retained in order with resolvable provenance; a readable live source view that finds literal evidence and survives reload.

| Criterion | Score | Inspected evidence |
| --- | --- | --- |
| Original retention | 3 | Private original download is 67,804 bytes, SHA-256 `3cfdd5c4514fc767ac45e3383ac813c0498bed9f85ff89180ad5798a182d583b`, matching the supplied DOCX. |
| Text retention and anchors | 3 | Independent OOXML audit compared all 1,019 body paragraphs, including blank/break paragraphs, in exact order. All 1,021 retained anchors resolve. Header/footer are identified separately. |
| Literal source search | 3 | Native browser found “Her father remained.” at line 506, characters 16640–16660, beside Lyron’s uniform and mane description. “Lyra” yielded 219 matches; Next moved from line 29 to line 35. An absent phrase displayed no matches and disabled both navigation buttons. |
| Reader layout | 3 | Native browser inspected 1440×900, 1024×768 and 390×844. A filename/minimum-width overflow was found, fixed and rechecked. Document scroll width stays within the viewport. Highlight remains visible after resizing. |
| Keyboard and persistence | 3 | Escape closes the dialog and returns focus to Read source. In a populated native search input, the first Escape clears its query; the second closes. Reload preserves the same source ID, revision and text. |
| Warnings and runtime | 3 | Native provenance disclosure shows two informational field/header warnings. Console review found no errors or warnings. API readiness is true with database and worker evidence. |
| Generated Bible fidelity and exploration | 0 — missing | No generated canon exists for this source yet. These source checks do not pass the Bible gate. |

Project: `ccf774b0-b0f1-4fc2-9a8a-2d07de9943da`. Source: `87e1eee2-af91-46bc-9c37-e64457015242`, revision `0f474780-2b67-47d0-a190-0b29591234f8`.

Upload and extraction request: `5450c3a4-fbe5-4a89-a3ba-93e763a1b141`. Extraction operation: `6520e626-cbb6-4657-9dd4-d9f8f0e617ee`. The worker log contains `source_extracted` for this operation, and live DB state confirms the successful source record.

Evidence files: `interknotted-retained-source-fidelity.md/.json`, `verification/creative-proof/interknotted-bible-evidence.json`; central-log screenshots ending `_interknotted-source-desktop.png`, `_interknotted-source-tablet.png`, `_interknotted-source-mobile.png`; readiness snapshot `_source-reader-ready.json`.

Physical Word pagination remains unreviewed. Cached footer text is informational and is not treated as a verified page map. Tests using isolated fixtures are excluded from these scores.
