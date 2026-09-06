---
tags: [type/contract, area/media, project/morpheus-wire]
updated: 2026-09-06
---
# MS Named Renderer Projection

New video-director inputs record `EXECUTION.renderer_projection` before their
first reasoning reservation. Its exact `ms.renderer_projection_policy/v1`
selects `ms.named_renderer_bindings/v1` and `ms.compiled-video/3.0.0`.
Inputs without the marker retain the previous compiler and complete provider
prompt. Unknown or modified markers fail before reservation. This release
changes prompt representation only; [[MS Video Renderer Profiles]], input
pixels, provider payload fields, tariffs, geometry and timing policies stay
bound to the existing frozen executor.

The provider sees ordered input slots, provider aliases where documented,
roles, the director's exact reasons and visual guidance, and pictured subject
names with explicit source-owned age, state, mode and sublocation labels.
Compiler-local aliases such as `S1` identify a single canonical entity/variant
composition. Missing labels, ambiguous names or indistinguishable variant
labels fail closed. The compiler never derives a human name from an opaque ID.
Board cells retain their reading order, bounding boxes and pictured subjects.

The immutable compiled request retains every original canonical input binding,
component and state ID, board cell/frame/chronology ID, the complete catalog and
authored-source records, and the lossless alias mapping. Provenance binds exact
director input and decision digests, source/graph/catalog/look references,
revision and selected image hashes. These records stay outside the provider
prompt. Complete authored clip facts, verbatim dialogue, speaker and clock,
explicit locks, approved look values, creative direction and visual guidance
remain in the provider prompt. Only redundant audit identifiers move; no prose
is truncated, summarized by a model or painted into reference pixels.

New-version prompt object keys use deterministic canonical order so a fresh
worker can reconstruct the same text from cloud bytes. Array order and string
content remain exact. Dispatch re-derives the alias mapping and provider prompt,
checks it against the selected profile/slots/images/revision, then validates the
whole prompt length and complete request digest.

Existing clip director attempts, including reserved attempts with no POST yet,
load their original prepared input through the recorded paid request. Existing
video attempts load their original compiled request rather than recompiling it.
They retain prior input markers and prompt bytes. Reserved attempts still pass
the existing capacity and expiry checks before a first POST. Known submitted
requests retain their recovery path and never acquire a new prompt version.

New clip planner and performance-owner requests receive immutable
`ms.clip_renderer_authoring_constraints/v1`: exact frozen eligible profiles,
whole-prompt ceilings, approved look/envelope minimums, and remaining upper
bounds. These explicitly exclude still-unknown visual bindings and clip
content. The instruction asks for concise per-clip actions without repeating
unchanged global look or the whole story, while preserving every assigned
moment, utterance, clock, lock and visual requirement. Historical owner inputs
without these constraints restore unchanged. This guidance does not promise
that a complete clip prompt fits; the final compiler still checks it whole.

## Verification and limits

Offline tests use actual source catalog/component records with synthetic
accepted pixels and intents, cloud doubles, the installed Story Atom SDK and
real media decoding where applicable. They exercise exact semantic retention,
mapping tampering, ambiguous labels, cold request reconstruction, old reserved
and submitted recovery, and new owner-budget evidence. No new provider call or
production acceptance is part of this change. The modal sentence now describes
a minimum bound; its unit regression is separate from deployed native UI proof.
The focused backend/documentation gate passed 165 tests in 79.20 seconds;
the modal suite passed 13 tests. Ruff, scoped ESLint and edited-line E128 checks
passed. Exact command output is in central
`20260906-named-renderer-projection-final.log`.

A read-only Supabase/Storage check restored historical compiled-v2 request
`b13c7405-2dca-52e4-b18c-c2ef0317b097` byte-for-byte, including digest
`dc31d584d34c503495adea75078a03a1c678c83c8e342961c49e9bd37be65084`.
The exact cloud artifact SHA remains
`0be8c186522142f5d807f315e96284e5c526694e3a795ae4df10edbbf49948ab`.
It belongs to completed operator canary `1cf329aa-460b-5ebb-b0b0-64278889b628`;
no provider request, settlement or receipt was changed.

In a read-only sizing case using all six actual Brass Key source compositions,
one binding falls from 1314 to 485 Unicode characters. An **unapproved** proposed
1958-character look plus the mandatory empty envelope and that binding totals
2871 characters, leaving an upper bound of 1225 before actual clip facts,
dialogue, locks, guidance and direction. This is not an authored or accepted
six-subject frame, nor proof that any complete production clip fits. Evidence:
central `20260906-named-renderer-projection-readonly-proof.json`.

See [[MS Video Renderer Profiles]], [[MS Director Media Input]],
[[MS Paid Director]] and [[MS Production Run Approval]].
