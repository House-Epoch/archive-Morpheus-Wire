# MS handoff takeover audit - 2026-09-05

Release status: unfinished. Both existing PRs remain drafts; no production
merge, deployment or paid generation is authorized by this report.

## Baseline and source authority

Remote main remains Morpheus `52048324a38297bbb9a029e30a7e99e5f23837fc`
and Story Atom `32b33f65e5167cab3c58b4fc9c4b25bb9379a417`. The draft heads
at takeover were Morpheus `f8b6a8d4f5a774d1ce68c02b24213c63d98a78dc`
and Story Atom `7732d54458d1489fe516c5184e3bbf306810f3ba`.
The original main/NK-edit checkouts were left alone; work continued in the
existing clean handoff worktrees. Story Atom's original untracked file remains.

The supplied zip's START_HERE, work packages and specifications define the
target; the supplied PDF is explanatory. Exact director release
`ms.directors/1.0.0` remains unchanged. The shared schema remains
`ms.handoff/1.0.0`. The old WP-10 proposal does not define the new adaptive
route: accepted observed media must precede dependent direction. Existing
static execution is not evidence of that new route.

## Independent execution-path findings

| Area | Actual code evidence | Finding |
|---|---|---|
| Contract SDK | Story Atom `contracts/`; Morpheus `pipeline/storyatom/contracts.py` | Schema, semantic validators and allocation are callable through the pinned subprocess. They do not create complete authored handoffs. |
| Required context | Story Atom `context/working_set.py` is called by `_runner_llm._working_set_lines` | Runtime had a three-hop cutoff despite a separate complete-closure helper. Corrected in this increment; revision-pinned production context remains open. |
| Source completion | Story Atom `_runner_llm._report_unfinished` | `has_more` only appended a report. Corrected to persist execution findings, block progression and prevent package bypass; full span accounting and bounded continuation remain open. |
| Cloud artifacts | Morpheus `pipeline/production/artifacts.py` | Real ownership-checked immutable storage service; not the complete authoring/job/package lifecycle. |
| Exact prompts | Morpheus `pipeline/directing/prompts.py` | Exact release assembly and hashes pass. No integrated paid director/observer dispatcher or accepted-predecessor loop exists in these modules. |
| Paid execution | `pipeline/ensemble/spend.py`, `persistence/economy.py`, package executor | Existing wallet/spend safeguards must be preserved. They are not the handoff's atomic run-wide micro-USD/attempt/generated-duration reservation and acceptance services. |
| Catalog and boards | `pipeline/handlers/reference_pack.py`; production folder inventory | Existing reference pack does not establish the specified searchable complete catalog/PDF, accepted board or cold export. |
| Images | `pipeline/storyatom/packages/execute.py`, planner/resolver | Existing sequential execution and reference resolution do not prove observation, acceptance or actual predecessor use. |
| Video | existing video handler/package path | Existing clip production does not establish the handoff's adaptive clip intent, observed exit, bounded duration ledger and final timeline. |
| Studio | existing workspace and package views | No new adaptive production service/snapshot is wired. No UI was changed or claimed verified in this increment. |
| Migration/recovery | existing hydration and asset index; earlier probe | Earlier synthetic storage checks were real but not full application recovery. Comprehensive legacy migration/runtime storage audit remains open. |

## Implemented in this increment

Story Atom commit `e4953956880176319524df583d786bfa3e1f66f1`:

- An additive checkpoint ledger records exact authoring subjects as started,
  complete, incomplete or unparsed. Interrupted calls stay unresolved. A later
  complete call supersedes only the same agent, scope and subject; history stays.
- Unfinished waves stop downstream work and later-wave resume cannot bypass
  the owner. CLI authoring failures return exit 2. No new provider call is made.
- Manual packages carry `authoring_incomplete` and have `provider_ready=false`.
  The graph projection preserves findings so graph-only reconstruction retains
  the same blocked package and revision. Final video-v2 materialization retains
  the blocker too. Story fields are untouched.
- Runtime context reaches a fixed point within permitted namespaces, handles
  cycles/renamed handles, reports wrong-scope dependencies and raises on object
  overflow. Explicit diagnostic hop limits report unloaded IDs.

Follow-up commit `79244797e01b42a8b1505fc47d1050d29b401473` permits repairing
upstream waves while retaining a later unfinished subject. This is the final
vendor pin for this increment. Its focused suite passes 21 tests and 16 subtests.

