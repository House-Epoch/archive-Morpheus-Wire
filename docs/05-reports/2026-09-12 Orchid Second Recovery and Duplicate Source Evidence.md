---
tags: [type/report, project/morpheus-wire, area/recovery]
updated: 2026-09-12
---
# Orchid second recovery and duplicate source evidence

## Result

The second live recovery stopped safely as incomplete. Dialogue was not
repurchased. One Chrono call produced valid compact JSON and stopped normally
below its output ceiling, but 399 required speech units remained unclaimed.
No third Chrono request was submitted. No accepted authoring revision or media
progression is established by this result.

The decisive new finding is duplicated input authority: the uploaded story is
present verbatim inside the generated `pitch.md`, and both were ingested into
the canonical source grid. All 399 missing speech units belong to that second
copy. Every speech unit attributed to the original document was placed.

## Verified release

- Story Atom #127 merged main: `0cba3ca9962affcc482662c63aaa403a09910ea0`.
- Morpheus #770 merged at `2026-09-12T14:01:34Z`:
  `0673cf1d58d2b57e217bbda4b6899fcdc52f048e`.
- CI `34697161589`: all four jobs passed. Backend: 4,679 passed, five skipped,
  one deselected. Published pin, frozen package, Studio smoke, dependency audit,
  frontend, and SQL checks passed. The three earlier integration failures were
  corrected before merge; 91 focused recovery/source/checkpoint tests passed.
- Web deployment: `22de8a38-7d36-4646-8072-493a2fcd854b`.
- Worker deployment: `fb9933a0-f5ba-4a8d-94eb-4bb080b1a066`.
- Both running images reported the exact merged commit and installed==pinned
  Story Atom. Sol output ceiling: 128,000. Shared adapter response timeout:
  1,800 seconds; idle deadline: 1,920 seconds. No timeout or vendor override.
- Required post-deploy probe `34698065240` passed: maximum measured route p95
  305 ms against 1,500 ms budget, zero gateway event-loop stalls in 121 scanned
  log lines, signed-in smoke three passed / zero failed (56.6 seconds).
- The original Orchid workspace was reopened in the signed-in Studio browser.

See [[Story Atom Runner]] for the explicit semantic-parent / derived-child
ownership rule. The shared timeout change adds no provider retries. Audited
source-repair reasons now survive speech reconciliation and cloud-interface
scratch deletion/restoration, preserving the existing suffix recovery path.

## Exact live measurement

Project:
`orchid__fresh_director_v2__20260912_1789198112557_48wptyg0gy2nzfer91f8n7832a`.

Recovery requested at `2026-09-12T14:05:32.836623Z` through the existing project
outline retry route. Correlation: `c3c1aded0e8e4c8d9fa791213d6fb4b5`.
Authoring run: `01a095f0-5cb9-7368-bea7-eaadda9324d6`; Chrono sequence 73.
Worker job ran from `14:05:40.017901Z` to `14:14:19.321024Z` and exited 2,
`storyatom_authoring_incomplete`. The raw response was saved before validation.

| Measurement | Result |
|---|---:|
| Active `spk_` | 803 |
| Speech-bearing `chr_` | 404 |
| Speech units placed exactly once | 404 |
| Missing | 399 |
| Multiply claimed | 0 |
| Malformed speech-bearing happenings | 0 |
| Unknown speech claims | 0 |
| Total `chr_` | 567 |
| Lane nodes | 2 |
| Input tokens | 251,348 |
| Output tokens | 48,430 |
| Output ceiling | 128,000 |
| Output ceiling utilization | 37.8359375% |
| Output / prior 79,645.75-token point estimate | 60.80676% |
| Dialogue provider calls during this recovery | 0 |
| Chrono provider calls during this recovery | 1 |
| Other new provider calls | 0 |

Response and persisted-graph ownership counts agree. `finish_reason=stop`;
valid JSON object; no `has_more`; no per-node `tags`, `grain`, `sweep_close`,
or derived `edges`; top-level edges empty. The compact contract was followed.
This is **not** proof that a complete 803-unit response fits in 48,430 tokens:
the returned graph was incomplete. It did not exhaust the configured ceiling.

