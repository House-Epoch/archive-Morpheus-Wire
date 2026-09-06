# MS handoff verification — incomplete release

## Localhost cloud proof follow-up

[[MS Localhost Cloud Proof]] supersedes the earlier localhost availability
blocker: real browser sign-in, project creation, source upload, cloud byte
verification and recovery in a replacement local app instance now pass.
Story Atom is only the pinned Morpheus vendor. Generation was blocked with
zero jobs. The browser found source-prefill and false local-progress defects;
both were corrected and exercised live. Frontend build and all 476 tests pass.

The full backend run at `466f068dede63606dc578705b3331faa8b81148e` had
3,273 passes, eight failures, eight skips and one deselection (405.34 seconds).
Seven are the documented baseline identities; one new event-registry failure
was fixed by registering `gateway_global_maintenance_disabled`. The subsequent
targeted registry/startup/dispatch/status retest passed 24 tests. Do not call
that first full run green or omit its new finding.

## Takeover retest (2026-09-05)

Subsequent user-requested native browser attempt: see [[MS Browser Proof Attempt]].
The configured development domain is live, but serves old main revisions;
localhost is offline. Landing/sign-in navigation passed, not draft-feature proof.

The earlier results below are historical. The current implementation and scope
are in [[MS Handoff Takeover Audit]]. No end-to-end release is claimed.

- Morpheus code `0dc5748c3ea0f7e2bdd6b6e1023c4bb5e693802a`, pinned Story Atom
  `79244797e01b42a8b1505fc47d1050d29b401473`: full non-live backend run
  **3,267 passed, 7 failed, 8 skipped, 1 deselected** in 406.10 seconds.
  The failures are the same seven previously documented (the vendor-pin test
  passes). Focused package/cloud/director/recovery regression: **131 passed**.
- Story Atom at that exact pin: **21 focused tests and 16 subtests passed**;
  full pytest **1,606 passed, 198 failed, 5 skipped, 3,656 subtests passed**.
  Fresh baseline comparison found the same 107 unique failing identities and
  no new ones; displayed failure totals include failed subtests.
- All 26 supplied prompt checks and the committed vendor pin check pass.
- [MS Authoring Checkpoint Evidence.json](MS%20Authoring%20Checkpoint%20Evidence.json)
  records eight passing real-cloud assertions in isolated project
  `ms-test-0d160d3630714dca`: discarded scratch, fresh clients/subprocesses,
  checkpoint/graph/package rehydration and actual Morpheus graph recovery and
  planner preserve the unfinished-authoring blocker. No provider was called.
- Native Browser is now available. No UI changes or browser verification were
  performed. Isolated runtime and paid budget remain unspecified; Docker's
  engine is unavailable. CI run `33958784773` did not start jobs due to account
  billing/spending restrictions; `STORY_ATOM_READ_TOKEN` remains absent.

Full suites remain red. This evidence does not prove source coverage, complete
application restart, actual predecessor context, generation or cinematic quality.
Both PRs remain drafts; no production merge or deploy occurred.

## Reproduction

Use Python 3.12 and the repository requirements, including requirements-dev.txt.
Fetch the committed private Story Atom gitlink with authorized read access; do
not install an editable sibling checkout. From the Morpheus repository root:

```powershell
git submodule update --init vendors/story_atom
python scripts/bump_story_atom.py --check
python -X utf8 docs/02-redesign/ms-handoff/checks/build_director_prompts.py --check
python -X utf8 docs/02-redesign/ms-handoff/checks/validate_director_prompts.py
python -m pytest tests/test_ms_cloud_artifacts.py tests/test_ms_director_release.py -q
python -m pytest tests/ -m 'not live and not network and not e2e' --tb=short -q
python -m compileall -q pipeline/production pipeline/directing pipeline/storyatom/contracts.py
```

In `apps/morpheus-studio`, run `npm ci`, `npm run build:web`, `npm run lint`,
and `npm test -- --reporter=dot`.

