# MS handoff implementation and evidence

Status: implementation in progress; no release or end-to-end verification claimed.

Takeover update: [[MS Handoff Takeover Audit]] records an independent runtime
audit and the next tested increment. Story Atom is now pinned to
`79244797e01b42a8b1505fc47d1050d29b401473`: unfinished-authoring gates, checkpoint
and graph-projection findings, and complete runtime working-set traversal.
Morpheus blocks those findings before recovery/pricing. Real cloud checkpoint
evidence is in [MS Authoring Checkpoint Evidence.json](MS%20Authoring%20Checkpoint%20Evidence.json). All release gates
listed below remain open; the historical results below are the prior baseline.

Baselines fetched from origin/main on 2026-09-05:

- Story Atom: `32b33f65e5167cab3c58b4fc9c4b25bb9379a417`.
- Morpheus: `52048324a38297bbb9a029e30a7e99e5f23837fc`.

Both equal the supplied handoff's audited commits. Work is isolated in new
worktrees; the existing Story Atom untracked file is preserved.
Contracts: `ms.handoff/1.0.0`; director release: `ms.directors/1.0.0`.
The supported consumption mechanism is the Git submodule plus
`vendors/STORY_ATOM_REF`. Story Atom merges first; Morpheus remains draft
until its tested vendor revision meets the upstream-main pin policy.

| Requirement | Owner | Dependencies | Acceptance evidence | Status |
|---|---|---|---|---|
| Versioned contracts, exact semantics, closure, coverage | Story Atom | baseline | T01-T05, T20, T24, T27 | In progress |
| Cloud identities, ownership, checkpoints and migration | Both | contracts | `test_ms_cloud_artifacts.py`; `MS Storage Evidence.json` | Artifact service implemented; global migration and jobs pending |
| Atomic spend, attempt/duration limits, receipts | Morpheus | contracts, persistence | T06-T10, T14, T26 | Pending |
| Approved look with deterministic inheritance | Story Atom | contracts | `test_ms_handoff.py` | Pure resolver tested; producer wiring pending |
| Full catalog, tagged PDF, clean boards, export | Both | contracts, persistence, look | T11-T12, T25 | Pending |
| Exact director prompts and input assembly | Morpheus | contracts | release hashes; 26 structural checks; `test_ms_director_release.py` | Installed and tested; provider dispatcher wiring pending |
| Sequential persistence/observation/acceptance image loop | Morpheus | all foundations | T04, T12-T16, T27-T28; live six-frame trace | Pending |
| Single-image video, optional references, timeline | Both | image loop | T10, T18-T21, T26 | Pending |
| Authenticated Studio controls and state | Morpheus | production services | T19, T22-T23; native browser | Pending |
| Restart, clean instance, URL renewal, tenant denial | Both | complete runtime | `MS Storage Evidence.json` | Fresh storage client and expiration tested; app/browser recovery pending |
| Production build and authorized preview | Morpheus | integrated runtime | Vite/TypeScript build passed | Frontend build passed; container/runtime/preview pending |
| Separate cross-linked PRs and exact vendor revision | Both | tested commits | PR URLs and final SHAs | Pending |

## Environment findings

The development Railway block has no configured project, service or token
identifiers. The existing production project block has Supabase configuration;
any storage verification must be restricted to isolated test records/object keys.
No paid generation ceiling has yet been established for this task.
Docker CLI is installed, but its Linux engine is not running. Existing local
virtual environments use Python 3.13/3.14; the deployment requires Python 3.12.
New worktree environments use Python 3.12.13.

The native Browser runtime returned `No browser is available`, and its supported
browser-list call returned `[]`. No substitute automation was used and no UI
screenshots or E2E success are claimed.

CI requires a repository secret named `STORY_ATOM_READ_TOKEN`, with read-only
contents access to the private `houseepoch/story-atom` repository. The existing
secret-name inventory does not include this credential. The workflow fails
explicitly when absent; it does not skip the real vendor contract checks.
No credentials or deployment settings were modified.

Gateway startup installs database-wide idempotency pruning, stalled-project
sweeping and payment reconciliation (`web/gateway_app.py:startup_event`).
Launching it against production would exceed isolated-test-record scope. A
separate configured nonproduction database/runtime or audited isolation of those
maintenance jobs is required before the full application demonstration.

## Evidence classification

Contract fixtures are synthetic. Storage integration and mocked-provider
orchestration do not establish real generation or cinematic quality. No live
application, full-application recovery, deployment or media-quality checks have
passed yet. The standalone storage probe DID pass real Supabase DB/Storage
checks. It used synthetic text, not generated media. Its fresh client is not a
fresh full application instance.

## Delivery and verification

Story Atom dependency: https://github.com/houseepoch/story-atom/pull/101 (draft).
Exact published/tested revision:
`7732d54458d1489fe516c5184e3bbf306810f3ba`.
Both the gitlink and `vendors/STORY_ATOM_REF` are updated together. This repairs
the baseline mismatch: its gitlink was `8d933f78a118e957351e9d37472587ab99ab1b7a`
while its text pin named `32b33f65e5167cab3c58b4fc9c4b25bb9379a417`.
Merge order is Story Atom first, then refresh the Morpheus pin to its available
main revision and rerun checks. Both PRs must stay draft: integration is incomplete.

See [MS Handoff Verification.md](MS%20Handoff%20Verification.md) for reproducible
commands, actual results, limitations and the execution-path/migration audit.
See [MS Storage Evidence.json](MS%20Storage%20Evidence.json) for sanitized artifact
identity, checksum, access-expiry and authorization results.
