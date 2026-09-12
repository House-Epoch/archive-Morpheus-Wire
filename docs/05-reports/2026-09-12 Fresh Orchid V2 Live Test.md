---
tags: [type/report, area/production, area/ux]
updated: 2026-09-12
---
# Fresh Orchid Director Semantics v2 live test

## EXECUTIVE RESULT

**FAIL.** Full execution was attempted with the user's explicit credit-spending authorization. The fresh project failed in Story Atom chronology authoring, before reference images or a production run existed. Normal Studio continuation then failed because its expected authored revision was missing. The next casting approval could not start reference generation without a generation-package handoff. Studio continued showing casting progress with both jobs in terminal error, including after reload. Full execution and the required Director v2 media proof remain blocked.

Failure evidence was preserved before continuation attempts. The original source was unchanged. No workflow rows were manually mutated and no old project was resumed. No repair or deployment is claimed.

## ENVIRONMENT

| Field | Observed value |
|---|---|
| Live URL | https://app.morpheuswire.io/?surface=studio |
| Project ID | `orchid__fresh_director_v2__20260912_1789198112557_48wptyg0gy2nzfer91f8n7832a` |
| Name | Orchid — Fresh Director V2 — 2026-09-12 |
| Created | 2026-09-12 07:28:34.524835 UTC, normal Studio onboarding |
| Production run ID | None; database verified at 08:14:50 UTC |
| Web build | `7ae93e81d8f9`, built 06:32:16 UTC |
| Web deployment | `2a65f508-266b-4611-aa8d-c4d6dba43ca5` |
| Worker / dispatch builds | Both `7ae93e81d8f9` on both fresh jobs |
| Story Atom actual / pinned ref | Both `cb2d530a925207399036ee53aa3b7d855b1a05ae`; match true |
| Director contract | Required `storyatom.director_semantics/v2`; run creation not reached, opt-in not established |
| Director prompt release | Not reached |
| Submitted configuration | Film, Live Clear, default 24 frames, Stick to it, expansion off |

The authenticated owner session stayed visible in the Codex in-app browser. Production /version responded. Two gateway event-loop-stall log checks returned no entries during authoring; no p95 benchmark is claimed. The standalone Browser skill and mcp__node_repl__js were unavailable; working CUA browser-runtime guidance was read and used. The initial iab alias timed out; discovered browser ID 1 worked.

### Original source

- Exact file: `C:/Users/thriv/Downloads/the_orchid_and_the_florist.md`, 55,923 bytes.
- SHA-256: `9a1b7f434c4a41a6ca28785469033c8a8dece73dd8332bbb0f1c58d998dc9b5b`.
- Numbered duplicate has the same hash; neither file altered.
- Identifier: “The Orchid and the Florist”, “A short story set in late Ming Dynasty Nanjing”, first section “I. The Pavilion of Lu Xian”. Opening begins “In the seventh year of the Wanli reign, on the south bank of the Qinhuai canal”.
- Read-only comparison to Orchid’s Gambit project `the_orchids_gambit_1787574920998_01m0sw99s65kkksqhd60c31j0a` matched the filename and opening text.
- Attached through the normal file chooser. Original and normalized-original cloud assets were indexed at 55,923 bytes. Faithful-adaptation instructions were separate from the source.

## PIPELINE RESULT

| Stage | Result | Evidence |
|---|---|---|
| Fresh project / story intake | PASS | Normal onboarding, source persisted, worker cloud hydration |
| Outline | FAIL | `storyatom_authoring_incomplete`, wave 3, `chrono_agent:main` |
| References | BLOCKED | No generation-package handoff; reference pricing rejected |
| Production preparation | FAIL | Missing expected authored revision |
| Frame 1 | NOT REACHED | No production run |
| Frame observation | NOT REACHED | No frame |
| Frame acceptance | NOT REACHED | No acceptance |
| Frame 2 context | NOT REACHED | No subsequent Frame Director |
| Clip direction | NOT REACHED | No Video Director |
| Video generation | NOT REACHED | No media usage |
| Video observation | NOT REACHED | No clip |
| Clip acceptance | NOT REACHED | No acceptance |
| Continuation | NOT REACHED | Required accepted-media sequence unproven |

### Failures and identifiers

All times UTC on 2026-09-12.