The opt-in probe needs server-side `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`,
configured asset/export bucket names, `SUPABASE_ANON_KEY` (or
`VITE_SUPABASE_ANON_KEY`), `TEST_USER_EMAIL` and `TEST_USER_PASSWORD`.
Read only the intended labeled environment block. Never print values or place
credentials in command arguments, Git, reports or screenshots. Run:

```powershell
python scripts/ms_storage_probe.py
# To reopen this report's exact isolated test project:
python scripts/ms_storage_probe.py --project ms-test-7f8e3aa0c61149fc
```

The probe creates only an isolated `ms-test-*` project. It is NOT the application
server, performs no generation, and does not start global maintenance workers.
Evidence objects are retained; cleanup must explicitly select the recorded
project, namespace and object key, never a bucket-wide or user-wide operation.

## Actual results (2026-09-05)

| Check | Result | Evidence class |
|---|---|---|
| Exact prompt generation drift check | Passed, no drift | Local deterministic |
| Supplied structural evaluation | 26 passed: 14 valid, 12 expected rejects | Synthetic contracts |
| P01–P28 director model evaluations | 0 run | No generation budget authorized |
| New artifact and director tests | 14 passed | Mock Storage plus real pinned SDK subprocess |
| Artifact/director plus existing persistence and upload runtime tests | 39 passed, 2 skipped | Regression suite |
| Cloud probe | Passed | Real Supabase DB and Storage, 59 synthetic bytes |
| Frontend production build | Passed TypeScript + Vite | Build only |
| Frontend tests | 73 files, 474 tests passed | Existing unit/component fixtures |
| Frontend lint | 0 errors, 1 existing hook-dependency warning in TimelineBar | Static |
| npm install audit | 7 reported vulnerabilities: 1 low, 2 moderate, 4 high | Unresolved dependency findings |
| Morpheus baseline backend suite | 3,232 passed, 8 failed, 18 skipped, 1 deselected | Existing non-live suite |
| Morpheus full backend retest | 3,257 passed, 7 failed, 8 skipped, 1 deselected; 402.03 seconds | No new failing test identities; vendor-pin failure fixed |
| Story Atom baseline suite | 1,638 tests; 191 failures, 6 errors, 5 skipped | Existing unittest suite |
| Story Atom after foundations | 1,649 tests; same 191 failures, 6 errors, 5 skipped | Failure signatures compared: no new failures |
| Story Atom focused regression suite | 31 passed, 16 subtests passed | Deterministic fixtures/store regression |
| Native browser | Unavailable, list `[]` | No UI verification |
| Docker production runtime | Linux engine unavailable | Not run |
| Authorized preview | No configured development Railway target | Not run |
| GitHub CI run 33954592930 | Jobs not started: account payments/spending-limit restriction | External CI blocker |

Morpheus baseline failing tests (not silently rebaselined):

- `test_stage_spend_invariant::test_partial_reference_package_blocks_unowned_base_identity`
- `test_stage_spend_invariant::test_completed_cast_does_not_hide_missing_base_packages`
- `test_story_atom_vendor_pin::test_the_pin_file_matches_the_submodule_gitlink`
- `test_storyatom_frozen_production_rehearsal::test_frozen_graph_rehearses_references_restart_frames_and_failures`
- `test_storyatom_package_smoke::test_current_orchid_trace_exercises_supplied_and_generated_branches`
- `test_storyatom_package_smoke::test_current_orchid_trace_fails_the_declared_short_film_handoff`
- `test_storyatom_package_smoke::test_canonical_frozen_graph_is_the_complete_media_free_smoke_source`
- `test_storyatom_package_smoke_studio::test_smoke_studio_walks_real_gates_without_provider_or_billing`

Package-focused retest after vendor update: 76 passed, 3 existing package-smoke
failures. The committed vendor pin check is run after the commit because the
supported script deliberately compares the gitlink in HEAD.
It passed with all three identities equal to `7732d54458d1489fe516c5184e3bbf306810f3ba`.
The full retest enabled ten previously skipped vendor interpreter/scope checks;
all passed. A final focused run after adding the probe-outage regression passed
39 tests with 2 skips; the full suite was not rerun for that final isolated test
and reporting/build-context changes.

