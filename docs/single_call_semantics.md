# Single-call semantic architecture

This repair replaces source-row and event-interval fanout with one global call
per semantic agent. The machine roster names all 23 semantic agents explicitly.
Dialogue and Chrono use GPT-5.6 Sol / medium; DLGX uses Grok 4.6 / high and remains
absent under STRICT freedom. One semantic attempt makes one provider submission,
including on transport failure; it never switches provider or splits the source.
Exceeding a model context limit is an explicit failed contract requiring a
versioned architecture decision, not permission to partition the source.

Only authored production containers may fan out: Beat over Scene, Panel over
Page, and standalone frame/video work over its declared production container.
Morpheus owns adaptive frame/video production; Story Atom's historical rendering
waves are standalone tools, not Morpheus media authority.

## Dialogue field audit

| Field | Current consumer / ownership decision |
|---|---|
| cid, speaker, extent, mode | Speech tags, source validation, Chrono and production contracts need exact source identity. Extraction owns these. Unresolved speakers retain speaker_gap. |
| line | speech_tags and media dialogue readers currently consume text. Keep verbatim source text until a separately versioned coordinate-only reader exists. |
| addressee | Relation's semantic input and retained dialogue context use source-established addresses. Optional unless evidenced; no inferred staging. |
| tone, delivery | package/media.py, video_v2.py, video_prompt.py and Morpheus clip_runtime read these optionally. Extraction may record an explicit source cue; it must not author performance. Missing values remain absent; Director/performance work owns new interpretation. |
| attribution | Wiki and graph-handle diagnostics display this provenance. Keep source-established attribution optionally; it does not authorize performance. |
| overlaps | No mandatory typed downstream consumer found. New extraction omits inferred overlap commentary; Chrono owns temporal placement. |
| voice_source, distance, tense, access | No mandatory typed consumer found. New extraction omits these narrative/voice judgments; retained legacy fields remain readable and are not deleted from stored artifacts. |

No word-count cap applies to dlg_. Mechanical speech_tags derives bounded spk_
units afterward without an LLM. DLGX stays authored dlgx_ with its existing
authored segmentation and freedom semantics. Every source spk_ must have one
dedicated chr_; missing, duplicate, bare dlg_ and malformed claims stop the wave.

## Recovery and limits

Semantic requests contain declared dependency registries. Receipts hash the
complete effective request, policy, model, effort and image bytes, avoiding
worker-local path identity. Same-run context caches are invalidated for a new
semantic attempt. Accepted expansion is reused across runs only with a matching
current-policy receipt; it never enters STRICT context or source Dialogue. Acceptance additionally fingerprints owner output;
missing, edited or stale output cannot borrow an older success. Reuse records
the accepted sequence without purchasing or adding another attempt.

The cloud-hydrated authoring checkpoint carries source_revision,
dependency_revision, attempt_count, accepted_artifact, reason_for_retry and
usage_evidence. Repair is bounded to three submissions per dependency revision
and six per semantic agent/source revision. An unresolved started submission
blocks replacement until reconciled. Unknown actual_cost remains NULL, never
zero; canonical usage evidence must be reconciled before a cost claim.

A complete global artifact can retire historical partition obligations only
after acceptance. Historical rows remain preserved. Legacy accepted work without
new receipts is retained through the proven checkpoint frontier; the migration
does not fabricate acceptance receipts from partial outputs.

Hosted execution must publish this checkpoint to Supabase Storage and its
durable queue/fence state to Supabase before advancing. Scratch directories
never authorize recovery. Cold-worker recovery and live cost reconciliation
remain required release proofs; local mocked tests do not establish deployment.

Paid response bytes and meter evidence enter the checkpoint ledger before
parsing or graph validation. An unexpected validator failure retains those bytes
and prohibits replacement until reconciliation. The final consumer integration
test persists the source and checkpoint through CloudArtifacts, discards scratch,
rehydrates into a replacement worker, and verifies no additional provider purchase.

Verification at this review: focused suite 147 tests / 2,350 subtests passed;
full unittest suite 1,832 tests, 167 failures and 20 errors. Unchanged main baseline
is 1,822 tests, 179 failures and 30 errors; every current failing identity also
fails on baseline. This documents existing failures; it does not call the suite green.

Review follow-up: legacy sibling reuse compares intervening upstream calls with
the completed sibling's sequence, not the later Chrono failure. A successful
Dialogue rerun between those events invalidates the retained sibling. The exact
review counterexample is a regression test; the preserved Orchid checkpoint's
valid recovery frontier remains unchanged. Full suite after this fix: 1,833
tests, 167 failures and 20 errors, with no newly failing identity against main.