Morpheus's actual package planner rejects this whole-handoff blocker before
reference recovery, filtering, prior-artifact adoption or pricing. Forced and
targeted retries cannot convert it into an optional variant or recoverable clip
gap. Paid artifacts remain stored. The supported submodule and pin file both
name the final published Story Atom commit above; no editable sibling install is used.
Morpheus's SQLite-to-graph recovery also carries completion findings, including
when node counts have not changed or no packaged graph exists. A malformed
present completion ledger fails explicitly. This closes a recovery path that
could otherwise discard the vendor's finding before graph-only recompilation.

## Verification and limits

- Story Atom focused: **21 passed, 16 subtests passed** at `7924479`.
- Story Atom full pytest at `7924479`: **1,606 passed, 198 failed, 5 skipped, 3,656 subtests
  passed**. Fresh untouched-baseline comparison has **zero new failing test
  identities**, with 107 unique failing identities in both (pytest includes
  failed subtests in the displayed failure total). This is not a green suite.
- Morpheus targeted package/artifact/director and recovery regression: **131 passed**.
- Morpheus full backend at `0dc5748c3ea0f7e2bdd6b6e1023c4bb5e693802a`:
  **3,267 passed, 7 failed, 8 skipped, 1 deselected**, 406.10 seconds.
  All seven failing identities match the previous handoff's documented failures;
  no new failing identities appeared. The full suite is not green.
  The committed pin check and 26 supplied prompt checks also pass.
- Real Supabase checkpoint probe: **all eight assertions passed**, using only
  isolated project `ms-test-0d160d3630714dca`. Checkpoint, graph and package were
  uploaded, their original scratch discarded, downloaded through a fresh
  client, and consumed by new pinned Story Atom subprocesses and the real
  Morpheus package planner. All representations remained blocked with identical
  package payload/revision. No provider was invoked. The final probe ran at
  Story Atom `7924479` and also exercised Morpheus's actual graph-recovery
  projection after rehydrating the checkpoint from Storage.

See [MS Authoring Checkpoint Evidence.json](MS%20Authoring%20Checkpoint%20Evidence.json) for exact immutable identities,
checksums and limitations. This proves cloud persistence of these execution
findings. It does not prove full source coverage, an app restart, a second clean
application instance, browser E2E, real generation or cinematic quality.

Reproduce with Python 3.12 and the committed vendor:

```powershell
python -m pytest tests/test_ms_authoring_gate.py tests/test_ms_checkpoint_projection.py tests/test_ms_cloud_artifacts.py tests/test_ms_director_release.py tests/test_storyatom_packages.py tests/test_package_revision_authority.py tests/test_storyatom_graph_read_scope.py tests/test_hydrate_force_refresh.py -q
python scripts/ms_authoring_checkpoint_probe.py
python scripts/bump_story_atom.py --check
```

The cloud probe requires existing server Supabase configuration and test-account
credentials through environment variables. It creates only a fresh `ms-test-*`
project and three synthetic objects, retains them for evidence, and never starts
the gateway or global maintenance. No credentials belong in reports.

## Remaining gates and environment

G1 remains open: complete authored coverage/contract producers and atomic paid
reservations/reconciliation are not implemented. G2-G5 remain open: approved
look wiring, catalog/PDF/boards, adaptive image loop, actual predecessor context,
video/finishing, Studio integration, migration and full release evidence.
T03/T27 have additional real implementation evidence, not blanket acceptance.
No milestone or advertised release scope has been reduced.

Native in-app Browser is now connected; the prior browser-availability blocker
is cleared. Docker's Linux engine remains unavailable. The development Railway
block still has empty project/environment/service/token identifiers and supplies
no isolated Supabase target. The production gateway still starts database-wide
maintenance, so it was not launched under isolated-test-record authorization.
No paid-generation budget has been provided. `STORY_ATOM_READ_TOKEN` is still
absent from the Morpheus repository's secret-name inventory. GitHub CI run
`33958784773` could not start jobs due to account billing/spending restrictions.
CI acceptance and
production container/preview checks remain open.

Next implementation dependency is WP02's durable budget/receipt/acceptance
service alongside WP01's remaining producer contracts. A confirmed isolated
runtime and explicit USD ceiling are required for the later live application and
generation gates. These external prerequisites do not make the unimplemented
requirements complete.

Rollback retains new checkpoint metadata, cloud artifacts and history. Keep
adaptive scheduling disabled. Do not delete receipts/assets or treat removing
a known authoring blocker as a safe production rollback.

Drafts: [Story Atom #101](https://github.com/houseepoch/story-atom/pull/101) and
[Morpheus #675](https://github.com/houseepoch/morpheuse-wire/pull/675).