**Outline, 07:33:33–08:02:14.** Job `8c5009e8-19f1-4465-a578-ce2b0b4e3ddc`, correlation `d67fdb2c442c4e878fc3b8e5ebbdefd9`, worker `worker:ceadc8c9:e9e9018fd20f:26`. Initial Story Atom run `01a09489-47b1-726d-9e1d-4d438b192077` made 42 recorded authoring calls. A provider-output failure scheduled a checkpoint retry at 07:54:43, reclaimed 07:55:14. Second run `01a0949d-4630-7093-9114-ffbcc44e8a2f` made 29 calls. Terminal error: `AuthoringWaveFailed: authoring_incomplete: wave 3: chrono_agent:main`. The worker explicitly required completion of these exact subjects before downstream work and reported no automatic extra call purchased after the terminal failure.

Final cloud report: 914 problems, comprising 907 chronology and seven dialogue problems. Pointer: `agents/wave_3/chrono_agent/main.problems.json`. Example: `spk_dlg_0007_0001 is placed on no happening; the line will never be spoken`. Earlier reports also showed hundreds of unplaced-dialogue problems. The report's `by_call.blocking_problems` and `stopped_at` are empty despite the failed completeness barrier. Classification: **contract_repair (provisional)**; the exact code root cause remains undiagnosed.

**Preproduction, 08:06:09–08:06:31.** After preserving the outline failure, normal outline approval created job `d9c09457-c03e-43f7-8ec9-773559415e25`, correlation `6554ade154bd44eaaf29136498f45935`. Error `authoring_revision_mismatch`; `revisionState=missing`; expected revision null; current revision `sha256:346071b815f297056a8af2a12622ce18b57fbbe4c97b3c482460b639ced05131`. Payload: `resolutionAction=retry_current_revision`, `replanRequired=true`. Classification: **semantic_replan**, with missing dispatch binding to investigate. No paid media call or linked hold observed.

**Reference pricing, 08:07:18.** After preserving the preproduction failure, the visible casting approval failed. Console: `ApiProblemError: reference_build cannot be priced: current Story Atom project has no generation-package handoff; re-run packaging.` No reference job was created. Classification: **capability_block** from the absent upstream handoff. The completeness boundary must not be bypassed.

**Persistent false progress, through 08:14:50.** Studio showed “casting in progress, 71.42857142857143%”, World Creating, disabled Frames and Video. Both jobs were terminal errors. Reload returned to the project list, where this fresh card showed “Refreshing changes” / “Making reference images · 50%”. Reopening retained casting progress. Neither Project nor World exposed a usable recovery control. Classification: **frontend_only** for the visible contradiction; backend projection also requires diagnosis.

A premature outline approval briefly appeared while outline work was still running. Clicking it then created no next job; this is distinct from the later preproduction dispatch.

No raw provider request ID, span ID, or failing authoring attempt ID was captured. These remain unknown. Story Atom run, job, usage-job, correlation, and diagnostic pointers identify the preserved execution.

## FRAME SCORES

| frame_id | story | identity | continuity | composition | camera | physical quality | references | artifacts | average | accepted? |
|---|---|---|---|---|---|---|---|---|---|---|
| None generated | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | No |

## VIDEO SCORES

| clip_id | story | start continuity | end continuity | identity | motion | camera | pacing | environment | artifacts | cinematic usefulness | average | accepted? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| None generated | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A | No |

## SEQUENCE SCORE

Narrative continuity, visual continuity, directorial progression, reuse/edit intelligence, observed-state adaptation: **N/A, not reached**. No accepted-frame → predecessor-context → accepted-clip → continuation arrow is proven. A project name containing V2 is not contract opt-in evidence.

## UX SCORE

Scores cover observed onboarding, authoring, and blocked preproduction only.

| Category | Score / 5 | Reason |
|---|---:|---|
| Progress clarity | 1 | Generic outlining / ~5min wait for roughly 22 minutes; terminal cause not useful to user |
| Progressive disclosure | 2 | 174 story cards and World entries arrived without refresh, long after cloud outputs existed |
| Backend/UI synchronization | 0 | Casting/refreshing labels persisted with only terminal-error jobs |
| Intervention discipline | 1 | Premature approval and casting approval unable to proceed; intentional gate authority not established by label alone |
| Stability | 2 | World placeholders overlapped, truncated names and tiny inner scroll regions; stale state survived reload |
| Responsiveness | 3 | Navigation/setup generally responsive; continuation request failed; no instrumented latency benchmark |
| Creative usability | 1 | Raw cast/prop/location IDs and technical state names in normal story/world views; blocked media controls |
| Average | 1.43 | Pre-media phase only |

