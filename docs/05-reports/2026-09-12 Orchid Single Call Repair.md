---
tags: [type/report, area/pipeline, status/in-progress]
updated: 2026-09-12
---

> Historical report: Viewer-era observations below describe the prior contract. Graph v2 retires Viewer; see [[Audience Context]].


# Orchid single-call repair — release checkpoint

This is a work-in-progress release record, not the completed end-to-end report.
The only recovery target is
`orchid__fresh_director_v2__20260912_1789198112557_48wptyg0gy2nzfer91f8n7832a`.
No replacement project was created. The subsequent deployed release and first
paid recovery are recorded in [[2026-09-12 Orchid Release Verification and First Recovery]].
The sections below retain the earlier implementation and review checkpoint.

## Implemented for review

- Removed runtime source chunking and event packet splitting. All 23 semantic
  agents have no fan-out; only existing authored production containers may fan out.
- Dialogue and Chrono: GPT-5.6 Sol / medium. DLGX: Grok 4.6 / high, absent in STRICT.
- Dialogue is whole-source extraction, with mechanical `spk_` segmentation and
  no `dlg_` word cap. Coordinate validation rejects invalid bounds; lexical
  admission rejects absent/reordered words while permitting attribution to
  interrupt quoted speech. This is structural validation, not proof of semantic
  completeness. Field ownership audit is in upstream `docs/single_call_semantics.md`.
- Chrono ownership is a blocking structural check before downstream authoring.
  Reports identify the failed subject, codes, IDs, count and repair classification.
- Accepted semantic receipts prevent another purchase for unchanged dependencies;
  source/dependency retry limits and unresolved-outcome guards survive checkpoint
  hydration. Paid response bytes are recorded before parsing and validation.
- Parent server gates refuse preproduction/reference dispatch before accepted
  authoring/package authority. Terminal story failure supersedes stale progress.
- System-owned repair exposes no member retry. The production ProgressButton was
  inspected in the in-app browser using a synthetic stopped-authoring fixture:
  “story needs repair”, disabled control, no approval or retry tooltip.
- Both normal Studio new-run entry points explicitly request Director v2.
  Existing run continuation retains the saved contract.

## Verification

- Studio: all 622 tests passed; TypeScript/Vite production build passed.
- Parent recovery, dispatch and review-state selection: all 61 tests passed,
  including the additional cloud receipt test.
- Cloud receipt test uses real CloudArtifacts interfaces with the deterministic
  Supabase transport double: persist source/checkpoint/artifacts, delete scratch,
  hydrate a replacement worker, reuse accepted output with one total provider
  purchase and unchanged paid output bytes. This is not a live deployment claim.
- Upstream focused contract suite: 147 tests and 2,350 subtests passed.
- Unchanged upstream main baseline: 1,822 tests; 179 failures and 30 errors.
  Frozen updated suite: 1,832 tests; 167 failures and 20 errors. All 187 failing
  test identities also fail on baseline; no newly failing test identities. The
  full suite is not green. Python 3.12 compilation passed.

## Release fence

Upstream PR #126 requires an approving review. Parent PR #769 remains draft.
Per [[Vendor Pin Bump]], the parent must not pin an unmerged branch tip.
Published main pin remains `cb2d530a925207399036ee53aa3b7d855b1a05ae`.
After upstream merge: pin main, run full parent CI, merge, deploy matching web
and worker, verify version/pin, run the required signed-in deployment probe.
Only then recover Orchid and continue through accepted-frame history, accepted
clip and downstream production. None of those live proofs is claimed here.

Baseline project usage remains 71 authoring calls / $39.8943466 provider cost;
customer debit was zero. Recovered-project cost comparison remains pending.

## Current proof status

Architecture below describes the proposed branch candidate, not the deployed site.

| Requirement | Candidate | Deployed/live proof |
|---|---|---|
| Runtime source chunking removed | YES | NO |
| All 23 semantic agents single-call | YES | NO |
| Same Orchid recovered | Pending | NO |
| Chrono repaired without repurchasing Dialogue | Regression test passes | NO |
| Accepted authored revision produced | Pending | NO |
| Generation-package handoff produced | Pending | NO |
| References generated | Pending | NO |
| Director v2 run created | Explicit Studio request tested | NO |
| Accepted frame | Pending | NO |
| Next Frame Director consumed accepted frame/history | Pending | NO |
| Accepted clip | Pending | NO |
| Production continued | Pending | NO |

Recovered-project Dialogue/Chrono call counts and costs, total authoring cost and
successful-duplicate count are not yet measurable: no recovery has been run.
The failed baseline's Dialogue figure is 28 calls / approximately $30.80; total
baseline authoring is 71 calls / $39.8943466. No live cost reduction is claimed.

Upstream candidate commit: `796c46fb050b82685ddd18883d8cb787c2c2d954`.
GitHub reports `REVIEW_REQUIRED` / `BLOCKED` on PR #126. This is a repository
review requirement, not missing user permission to commit or merge. Obtain the
required approving review and merge upstream before the ordered pin/CI/deploy
steps. This checkpoint leaves production and the existing Orchid graph intact.

The preserved Orchid cloud checkpoint was also inspected read-only with the
candidate reader. It selects waves 3, 3.2, 3.4 and 3.5, identifies Chrono main
and the historical Viewer packet as incomplete, and retains 1,229 dlg_ records,
906 spk_ units and 174 current chr_ records. This confirms compatibility of the
recovery frontier, not successful repair of chronology. The new repair-budget
and unresolved-submission exit codes have explicit terminal worker classes;
both project to system ownership with no user retry action.

## Upstream merge and pin

With explicit user authorization for admin bypass, #126 merged on 2026-09-12
at `84fbb573f3fc6c1a925ba1ac76a8f2558fe346bb`. Both parent pin authorities are
updated to that exact published main commit. The legacy sibling review fix is
included. Final upstream full tests: 1,833 tests, the same 167 failures and
20 errors present on baseline, no newly failing identity. Parent backend CI
with the published pin, deployment and all live recovery/media proof remain
pending. Earlier review-blocked entries above describe the historical gate.