## Cloud evidence and its limits

`MS Storage Evidence.json` records immutable artifact IDs/keys, SHA-256, verified
byte count, missing-source reporting, a fresh persistence-client read after
temporary-directory cleanup, wrong-user service denial and anonymous database
RLS denial. Signed access returned 200, then 400 after expiration, then a newly
issued URL returned 200 with matching bytes. No signed URLs were persisted.
The same probe was rerun in a separate Python process with `--project` and
reopened the exact same artifact successfully, without creating another project.

This does not prove full application restart, a second clean app instance,
second-authenticated-user RLS denial, actual image observation, provider callback
reachability, generation, storyboard/PDF output or cinematic quality. No
screenshots or predecessor execution traces exist yet. Exact prompt assembly is
tested as shared authority → role → full thinking → generated emit; untrusted
task JSON remains separate. This is not evidence that a provider received it.

## Execution-path and migration audit

The existing upload path uses `web/sidecar_upload_helpers.py` to normalize images
into a project directory, then `sync_project_asset_if_needed` calls
`persistence.assets.core.ensure_asset_synced`. Its previous cloud-required
condition combined policy with credential presence, allowing absent credentials
to suppress the required-cloud branch. This PR removes that credential gate;
regressions verify missing persistence and failed writes cannot succeed silently.
This targeted fix does not establish compliance of all legacy upload paths.

The existing Story Atom adapter executes the pinned subprocess against a local
sandbox, reads its emitted graph/package, and persists retry checkpoints in that
sandbox. Existing recovery/hydration code must be integrated with cloud-backed
versioned checkpoint and acceptance identities before claiming resumability for
the new loop. The new mechanical contract subprocess reads only bundled schema
and input JSON; it receives no provider/storage credentials or local media paths.

The new `CloudArtifacts.put` checks ownership before upload, creates a stable
role/MIME/content-addressed object, downloads and checks bytes before indexing,
and reads the indexed object back before returning. `read` rechecks ownership,
namespace, bucket, key and checksum. `access` issues a fresh credential without
writing it into the identity. No local durable fallback exists in this service.
This byte-integrity check is not a media decode or quality acceptance check.

Legacy migration is explicit and additive: inventory each project-owned record;
resolve existing bytes via its current storage object first or an operator-
supplied exact local source; upload and verify with `migrate_file`/`put`; record
the new ArtifactRef only after verification; retain the legacy record for audit.
Absent files produce `missing_source` with no fabricated reference. Expired
signed URLs must be resolved through their known object identity, not copied as
identities. Records without recoverable bytes remain unresolved and block
dependent work. No global migration was executed and no legacy data was deleted.

The inventory, compatibility index, upload-route cutover, provider URL/callback
audit and all package/export/background-job call-site changes remain unfinished.
The source reads above establish specific gaps, not a claim of exhaustive audit.

Deployment audit found `.dockerignore` excluded Markdown and all docs, including
the new runtime prompt release. Explicit exceptions now retain the exact leaves
and MS release subtree, and a Docker build step verifies all release hashes after
the supported vendor restore. Python 3.12, existing Supabase credentials and
ephemeral `/tmp/morpheuswire` remain the deployment architecture. The image build
itself has NOT run because the Docker engine is unavailable.

## Release gates still open

Complete cloud authoring lifecycle; catalog/tagged PDF and clean boards;
transactional budget reservations and uncertain-provider receipts; complete
persist/inspect/accept sequential image loop; adaptive video/finishing; production
UI integration; all ten requested browser/recovery/security scenarios; real
generation within an explicit ceiling; deployment runtime and preview checks.
These are implementation work as well as verification gaps. Neither draft PR is
ready to merge. Baselines, tested dependency and merge order are in the adjacent
implementation checklist; exact delivered PR head SHAs are recorded in PRs and
the central verification summary after committing.

Draft PRs: [Story Atom #101](https://github.com/houseepoch/story-atom/pull/101)
and [Morpheus #675](https://github.com/houseepoch/morpheuse-wire/pull/675).