Frontend fails independently on persistent state contradiction and internal vocabulary leakage. Completed story/world content remained accessible once it appeared. No duplicated generated media was observed because no media existed. Repeated character mentions in events are not counted as duplicate assets. Long authoring time alone is not a browser stall.

### Observation limits

- Console error saved; earlier warning/error checks were empty.
- CDP network reads returned no useful HTTP evidence and reported cursor eviction. Failed HTTP status codes and complete timings were not captured.
- Narrow Fetch/XHR interception was briefly prepared to add explicit v2 opt-in to eventual run creation. No production request occurred, nothing was modified, and interception was cleared before reload.
- Evidence is a screenshot sequence, not a video recording.
- Current Studio create-run code omits `director_contract_version`. Explicit supported API opt-in remains necessary when this project reaches run creation.

## FINANCIAL RESULT

Final read-only database snapshot: **08:14:50.841183 UTC**.

| Measure | Before execution | Final |
|---|---|---|
| Spending authority | User explicitly permitted full execution and credits | Authorization remains; no further ceiling requested |
| Wallet shown | 8,018 credits | 8,018 credits |
| Project customer transactions | None | None; 0 customer credits debited |
| Holds linked to the two job IDs | No baseline hold asserted | None found |
| Authoring calls | 0 | 71 token-usage rows |
| Canonical provider cost | 0 | **USD 39.8943466** |
| Image/video attempts | None | No media-creation usage, reference job, or production run |
| Generated video | 0 ms | 0 ms |
| Production run budget | None | None created |

Usage job `38b1a784-3b0f-451a-8737-82fc467f0980` was interrupted for provider-output failure; `29073621-e083-4001-84a8-c8903f10f1e3` failed for incomplete authoring. Both record `cost_class=platform_loss`. Their estimated cost is zero; actual provider cost above comes from canonical token-usage costs. No duplicate customer settlement observed. Zero customer debit does not mean provider work was free. Accepted-media/derivative settlement invariants were not exercised.

## EVIDENCE

All local evidence copies are under:

`C:/Users/thriv/.codex/visualizations/2026/09/12/01a09481-bfaa-7132-b916-3dfec391f9fe/`

| Files | Purpose |
|---|---|
| `orchid-preflight.png` | Original source and prepared setup |
| `orchid-01-outline-running.png`, `orchid-02-outline-wait.png`, `orchid-03-authoring-15min.png` | Writing phase |
| `orchid-04-first-story-cards.png` | Content arrival |
| `orchid-05-world-available.png` | World layout |
| `orchid-06-outline-warning.png` | Outline failure/gate |
| `orchid-07-preproduction-revision.png` | Next-stage failure |
| `orchid-08-false-casting-progress.png` | False progress after rejected request |
| `orchid-09-reloaded-stale-casting.png` | Persistent contradiction after reload |
| `orchid-browser-errors.json` | Missing-handoff console error |
| `orchid-outline-failure-database.json` | Outline and financial snapshot |
| `orchid-preproduction-failure-database.json` | Missing revision snapshot |
| `orchid-final-database.json` | Final jobs, absent run/media/holds/transactions, cost |
| `cloud-e46693ad-359b-4503-b61b-f2454737cd90-2ede84672edd.json` | Final Story Atom report |

Cloud report logical path: `story_atom/sw_lg_orchid__fresh_director_v2__20260912_1789198112557_48wptyg0gy2nzfer91f8n7832a/run_report.json`.

Asset ID `e46693ad-359b-4503-b61b-f2454737cd90`; verified SHA-256 `2ede84672eddbffef2d67cac074b1739b0b864a23a09dd7419f6cf52c9cad76e`. The cloud report changes during execution; earlier hash-named copies preserve intermediate evidence. Supabase and Storage remain authoritative; local files are inspection copies only.

## REQUIRED RECOVERY

Diagnose the unplaced-dialogue/completeness mismatch, then complete the exact failed chronology subject through supported authoring recovery while preserving cloud output. Bind the current revision on preproduction dispatch, require a complete handoff before offering casting approval, and render terminal/replan state with a usable supported recovery action. A normal retry endpoint exists in source, but the live workspace did not expose it; it was not invoked outside the UI during this test.

Resume this same fresh project after recovery, explicitly select v2 at run creation, and perform the still-outstanding media and continuation checks. The current live UI has no usable continuation path. This is a failed execution report, not a completed film or a repaired system. Earlier Lamp/canary results and the referenced local journey-fix task are historical context only.