The before/after cloud checkpoints contain identical fields for all 1,229 current
Dialogue nodes and identical records for all 28 historical Dialogue calls.
Exactly 103 previously current speech IDs retired; no new speech IDs appeared.

## Billing

Before and after: zero project credit transactions, zero project credits used,
zero holds. Wallet remained 8,018 credits. Customer credit delta: **0**.

The new usage row is `d305a3b3-a467-458b-872e-16cb7cf386c1`; usage job
`3b759a0e-5f1d-4826-9b2b-e7e167e6369f` is failed with
`metadata.cost_class=platform_loss`.

- Morpheus canonical recorded cost: **$1.973992**, source `rate_card_estimate`.
- Provider-reported actual cost: **unavailable / null**.
- Story Atom's separate list-rate estimate: **$2.225337**.

These are estimates, not an invoice or confirmed provider charge. Historical
platform-loss costs were not charged to the customer. Billing evidence was read
at `2026-09-12T14:15:22.236934Z` after terminal settlement.
The final check at `14:22:48.263995Z` still showed only one new provider usage
row, zero project credits charged, no holds, and both workflow jobs stopped.

## Duplicate source proof

Read-only downloads from the project's canonical Supabase Storage pointers
were checked against their recorded SHA-256 checksums.

| Input | Bytes | SHA-256 |
|---|---:|---|
| Original story | 55,923 | `9a1b7f434c4a41a6ca28785469033c8a8dece73dd8332bbb0f1c58d998dc9b5b` |
| `pitch.md` | 56,172 | `fa69fe832142085d676e81204d2da0eb89716897b6cfae5acb1ad03a6e886c84` |
| Source grid | 483,803 | `dbcd9790bd27d19513b5ae2603aa26c4f88dea62239081e30a043526aa489f3a` |

The original story is an **exact byte substring** of `pitch.md`, beginning at
byte 249 and continuing to its end. The prefix is the adaptation instruction
and a filename heading. The source index registers both as separate documents.
The grid lists both files: rows 1–1,382 are the original document; rows
1,383–2,770 are the instruction wrapper plus the duplicate story.

| Source lineage | Required speech | Placed | Missing |
|---|---:|---:|---:|
| Original uploaded story | 396 | 396 | 0 |
| Duplicate pitch copy | 407 | 8 | 399 |
| Total | 803 | 404 | 399 |

All 803 current speech IDs were present in the saved Chrono handoff. The last
returned event, `chr_0567`, cites original-source rows 1,375–1,378, the final
orchid-opening paragraph. These observations support a duplicate-source
authority diagnosis; they do not authorize silently deleting semantic nodes or
relabeling the incomplete response as accepted.

The next repair must address input/lineage authority in this same project
before another paid request. It must preserve paid evidence and must not
invalidate Dialogue into an automatic repurchase. The duplicate pitch copy and
its semantic records were **not** modified during this measurement run.

## Preserved evidence and UI

Canonical terminal checkpoint SHA-256:
`5d362ed018105fcc338c5dc12a89ccc4b8e329e73199dd8770e890718ccc7e1f`.
Raw output SHA-256:
`60b4fae083cdbade09dbc032b9839b74b896be62b771c861dd4cbf40a012347d`.
Usage SHA-256:
`c14839be9e1da1f8e4ef0a678239d3878e79a1b6de843c1f663ab1e27874c12d`.

Local read-only evidence copies and analyses are under `.artifacts/`, including
`orchid-attempt-two-metrics.json`, `orchid-attempt-two-billing-before.json`,
`orchid-attempt-two-billing-after.json`, `orchid-input-duplication-audit.json`,
and `orchid-attempt-two-source-ownership.json`. These are downloaded evidence,
not production state authority.

Studio's terminal authoring-repair message and disabled Frames/Video controls
were verified after the failure; the project still shows zero credits used.
Auxiliary `World Creating` / `Creating` labels remain stale. While recovery was
running, an old preproduction retry message also remained visible. Neither
message was used to dispatch downstream work. Media proof remains blocked by
the missing accepted authored revision.
