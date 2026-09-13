---
tags: [type/report, project/morpheus-wire, reference-images, quality]
updated: 2026-09-13
status: integration-required
---
# Reference input alignment and developer assignments

Base reviewed: PR #787 at `5fe5d2ae1f0c3812df4ea58fdbfad204a6c00c40`, stacked on
#785 at `aa801f2fe8629fe0175bcede6397af80421b16bc`. This increment follows the
owner's confirmation of Q01-Q22 and clarification of actual image references.
No new release approval is implied.

## Product clarification

References are existing cast plate images, location images, prop images and
optional eligible existing frames. Resolve cast -> age -> state to the intended
plate variant; do not turn state metadata into a new mandatory image-generation,
certification or approval stage. Composite plates may supply multiple appearance
components explicitly bound by their selected catalog variant. Prior frames are
useful optional inputs, not automatic substitutes for missing required cast plates.
A video's opening-anchor requirement is separate from optional prior-frame context.

The distinction between source ancestry and reference appearance remains valid.
The existing approved reference catalog is the binding source for these plates,
not a model-generated union of ancestor IDs. Actual media quality is still a
separate output-quality obligation, not something a metadata validator can prove.

## Implemented

- `reference_inputs.py` reads the actual EntityCatalog shape and checks selected
  cast/location/prop plate bindings against actual attachment references. It
  permits eligible existing-frame roles, including temporal anchors, without
  requiring a previous frame for every still.
- The new explicit `ms.catalog_reference_inputs/v1` policy is integrated into
  `validate_selected_bindings`. Trusted media preparation must supply the separate
  CatalogReferenceInputs view. Required states and catalog variants must be both
  properly bound and selected. An unselected catalog item is not a renderer input.
- The existing catalog's ready/approved state and look revision are checked; no
  new approval workflow is added. Exact artifact equality prevents substituted
  bytes. The selected variant's component IDs, not arbitrary source ancestry,
  supply cast-state coverage.
- Old no-policy requests and the earlier experimental state-reference policy
  retain their paths. New production must freeze and enforce its chosen policy;
  removing a policy field must not downgrade a new run.
- Invalid binding IDs now produce a named contract error before dictionary
  lookup. Invalid image MIME metadata also fails as a named contract error.
- [[Sequential Director Developer Handoffs]] assigns four separate developer roles
  and accounts for all Q01-Q22 findings. The mandatory Quality Addendum points to
  that clarification. The older report and original handoff remain historical.

No new database table, provider call, prompt-release activation, vendor pin,
production flag, migration, deployment, protected-main merge or agent automation
was added by this increment.

## Source grounding and local evidence

The previous attached verification bundle was extracted into disposable local
scratch. Existing selected source blobs were checked against the reviewed PR:
reference_bindings.py `599ec67774e81a485de6e5505f6b0db555f5f244`, director_cache.py
`07eb9442172e7460401cc1794535a032cb363351`, sequential_contract.py
`21a4686138374792e49f72c66581f442914821fb`, and unchanged prompts.py
`ac72623c3082430cae34dadb59db4fdd3c7a33b2`. The original handoff matched
`b73333cb12128c6668dc84481eda619a50513bb0` and was left unchanged.

The catalog fields and existing approval/plate behavior were read directly from
`pipeline/directing/visual_preparation.py` at the same reviewed head, blob
`066ad9011e5f4733cffe404b120819ac182449d0`. The new helper uses those fields rather
than requiring a synthetic second catalog or altered vendor output.

The original selected-module suite was rerun first: 60 tests passed. A new module
adds 37 tests using synthetic catalog metadata, through the actual selected-binding
validator with no package-import stubs. The final local run: **97 tests passed,
zero failures or skips**, on Linux/Python 3.13.5. Byte compilation passed.

Cases include existing plates without a new depiction pass; composite state and
condition bindings; optional prior frames and opening anchors; a later entrant
whose plate was not selected; incorrect lineage substitutions; missing/altered
attachments; pending or stale plates; missing required location/prop references;
duplicate metadata; unknown image families; invalid input shapes; and legacy
compatibility. New fixture candidate and catalog lists are deliberately separate
copies to prevent a candidate mutation from also changing the supposed authority.

Commands in the selected-module scratch checkout:

```sh
python -m unittest discover -s tests -p 'test_*.py' -v
python -m compileall -q pipeline/directing tests
```

In a full installed repository, run the new test and all existing relevant suites:

```sh
python -m unittest discover -s tests -p 'test_catalog_reference_inputs.py' -v
```

The evidence JSON records exact changed-source hashes and the log hash. The
handoff download includes the full selected-module test log. Those hashes can be
compared to uploaded Git blobs; the final commit ID is recorded by the PR and
bundle release metadata rather than a self-referential hash in this report.

## Explicit remaining gaps

Production still does not activate this new policy or build CatalogReferenceInputs
inside its actual image/video preparation callers. This increment integrates the
new contract into the shared validator, not the whole Studio-to-provider path.

Agent B must supply the authorized frozen catalog, actual verified attachments,
and eligible frames with current owner/run/revision and temporal checks, then
prove the compiled request really contains them. The helper accepts those inputs
from trusted code; it does not authenticate arbitrary Python callers, fetch bytes,
resolve graph chronology/age/state triggers, or discover omitted clip subjects.
The tests compare metadata, not real pixels or cloud permissions.

All other Q01-Q22 implementation and proof requirements are retained and assigned
in the developer handoff: semantic-only routing; full emits; exact authored
renderer prompts; atomic budgets; rolling tool use; eligible models and video
anchor/reference combinations; finishing/audio/delivery; progressive revision-safe
UI; editing; isolation/security; capacity/cost; recovery/retention; observability;
launch scope and independent final release validation.

No current-runtime read was performed in this increment. Prior Railway/Supabase
snapshots remain dated historical evidence, not newly verified runtime status.
No full-repository Python 3.12, installed vendor, real PostgreSQL, browser,
provider, visual/audio, or cloud-recovery proof is claimed by the 97 tests.

Disposition: changes committed for development and independent integration;
RELEASE HOLD remains under #786. The development handoffs are instructions for
agents the owner starts, not a claim that unattended agents are now running.
